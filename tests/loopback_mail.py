"""一次性本机 SMTP 验收。仅使用回环地址、临时信任与虚构的 .test 收件人。

Run from root: python -B tests/loopback_mail.py
"""
from __future__ import annotations

import ipaddress
import os
import socket
import ssl
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server.config import Settings
from server.main import create_app
from server.store import initialize

HOST = "127.0.0.1"
FROM, TO, CC = "delivery@example.test", "client@example.test", "archive@example.test"


def certificate(tmp: Path):
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Nexus loopback only")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=2)).not_valid_after(now + timedelta(minutes=20))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(HOST))]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256()))
    crt, pem = tmp / "loop.crt", tmp / "loop.key"
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(crt, pem)
    return context, crt


def receive(listener, context, mode, partial):
    """Receive exactly one TLS-protected transaction. No relay and no filesystem access."""
    conn, ip = listener.accept()
    assert ip[0] == HOST
    conn.settimeout(10)
    if mode == "ssl":
        conn = context.wrap_socket(conn, server_side=True)
    stream = conn.makefile("rb")
    def reply(line):
        conn.sendall(line.encode("ascii") + b"\r\n")
    def read():
        line = stream.readline(65537)
        assert line.endswith(b"\r\n") and len(line) <= 65536
        return line
    def expect(prefix):
        line = read().decode("ascii").lower()
        assert line.startswith(prefix), (line, prefix)
    try:
        reply("220 audit.example.test ESMTP")
        expect("ehlo ")
        if mode == "starttls":
            reply("250-audit.example.test\r\n250 STARTTLS")
            expect("starttls")
            reply("220 start TLS")
            stream.close()
            conn = context.wrap_socket(conn, server_side=True)
            stream = conn.makefile("rb")
            expect("ehlo ")
        version = conn.version()
        assert version in {"TLSv1.2", "TLSv1.3"}
        reply("250 audit.example.test")
        expect("mail from:<" + FROM + ">")
        reply("250 sender ok")
        for addr in (TO, CC):
            expect("rcpt to:<" + addr + ">")
            reply("550 archive refused" if partial and addr == CC else "250 recipient ok")
        expect("data")
        reply("354 send message")
        raw = bytearray()
        while (line := read()) != b".\r\n":
            raw.extend(line[1:] if line.startswith(b"..") else line)
            assert len(raw) < 512 * 1024
        reply("250 accepted")
        expect("quit")
        reply("221 bye")
        return version, bytes(raw)
    finally:
        stream.close()
        conn.close()


def exercise(tmp, mode, partial=False):
    context, crt = certificate(tmp)
    data = tmp / "data"
    initialize(Settings.read(data, env={}))
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
        listener.bind((HOST, 0))
        listener.listen(1)
        listener.settimeout(12)
        port = listener.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith("NEXUS_")}
        env.update(SSL_CERT_FILE=str(crt), NEXUS_MAIL_MODE="smtp", NEXUS_SMTP_HOST=HOST,
                   NEXUS_SMTP_PORT=str(port), NEXUS_SMTP_TLS=mode, NEXUS_MAIL_FROM=FROM,
                   NEXUS_ARCHIVE_EMAIL=CC, NEXUS_DEMO="1", NEXUS_AI_ENABLED="0")
        with patch.dict(os.environ, env, clear=True), TestClient(
                create_app(data), headers={"X-Nexus": "1"}) as client:
            def post(path, expected=200, **kw):
                r = client.post("/api/" + path, json=kw)
                assert r.status_code == expected, (path, r.text)
                return r.json()
            def state():
                return client.get("/api/state").json()
            post("login", username="ops", password="Ops@2026")
            rows = state()
            doc = next(x for x in rows["documents"] if x["name"] == "第二批交付清单.pdf")
            v2 = next(x for x in rows["versions"] if x["document_id"] == doc["id"] and x["version"] == 2)
            ids = [v2["id"]]
            key = post("deliveries", project_id="p-beimu", title="第二批交付（隔离测试）",
                       body="请复核第二批清单。\n.逐行验证\n..保留前导点", to_email=TO, version_ids=ids)["id"]
            url = "deliveries/" + key
            def row():
                return next(d for d in state()["deliveries"] if d["id"] == key)
            payload = dict(version_ids=ids, updated_at=row()["updated_at"])
            received = pool.submit(receive, listener, context, mode, partial)
            reply = post(url + "/send", 502 if partial else 200, **payload)
            tls, raw = received.result(timeout=15)
            message = BytesParser(policy=policy.default).parsebytes(raw)
            assert [str(message[k]) for k in ("From", "To", "Cc", "X-Nexus-Mode")] == [FROM, TO, CC, "smtp"]
            assert str(message["Message-ID"]) == row()["message_id"] and str(message["X-Nexus-Delivery"]) == key
            attachment, = message.iter_attachments()
            binary = attachment.get_payload(decode=True)
            assert binary == (ROOT / "server/samples/bm-delivery-v2.pdf").read_bytes()
            assert sha256(binary).hexdigest() == v2["sha256"]
            if partial:
                assert row()["status"] == "failed" and "部分邮箱" in reply["detail"]
                assert client.get("/api/" + url + "/eml").status_code == 409
                post(url + "/send", 409, **payload)
                print(f"PASS {mode} {tls} · 留档地址拒收，状态未确认，禁止直接重送及导出成功凭证")
            else:
                assert row()["status"] == "sent"
                assert client.get("/api/" + url + "/eml").content == raw
                assert client.get("/api/" + url + "/verify").json()["ok"]
                post(url + "/send", **payload)
                print(f"PASS {mode} {tls} · 两名信封收件人、邮件头、锁定 V2、原始 EML {len(raw)} 字节完全一致")
            listener.settimeout(0.15)
            try:
                extra, _ = listener.accept()
            except TimeoutError:
                return
            extra.close()
            raise AssertionError("Unexpected second SMTP transaction")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O so assertions are enabled")
    for method, failed in (("ssl", False), ("starttls", False), ("starttls", True)):
        with tempfile.TemporaryDirectory(prefix="nexus-loop-") as folder:
            exercise(Path(folder), method, failed)

