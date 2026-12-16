from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
from threading import Event

import pytest
from fastapi.testclient import TestClient

from server import mail
from server.config import MIB, Settings
from server.main import create_app
from server.objects import object_path
from server.store import digest, transaction

from .conftest import archive, get_row, login, post, state, upload


def parse(raw):
    return BytesParser(policy=policy.default).parsebytes(raw)


def test_beimu_cross_year_delivery_is_v2_not_latest(client):
    login(client)
    full = state(client)
    doc = next(x for x in full["documents"] if x["name"] == "第二批交付清单.pdf")
    assert (doc["customer_id"], doc["opportunity_id"], doc["project_id"]) == ("c-beimu", "o-beimu", "p-beimu")
    versions = {v["version"]: v for v in full["versions"] if v["document_id"] == doc["id"]}
    assert versions[2]["created_at"][:10] == "2025-12-28"
    assert versions[3]["created_at"][:10] == "2026-01-03"
    assert doc["latest_version_id"] == versions[3]["id"]
    assert "129,600.00" in versions[2]["summary"] and "118.50" in versions[3]["summary"]
    sent = next(x for x in full["deliveries"] if versions[2]["id"] in x["version_ids"])
    assert sent["status"] == "sent" and sent["mode"] == "local"
    message = parse(client.get(f"/api/deliveries/{sent['id']}/eml").content)
    assert str(message["Message-ID"]) == sent["message_id"]
    assert str(message["Cc"]) == full["config"]["cc_email"]
    raw = next(message.iter_attachments()).get_payload(decode=True)
    assert digest(raw) == versions[2]["sha256"] and digest(raw) != versions[3]["sha256"]
    assert raw == client.get(f"/api/versions/{versions[2]['id']}/preview").content
    assert raw.startswith(b"%PDF-")
    result = client.post("/api/check-file", files={"file": ("renamed", raw)}).json()
    assert result["version_ids"] == [versions[2]["id"]] and result["delivery_ids"] == [sent["id"]]
    login(client, "sales")
    result = client.post("/api/check-file", files={"file": ("renamed", raw)}).json()
    assert not result["version_ids"] and not result["delivery_ids"]


def test_delivery_freezes_bytes_multiple_attachments_and_supports_archive(client):
    login(client, "sales")
    one = "甲方确认函\n完整保留原文换行\n".encode()
    two = b"\x01\x00\x80\xff\n"
    v1 = upload(client, project_id="p-qinghe", raw=one, name="确认函.txt")
    other = upload(client, project_id="p-qinghe", raw=two, name="附件.bin")
    refs = [v1["version_id"], other["version_id"]]
    data = dict(project_id="p-qinghe", title="青禾草捆签收资料", to_email="qinghe@example.test",
                version_ids=refs, cc_email="ignored@example.test", body="请查收。", due_date="2026-12-20")
    post(client, "deliveries", data, 403)
    login(client, "ops")
    for address in ("invalid", "bad@example.test\nBcc: other@example.test", "two@example.test,a@example.test",
                    "archive@example.test"):
        post(client, "deliveries", {**data, "to_email": address}, 400)
    post(client, "deliveries", {**data, "version_ids": []}, 400)
    post(client, "deliveries", {**data, "version_ids": [refs[0], refs[0]]}, 400)
    post(client, "deliveries", {**data, "project_id": "p-yunshan"}, 400)
    key = post(client, "deliveries", data)["id"]
    url = f"deliveries/{key}"
    draft = get_row(client, "deliveries", key)
    assert draft["status"] == "draft" and draft["cc_email"] == "archive@example.test"
    assert client.get(f"/api/{url}/eml").status_code == 409
    post(client, url + "/send", dict(version_ids=[refs[0]]), 409)
    post(client, url + "/send", dict(version_ids=refs, updated_at="stale"), 409)
    post(client, url, {"to_email": "qinghe.ops@example.test", "updated_at": draft["updated_at"]})
    revised = get_row(client, "deliveries", key)
    upload(client, document_id=v1["id"], name="确认函.txt", raw=b"newer draft")
    send_data = dict(version_ids=refs, updated_at=revised["updated_at"])
    post(client, url + "/send", send_data)
    sent = get_row(client, "deliveries", key)
    post(client, url + "/send", send_data)
    assert get_row(client, "deliveries", key) == sent
    assert sent["status"] == "sent" and sent["user_id"] == "ops" and sent["sent_at"] and sent["message_id"]
    post(client, url, {"body": "更改"}, 409)
    evidence = client.get(f"/api/{url}/eml")
    msg = parse(evidence.content)
    assert str(msg["To"]) == "qinghe.ops@example.test"
    assert str(msg["Cc"]) == "archive@example.test"
    assert str(msg["Subject"]) == "青禾草捆签收资料"
    assert str(msg["X-Nexus-Mode"]) == "local"
    parts = list(msg.iter_attachments())
    assert [x.get_payload(decode=True) for x in parts] == [one, two]
    assert [x.get_filename() for x in parts] == ["确认函.txt", "附件.bin"]
    assert [str(x["X-Nexus-SHA256"]).strip() for x in parts] == [digest(one), digest(two)]
    archive(client, "deliveries", key)
    assert client.get(f"/api/{url}/eml").content == evidence.content
    archive(client, "deliveries", key, False)
    login(client)
    assert len([a for a in state(client)["audit"] if a["action"] == "本地模拟发送" and a["entity_id"] == key]) == 1
    cfg = client.app.state.cfg
    object_path(cfg, digest(evidence.content)).write_bytes(b"broken")
    assert client.get(f"/api/{url}/eml").status_code == 409
    assert client.get("/api/audit/verify?blobs=1").json()["corrupt_delivery_ids"] == [key]


def test_bounded_mail_and_tampered_attachment_never_sent(sandbox, monkeypatch):
    monkeypatch.setenv("NEXUS_MAX_MAIL_MB", "1")
    with TestClient(create_app(sandbox), headers={"X-Nexus": "1"}) as client:
        login(client)
        big = upload(client, name="data.bin", project_id="p-beimu", raw=b"z" * (MIB + 1))
        data = dict(project_id="p-beimu", title="草捆签收资料", to_email="buyer@example.test")
        post(client, "deliveries", {**data, "version_ids": [big["version_id"]]}, 413)
        doc = upload(client, project_id="p-beimu", raw=b"ok")
        ids = [doc["version_id"]]
        key = post(client, "deliveries", {**data, "version_ids": ids})["id"]
        object_path(client.app.state.cfg, doc["sha256"]).write_bytes(b"xx")
        post(client, f"deliveries/{key}/send", {"version_ids": ids}, 409)
        assert get_row(client, "deliveries", key)["status"] == "draft"


def test_inflight_send_serialized_without_holding_writer(client, monkeypatch):
    login(client)
    started, finish = Event(), Event()
    calls = []

    def offline(cfg, raw, to, cc):
        calls.append((to, cc))
        started.set()
        assert finish.wait(4)
        return ""

    monkeypatch.setattr(mail, "transport", offline)
    draft = next(d for d in state(client)["deliveries"] if d["status"] == "draft")
    route = f"deliveries/{draft['id']}/send"
    data = dict(version_ids=draft["version_ids"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        active = pool.submit(post, client, route, data)
        assert started.wait(3)
        try:
            post(client, route, data, 409)
            post(client, "backups", {"passphrase": "12345678"}, 409)
            archive(client, "deliveries", draft["id"], status=409)
            post(client, "customers", dict(name="发件期间仍可写入", kind="customer"))
        finally:
            finish.set()
        assert active.result(timeout=4)["id"] == draft["id"]
    post(client, route, data)
    assert len(calls) == 1


def test_mock_smtp_partial_failure_needs_confirmation_and_resave(monkeypatch, sandbox):
    with pytest.raises(RuntimeError):
        Settings.read(sandbox, env={"NEXUS_MAIL_MODE": "smtp"})
    monkeypatch.setenv("NEXUS_MAIL_MODE", "smtp")
    monkeypatch.setenv("NEXUS_SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("NEXUS_SMTP_TLS", "starttls")
    calls = []

    class LocalStub:
        def __init__(self, *args, **kwargs):
            calls.append("connect")

        def starttls(self, context):
            calls.append("tls")

        def sendmail(self, sender, recipients, body):
            assert recipients == ["buyer@example.test", "archive@example.test"]
            assert parse(body)["X-Nexus-Mode"] == "smtp"
            calls.append(body)
            return {"archive@example.test": (550, "test-only")} if len(calls) == 3 else {}

        def quit(self):
            calls.append("quit")

    monkeypatch.setattr(mail.smtplib, "SMTP", LocalStub)
    with TestClient(create_app(sandbox), headers={"X-Nexus": "1"}) as client:
        login(client)
        draft = next(d for d in state(client)["deliveries"] if d["status"] == "draft")
        url = f"deliveries/{draft['id']}"
        body = dict(version_ids=draft["version_ids"])
        post(client, url + "/send", body, 409)  # sender mode changed
        post(client, url, dict(to_email="buyer@example.test"))
        post(client, url + "/send", body, 502)
        failed = get_row(client, "deliveries", draft["id"])
        assert failed["status"] == "failed" and "部分" in failed["error"]
        post(client, url + "/send", body, 409)
        post(client, url, dict(body="人工已核对，重新发送"))
        post(client, url + "/send", body)
        assert calls[:2] == ["connect", "tls"] and len(calls) == 8
        assert client.get(f"/api/{url}/eml").content == calls[6]


def test_startup_recovers_uncertain_send_without_retry(sandbox):
    cfg = Settings.read(sandbox)
    with transaction(cfg.db) as db:
        key = db.execute("SELECT id FROM deliveries WHERE status='draft'").fetchone()[0]
        db.execute("UPDATE deliveries SET status='sending' WHERE id=?", (key,))
    with TestClient(create_app(sandbox), headers={"X-Nexus": "1"}) as client:
        login(client)
        row = get_row(client, "deliveries", key)
        assert row["status"] == "failed" and "中断" in row["error"]


def test_independent_eml_checks_headers_attachment_bytes_and_permissions(client):
    login(client, "ops")
    doc = upload(client, raw=b"version1", project_id="p-beimu", name="签收清单.txt")
    nested = upload(client, raw=b"Subject: sample\r\n\r\nbody\r\n", project_id="p-beimu", name="回函.eml")
    vids = [doc["version_id"], nested["version_id"]]
    key = post(client, "deliveries", dict(project_id="p-beimu", to_email="beimu@example.test",
               title="北牧交付", version_ids=vids))["id"]
    url = f"/api/deliveries/{key}"
    assert client.get(url + "/verify").status_code == 409
    post(client, f"deliveries/{key}/send", {"version_ids": vids})
    upload(client, document_id=doc["id"], raw=b"version2")
    verified = client.get(url + "/verify").json()
    assert verified["ok"] and verified["headers_ok"] and verified["eml_ok"]
    assert [a["sha256"] for a in verified["attachments"]] == [doc["sha256"], nested["sha256"]]
    login(client, "sales")
    assert client.get(url + "/verify").status_code == 404
    login(client)
    raw = client.get(url + "/eml").content
    path = object_path(client.app.state.cfg, digest(raw))
    path.write_bytes(raw.replace(b"beimu@example.test", b"other@example.test"))
    changed = client.get(url + "/verify").json()
    assert not changed["ok"] and not changed["headers_ok"] and not changed["eml_ok"]
    assert all(a["ok"] for a in changed["attachments"])
    import base64
    path.write_bytes(raw.replace(base64.b64encode(b"version1"), base64.b64encode(b"versionX")))
    changed = client.get(url + "/verify").json()
    assert changed["headers_ok"] and not changed["eml_ok"] and not changed["ok"]
    assert changed["attachments"][0]["sha256"] == digest(b"versionX")
    assert not changed["attachments"][0]["ok"] and changed["attachments"][1]["ok"]
    path.unlink()
    absent = client.get(url + "/verify").json()
    assert not absent["ok"] and not absent["headers_ok"] and not absent["eml_ok"]
    assert not any(a["sha256"] for a in absent["attachments"])
    sample = next(d for d in state(client)["deliveries"] if "第二批交付清单" in d["title"])
    assert client.get(f"/api/deliveries/{sample['id']}/verify").json()["ok"]
