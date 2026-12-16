"""Recovery and audit integrity in disposable local directories only."""
from __future__ import annotations

import hashlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from server import backup
from server.config import MIB
from server.main import create_app
from server.objects import object_path
from server.store import transaction

from .conftest import get_row, login, post, state, upload

SECRET = {"passphrase": "本地临时备份口令-2026"}


def test_independent_audit_export_anchor_and_guarded_tables(client):
    login(client)
    first = client.get("/api/audit/verify").json()
    assert first["ok"] and first["count"] > 0 and len(first["head"]) == 64
    upload(client, project_id="p-beimu", raw=b"audit me")
    result = client.get("/api/audit/verify", params={"head": first["head"], "blobs": "1"}).json()
    assert result["ok"] and result["anchor_found"] and result["count"] > first["count"]
    unknown = client.get("/api/audit/verify", params={"head": "a" * 64}).json()
    assert not unknown["ok"] and not unknown["anchor_found"]
    exported = client.get("/api/audit/export").json()
    previous = "0" * 64
    for event in exported["events"]:
        assert event["prev_hash"] == previous
        recorded = event.pop("hash")
        payload = json.dumps(event, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        previous = hashlib.sha256(payload.encode()).hexdigest()
        assert previous == recorded
    assert previous == result["head"] == exported["head"]
    cfg = client.app.state.cfg
    with transaction(cfg.db) as db:
        for table in ("audit", "versions"):
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                db.execute(f"UPDATE {table} SET id=id WHERE rowid=1")
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                db.execute(f"DELETE FROM {table} WHERE rowid=1")


def test_synthetic_tampered_audit_entry_detected(client):
    login(client)
    cfg = client.app.state.cfg
    with transaction(cfg.db) as db:
        # Simulate an out-of-band change to a throwaway demo snapshot.
        target = db.execute("SELECT id FROM audit WHERE seq=2").fetchone()[0]
        db.execute("DROP TRIGGER immutable_audit_update")
        db.execute("UPDATE audit SET detail='changed test copy' WHERE seq=2")
    report = client.get("/api/audit/verify").json()
    assert not report["ok"] and report["failed_id"] == target
    post(client, "backups", SECRET, 409)


def test_backup_requires_permission_and_valid_secret(client):
    login(client, "sales")
    post(client, "backups", SECRET, 403)
    assert client.get("/api/backups").status_code == 403
    assert client.post("/api/backups/import", files={"file": ("fake.nxb", b"no")},
                       data=SECRET).status_code == 403
    login(client, "ops")
    post(client, "backups", SECRET, 403)
    login(client)
    post(client, "backups", {"passphrase": "short"}, 400)
    key = post(client, "backups", SECRET)["id"]
    post(client, f"backups/{key}/check", {"passphrase": "wrong key!"}, 422)
    post(client, f"backups/{key}/restore", SECRET, 400)
    post(client, f"backups/{key}/restore", {"passphrase": "wrong key!", "confirm": "恢复"}, 422)
    assert len(client.get("/api/backups").json()["items"]) == 1
    assert client.get("/api/backups/invalid/download").status_code == 404
    login(client, "ops")
    assert client.get(f"/api/backups/{key}/download").status_code == 403
    post(client, f"backups/{key}/check", SECRET, 403)


def test_encrypted_snapshot_restore_safety_copy_password_and_sessions(client):
    login(client)
    body = b"confidential ledger note" + bytes(range(256)) * (2 * MIB // 256)
    doc = upload(client, name="大附件.bin", raw=body, project_id="p-beimu")
    before = client.get("/api/audit/verify").json()
    key = post(client, "backups", SECRET)["id"]
    report = post(client, f"backups/{key}/check", SECRET)
    assert report["head"] == before["head"] and report["count"] == before["count"]
    assert report["objects"] > 20 and report["bytes"] > len(body)
    exported = client.get(f"/api/backups/{key}/download").content
    assert exported.startswith(backup.MAGIC)
    assert b"confidential ledger note" not in exported
    assert b"example.test" not in exported and "北牧牧业".encode() not in exported
    assert SECRET["passphrase"].encode() not in exported
    upload(client, name="草稿.txt", raw=b"later changes", document_id=doc["id"])
    local = post(client, "customers", {"name": "新建客户", "kind": "customer"})["id"]
    post(client, "password", {"current_password": "Boss@2026", "new_password": "changed-after-backup"})
    restored = post(client, f"backups/{key}/restore", {**SECRET, "confirm": "恢复"})
    assert restored["safety_complete"] and restored["safety_id"] != key
    assert client.get("/api/state").status_code == 401
    post(client, "login", {"username": "boss", "password": "Boss@2026"}, 401)
    auth = {"username": "boss", "password": "changed-after-backup"}
    post(client, "login", auth)
    assert local not in [c["id"] for c in state(client)["customers"]]
    assert get_row(client, "documents", doc["id"])["latest_version_id"] == doc["version_id"]
    assert client.get(f"/api/versions/{doc['version_id']}/download").content == body
    verified = client.get("/api/audit/verify", params={"head": before["head"], "blobs": 1}).json()
    assert verified["ok"] and verified["anchor_found"]
    safety = restored["safety_id"]
    assert post(client, f"backups/{safety}/check", SECRET)["ok"]
    post(client, f"backups/{safety}/restore", {**SECRET, "confirm": "恢复"})
    post(client, "login", auth)
    assert get_row(client, "customers", local)["name"] == "新建客户"
    assert get_row(client, "documents", doc["id"])["latest_version_id"] != doc["version_id"]
    with transaction(client.app.state.cfg.db) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM audit WHERE seq=1")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM versions WHERE rowid=1")


def test_import_to_empty_second_machine_and_truncated_files(client, tmp_path):
    login(client)
    upload_result = upload(client, raw="异地归档".encode(), project_id="p-beimu")
    key = post(client, "backups", SECRET)["id"]
    backup_file = client.get(f"/api/backups/{key}/download").content
    for invalid in (b"invalid", backup_file[:-1], backup_file + b"extra",
                    backup_file[:1024] + bytes([backup_file[1024] ^ 1]) + backup_file[1025:]):
        check = client.post("/api/backups/import", data=SECRET, files={"file": ("bad.nxb", invalid)})
        assert check.status_code == 422 and check.json()["detail"]
    assert len(client.get("/api/backups").json()["items"]) == 1
    with TestClient(create_app(tmp_path / "other-host"), headers={"X-Nexus": "1"}) as remote:
        login(remote)
        imported = remote.post("/api/backups/import", data=SECRET, files={"file": ("external.nxb", backup_file)})
        assert imported.status_code == 200, imported.text
        other = imported.json()["id"]
        assert other != key
        assert post(remote, f"backups/{other}/check", SECRET)["ok"]
        post(remote, f"backups/{other}/restore", {**SECRET, "confirm": "恢复"})
        login(remote)
        assert remote.get(f"/api/versions/{upload_result['version_id']}/download").content == "异地归档".encode()
        assert remote.get("/api/audit/verify?blobs=1").json()["ok"]
        sent = next(d for d in state(remote)["deliveries"] if d["status"] == "sent")
        assert remote.get(f"/api/deliveries/{sent['id']}/verify").json()["ok"]


def test_corrupt_object_recovery_and_rescue_marker(client):
    login(client)
    doc = upload(client, name="测试.txt", raw=b"original content", project_id="p-beimu")
    key = post(client, "backups", SECRET)["id"]
    path = object_path(client.app.state.cfg, doc["sha256"])
    path.write_bytes(b"corrupt")
    assert not client.get("/api/audit/verify?blobs=1").json()["ok"]
    post(client, "backups", SECRET, 409)
    restored = post(client, f"backups/{key}/restore", {**SECRET, "confirm": "恢复"})
    assert not restored["safety_complete"]
    assert path.read_bytes() == b"original content"
    login(client)
    meta = client.get("/api/backups").json()["items"]
    assert any(m["id"] == restored["safety_id"] and not m["verified"] for m in meta)
    assert client.get("/api/audit/verify?blobs=1").json()["ok"]


def test_transaction_rolls_back_failed_restore(client, monkeypatch):
    login(client)
    key = post(client, "backups", SECRET)["id"]
    cid = post(client, "customers", {"name": "需要保留", "kind": "customer"})["id"]
    original = backup.replace_rows

    def injected_failure(current, candidate):
        original(current, candidate)
        raise sqlite3.OperationalError("simulated storage fault in isolated test")

    monkeypatch.setattr(backup, "replace_rows", injected_failure)
    post(client, f"backups/{key}/restore", {**SECRET, "confirm": "恢复"}, 503)
    assert get_row(client, "customers", cid)["name"] == "需要保留"
    assert client.get("/api/audit/verify?blobs=1").json()["ok"]
    with transaction(client.app.state.cfg.db) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM audit WHERE seq=1")


def test_portable_audit_checker_uses_standard_library_only(client, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    login(client)
    first = client.get("/api/audit/verify").json()["head"]
    upload(client, project_id="p-beimu", name="留档原件.txt", raw=b"another row")
    path = tmp_path / "audit.json"
    export = client.get("/api/audit/export")
    path.write_bytes(export.content)
    checker = Path(__file__).resolve().parents[2] / "server" / "verify_export.py"

    def run_cli(head):
        return subprocess.run([sys.executable, "-I", "-S", str(checker), str(path), "--head", head],
                              capture_output=True, text=True, check=False, timeout=10)

    assert run_cli(first).returncode == 0
    assert run_cli("2" * 64).returncode == 1
    value = export.json()
    value["events"][2]["detail"] = "改动内容"
    path.write_text(json.dumps(value), encoding="utf-8")
    assert run_cli(first).returncode == 1


def test_truncated_chain_tail_is_detected(client):
    login(client)
    with transaction(client.app.state.cfg.db) as db:
        db.execute("DROP TRIGGER immutable_audit_delete")
        db.execute("DELETE FROM audit WHERE seq=(SELECT max(seq) FROM audit)")
    report = client.get("/api/audit/verify").json()
    assert not report["ok"] and report["failed_id"] == "audit-length"
