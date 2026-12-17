"""Run the browser against a private copy of web/dist and a fresh demo store."""
from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

import uvicorn


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", action="store_true", help="keep demo-only views in screenshots/")
    parser.add_argument("--business", action="store_true", help="run the existing CRM checks in this isolated instance")
    parser.add_argument("--management", action="store_true", help="verify the role-specific executive home")
    parser.add_argument("--workflow", action="store_true", help="verify assignments, instalments and acceptance")
    args = parser.parse_args()
    dist = ROOT / "web" / "dist"
    if not (dist / "index.html").is_file():
        parser.error("Build web/dist first with npm --prefix web run build")
    if not shutil.which("node"):
        parser.error("Node.js is required")
    # Do not inherit any existing Nexus workspace, backup, mail or model settings.
    for name in tuple(os.environ):
        if name.startswith("NEXUS_"):
            os.environ.pop(name)
    with tempfile.TemporaryDirectory(prefix=".research-", dir=HERE) as folder:
        temp = Path(folder).resolve()
        assets, store = temp / "static", temp / "data"
        shutil.copytree(dist, assets)
        os.environ.update(
            NEXUS_DATA_DIR=str(store), NEXUS_STATIC_DIR=str(assets),
            NEXUS_DEMO="1", NEXUS_AI_ENABLED="0", NEXUS_MAIL_MODE="local",
            NEXUS_ALLOWED_HOSTS="127.0.0.1", PYTHONDONTWRITEBYTECODE="1",
        )
        if args.management:
            volume = temp / "nas"
            volume.mkdir()
            marker = secrets.token_hex(16)
            (volume / ".nexus-volume").write_text(marker)
            os.environ.update(NEXUS_NAS_DIR=str(volume), NEXUS_NAS_VOLUME_ID=marker,
                              NEXUS_NAS_MIB_PER_SEC="64")
        sys.dont_write_bytecode = True
        from server.main import create_app
        app = create_app(store)
        if args.management:
            app.state.nas_trial = True
        cfg = app.state.cfg
        if (store.exists() or cfg.data != store or cfg.static != assets
                or cfg.mail_mode != "local" or not cfg.demo or cfg.ai_enabled):
            raise RuntimeError("Isolated demo application required")
        proof = secrets.token_hex(32)

        async def test_scope(scope, receive, send):
            # Only this process can prove ownership. Product endpoints remain untouched.
            if scope["type"] == "http" and scope["path"] == "/.research-ownership":
                valid = cfg.data.resolve() == store and cfg.data.is_relative_to(temp) and cfg.db.is_file()
                body = proof.encode() if valid else b""
                await send({"type": "http.response.start", "status": 200 if valid else 403,
                            "headers": [(b"content-type", b"text/plain"), (b"cache-control", b"no-store")]})
                await send({"type": "http.response.body", "body": body})
                return
            await app(scope, receive, send)

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            if port <= 10000 or port == 8731:
                raise RuntimeError("Expected an isolated high port")
            sock.listen(64)
            config = uvicorn.Config(test_scope, host="127.0.0.1", port=port,
                                    log_level="warning", access_log=False, proxy_headers=False)
            server = uvicorn.Server(config)
            def serve():
                asyncio.run(server.serve(sockets=[sock]))
            worker = threading.Thread(target=serve, daemon=True)
            worker.start()
            try:
                deadline = time.monotonic() + 50
                while worker.is_alive() and not server.started and time.monotonic() < deadline:
                    time.sleep(.03)
                if not server.started or not worker.is_alive():
                    raise RuntimeError("Temporary application failed to start")
                env = dict(os.environ, NEXUS_RESEARCH_TEST_ORIGIN=f"http://127.0.0.1:{port}",
                           NEXUS_RESEARCH_TEST_PROOF=proof, NEXUS_RESEARCH_TEST_TMP=str(temp))
                if args.screenshots:
                    env["NEXUS_RESEARCH_TEST_SCREENSHOTS"] = "1"
                script = HERE / "acceptance.cjs"
                if args.management:
                    script = HERE.parent / "management" / "acceptance.cjs"
                if args.workflow:
                    script = HERE.parent / "management" / "workflow.cjs"
                if args.business:
                    script = HERE.parent / "business" / "acceptance.cjs"
                    env["NEXUS_ACCEPTANCE_URL"] = env["NEXUS_RESEARCH_TEST_ORIGIN"]
                completed = subprocess.run(
                    ["node", str(script)],
                    check=False, env=env, cwd=HERE, timeout=420,
                )
                if completed.returncode:
                    return completed.returncode
                return 0
            finally:
                server.should_exit = True
                worker.join(timeout=12)
                if worker.is_alive():
                    server.force_exit = True
                    worker.join(timeout=6)


if __name__ == "__main__":
    raise SystemExit(main())
