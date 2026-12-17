"""Only temp folders and an in-process demo. No real mounts, accounts or external services."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import threading

import pytest

from server import backup, nas
from server.store import transaction, verify_audit

from .conftest import login, post, state

PASSPHRASE = "disposable sample for tests"
pytestmark = pytest.mark.skipif(os.name != "posix", reason="mounted service requires POSIX")


@pytest.fixture
def volume(client, tmp_path, monkeypatch):
    folder = (tmp_path / "专用存档").resolve()
    folder.mkdir()
    token = secrets.token_hex(16)
    (folder / nas.MARKER).write_text(token + "\n")
    monkeypatch.setenv("NEXUS_NAS_DIR", str(folder))
    monkeypatch.setenv("NEXUS_NAS_VOLUME_ID", token)
    monkeypatch.setenv("NEXUS_NAS_MIB_PER_SEC", "256")
    client.app.state.nas = nas.ArchiveJobs(client.app.state.cfg)
    return folder


@pytest.fixture
def created(client, volume):
    login(client)
    key = post(client, "backups", {"passphrase": PASSPHRASE})["id"]
    src = backup.local_path(client.app.state.cfg, key)
    return key, src


def inspect(client):
    r = client.get("/api/nas/status")
    assert r.status_code == 200, r.text
    return r.json()


def finish(client):
    worker = client.app.state.nas.thread
    worker.join(10)
    assert not worker.is_alive()
    job = inspect(client)["job"]
    assert job["running"] is False
    return job


def start(client, key):
    job = post(client, "nas/backups/" + key, {"confirm": True}, 202)
    assert job["running"] and job["phase"] == "starting" and job["backup_id"] == key
    return job


def test_disabled_by_default_and_unauthenticated(client):
    assert client.get("/api/nas/status").status_code == 401
    login(client)
    assert state(client)["config"]["nas_api"] is True
    assert inspect(client) == {"configured": False, "rate": 0, "error": "", "job": None}
    post(client, "nas/backups/" + "0" * 32, {"confirm": True}, 409)


@pytest.mark.parametrize("role", ["sales", "ops"])
def test_boss_only(client, volume, role):
    login(client, role)
    assert "nas_api" not in state(client)["config"]
    assert client.get("/api/nas/status").status_code == 403
    post(client, "nas/backups/" + "a" * 32, {"confirm": True}, 403)
    post(client, "nas/jobs/x/pause", {}, 403)
    assert list(volume.iterdir()) == [volume / nas.MARKER]


@pytest.mark.parametrize("data", [{}, {"confirm": 1}, {"confirm": False}, {"confirm": True, "path": "x"}])
def test_requires_confirmation_no_arbitrary_paths(client, volume, data):
    login(client)
    post(client, "nas/backups/abc", data, 400)
    assert inspect(client)["job"] is None


def test_transfer_audit_reuse_and_recovery(client, volume, created):
    key, src = created
    status = inspect(client)
    assert status["configured"] and status["rate"] == 256
    assert str(volume) not in str(status) and client.app.state.nas.dst.volume not in str(status)
    post(client, "nas/backups/not-a-key", {"confirm": True}, 404)
    start(client, key)
    job = finish(client)
    assert job["phase"] == "done" and not job["reused"], job
    target = volume / ("nexus-" + key)
    file = target / (target.name + ".nxb")
    assert {p.name for p in target.iterdir()} == {file.name, "SHA256SUMS.txt"}
    assert file.read_bytes() == src.read_bytes()
    assert job["total"] == job["bytes"] == src.stat().st_size
    sha = hashlib.sha256(file.read_bytes()).hexdigest()
    assert sha == job["sha256"]
    assert (target / "SHA256SUMS.txt").read_text() == f"{sha}  {file.name}\n"
    before = file.stat().st_mtime_ns
    start(client, key)
    assert finish(client)["reused"] is True
    assert before == file.stat().st_mtime_ns
    with transaction(client.app.state.cfg.db, write=False) as db:
        assert verify_audit(db)["ok"]
        events = db.execute("SELECT * FROM audit WHERE action LIKE '%NAS%' ORDER BY rowid").fetchall()
        assert [x["action"] for x in events] == ["开始 NAS 转存", "完成 NAS 转存"] * 2
        assert all(x["entity_id"] == key and x["user_id"] == "boss" for x in events)
        assert all(str(volume) not in x["detail"] and PASSPHRASE not in x["detail"] for x in events)
    response = client.post("/api/backups/import", data={"passphrase": PASSPHRASE},
                           files={"file": (file.name, file.read_bytes(), "application/octet-stream")})
    assert response.status_code == 200, response.text
    check = post(client, "backups/" + response.json()["id"] + "/check", {"passphrase": PASSPHRASE})
    assert check["ok"] and check["objects"] > 0


def test_pause_busy_and_restart_resume(client, created, volume, monkeypatch):
    key, src = created
    manager = client.app.state.nas
    partial = volume / (".nexus-" + key + ".partial") / ("nexus-" + key + ".nxb")
    began, completed = threading.Event(), threading.Event()
    monkeypatch.setattr(nas, "BLOCK", 8192)
    step = manager.step

    def wait_after_write(phase, size):
        step(phase, size)
        if not began.is_set() and phase == "copying":
            began.set()
            completed.wait(5)

    monkeypatch.setattr(manager, "step", wait_after_write)
    first = start(client, key)
    try:
        assert began.wait(3)
        assert 0 < partial.stat().st_size < src.stat().st_size
        post(client, "nas/backups/" + key, {"confirm": True}, 409)
        post(client, "nas/jobs/other/pause", {}, 409)
        post(client, "nas/jobs/" + first["id"] + "/pause")
    finally:
        completed.set()
    assert finish(client)["phase"] == "paused"
    assert partial.read_bytes() == src.read_bytes()[:8192]
    post(client, "nas/jobs/" + first["id"] + "/pause", {}, 409)
    manager.shutdown()
    manager = client.app.state.nas = nas.ArchiveJobs(client.app.state.cfg)
    events = []
    original_step = manager.step

    def remember(phase, size):
        original_step(phase, size)
        events.append((phase, size))

    monkeypatch.setattr(manager, "step", remember)
    start(client, key)
    assert finish(client)["phase"] == "done"
    assert events[0] == ("checking", 8192) and ("copying", 16384) in events
    assert ("verifying", 0) in events and not partial.exists()


@pytest.mark.parametrize("entry", ["missing", "changed", "symlink", "hardlink", "nondirectory"])
def test_bad_marker_blocks_write(client, created, volume, entry):
    key, src = created
    token = volume / nas.MARKER
    removed = volume.parent / "moved-marker"
    token.rename(removed)
    if entry == "changed":
        token.write_text("0" * 32)
    elif entry == "symlink":
        token.symlink_to(removed)
    elif entry == "hardlink":
        os.link(removed, token)
    elif entry == "nondirectory":
        token.mkdir()
    start(client, key)
    job = finish(client)
    assert job["phase"] == "failed" and str(volume) not in str(job)
    assert not any(v for v in volume.iterdir() if v.name != nas.MARKER)


@pytest.mark.parametrize("error", ["damaged", "link", "extra", "manifest", "corrupt-existing"])
def test_never_overwrite_unexpected_target(client, created, volume, error):
    key, src = created
    final = volume / ("nexus-" + key)
    path = volume / (".nexus-" + key + ".partial")
    name = final.name + ".nxb"
    if error == "corrupt-existing":
        start(client, key)
        assert finish(client)["phase"] == "done"
        path = final
        (path / name).write_bytes(b"x" * src.stat().st_size)
    else:
        path.mkdir()
        if error == "link":
            (path / name).symlink_to(src)
        elif error == "extra":
            (path / "extra").write_text("do not overwrite")
        elif error == "manifest":
            (path / "SHA256SUMS.txt").write_text("different")
        else:
            (path / name).write_bytes(b"unexpected")
    before = {v.name: v.read_bytes() for v in path.iterdir()}
    start(client, key)
    assert finish(client)["phase"] == "failed"
    assert all((path / f).read_bytes() == v for f, v in before.items())
    assert final.exists() == (error == "corrupt-existing")


@pytest.mark.parametrize("action", ["corrupt", "volume-swapped"])
def test_recheck_before_publication(client, created, volume, action, monkeypatch):
    key, _ = created
    manager = client.app.state.nas
    step = manager.step

    def interfere(phase, size):
        step(phase, size)
        if phase == "verifying" and not size:
            if action == "corrupt":
                file = volume / (".nexus-" + key + ".partial") / ("nexus-" + key + ".nxb")
                with file.open("r+b") as data:
                    data.write(b"broken")
            else:
                (volume / nas.MARKER).write_text(secrets.token_hex(16))

    monkeypatch.setattr(manager, "step", interfere)
    start(client, key)
    job = finish(client)
    assert job["phase"] == "failed" and str(volume) not in str(job)
    assert not (volume / ("nexus-" + key)).exists()


def test_unverified_and_bad_source(client, created, volume):
    key, src = created
    meta = src.with_suffix(".json")
    info = json.loads(meta.read_text())
    meta.write_text(json.dumps({**info, "verified": False}))
    post(client, "nas/backups/" + key, {"confirm": True}, 409)
    meta.write_text(json.dumps(info))
    with src.open("r+b") as f:
        f.write(b"plaintext")
    start(client, key)
    assert finish(client)["phase"] == "failed"
    assert list(volume.iterdir()) == [volume / nas.MARKER]


@pytest.mark.parametrize("field,invalid", [
    ("DIR", "relative"), ("DIR", "/path/../other"), ("VOLUME_ID", ""),
    ("MIB_PER_SEC", "0"), ("MIB_PER_SEC", "513"), ("MIB_PER_SEC", "-1"),
])
def test_environment_fails_closed(client, volume, monkeypatch, field, invalid):
    monkeypatch.setenv("NEXUS_NAS_" + field, invalid)
    result = nas.ArchiveJobs(client.app.state.cfg).status()
    assert result["error"] and not result["configured"] and str(volume) not in str(result)


def test_no_business_or_web_storage(client, volume):
    cfg = client.app.state.cfg
    for path in (cfg.data, cfg.static, cfg.backups, cfg.data.parent, Path("/")):
        path.mkdir(exist_ok=True)
        with pytest.raises(nas.VolumeError):
            with nas.mount(cfg, nas.Target(path, "a" * 32, 5)):
                pytest.fail("must reject overlapping folders")


def test_digest_stops_silent_local_corruption(client, created, volume):
    key, src = created
    with src.open("r+b") as f:
        f.seek(-1, os.SEEK_END)
        byte = f.read(1)[0]
        f.seek(-1, os.SEEK_END)
        f.write(bytes([byte ^ 1]))
    start(client, key)
    job = finish(client)
    assert job["phase"] == "failed" and "摘要" in job["message"]
    assert not (volume / ("nexus-" + key)).exists()


def test_prior_snapshot_import_registers_checksum(client, created, volume):
    key, src = created
    meta = src.with_suffix(".json")
    record = json.loads(meta.read_text())
    record.pop("sha256")
    meta.write_text(json.dumps(record))
    post(client, "nas/backups/" + key, {"confirm": True}, 409)
    r = client.post("/api/backups/import", data={"passphrase": PASSPHRASE},
                    files={"file": ("old.nxb", src.read_bytes(), "application/octet-stream")})
    assert r.status_code == 200
    new = r.json()["id"]
    start(client, new)
    assert finish(client)["sha256"] == hashlib.sha256(src.read_bytes()).hexdigest()


def test_marker_cli_defaults_to_check_only(tmp_path):
    from connectors.nas.init_volume import identify
    folder = (tmp_path / "dedicated").resolve()
    folder.mkdir()
    with pytest.raises(FileNotFoundError):
        identify(folder)
    assert not list(folder.iterdir())
    token = identify(folder, initialize=True)
    assert nas.ID.fullmatch(token) and identify(folder) == token
    with pytest.raises(ValueError):
        identify(folder, initialize=True)
    assert identify(folder) == token
    alias = tmp_path / "alias"
    alias.symlink_to(folder)
    with pytest.raises(ValueError):
        identify(alias)
    (folder / nas.MARKER).write_bytes(b"bad")
    with pytest.raises(ValueError):
        identify(folder)


def test_marker_cli_existing_content_untouched(tmp_path):
    from connectors.nas.init_volume import identify
    folder = tmp_path.resolve()
    (folder / "example.txt").write_text("sample")
    with pytest.raises(ValueError):
        identify(folder, initialize=True)
    assert not (folder / nas.MARKER).exists()
    assert (folder / "example.txt").read_text() == "sample"


def test_two_desktop_versions_survive_restore_on_another_service(client, tmp_path, volume):
    """Drive the authenticated desktop protocol. No network, no real employees, no SMB server."""
    from fastapi.testclient import TestClient
    from server.main import create_app

    login(client, "sales")
    versions = {}
    last = ""
    for payload in (b"first temporary revision", b"approved temporary revision"):
        start_data = dict(project_id="p-qinghe", sync_key="desktop.nas-roundtrip", name="模拟报价.txt",
                          size=len(payload), sha256=hashlib.sha256(payload).hexdigest(), last_version_id=last)
        handle = post(client, "sync/begin", start_data)["id"]
        for offset, block in ((0, payload[:5]), (5, payload[5:])):
            response = client.post(f"/api/sync/{handle}/chunk?offset={offset}", content=block,
                                   headers={"Content-Type": "application/octet-stream"})
            assert response.status_code == 200
        done = post(client, "sync/" + handle + "/finish")
        last = done["version_id"]
        versions[last] = payload
    assert len(versions) == 2 and done["version"] == 2
    login(client)
    key = post(client, "backups", {"passphrase": PASSPHRASE})["id"]
    start(client, key)
    assert finish(client)["phase"] == "done"
    file = volume / ("nexus-" + key) / ("nexus-" + key + ".nxb")
    raw = file.read_bytes()
    assert all(p not in raw for p in versions.values()) and "模拟报价".encode() not in raw
    with TestClient(create_app(tmp_path / "recovery"), headers={"X-Nexus": "1"}) as restored:
        login(restored)
        assert restored.get("/api/versions/" + last + "/download").status_code == 404
        r = restored.post("/api/backups/import", data={"passphrase": PASSPHRASE},
                          files={"file": (file.name, raw, "application/octet-stream")})
        assert r.status_code == 200, r.text
        path = "backups/" + r.json()["id"]
        assert post(restored, path + "/check", {"passphrase": PASSPHRASE})["ok"]
        result = post(restored, path + "/restore", {"passphrase": PASSPHRASE, "confirm": "恢复"})
        assert result["safety_complete"]
        login(restored, "sales")
        for vid, payload in versions.items():
            assert restored.get(f"/api/versions/{vid}/download").content == payload
        with transaction(restored.app.state.cfg.db, write=False) as db:
            assert verify_audit(db)["ok"]


def test_local_rehearsal_keeps_business_session_and_external_paths_untouched(client, volume):
    from fastapi.testclient import TestClient
    from connectors.nas.rehearse import SAMPLE, rehearsal
    from server.store import COOKIE

    login(client)
    with rehearsal() as app:
        folder = app.state.cfg.data.parent
        assert folder != volume and not folder.is_relative_to(volume)
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-Nexus": "1"}) as trial:
            assert trial.get("/api/health?menu=true").json()["nas_trial"] is True
            trial.cookies.set(COOKIE, "separate-service", domain="127.0.0.1", path="/")
            assert trial.get("/api/nas/status").status_code == 401
            login(trial)
            assert state(trial)["config"]["nas_trial"]
            assert trial.cookies.get(COOKIE) == "separate-service"
            items = trial.get("/api/backups").json()["items"]
            assert len(items) == 1
            key = items[0]["id"]
            assert post(trial, f"backups/{key}/check", {"passphrase": SAMPLE})["ok"]
            start(trial, key)
            assert finish(trial)["phase"] == "done"
            assert (folder / "local-volume" / ("nexus-" + key)).is_dir()
            post(trial, "logout")
            assert trial.cookies.get(COOKIE) == "separate-service"
            assert trial.get("/api/nas/status").status_code == 401
    assert not folder.exists() and os.environ["NEXUS_NAS_DIR"] == str(volume)
    assert list(volume.iterdir()) == [volume / nas.MARKER]
    assert state(client)["user"]["role"] == "boss" and inspect(client)["job"] is None
