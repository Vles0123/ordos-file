"""Test model discovery without opening any local or remote connection."""
import importlib.util
import json
from pathlib import Path

import pytest

ENTRY = Path(__file__).resolve().parents[2] / "packaging" / "macos" / "service.py"


@pytest.mark.skipif(not ENTRY.is_file(), reason="Optional macOS build sources not present")
def test_loopback_only_model_discovery_and_opt_out(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("menu_service", ENTRY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    events = []

    class Discovery:
        model_info = {"details": {"family": "qwen"}}
        status = 200

        def __init__(self, host, port, timeout):
            assert (host, port) == ("127.0.0.1", 11434)
            assert timeout < 1

        def request(self, method, route, payload, headers):
            assert (method, route, json.loads(payload)) == ("POST", "/api/show", {"model": "qwen-fast"})
            events.append("request")

        def getresponse(self):
            return self

        def read(self, size):
            assert size <= 750_000
            return json.dumps(self.model_info).encode()

        def close(self):
            events.append("close")

    monkeypatch.setattr(module.http.client, "HTTPConnection", Discovery)
    assert not module.local_model(tmp_path)
    assert not events
    monkeypatch.delenv("NEXUS_AI_ENABLED")
    (tmp_path / "LocalAI.off").touch()
    assert not module.local_model(tmp_path)
    assert not events
    (tmp_path / "LocalAI.off").unlink()
    assert module.local_model(tmp_path)
    assert events == ["request", "close"]
    Discovery.model_info["remote_host"] = "model.example.test"
    assert not module.local_model(tmp_path)
    Discovery.model_info = {"details": {"family": "qwen"}, "capabilities": ["cloud"]}
    assert not module.local_model(tmp_path)
    Discovery.model_info = {"details": {"family": "qwen"}}
    Discovery.status = 302
    assert not module.local_model(tmp_path)


def test_only_demo_v2_v3_queued_on_explicit_app_optin(monkeypatch, tmp_path):
    from server.config import Settings
    from server.store import initialize, transaction

    monkeypatch.setenv("NEXUS_DEMO_ANALYZE", "1")
    monkeypatch.setenv("NEXUS_AI_ENABLED", "1")
    cfg = Settings.read(tmp_path / "demonstration")
    initialize(cfg)
    with transaction(cfg.db, write=False) as db:
        tasks = list(db.execute(
            "SELECT name,version FROM versions v JOIN annotations a ON v.id=a.version_id "
            "WHERE pending=1 ORDER BY version"
        ))
        assert [tuple(row) for row in tasks] == [("第二批交付清单.pdf", 2), ("第二批交付清单.pdf", 3)]
