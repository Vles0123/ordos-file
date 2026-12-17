"""Private PyInstaller entry point for the macOS menu-bar demonstration app."""
from __future__ import annotations

import errno
import http.client
import json
import os
import socket
import sys
import threading
from pathlib import Path


def local_model(data: Path) -> bool:
    """Check only a known loopback endpoint. No redirects, model downloads or cloud fallback."""
    if os.environ.get("NEXUS_AI_ENABLED", "auto").casefold() in ("0", "false", "no", "off"):
        return False
    if (data / "LocalAI.off").exists():
        return False
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=0.8)
    try:
        conn.request("POST", "/api/show", json.dumps({"model": "qwen-fast"}), {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return False
        info = json.loads(response.read(750_000))
        return bool(isinstance(info, dict) and (info.get("model_info") or info.get("details"))
                    and not info.get("remote_host") and not info.get("remote_model")
                    and isinstance(info.get("capabilities", []), list)
                    and not any("cloud" in str(cap).casefold() for cap in info.get("capabilities", [])))
    except (OSError, http.client.HTTPException, ValueError, TypeError, RecursionError):
        return False
    finally:
        conn.close()


def _bind(preferred: int) -> socket.socket:
    """Own the port before advertising it, even if a standalone B demo is running."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", preferred))
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            sock.bind(("127.0.0.1", 0))
        sock.listen(128)
        return sock
    except BaseException:
        sock.close()
        raise


def run() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--parse-document":
        from server.indexer import parse_worker
        if sys.argv[3] not in {".pdf", ".docx", ".xlsx", ".pptx"}:
            return 2
        parse_worker(Path(sys.argv[2]), sys.argv[3])
        return 0
    if len(sys.argv) != 2 or sys.argv[1] != "--menu-service":
        sys.stderr.write("请从“脉络 Nexus 1.3.app”启动本地服务。\n")
        return 2

    data = Path(os.environ["NEXUS_DATA_DIR"]).resolve()
    web = Path(os.environ["NEXUS_STATIC_DIR"]).resolve()
    port = int(os.environ["NEXUS_PORT"])
    if (not all((web / item).is_file() for item in ("index.html", "intake/invoice.pdf", "intake/delivery.png"))
            or not 1024 <= port <= 65535 or port == 8731):
        sys.stderr.write("缺少前端文件或本机端口设置无效。\n")
        return 2

    import fcntl

    # Independent even when the service is invoked directly instead of by Swift.
    # A demo subprocess must never acquire connector or SMTP settings from its parent.
    allow_local = os.environ.get("NEXUS_AI_ENABLED") == "1"
    for key in tuple(os.environ):
        if key.startswith("NEXUS_"):
            del os.environ[key]
    os.environ["NEXUS_AI_ENABLED"] = "1" if allow_local else "0"
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    guard = (data / ".nexus-v13.lock").open("a+b")
    try:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.stderr.write("此 1.3 版演示目录已在使用。\n")
        return 2
    listener = _bind(port)
    port = listener.getsockname()[1]
    os.write(1, f"NEXUS_BOUND {port}\n".encode("ascii"))
    sys.stdout = sys.stderr
    ai = local_model(data)
    os.environ.update(
        NEXUS_DATA_DIR=str(data),
        NEXUS_STATIC_DIR=str(web),
        NEXUS_INTAKE_OCR="0",
        NEXUS_AI_ENABLED="1" if ai else "0",
        NEXUS_AI_MODEL="qwen-fast",
        NEXUS_OLLAMA_URL="http://127.0.0.1:11434",
        NEXUS_OCR_URL="",
        NEXUS_MAIL_MODE="local",
        NEXUS_ARCHIVE_EMAIL="archive@example.test",
        NEXUS_MAIL_FROM="delivery@example.test",
        NEXUS_DEMO="1",
        NEXUS_DEMO_WORKFLOW="1",
        NEXUS_DEMO_ANALYZE="1" if ai else "0",
        NEXUS_ALLOWED_HOSTS="localhost,127.0.0.1",
        NEXUS_SECURE_COOKIES="0",
    )
    import uvicorn

    # Cookies are host scoped, not port scoped. Keep browser login sessions separate
    # from both the A application and a parallel developer preview of the B service.
    from server import store
    store.COOKIE = "nexus_mac_13_session"
    from server.main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=port, loop="asyncio", http="h11", ws="none",
                            lifespan="on", log_level="warning", access_log=False, proxy_headers=False,
                            server_header=False, timeout_keep_alive=15)
    service = uvicorn.Server(config)

    def monitor_menu():
        # Standard input is a pipe owned by the Swift launcher. EOF means the
        # menu process quit or terminated unexpectedly. Do not orphan a server.
        try:
            while os.read(0, 1):
                pass
        except OSError:
            pass
        service.should_exit = True

    threading.Thread(target=monitor_menu, daemon=True, name="nexus-menu-owner").start()
    sys.stderr.write(f"本地演示服务 · {port} · 本机模型{'已启用' if ai else '未启用'}\n")
    try:
        service.run(sockets=[listener])
        return 0 if service.started else 1
    finally:
        listener.close()
        guard.close()


if __name__ == "__main__":
    raise SystemExit(run())
