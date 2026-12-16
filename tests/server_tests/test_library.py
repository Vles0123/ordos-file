from __future__ import annotations

import hashlib
import os
import threading
import time

import pytest
from fastapi.testclient import TestClient

from server import indexer
from server.config import MIB
from server.main import create_app
from server.objects import object_path
from server.store import digest

from .conftest import archive, get_row, login, post, upload


def test_multipart_relationships_dedup_and_search(client):
    login(client, "sales")
    data = "供货说明\n订单 BZ-1001\n合计 382.50 元\n草捆收货安排".encode()
    name = "装运说明.txt"
    doc = upload(client, name=name, raw=data, project_id="p-qinghe", note="仓库上传")
    assert doc["sha256"] == digest(data)
    same = upload(client, name=name, raw=data, document_id=doc["id"])
    assert same == doc
    other = upload(client, name="跨入口副本.txt", raw=data, customer_id="c-yunshan")
    assert other["id"] != doc["id"] and other["sha256"] == doc["sha256"]
    cfg = client.app.state.cfg
    assert len(list(cfg.blobs.rglob(doc["sha256"]))) == 1
    row = get_row(client, "documents", doc["id"])
    assert [row[k] for k in ("project_id", "opportunity_id", "customer_id")] == ["p-qinghe", "o-qinghe", "c-qinghe"]
    upload(client, project_id="p-qinghe", customer_id="c-yunshan", status=400)
    upload(client, document_id=doc["id"], customer_id="c-yunshan", status=409)
    changed = upload(client, name=name, raw=b"revised", document_id=doc["id"])
    assert changed["version"] == 2 and changed["version_id"] != doc["version_id"]
    assert get_row(client, "documents", doc["id"])["latest_version_id"] == changed["version_id"]
    url = "/api/versions/" + doc["version_id"]
    preview = client.get(url + "/preview")
    assert preview.content == data
    assert preview.headers["content-type"].startswith("text/plain") and "inline" in preview.headers["content-disposition"]
    assert "nosniff" in preview.headers["x-content-type-options"]
    download = client.get(url + "/download")
    assert download.content == data and "attachment" in download.headers["content-disposition"]
    content = client.get(url + "/content").json()
    assert "合计" in content["text"] and content["engine"] == "extract"
    assert post(client, "versions/" + doc["version_id"] + "/analyze") == content
    hits = client.get("/api/search", params={"q": "bz-1001"}).json()["items"]
    assert {item["version_id"] for item in hits} == {doc["version_id"], other["version_id"]}
    assert all("BZ-1001" in item["excerpt"] for item in hits)
    assert client.get("/api/search?q=").json()["items"] == []
    checked = client.post("/api/check-file", files={"file": ("renamed.txt", data)}).json()
    assert set(checked["version_ids"]) == {doc["version_id"], other["version_id"]}
    assert not checked["delivery_ids"]
    assert client.get(url + "/verify").json() == {"ok": True, "sha256": digest(data)}
    restored = upload(client, name=name, raw=data, document_id=doc["id"])
    assert restored["version"] == 3 and restored["sha256"] == doc["sha256"]


def test_multipart_size_filename_and_preview(sandbox, monkeypatch):
    monkeypatch.setenv("NEXUS_MAX_FILE_MB", "1")
    with TestClient(create_app(sandbox), headers={"X-Nexus": "1"}) as client:
        login(client, "ops")
        for bad in ("../invalid.txt", "x/invalid.txt", "界" * 81 + ".txt"):
            upload(client, name=bad, project_id="p-beimu", status=400)
        upload(client, raw=b"", project_id="p-beimu", status=400)
        upload(client, raw=b"x" * (MIB + 1), project_id="p-beimu", status=413)
        upload(client, raw=b"y" * (3 * MIB), project_id="p-beimu", status=413)
        assert not any(client.app.state.cfg.spool.iterdir())
        pdf = upload(client, name="not-a-pdf.pdf", raw=b"ordinary text", project_id="p-beimu")
        assert client.get(f"/api/versions/{pdf['version_id']}/preview").status_code == 415
        binary = upload(client, name="record.bin", project_id="p-beimu", raw=b"\x00" * MIB)
        assert client.get(f"/api/versions/{binary['version_id']}/preview").status_code == 415
        assert client.get(f"/api/versions/{binary['version_id']}/content").json()["engine"] == "none"


def test_dedup_and_entity_tamper_detection(client):
    login(client)
    record = upload(client, project_id="p-beimu", raw=b"known content")
    path = object_path(client.app.state.cfg, record["sha256"])
    path.write_bytes(b"changed")
    verify = client.get(f"/api/versions/{record['version_id']}/verify").json()
    assert verify == {"ok": False, "sha256": digest(b"changed")}
    overview = client.get("/api/audit/verify?blobs=1").json()
    assert not overview["ok"] and overview["corrupt_version_ids"] == [record["version_id"]]
    upload(client, raw=b"known content", project_id="p-beimu", status=409)
    post(client, f"versions/{record['version_id']}/analyze", status=409)
    path.unlink()
    assert client.get(f"/api/versions/{record['version_id']}/download").status_code == 409
    assert client.get(f"/api/versions/{record['version_id']}/verify").json() == {"ok": False, "sha256": ""}


def test_manual_and_queue_local_only(sandbox, monkeypatch):
    analyzed = threading.Event()
    calls = []

    def local(path, name):
        calls.append(name)
        result = indexer.extract(path, name)
        result.update(summary="仅本机测试", engine="ollama:offline-test")
        analyzed.set()
        return result

    monkeypatch.setattr(indexer, "analyze", local)
    monkeypatch.setenv("NEXUS_AI_ENABLED", "1")
    with TestClient(create_app(sandbox), headers={"X-Nexus": "1"}) as client:
        login(client)
        doc = upload(client, project_id="p-beimu", name="本地测试.txt", raw="本地文件".encode())
        assert analyzed.wait(5)
        endpoint = f"/api/versions/{doc['version_id']}/content"
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if client.get(endpoint).json()["engine"] == "ollama:offline-test":
                break
        assert client.get(endpoint).json()["summary"] == "仅本机测试"
        assert calls == ["本地测试.txt"]
        manual = post(client, f"versions/{doc['version_id']}/analyze")
        assert manual["summary"] == "仅本机测试"
        assert len(calls) == 2


def chunk(client, uid, offset, body, status=200):
    response = client.post(f"/api/sync/{uid}/chunk?offset={offset}", content=body,
                           headers={"Content-Type": "application/octet-stream"})
    assert response.status_code == status, response.text
    return response.json()


def begin_args(body, sync_key="desk.42", name="本地报价.txt", project="p-qinghe", last=""):
    return dict(project_id=project, sync_key=sync_key, name=name, size=len(body), sha256=digest(body),
                last_version_id=last)


def test_sync_resume_confirmation_conflict_and_integrity(client):
    login(client, "sales")
    status = "/api/sync/status?project_id=p-qinghe&sync_key=desk.42"
    assert client.get(status).json() == {"exists": False}
    first = b"offline data changes"
    begin = begin_args(first)
    post(client, "sync/begin", {**begin, "size": 0}, 400)
    post(client, "sync/begin", {**begin, "size": 1024 * MIB + 1}, 413)
    post(client, "sync/begin", {**begin, "sync_key": "folder/file"}, 400)
    post(client, "sync/begin", {**begin, "project_id": "p-beimu"}, 404)
    job = post(client, "sync/begin", begin)
    key = job["id"]
    assert job["offset"] == 0 and job["complete"] is False
    assert chunk(client, key, 0, first[:7])["offset"] == 7
    chunk(client, key, 3, first[:3], 409)
    chunk(client, key, 7, first, 413)
    post(client, f"sync/{key}/finish", status=409)
    login(client, "ops")
    chunk(client, key, 7, b"z", 404)
    login(client, "sales")
    resumed = post(client, "sync/begin", begin)
    assert resumed["id"] == key and resumed["offset"] == 7
    chunk(client, key, 7, first[7:])
    sent = post(client, f"sync/{key}/finish")
    assert sent["complete"] and sent["version"] == 1 and sent["sha256"] == digest(first)
    assert post(client, "sync/begin", begin) == sent
    head = client.get(status).json()
    assert head["exists"] and head["version_id"] == sent["version_id"]
    more = b"second version"
    post(client, "sync/begin", begin_args(more), 409)
    start2 = begin_args(more, last=sent["version_id"])
    job = post(client, "sync/begin", start2)["id"]
    chunk(client, job, 0, b"z" * len(more))
    post(client, f"sync/{job}/finish", status=409)
    job2 = post(client, "sync/begin", start2)
    assert job2["id"] != job and job2["offset"] == 0
    chunk(client, job2["id"], 0, more)
    remote = upload(client, document_id=sent["id"], raw=b"browser edit")
    post(client, f"sync/{job2['id']}/finish", status=409)
    confirm = {**start2, "last_version_id": remote["version_id"]}
    key = post(client, "sync/begin", confirm)["id"]
    chunk(client, key, 0, more)
    final = post(client, f"sync/{key}/finish")
    assert final["version"] == 3 and final["id"] == sent["id"]
    assert client.get(f"/api/versions/{final['version_id']}/download").content == more
    assert not any(client.app.state.cfg.spool.iterdir())
    login(client)
    archive(client, "projects", "p-qinghe")
    login(client, "sales")
    assert client.get(status).status_code == 409
    assert "归档" in client.get(status).json()["detail"]


def test_sync_multipart_and_chunk_are_interoperable(client):
    login(client, "sales")
    first = upload(client, project_id="p-qinghe", sync_key="desk-demo", raw=b"source")
    same = upload(client, project_id="p-qinghe", sync_key="desk-demo", raw=b"source")
    assert first == same
    args = begin_args(b"source", sync_key="desk-demo")
    assert post(client, "sync/begin", args)["version_id"] == first["version_id"]
    login(client, "ops")
    independent = upload(client, project_id="p-qinghe", sync_key="desk-demo", raw=b"source")
    assert first["id"] != independent["id"] and first["sha256"] == independent["sha256"]


@pytest.mark.skipif(os.environ.get("NEXUS_TEST_LARGE") != "1", reason="Opt-in 1 GiB transfer and disk check")
def test_stream_real_gib_in_256_parts(client):
    login(client, "ops")
    block = bytes(range(256)) * (4 * MIB // 256)
    expected = hashlib.sha256()
    for _ in range(256):
        expected.update(block)
    data = dict(sync_key="one-gib", project_id="p-beimu", size=1024 * MIB,
                name="资料.bin", sha256=expected.hexdigest())
    key = post(client, "sync/begin", data)["id"]
    try:
        for index in range(256):
            assert chunk(client, key, len(block) * index, block)["offset"] == len(block) * (index + 1)
        response = post(client, f"sync/{key}/finish")
        assert response["sha256"] == expected.hexdigest()
        assert client.get(f"/api/versions/{response['version_id']}/verify").json()["ok"]
        assert get_row(client, "versions", response["version_id"])["size"] == 1024 * MIB
    finally:
        object_path(client.app.state.cfg, expected.hexdigest()).unlink(missing_ok=True)


@pytest.mark.skipif(os.environ.get("NEXUS_TEST_LARGE") != "1", reason="Opt-in 1 GiB multipart over loopback")
def test_browser_multipart_real_gib_local_ephemeral_server(sandbox):
    """Exercise the ordinary browser route, without buffering 1 GiB inside an HTTP test client."""
    import http.client
    import json
    import socket

    import uvicorn

    app = create_app(sandbox)
    ready = threading.Event()

    class LocalServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            ready.set()

    block = bytes(reversed(range(256))) * (4 * MIB // 256)
    expected = hashlib.sha256()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        config = uvicorn.Config(app, log_level="error", access_log=False, ws="none")
        service = LocalServer(config)
        worker = threading.Thread(target=service.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        http_session = http.client.HTTPConnection(*sock.getsockname(), timeout=90)
        try:
            assert ready.wait(15)
            security = {"X-Nexus": "1", "Content-Type": "application/json"}
            http_session.request("POST", "/api/login",
                                 json.dumps({"username": "ops", "password": "Ops@2026"}), headers=security)
            response = http_session.getresponse()
            assert response.status == 200
            cookie = response.getheader("Set-Cookie").partition(";")[0]
            response.read()
            boundary = "nexus-local-gib-boundary"
            start = (f'--{boundary}\r\nContent-Disposition: form-data; name="project_id"\r\n\r\np-beimu\r\n'
                     f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="large.bin"\r\n'
                     'Content-Type: application/octet-stream\r\n\r\n').encode()
            end = f"\r\n--{boundary}--\r\n".encode()
            http_session.putrequest("POST", "/api/files")
            for key, value in {"X-Nexus": "1", "Cookie": cookie,
                               "Content-Type": f"multipart/form-data; boundary={boundary}",
                               "Content-Length": str(len(start) + len(block) * 256 + len(end))}.items():
                http_session.putheader(key, value)
            http_session.endheaders()
            http_session.send(start)
            for _ in range(256):
                http_session.send(block)
                expected.update(block)
            http_session.send(end)
            response = http_session.getresponse()
            raw = response.read()
            assert response.status == 200, raw
            uploaded = json.loads(raw)
            assert uploaded["sha256"] == expected.hexdigest()
            route = f"/api/versions/{uploaded['version_id']}"
            http_session.request("GET", route + "/verify", headers={"Cookie": cookie})
            assert json.loads(http_session.getresponse().read()) == {"ok": True, "sha256": expected.hexdigest()}
            http_session.request("GET", route + "/download",
                                 headers={"Cookie": cookie, "Range": "bytes=-100"})
            response = http_session.getresponse()
            assert response.status == 206 and response.read() == block[-100:]
        finally:
            http_session.close()
            service.should_exit = True
            worker.join(timeout=15)
            assert not worker.is_alive()
            object_path(app.state.cfg, expected.hexdigest()).unlink(missing_ok=True)
