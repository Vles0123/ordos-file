"""Run the browser against a private copy of web/dist and a fresh demo store."""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone, timedelta
import hashlib
import json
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


def write_report(result: dict, bundle_hash: str) -> None:
    now = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    rows = [
        "# 工作台与文件流程实测",
        "",
        f"北京时间 {now}，{len(result['groups'])} 组浏览器验收全部通过。",
        "",
        "本次使用项目实际构建的静态文件、独立临时演示数据库和随机分配的本机端口。"
        "脚本通过网页执行所有业务写入。归档、导入和恢复均在临时数据目录中完成。",
        "",
        f"- 浏览器 {result['browser']}，Playwright {result['playwright']}",
        f"- Python {sys.version.split()[0]}，Node.js {result['node']}",
        f"- 前端构建清单 SHA-256 为 `{bundle_hash}`",
        f"- 演示查询使用的浏览器日历年份为 {result['year']} 年",
        "",
        "| 检查项 | 实际结果 |",
        "| --- | --- |",
    ]
    for item in result["groups"]:
        rows.append("| " + item["name"] + " | " + item["detail"].replace("|", "／") + " |")
    rows.extend([
        "",
        "无未处理的页面异常。窄屏检查使用 Chromium 模拟视口。"
        "测试未接入外部邮箱、实际飞书或企业微信租户，也未覆盖物理故障、异地恢复或大文件压力测试。",
        "",
        "运行方法见本目录 README.md。",
        "",
    ])
    (HERE / "REPORT.md").write_text("\n".join(rows), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true", help="write REPORT.md after success")
    parser.add_argument("--screenshots", action="store_true", help="keep demo-only views in screenshots/")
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
    with tempfile.TemporaryDirectory(prefix=".desk-", dir=HERE) as folder:
        temp = Path(folder).resolve()
        assets, store = temp / "static", temp / "data"
        shutil.copytree(dist, assets)
        bundle = hashlib.sha256()
        for file in sorted(assets.rglob("*")):
            if file.is_file():
                bundle.update(file.relative_to(assets).as_posix().encode() + b"\0")
                bundle.update(hashlib.sha256(file.read_bytes()).digest())
        os.environ.update(
            NEXUS_DATA_DIR=str(store), NEXUS_STATIC_DIR=str(assets),
            NEXUS_DEMO="1", NEXUS_AI_ENABLED="0", NEXUS_MAIL_MODE="local",
            NEXUS_ALLOWED_HOSTS="127.0.0.1", PYTHONDONTWRITEBYTECODE="1",
        )
        sys.dont_write_bytecode = True
        from filing_samples import create_samples
        create_samples(temp)
        from server.main import create_app
        app = create_app(store)
        cfg = app.state.cfg
        if (store.exists() or cfg.data != store or cfg.static != assets
                or cfg.mail_mode != "local" or not cfg.demo or cfg.ai_enabled):
            raise RuntimeError("Isolated demo application required")
        proof = secrets.token_hex(32)

        async def test_scope(scope, receive, send):
            # Only this process can prove ownership. Product endpoints remain untouched.
            if scope["type"] == "http" and scope["path"] == "/.desk-ownership":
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
                env = dict(os.environ, NEXUS_DESK_ORIGIN=f"http://127.0.0.1:{port}",
                           NEXUS_DESK_PROOF=proof, NEXUS_DESK_TMP=str(temp))
                if args.screenshots:
                    env["NEXUS_DESK_SCREENSHOTS"] = "1"
                completed = subprocess.run(
                    ["node", str(HERE / "acceptance.cjs")],
                    check=False, env=env, cwd=HERE, timeout=420,
                )
                if completed.returncode:
                    return completed.returncode
                result = json.loads((temp / "result.json").read_text(encoding="utf-8"))
                if args.report:
                    write_report(result, bundle.hexdigest())
                return 0
            finally:
                server.should_exit = True
                worker.join(timeout=12)
                if worker.is_alive():
                    server.force_exit = True
                    worker.join(timeout=6)


if __name__ == "__main__":
    raise SystemExit(main())
