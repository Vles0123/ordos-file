"""Ephemeral in-process workspace; never use any operator-supplied service or data directory."""
from __future__ import annotations

import shutil
import smtplib

import pytest
from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app
from server.store import initialize


@pytest.fixture(scope="session")
def base(tmp_path_factory):
    path = tmp_path_factory.mktemp("nexus-seed")
    initialize(Settings.read(path, env={}))
    return path


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("Tests must not open an SMTP connection")
    monkeypatch.setattr(smtplib, "SMTP", forbidden)
    monkeypatch.setattr(smtplib, "SMTP_SSL", forbidden)
    for key in ("NEXUS_NAS_DIR", "NEXUS_NAS_VOLUME_ID", "NEXUS_NAS_MIB_PER_SEC"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("NEXUS_DEMO", "1")
    monkeypatch.setenv("NEXUS_AI_ENABLED", "0")
    monkeypatch.setenv("NEXUS_MAIL_MODE", "local")
    monkeypatch.setenv("NEXUS_MAIL_FROM", "delivery@example.test")
    monkeypatch.setenv("NEXUS_ARCHIVE_EMAIL", "archive@example.test")
    monkeypatch.setenv("NEXUS_SECURE_COOKIES", "0")
    monkeypatch.setenv("NEXUS_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
    monkeypatch.setenv("NEXUS_MAX_FILE_MB", "1024")
    monkeypatch.setenv("NEXUS_MAX_MAIL_MB", "18")
    monkeypatch.setenv("NEXUS_STATIC_DIR", str(tmp_path / "web"))
    monkeypatch.setenv("NEXUS_DATA_DIR", str(tmp_path / "app"))


@pytest.fixture
def sandbox(base, tmp_path):
    return shutil.copytree(base, tmp_path / "workspace")


@pytest.fixture
def client(sandbox):
    with TestClient(create_app(sandbox), headers={"X-Nexus": "1"}) as session:
        yield session


def post(client, route, payload=None, status=200, **kwargs):
    r = client.post("/api/" + route, json={} if payload is None else payload, **kwargs)
    assert r.status_code == status, (route, r.text)
    if status >= 400:
        assert r.json()["detail"]
    return r.json()


def login(client, role="boss"):
    result = post(client, "login", dict(username=role, password=role.capitalize() + "@2026"))
    assert result["user"]["id"] == role
    assert "password" not in str(result)
    return result["user"]


def state(client):
    r = client.get("/api/state")
    assert r.status_code == 200, r.text
    return r.json()


def get_row(client, table, key):
    return next(t for t in state(client)[table] if t["id"] == key)


def upload(client, *, name="文件.txt", raw=b"v1", status=200, **target):
    r = client.post("/api/files", data=target, files={"file": (name, raw, "application/octet-stream")})
    assert r.status_code == status, r.text
    return r.json()


def archive(client, table, key, archived=True, status=200):
    return post(client, "archive", dict(entity=table, id=key, archived=archived, reason="核对业务记录"), status)
