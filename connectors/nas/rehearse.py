"""Run an isolated loopback demo against a new local folder. Never accept a target path."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time

REPO = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"
PORT = 18739
URL = f"http://{HOST}:{PORT}/#/settings"
# This is a public test fixture. It is created before the application starts serving.
SAMPLE = "Nexus-Trial-Only"


@contextmanager
def rehearsal():
    """Use this only in a dedicated process, before starting any request workers."""
    if not (REPO / "server/main.py").is_file() or not (REPO / "web/dist/index.html").is_file():
        raise RuntimeError("请使用解压后包含 server 和 web/dist 的完整脉络源码目录。")
    prefixes = ("NEXUS_", "OLLAMA_", "OPENAI_", "FEISHU_", "LARK_")
    inherited = {k: v for k, v in os.environ.items() if k.startswith(prefixes)}
    for k in inherited:
        del os.environ[k]
    try:
        with tempfile.TemporaryDirectory(prefix="nexus-nas-rehearsal-") as folder:
            root = Path(folder).resolve(strict=True)
            data = root / "demo"
            volume = root / "local-volume"
            volume.mkdir(mode=0o700)
            from connectors.nas.init_volume import identify
            marker = identify(volume, initialize=True)
            os.environ.update(NEXUS_DATA_DIR=str(data), NEXUS_STATIC_DIR=str(REPO / "web/dist"),
                              NEXUS_DEMO="1", NEXUS_MAIL_MODE="local", NEXUS_AI_ENABLED="0",
                              NEXUS_ALLOWED_HOSTS=HOST, NEXUS_NAS_DIR=str(volume),
                              NEXUS_NAS_VOLUME_ID=marker, NEXUS_NAS_MIB_PER_SEC="2")
            from server import backup
            from server.main import create_app
            from server.store import initialize, transaction
            app = create_app(data)
            cfg = app.state.cfg
            if (cfg.data != data or data.exists() or cfg.ai_enabled or not cfg.demo or cfg.mail_mode != "local"
                    or not app.state.nas.dst or app.state.nas.dst.path != volume):
                raise RuntimeError("无法确认临时演练目录与隔离配置，已停止。")
            app.state.nas_trial = True
            initialize(cfg)
            with transaction(cfg.db, write=False) as db:
                backup.capture(db, cfg, backup.password(SAMPLE))
            yield app
    finally:
        for k in tuple(os.environ):
            if k.startswith(prefixes):
                del os.environ[k]
        os.environ.update(inherited)


def ready():
    connection = http.client.HTTPConnection(HOST, PORT, timeout=1)
    try:
        connection.request("GET", "/api/health?menu=true")
        response = connection.getresponse()
        return response.status == 200 and json.loads(response.read(1024)) == {
            "ok": True, "app": "nexus", "version": "1.3.1", "nas_trial": True,
            "demo": True, "ui_ready": True, "mail_mode": "local"}
    except (ValueError, http.client.HTTPException, OSError):
        return False
    finally:
        connection.close()


def open_if_ready():
    import webbrowser
    for _ in range(60):
        if ready():
            webbrowser.open(URL)
            return
        time.sleep(.2)


def main():
    parser = argparse.ArgumentParser(description="本机临时目录演练 NAS 加密包转存。请只用虚构数据。")
    parser.add_argument("--open", action="store_true", help="演练服务就绪后打开设置页")
    args = parser.parse_args()
    print("NAS 本机演练 · 服务退出后清除临时工作区。请勿上传真实数据。", URL, flush=True)
    if ready():
        if args.open:
            open_if_ready()
        return
    import uvicorn
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, PORT))
        except OSError:
            parser.error("18739 正在使用或不允许监听。请先确认本机端口，不会关闭已有服务。")
        with rehearsal() as app:
            print("请选择老板。快照仅含内部生成的虚构样例。按 Ctrl+C 退出。", flush=True)
            if args.open:
                threading.Thread(target=open_if_ready, daemon=True).start()
            config = uvicorn.Config(app, host=HOST, port=PORT, proxy_headers=False, access_log=False,
                                    server_header=False, log_level="warning")
            uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    sys.path.insert(0, str(REPO))
    main()
