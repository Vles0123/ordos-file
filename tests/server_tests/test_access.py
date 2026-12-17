from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app
from server.store import COOKIE, digest, initialize, transaction

from .conftest import archive, get_row, login, post, state, upload


def test_login_policy_and_expiration(client):
    assert client.get("/api/health").json() == {"ok": True, "demo": True, "version": "1.3.1", "app": "nexus"}
    assert client.get("/api/state").status_code == 401
    auth = dict(username="boss", password="Boss@2026")
    assert client.post("/api/login", json=auth, headers={"X-Nexus": ""}).status_code == 403
    assert client.post("/api/login", json=auth, headers={"Origin": "https://untrusted.example.test"}).status_code == 403
    assert client.post("/api/login", content=b"{}").status_code == 415
    assert client.get("/api/health", headers={"host": "unknown.example.test"}).status_code == 400
    assert client.post("/api/files", files={"file": ("a", b"b")}).status_code == 401
    post(client, "login", {**auth, "password": "wrong"}, 401)
    r = client.post("/api/login", json=auth, headers={"origin": "http://testserver"})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    token = client.cookies.get(COOKIE)
    with transaction(client.app.state.cfg.db) as db:
        row = db.execute("SELECT * FROM sessions").fetchone()
        assert row["token"] == digest(token.encode()) and token not in str(dict(row))
        db.execute("UPDATE sessions SET expires_at=?", (time.time() - 1,))
    assert client.get("/api/state").status_code == 401
    login(client)
    post(client, "logout")
    assert client.get("/api/state").status_code == 401


def test_limit_failed_attempts(client):
    for _ in range(10):
        post(client, "login", {"username": "sales", "password": "wrong"}, 401)
    post(client, "login", {"username": "sales", "password": "wrong"}, 429)


def test_change_password_revokes_other_sessions(client):
    login(client)
    with TestClient(client.app, headers={"X-Nexus": "1"}) as second:
        login(second)
        update = {"current_password": "Boss@2026", "new_password": "alternate-demo-only"}
        post(client, "password", {**update, "new_password": "tiny"}, 400)
        post(client, "password", {**update, "current_password": "bad"}, 403)
        post(client, "password", update)
        assert second.get("/api/state").status_code == 401
        assert update["new_password"] not in str(state(client))
        post(second, "login", dict(username="boss", password="Boss@2026"), 401)
        post(second, "login", dict(username="boss", password=update["new_password"]))


def test_formal_fresh_install_without_shared_demo_credentials(tmp_path, monkeypatch):
    d = tmp_path / "production"
    monkeypatch.setenv("NEXUS_DEMO", "0")
    names = ("BOSS", "OPS", "SALES")
    for role in names:
        monkeypatch.delenv(f"NEXUS_{role}_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="三个不同"):
        initialize(Settings.read(d))
    for role in names:
        monkeypatch.setenv(f"NEXUS_{role}_PASSWORD", f"test-only-{role}-passphrase")
    with TestClient(create_app(d), headers={"X-Nexus": "1"}) as client:
        assert client.get("/api/health").json()["demo"] is False
        post(client, "login", dict(username="boss", password="Boss@2026"), 401)
        post(client, "login", dict(username="boss", password=os.environ["NEXUS_BOSS_PASSWORD"]))
        assert not state(client)["customers"]
        assert len(state(client)["users"]) == 3
    monkeypatch.setenv("NEXUS_DEMO", "1")
    with pytest.raises(RuntimeError, match="不同数据目录"):
        initialize(Settings.read(d))


def test_frontend_static_and_routes(tmp_path, sandbox, monkeypatch):
    web = tmp_path / "standalone"
    web.mkdir()
    (web / "index.html").write_text("<p>workspace</p>")
    (web / "logo.svg").write_text("<svg/>")
    monkeypatch.setenv("NEXUS_STATIC_DIR", str(web))
    with TestClient(create_app(sandbox)) as client:
        assert "workspace" in client.get("/projects").text
        assert "<svg/>" in client.get("/logo.svg").text
        assert client.get("/api/unknown").status_code == 404
        assert client.get("/missing.css").status_code == 404
    with pytest.raises(RuntimeError):
        Settings.read(web / "data")


def test_seed_acl_grants_search_share_and_revoke(client):
    login(client)
    full = state(client)
    assert len(full["customers"]) > 100
    assert len([p for p in full["projects"] if p["status"]=="active"]) == 5
    assert len(full["projects"]) == 6 and any(p["id"]=="p-chengchuan" for p in full["projects"])
    assert [x["status"] for x in full["contracts"]].count("pending") >= 2
    assert len(full["shares"]) == 1 and full["shares"][0]["user_id"] == "boss"
    assert all("password_hash" not in str(u) for u in full["users"])
    assert not any("text" in v for v in full["versions"])
    vid = next(v["id"] for v in full["versions"] if "第二批交付清单" in v["name"] and v["version"] == 2)
    did = next(d["id"] for d in full["deliveries"] if vid in d["version_ids"])
    assert client.get("/api/search?q=复磅").json()["items"]
    assert get_row(client, "customers", "c-beimu")["owner_id"] == "ops"
    post(client, "shares", dict(user_id="sales", version_id=vid), 403)
    login(client, "sales")
    visible = state(client)
    assert not visible["audit"] and "北牧" not in str(visible)
    assert "c-beimu" not in str(visible) and vid not in str(visible) and did not in str(visible)
    assert "p-xingye" in str(visible)  # granted
    assert "p-qinghe" in str(visible)  # owned
    for route in ("download", "verify", "content", "preview"):
        assert client.get(f"/api/versions/{vid}/{route}").status_code == 404
    assert client.get(f"/api/deliveries/{did}/eml").status_code == 404
    assert client.get("/api/search?q=北牧").json()["items"] == []
    for route in ("audit/verify", "audit/export", "backups"):
        assert client.get("/api/" + route).status_code == 403
    post(client, f"versions/{vid}/analyze", {}, 404)
    post(client, "customers/c-beimu/grants", {"user_ids": ["sales"]}, 403)
    post(client, "customers/c-beimu", {"name": "不应保存"}, 404)
    upload(client, project_id="p-beimu", status=404)
    login(client, "ops")
    assert not state(client)["audit"]
    post(client, "customers/c-beimu/grants", {"user_ids": ["sales"]}, 403)
    login(client)
    post(client, "customers/c-beimu/grants", {"user_ids": ["sales"]})
    sid = post(client, "shares", dict(user_id="sales", version_id=vid, message="请核对"))["id"]
    post(client, f"shares/{sid}/read", {}, 404)
    login(client, "sales")
    assert "北牧" in str(state(client))
    assert client.get("/api/search?q=北牧").json()["items"]
    assert client.get(f"/api/versions/{vid}/download").status_code == 200
    post(client, f"shares/{sid}/read")
    first = get_row(client, "shares", sid)["read_at"]
    post(client, f"shares/{sid}/read")
    assert first and get_row(client, "shares", sid)["read_at"] == first
    login(client)
    post(client, "customers/c-beimu/grants", {"user_ids": []})
    login(client, "sales")
    assert sid not in str(state(client))
    post(client, f"shares/{sid}/read", {}, 404)


def test_customer_owner_and_archival_rules(client):
    login(client, "sales")
    payload = {"name": "北山合作社", "kind": "customer"}
    post(client, "customers", {**payload, "owner_id": "boss"}, 403)
    cid = post(client, "customers", payload)["id"]
    assert get_row(client, "customers", cid)["owner_id"] == "sales"
    post(client, f"customers/{cid}", {"owner_id": "ops"}, 403)
    post(client, "customers", {"name": "", "kind": "customer"}, 400)
    post(client, "customers", {"name": "客户", "kind": "other"}, 400)
    contact = post(client, "contacts", {"name": "张华", "customer_id": cid, "email": "demo@example.test"})["id"]
    post(client, f"contacts/{contact}", {"name": "张宁"})
    assert get_row(client, "contacts", contact)["name"] == "张宁"
    post(client, f"contacts/{contact}", {"customer_id": "c-qinghe"}, 409)
    post(client, "archive", dict(entity="contacts", id=contact, archived=True, reason=""), 400)
    archive(client, "customers", cid)
    archive(client, "contacts", contact, status=409)
    post(client, f"contacts/{contact}", {"name": "未保存"}, 409)
    upload(client, customer_id=cid, status=409)
    archive(client, "customers", cid, False)
    archive(client, "contacts", contact)
    assert get_row(client, "contacts", contact)["archived"] is True
    archive(client, "contacts", contact, False)
    login(client, "ops")
    post(client, f"customers/{cid}", {"owner_id": "boss"}, 403)
    login(client)
    post(client, f"customers/{cid}", {"owner_id": "ops"})
    login(client, "sales")
    assert cid not in str(state(client))
