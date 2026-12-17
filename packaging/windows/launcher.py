"""Local Windows demo entry point, isolated CPython and a single loopback service."""

from __future__ import annotations

import hashlib
import http.client
import importlib
import io
import json
import os
import re
import secrets
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

APP = Path(__file__).resolve().parent
ROOT = APP.parent
HOST = "127.0.0.1"
PORT = 18738
EDITION = "1.3.1"
SESSION = "nexus_research13_session"
DATA_SUBDIR = "Demo13"
URL = f"http://{HOST}:{PORT}/"
IDENTITY = hashlib.sha256(os.path.normcase(str(ROOT)).encode("utf-8")).hexdigest()[:20]


def say(message: str) -> None:
    print(message, flush=True)


def location() -> Path:
    raw = os.environ.get("LOCALAPPDATA", "")
    if not raw or not Path(raw).is_absolute():
        raise RuntimeError(
            "找不到当前用户的本地应用数据目录。请使用普通 Windows 桌面账号运行。"
        )
    return Path(raw) / "NexusFiles"


def configure(data: Path) -> None:
    # Ignore inherited production credentials, SMTP, model and data settings.
    # These changes are limited to this process and its document workers.
    for key in list(os.environ):
        if key.upper().startswith("NEXUS_"):
            del os.environ[key]
    static = APP / "web" / "dist"
    if (
        not (static / "index.html").is_file()
        or not (APP / "server" / "schema.sql").is_file()
    ):
        raise RuntimeError("安装包不完整。请先将整个 ZIP 解压到本地短路径，再运行。")
    os.environ.update(
        NEXUS_DATA_DIR=str(data.resolve()),
        NEXUS_STATIC_DIR=str(static.resolve()),
        NEXUS_DEMO="1",
        NEXUS_DEMO_WORKFLOW="1",
        NEXUS_ALLOWED_HOSTS="127.0.0.1,localhost",
        NEXUS_MAIL_MODE="local",
        NEXUS_ARCHIVE_EMAIL="archive@example.test",
        NEXUS_MAIL_FROM="delivery@example.test",
        NEXUS_AI_ENABLED="0",
        NEXUS_DEMO_ANALYZE="0",
        NEXUS_OCR_URL="",
        NEXUS_INTAKE_OCR="0",
        NEXUS_SECURE_COOKIES="0",
    )


def bind(port: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.set_inheritable(False)
        listener.bind((HOST, port))
        return listener
    except BaseException:
        listener.close()
        raise


def make_server(port: int):
    import uvicorn
    from server.main import app
    from server.store import COOKIE

    cfg = app.state.cfg
    if (
        not cfg.demo
        or cfg.mail_mode != "local"
        or cfg.ai_enabled
        or COOKIE != SESSION
        or app.version != EDITION
        or os.environ.get("NEXUS_INTAKE_OCR") != "0"
        or any(key.startswith("NEXUS_FEISHU_") for key in os.environ)
    ):
        raise RuntimeError("演示保护检查失败，已停止启动。")
    return uvicorn.Server(
        uvicorn.Config(
            app,
            host=HOST,
            port=port,
            loop="asyncio",
            http="h11",
            ws="none",
            lifespan="on",
            log_level="warning",
            access_log=False,
            proxy_headers=False,
            server_header=False,
            workers=1,
            timeout_keep_alive=10,
            timeout_graceful_shutdown=20,
        )
    )


def health(port: int) -> bool:
    conn = http.client.HTTPConnection(HOST, port, timeout=2)
    try:
        conn.request("GET", "/api/health?menu=true")
        response = conn.getresponse()
        result = json.loads(response.read(4096))
        return (
            response.status == 200
            and isinstance(result, dict)
            and result.get("ok") is True
            and result.get("demo") is True
            and result.get("app") == "nexus"
            and result.get("version") == EDITION
            and result.get("mail_mode") == "local"
            and result.get("ui_ready") is True
        )
    except (OSError, http.client.HTTPException, ValueError):
        return False
    finally:
        conn.close()


def open_browser() -> None:
    say(f"服务已就绪。浏览器地址  {URL}")
    if os.name == "nt":
        try:
            os.startfile(URL)
        except OSError:
            say("自动打开浏览器失败，请复制上方地址到浏览器。")


def marker() -> Path:
    return location() / "Control13" / f"demo-{PORT}-{IDENTITY}.run"


def read_active(indicator: Path) -> str:
    try:
        if not indicator.is_file() or indicator.stat().st_size != 32:
            return ""
        if abs(time.time() - indicator.stat().st_mtime) > 12:
            return ""
        key = indicator.read_text(encoding="ascii")
        return key if re.fullmatch("[0-9a-f]{32}", key) else ""
    except (OSError, UnicodeError):
        return ""


def request_file(indicator: Path, key: str) -> Path:
    return indicator.with_name(f"{indicator.stem}-{key}.stop")


def stop() -> int:
    indicator = marker()
    key = read_active(indicator)
    if not key:
        say("没有检测到从此目录启动的演示服务。若窗口仍在，请在原窗口按 Ctrl+C。")
        return 0
    # No PID lookup or taskkill. Only the owner of this fresh run token listens.
    stop_request = request_file(indicator, key)
    stop_request.touch(exist_ok=True)
    say("正在等待本次演示服务完成退出…")
    for _ in range(125):
        if not indicator.exists() or read_active(indicator) not in ("", key):
            say("演示服务已停止。已保存的数据保留在本机。")
            return 0
        time.sleep(0.2)
    say("服务尚未确认退出。如果仍有上传，请等待完成，或在原窗口按 Ctrl+C。")
    return 1


def serve() -> int:
    data = location() / DATA_SUBDIR
    configure(data)
    indicator = marker()
    indicator.parent.mkdir(parents=True, exist_ok=True)
    say("脉络 Nexus 1.3  ·  收件助手本机演示")
    try:
        listener = bind(PORT)
    except OSError as exc:
        if read_active(indicator) and health(PORT):
            say("当前副本已在运行，直接打开现有页面。")
            open_browser()
            return 0
        raise RuntimeError(
            f"无法使用本机端口 {PORT}。请检查是否有另一个程序或演示服务正在运行。"
        ) from exc
    with listener:
        key = secrets.token_hex(16)
        stop_request = request_file(indicator, key)
        staged = indicator.with_suffix(f".{key}.new")
        staged.write_text(key, encoding="ascii")
        os.replace(staged, indicator)
        finished = threading.Event()
        watcher = None
        try:
            say("正在准备演示资料。首次运行可能需要几十秒，请保留此窗口。")
            say(f"数据目录  {data}")
            say("邮件与飞书只在本机演示。AI 和扫描件 OCR 均已关闭。")
            say("结束演示请双击 02-停止演示.cmd，或在此窗口按 Ctrl+C。")
            service = make_server(PORT)

            def monitor():
                opened = False
                while not finished.wait(0.5):
                    if stop_request.is_file():
                        service.should_exit = True
                        return
                    try:
                        os.utime(indicator)
                    except OSError:
                        # If our control record disappears, do not run orphaned.
                        service.should_exit = True
                        return
                    if service.started and not opened and health(PORT):
                        opened = True
                        say(
                            "演示账号  sales / Sales@2026    ops / Ops@2026    boss / Boss@2026"
                        )
                        open_browser()

            watcher = threading.Thread(
                target=monitor, daemon=True, name="nexus-demo-control"
            )
            watcher.start()
            try:
                service.run(sockets=[listener])
            except KeyboardInterrupt:
                pass
            if not service.started and not stop_request.is_file():
                raise RuntimeError("服务未能启动。请先运行 03-运行自检.cmd。")
        finally:
            finished.set()
            if watcher:
                watcher.join(timeout=3)
            stop_request.unlink(missing_ok=True)
            if indicator.is_file() and indicator.read_text(encoding="ascii") == key:
                indicator.unlink(missing_ok=True)
    say("本机演示已退出。")
    return 0


def verify_files() -> int:
    manifest = json.loads((ROOT / "checksums.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not manifest:
        raise RuntimeError("安装包摘要清单缺失。")
    for rel, expected in manifest.items():
        path = (ROOT / rel).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            raise RuntimeError(f"安装包缺少文件  {rel}")
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != expected:
                raise RuntimeError(f"文件摘要不一致  {rel}")
    return len(manifest)


def check_desktop_upload(
    conn: http.client.HTTPConnection, cookie: str, project_id: str
) -> None:
    """Exercise the desktop upload API against the disposable self-test database."""
    path = APP / "checks" / "sample.docx"
    body = path.read_bytes()
    sha = hashlib.sha256(body).hexdigest()

    def send(route: str, content) -> dict:
        binary = isinstance(content, bytes)
        headers = {
            "Cookie": cookie,
            "X-Nexus": "1",
            "Content-Type": "application/octet-stream"
            if binary
            else "application/json",
        }
        conn.request("POST", route, content if binary else json.dumps(content), headers)
        response = conn.getresponse()
        result = json.loads(response.read())
        if response.status != 200 or not isinstance(result, dict):
            raise RuntimeError("临时演示库的分块归集自检失败。")
        return result

    spec = {
        "project_id": project_id,
        "sync_key": "selftest-docx",
        "name": "虚构自检.docx",
        "size": len(body),
        "sha256": sha,
        "last_version_id": "",
    }
    transfer = send("/api/sync/begin", spec)
    prefix = f"/api/sync/{transfer['id']}"
    split = len(body) // 2
    send(prefix + "/chunk?offset=0", body[:split])
    resumed = send("/api/sync/begin", spec)
    if resumed.get("offset") != split or resumed.get("id") != transfer["id"]:
        raise RuntimeError("分块续传位置校验失败。")
    send(prefix + f"/chunk?offset={split}", body[split:])
    complete = send(prefix + "/finish", {})
    if complete.get("sha256") != sha or complete.get("version") != 1:
        raise RuntimeError("归集版本或文件摘要校验失败。")
    duplicate = send("/api/sync/begin", spec)
    if not duplicate.get("complete") or duplicate.get("version_id") != complete.get(
        "version_id"
    ):
        raise RuntimeError("内容去重自检失败。")
    conn.request(
        "GET",
        f"/api/versions/{complete['version_id']}/content",
        headers={"Cookie": cookie},
    )
    response = conn.getresponse()
    parsed = json.loads(response.read())
    if response.status != 200 or "周三上午" not in parsed.get("text", ""):
        raise RuntimeError("已归集 Word 版本内容核验失败。")
    say("临时 Word 文件分块上传、断点续传、去重和内容读取通过。")


def demo_login(conn: http.client.HTTPConnection, username: str, password: str) -> str:
    conn.request(
        "POST",
        "/api/login",
        json.dumps({"username": username, "password": password}),
        {"X-Nexus": "1", "Content-Type": "application/json"},
    )
    response = conn.getresponse()
    cookie = response.getheader("Set-Cookie", "").split(";")[0]
    response.read()
    if response.status != 200 or not cookie.startswith(SESSION + "="):
        raise RuntimeError("1.3 版演示账号登录或会话核验失败。")
    return cookie


def check_intake(conn: http.client.HTTPConnection, cookie: str, project: str) -> None:
    """Use browser-compatible requests and only the self-test database."""
    from PIL import Image

    def request(
        path: str,
        data: bytes | dict | None = None,
        *,
        prefix: str = "/api/intake",
        content_type: str = "application/json",
        expected: int = 200,
    ):
        headers = {"X-Nexus": "1", "Cookie": cookie}
        if data is not None:
            headers["Content-Type"] = content_type
            headers["Origin"] = f"http://{HOST}:{conn.port}"
        if isinstance(data, dict):
            data = json.dumps(data).encode("utf-8")
        conn.request(
            "GET" if data is None else "POST", prefix + path, data, headers
        )
        response = conn.getresponse()
        payload = response.read()
        if response.status != expected:
            raise RuntimeError(
                f"收件自检未通过，{path or '列表'} 返回 {response.status}。"
            )
        if path.endswith("/preview"):
            return payload
        return json.loads(payload)

    def upload(
        filename: str,
        raw: bytes,
        source: str = "upload",
        *,
        message: str = "",
        caption: str = "",
        locked: str = "",
        endpoint: str = "",
        review_fields: dict | None = None,
        expected: int = 200,
    ):
        boundary = "NexusTest" + secrets.token_hex(12)
        fields = {"source": source, "message": message, "caption": caption}
        if source == "demo_group":
            fields["group_project"] = locked or project
        if endpoint:
            fields = review_fields or {}
        parts = [
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
            ).encode()
            for k, v in fields.items()
        ]
        parts.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n"
            ).encode()
        )
        parts.extend([raw, f"\r\n--{boundary}--\r\n".encode()])
        return request(
            endpoint or "/upload",
            b"".join(parts),
            prefix="/api" if endpoint else "/api/intake",
            content_type=f"multipart/form-data; boundary={boundary}",
            expected=expected,
        )

    def get_sample(name: str):
        conn.request("GET", f"/intake/{name}")
        response = conn.getresponse()
        data = response.read()
        if (
            response.status != 200
            or data != (APP / "web/dist/intake" / name).read_bytes()
        ):
            raise RuntimeError("浏览器未能加载收件样张。")
        return data

    inbox = request("")
    if any(inbox.get(key) is not False for key in ("configured", "ocr", "reader")):
        raise RuntimeError("演示保护检查未通过，请检查飞书和扫描件识别设置。")
    # A browser with a valid login cannot submit as a trusted connector.
    request("/bridge", {}, expected=403)
    upload("不可冒充飞书.png", b"placeholder", "feishu_dm", expected=403)
    upload("损坏的图片.png", b"not a PNG", expected=415)
    for fmt, ext, source in (
        ("JPEG", "jpg", "upload"),
        ("WEBP", "webp", "demo_group"),
        ("PNG", "png", "demo_dm"),
    ):
        if fmt == "PNG":
            body = get_sample("delivery.png")
        else:
            output = io.BytesIO()
            with Image.new("RGB", (12, 8), (13, 121, 125)) as sample_image:
                sample_image.save(output, format=fmt)
            body = output.getvalue()
        name = "虚构收件." + ext
        message = "nexus-selftest-" + ext
        first = upload(name, body, source, message=message)
        item = first["item"]
        if (
            first["duplicate"]
            or item["status"] != "pending"
            or item["source"] != source
            or item["name"] != name
            or item["engine"] != "none"
            or item["sha256"] != hashlib.sha256(body).hexdigest()
            or item["locked_project_id"] != (project if source == "demo_group" else "")
        ):
            raise RuntimeError(f"{fmt} 收件内容核验失败。")
        if request(f"/{item['id']}/preview") != body:
            raise RuntimeError(f"{fmt} 图片预览与原件不一致。")
        repeated = upload(name, body, source, message=message)
        if not repeated["duplicate"] or repeated["item"]["id"] != item["id"]:
            raise RuntimeError(f"{fmt} 消息重复收件核验失败。")
        if source != "demo_dm":
            continue
        route = f"/{item['id']}/review"
        annotated = request(
            route,
            {
                "action": "comment",
                "revision": item["revision"],
                "caption": "青禾牧场第一批到货，演示交付照片。",
            },
        )["item"]
        proposal = annotated["proposal"]
        if proposal["project_id"] != project or proposal["kind"] != "delivery":
            raise RuntimeError("补充说明未能关联到预期的青禾项目。")
        decision = {
            "action": "archive",
            "project_id": project,
            "kind": "delivery",
            "evidence": annotated["evidence"],
        }
        request(route, dict(decision, revision=item["revision"]), expected=409)
        request(
            route,
            dict(decision, revision=annotated["revision"], evidence="expired"),
            expected=409,
        )
        stored = request(route, dict(decision, revision=annotated["revision"]))
        if not stored["version_id"] or stored["project_id"] != project:
            raise RuntimeError("人工复核归档失败。")
        archived = request(f"/{item['id']}")
        if (
            archived["status"] != "archived"
            or archived["version_id"] != stored["version_id"]
        ):
            raise RuntimeError("已归档记录核验失败。")
        origins = request(f"/origins/{stored['version_id']}")
        if not any(
            row["id"] == item["id"] and row["sha256"] == item["sha256"]
            for row in origins
        ):
            raise RuntimeError("文件版本无法追溯到收件原件。")
    # The sales demo has no access to the Beimu project. Use the authorized ops role.
    cookie = demo_login(conn, "ops", "Ops@2026")
    file = APP / "web/dist/research/revisit.txt"
    form = upload(file.name, file.read_bytes(), endpoint="/surveys/read")
    state = request("/state", prefix="/api")
    company = next(row for row in state["customers"] if row["id"]=="c-chengchuan")
    if form["customer_id"]!=company["id"] or form["fields"]["energy"]!="5 亿度":
        raise RuntimeError("复访样例未能识别客户与能耗。")
    survey = dict(customer_id=company["id"],name=company["name"],project_id="p-chengchuan",
                  visited_on=form["fields"]["visited_on"],updated_at=company["updated_at"],
                  fields=dict(issue=form["fields"]["issue"]))
    saved=upload(file.name,file.read_bytes(),endpoint="/surveys/confirm",
                 review_fields=dict(ticket=form["ticket"],review=json.dumps(survey)))
    items=request("/resources",prefix="/api")["items"]
    study=next(row for row in items if row["external_id"]=="KJ-014")
    if not any(reason["version_id"]==saved["version_id"] for m in study["matches"] for reason in m["reasons"]):
        raise RuntimeError("成果匹配没有对应到复访原件。")
    say("调研建档、跨月归档和成果匹配的原件追溯通过。")
    before = request("/pulse")["pending"]
    pdf = upload(
        "北牧开票资料.pdf",
        get_sample("invoice.pdf"),
        "demo_dm",
        caption="这是北牧牧业的发票",
        message="sample-invoice",
    )["item"]
    group_item = upload(
        "第二批交付现场.png",
        get_sample("delivery.png"),
        "demo_group",
        caption="第二批交付现场照片",
        locked="p-beimu",
        message="sample-delivery",
    )["item"]
    if (
        group_item["locked_project_id"] != "p-beimu"
        or group_item["proposal"]["project_id"] != "p-beimu"
        or request("/pulse")["pending"] != before + 2
    ):
        raise RuntimeError("北牧项目群或待核数量核验失败。")
    request(f"/{pdf['id']}/read", {"revision": pdf["revision"]}, expected=409)
    suggestion = pdf["proposal"]
    if (
        pdf["engine"] != "extract"
        or "北牧" not in pdf["content"]
        or suggestion["invoice"] != "FP-0128"
        or suggestion["project_id"] != "p-beimu"
        or suggestion["cents"] != 12960000
        or not (suggestion["entry"] and suggestion["entry"]["match"])
        or not suggestion["difference"]
    ):
        raise RuntimeError("北牧演示发票、台账或版本差异核验失败。")
    say("北牧演示发票的票号、金额、项目和交付清单版本差异核验通过。")
    say("本机 PDF 与图片、演示私聊和项目群、补充说明、原件预览、去重及人工归档通过。")
    say("已确认飞书连接与扫描识别关闭，浏览器无法冒充飞书来源。")


def check() -> int:
    say("脉络 1.3 版自检开始。只使用全新的临时演示库，不读取现有业务数据。")
    count = verify_files()
    say(f"已核验 {count} 个随包文件。")
    if sys.version_info[:3] != (3, 14, 11) or sys.maxsize <= 2**32:
        raise RuntimeError("请使用安装包自带的 64 位 Python 3.14.11。")
    with tempfile.TemporaryDirectory(prefix="Nexus-Demo13-Test-") as name:
        configure(Path(name) / DATA_SUBDIR)
        for dependency in (
            "_cffi_backend",
            "_argon2_cffi_bindings._ffi",
            "cryptography.hazmat.bindings._rust",
            "pydantic_core",
            "PIL._imaging",
            "PIL._webp",
        ):
            importlib.import_module(dependency)
        from server.indexer import extract

        say("解释器与原生依赖载入成功。")
        for f, text in (
            (APP / "checks" / "sample.docx", "周三上午"),
            (APP / "server" / "samples" / "bm-delivery-v1.pdf", "北牧"),
        ):
            result = extract(f, f.name)
            if text not in result["text"]:
                raise RuntimeError(f"无法从 {f.name} 提取预期文字。请检查子进程权限。")
            say(f"{f.suffix[1:].upper()} 子进程解析成功。")
        with bind(0) as s:
            port = s.getsockname()[1]
            service = make_server(port)
            worker = threading.Thread(
                target=service.run, kwargs={"sockets": [s]}, daemon=True
            )
            worker.start()
            try:
                for _ in range(180):
                    if not worker.is_alive():
                        break
                    if service.started and health(port):
                        break
                    time.sleep(0.25)
                if not service.started or not health(port):
                    raise RuntimeError("临时演示服务健康检查未通过。")
                conn = http.client.HTTPConnection(HOST, port, timeout=10)
                try:
                    conn.request("GET", "/")
                    response = conn.getresponse()
                    if response.status != 200 or b'id="root"' not in response.read():
                        raise RuntimeError("主页加载失败。")
                    cookie = demo_login(conn, "sales", "Sales@2026")
                    conn.request("GET", "/api/state", headers={"Cookie": cookie})
                    response = conn.getresponse()
                    state = json.loads(response.read())
                    if (
                        response.status != 200
                        or not state.get("projects")
                        or state["config"]["mail_mode"] != "local"
                        or state["config"]["ai_enabled"]
                    ):
                        raise RuntimeError("演示项目或配置核验失败。")
                    target = next(
                        (p for p in state["projects"] if p["id"] == "p-qinghe"), None
                    )
                    if not target:
                        raise RuntimeError("未找到青禾牧场演示项目。")
                    check_desktop_upload(conn, cookie, target["id"])
                    check_intake(conn, cookie, target["id"])
                finally:
                    conn.close()
            finally:
                service.should_exit = True
                worker.join(timeout=25)
            if worker.is_alive():
                raise RuntimeError("临时服务未能正常退出。")
        say("临时数据库、主页、账号登录和项目读取通过。")
    say("自检通过。可以双击 01-启动演示.cmd。")
    return 0


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("start", "stop", "check"):
        say("请使用安装包中的启动、停止或自检脚本。")
        return 2
    try:
        return {"start": serve, "stop": stop, "check": check}[sys.argv[1]]()
    except KeyboardInterrupt:
        say("已取消。")
        return 0
    except (
        RuntimeError,
        OSError,
        ValueError,
        KeyError,
        ImportError,
        TimeoutError,
        http.client.HTTPException,
        TypeError,
        AttributeError,
    ) as exc:
        say(f"未完成  {type(exc).__name__}  {exc}")
        say("请完整解压到本机短路径后再试。如仍有问题，请保留此窗口中的错误信息。")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
