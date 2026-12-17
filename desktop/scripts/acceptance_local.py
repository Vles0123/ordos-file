"""Run B's real executable with --no-open and a disposable copy of the demo database.

Use the business server's Python environment. No UI, system account, external network
or existing user folders are needed. The only input files are the bundled demo fixtures.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
PROJECT = "p-qinghe"
WORD = "青禾牧场到货计划.docx"
SERVER = """
import socket, sys, uvicorn
sys.path.insert(0, sys.argv[1])
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", int(sys.argv[2])))
print(s.getsockname()[1], flush=True)
uvicorn.Server(uvicorn.Config(
    "server.main:app", host="127.0.0.1", port=s.getsockname()[1],
    loop="asyncio", http="h11", ws="none", access_log=False,
    proxy_headers=False, log_level="warning",
)).run(sockets=[s])
"""


def wait_for(check, label, timeout=50):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if value := check():
            return value
        time.sleep(0.18)
    raise AssertionError("Timed out: " + label)


def stop(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=12)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    if proc and proc.stdout:
        proc.stdout.close()


def request(port, route, body=None, *, headers=None, expected=200):
    client = http.client.HTTPConnection(HOST, port, timeout=25)
    h = {"X-Nexus": "1", **(headers or {})}
    if isinstance(body, dict):
        h["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    try:
        client.request("GET" if body is None else "POST", route, body, h)
        response = client.getresponse()
        raw = response.read()
        if response.status != expected:
            raise AssertionError(f"{route}: expected {expected}, got {response.status}")
        return raw, response.getheader("Set-Cookie", "").split(";", 1)[0]
    finally:
        client.close()


def word_version(original, new_text):
    revised = io.BytesIO()
    with (
        ZipFile(io.BytesIO(original)) as source,
        ZipFile(revised, "w", ZIP_DEFLATED) as target,
    ):
        for name in source.namelist():
            data = source.read(name)
            if name == "word/document.xml":
                assert "周三上午".encode() in data
                data = data.replace("周三上午".encode(), new_text.encode())
            target.writestr(name, data)
    return revised.getvalue()


class Demo:
    def __init__(self, base: Path, executable: Path):
        self.base, self.executable = base, executable
        self.backend = self.desk = None
        self.cookie = ""
        self.port = 0
        self.folder = base / "青禾资料"
        self.folder.mkdir()
        # Do not inherit a user's NEXUS_* values, proxy or business credentials.
        keep = (
            "PATH",
            "LANG",
            "SYSTEMROOT",
            "WINDIR",
            "DYLD_FRAMEWORK_PATH",
            "DYLD_LIBRARY_PATH",
        )
        self.env = {k: os.environ[k] for k in keep if k in os.environ}
        self.env.update(
            HOME=str(base / "profile"), TMPDIR=str(base), TEMP=str(base), TMP=str(base)
        )

    def start_server(self):
        env = dict(
            self.env,
            NEXUS_DATA_DIR=str(self.base / "business"),
            NEXUS_DEMO="1",
            NEXUS_AI_ENABLED="0",
            NEXUS_INTAKE_OCR="0",
            NEXUS_MAIL_MODE="local",
            NEXUS_SECURE_COOKIES="0",
            NEXUS_ALLOWED_HOSTS=HOST,
        )
        self.backend = subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                SERVER,
                str(HERE.parent),
                str(self.port),
            ],
            cwd=self.base,
            env=env,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        self.port = int(self.backend.stdout.readline())
        self.endpoint = f"http://{HOST}:{self.port}"

        def ready():
            assert self.backend.poll() is None, "demo server exited during setup"
            try:
                return self.api("/health?menu=true")
            except (OSError, http.client.HTTPException):
                return None

        result = wait_for(ready, "business startup")
        assert result["app"] == "nexus" and result["version"].startswith("1.3.")
        assert result["ok"] and result["demo"] and result["mail_mode"] == "local"

    def api(self, route, body=None, **headers):
        raw, cookie = request(
            self.port, "/api" + route, body, headers={"Cookie": self.cookie, **headers}
        )
        if route == "/login":
            assert cookie.startswith("nexus_research13_session="), "wrong B session cookie"
            self.cookie = cookie
        return json.loads(raw)

    def start_desk(self):
        env = dict(
            self.env,
            NEXUS_DESK_13_HOME=str(self.base / "state-b"),
            NEXUS_DESK_HOME=str(self.base / "never-use-a"),
        )
        self.desk = subprocess.Popen(
            [str(self.executable), "--no-open"],
            cwd=self.base,
            env=env,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        assert "桌面助手 1.3" in self.desk.stdout.readline()
        local = re.fullmatch(
            r"http://127\.0\.0\.1:(\d+)/#([a-f0-9]{64})",
            self.desk.stdout.readline().strip(),
        )
        assert local, "missing local control page"
        self.control, self.token = int(local[1]), local[2]
        request(self.control, "/local/state", expected=403)
        request(
            self.control,
            "/local/state",
            expected=403,
            headers={
                "Origin": "https://other.invalid",
                "Authorization": "Bearer " + self.token,
            },
        )
        html, _ = request(self.control, "/")
        assert b"http://127.0.0.1:18738" in html and self.token.encode() not in html
        state = self.local("state")
        assert (
            state["endpoint"] == "http://127.0.0.1:18738"
            and state["manual"]
            and not state.get("user")
        )
        login = self.local(
            "login", endpoint=self.endpoint, username="sales", password="Sales@2026"
        )
        ids = {p["id"] for p in login["projects"]}
        assert (
            login["user"]["id"] == "sales" and PROJECT in ids and "p-beimu" not in ids
        )
        assert self.cookie not in json.dumps(login) and "Sales@2026" not in json.dumps(
            login
        )

    def local(self, route, *, expected=200, **payload):
        data, _ = request(
            self.control,
            "/local/" + route,
            None if route == "state" else payload,
            expected=expected,
            headers={
                "Origin": f"http://{HOST}:{self.control}",
                "Authorization": "Bearer " + self.token,
            },
        )
        return json.loads(data)

    def end_desk(self):
        self.local("stop")
        assert "user" not in self.local("logout")
        self.local("quit")
        assert self.desk.wait(timeout=10) == 0
        stop(self.desk)

    def versions(self):
        state = self.api("/state")
        docs = [
            v
            for v in state["documents"]
            if v["name"] == WORD and v["project_id"] == PROJECT
        ]
        assert len(docs) <= 1, "multiple copies of the same Word document"
        if not docs:
            return []
        return sorted(
            (v for v in state["versions"] if v["document_id"] == docs[0]["id"]),
            key=lambda v: v["version"],
        )

    def append_remote(self, data):
        document_id = self.versions()[0]["document_id"]
        boundary = "nexus-proof-of-remote-change"
        parts = [
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
            ).encode()
            for k, v in (("document_id", document_id), ("project_id", PROJECT))
        ]
        parts.extend(
            [
                (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{WORD}"\r\n'
                    "Content-Type: application/octet-stream\r\n\r\n"
                ).encode(),
                data,
                f"\r\n--{boundary}--\r\n".encode(),
            ]
        )
        self.api(
            "/files",
            b"".join(parts),
            **{"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )

    def report(self):
        return self.local("state")["report"]

    def allow(self, count, kbps=0):
        scope = {"path": str(self.folder), "project_id": PROJECT}
        review = self.local("preview", **scope)
        assert review["files"] == count and review["skipped"] == (
            4 if os.name == "nt" else 5
        ), review["skip_reasons"]
        token = review["token"]
        assert self.local("inspect", token=token, query="到货计划")["count"] == 1
        self.local("start", expected=400, token=token, **scope)
        self.local("start", confirmed=True, token=token, kbps=kbps, **scope)

    def run(self, sample_dir):
        for name in (WORD, "分批清单.csv", "跟进记录/周二回访.txt"):
            file = self.folder / name
            file.parent.mkdir(exist_ok=True)
            file.write_bytes((sample_dir / name).read_bytes())
        original = (self.folder / WORD).read_bytes()
        for name in ("~$临时副本.docx", ".hidden.md", "密码/资料.txt", "空白.txt"):
            file = self.folder / name
            file.parent.mkdir(exist_ok=True)
            file.write_bytes(b"" if name == "空白.txt" else b"skip")
        if os.name != "nt":
            (self.base / "outside.txt").write_bytes(b"excluded")
            (self.folder / "link.txt").symlink_to(self.base / "outside.txt")
        large = self.folder / "大样本.csv"
        large.write_bytes(b"12,20261216,225\n" * 153600)
        self.start_server()
        self.api("/login", {"username": "sales", "password": "Sales@2026"})
        self.start_desk()
        self.local("preview", expected=400, project_id="p-beimu", path=str(self.folder))
        assert not self.versions() and not (self.base / "state-b").exists()
        self.allow(4, 256)
        assert not self.versions()
        staging = self.base / "business/staging"
        partial = wait_for(
            lambda: next(
                (p for p in staging.glob("sync-*") if p.stat().st_size >= 131072), None
            ),
            "partial upload",
        )
        assert self.local("pause")["report"]["paused"]
        size = partial.stat().st_size
        time.sleep(1.1)
        assert 0 < size == partial.stat().st_size < large.stat().st_size
        self.local("limit", kbps=1024)
        self.local("resume")
        wait_for(lambda: self.report()["synced"] == 4, "bulk upload")
        assert not partial.exists()
        (v1,) = self.versions()
        assert "周三上午" in self.api(f"/versions/{v1['id']}/content")["text"]
        print(
            "B cookie, project visibility, consent, filtering, pause/resume at",
            size,
            "bytes and V1 passed",
            flush=True,
        )

        def save(data):
            f = self.folder / WORD
            temp = f.with_suffix(".tmp")
            temp.write_bytes(data)
            temp.replace(f)
            self.local("refresh")

        revised = word_version(original, "周三下午")
        save(revised)
        wait_for(lambda: len(self.versions()) == 2, "Word V2")
        v2 = self.versions()[-1]
        content = self.api(f"/versions/{v2['id']}/content")
        assert "周三下午" in content["text"] and "周三下午" in content["summary"]
        assert "周三上午" in self.api(f"/versions/{v1['id']}/content")["text"]
        save(revised)
        wait_for(lambda: self.report()["pending"] == 1, "same-content recheck")
        wait_for(lambda: self.report()["synced"] == 4, "same-content deduplication")
        assert len(self.versions()) == 2
        self.append_remote(word_version(original, "周四上午"))
        save(word_version(original, "周四下午"))
        conflict = wait_for(
            lambda: next(
                (x for x in self.report()["listing"] if x["state"] == "conflict"), None
            ),
            "remote conflict",
        )
        assert len(self.versions()) == 3
        self.local("retry", expected=400, id=conflict["id"])
        self.local("retry", id=conflict["id"], force=True)
        wait_for(lambda: len(self.versions()) == 4, "appended V4")
        print(
            "Atomic Word V2, identical-byte dedup, remote V3 and explicit V4 passed",
            flush=True,
        )
        stop(self.backend)
        save(word_version(original, "周五上午"))
        wait_for(lambda: self.report()["error"], "offline status")
        self.start_server()
        wait_for(lambda: len(self.versions()) == 5, "outage recovery V5")
        wait_for(lambda: self.report()["synced"] == 4, "all synced")
        large.unlink()
        self.local("refresh")
        wait_for(lambda: self.report()["synced"] == 3, "local delete")
        assert any(d["name"] == large.name for d in self.api("/state")["documents"])
        self.end_desk()
        self.start_desk()
        self.allow(3)
        wait_for(lambda: self.report()["synced"] == 3, "desktop restart")
        assert len(self.versions()) == 5
        print(
            "Offline recovery V5, local-only deletion and restart index persistence passed",
            flush=True,
        )
        self.api("/login", {"username": "boss", "password": "Boss@2026"})
        self.api(
            "/archive",
            {
                "entity": "projects",
                "id": PROJECT,
                "archived": True,
                "reason": "虚构验收归档",
            },
        )
        forbidden = self.folder / "归档后不传.txt"
        forbidden.write_bytes(b"must not upload")
        self.local("refresh")
        wait_for(lambda: self.report()["paused"], "archive revocation")
        assert "归档" in self.report()["error"]
        assert not any(
            d["name"] == forbidden.name for d in self.api("/state")["documents"]
        )
        self.end_desk()
        assert not (self.base / "never-use-a").exists()
        records = list((self.base / "state-b/index").glob("deskb11-*.json"))
        assert len(records) == 4
        for p in records:
            data = json.loads(p.read_text())
            assert set(data) == {"v", "hash"}
            assert re.fullmatch("[0-9a-f]{64}", data["hash"])
            assert not any(
                x in p.read_text()
                for x in ("青禾", "Sales@2026", self.endpoint, str(self.folder))
            )
        assert (
            hashlib.sha256(original).digest()
            == hashlib.sha256((sample_dir / WORD).read_bytes()).digest()
        )
        print(
            "Archive pauses uploads, A/B data and journal isolation, logout and quit passed",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--samples", type=Path, default=HERE / "示例工作目录")
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="nexus-v13-e2e-", dir=args.work.resolve()
    ) as tmp:
        demo = Demo(Path(tmp), args.executable.resolve())
        try:
            demo.run(args.samples.resolve())
        finally:
            stop(demo.desk)
            stop(demo.backend)
    print("NEXUS_DESKTOP_13_LOCAL_E2E_PASS")


if __name__ == "__main__":
    main()
