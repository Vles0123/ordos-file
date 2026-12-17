"""Verify the distributed ZIP locally without displaying a window or touching the user's demo workspace."""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import plistlib
import re
import select
import socket
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote
from zipfile import ZipFile


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    assert port not in (8731, 18732, 18735, 18738)
    return port


def request(port: int, path: str, body: dict | None = None, cookie: str = ""):
    headers = {"X-Nexus": "1", "Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        conn.request("POST" if body is not None else "GET", path,
                     None if body is None else json.dumps(body).encode(), headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        assert resp.status == 200, (path, resp.status, raw[:400])
        return raw, (resp.getheader("Set-Cookie") or "").partition(";")[0]
    finally:
        conn.close()


def json_request(port: int, path: str, cookie: str, body: dict | None = None):
    return json.loads(request(port, "/api/" + path, body, cookie)[0])


def login(port: int) -> str:
    session = request(port, "/api/login", {"username": "boss", "password": "Boss@2026"})[1]
    assert session.startswith("nexus_mac_13_session="), "B 应用须使用独立的浏览器会话"
    return session


@contextmanager
def launch(app: Path, port: int, data: Path):
    path = app / "Contents/MacOS/NexusLauncher"
    sandbox = data.parent
    home = sandbox / "isolated-home"
    temp = sandbox / "tmp"
    home.mkdir(exist_ok=True)
    temp.mkdir(exist_ok=True)
    env = dict(HOME=str(home), TMPDIR=str(temp), PATH="/usr/bin:/bin", LANG="en_US.UTF-8",
               NEXUS_MAC_HEADLESS="1", NEXUS_DATA_DIR=str(data), NEXUS_PORT=str(port),
               NEXUS_AI_ENABLED="0", NEXUS_MAIL_MODE="smtp", NEXUS_DEMO="0",
               NEXUS_INTAKE_OCR="1", NEXUS_FEISHU_SECRET="smoke-disabled-" * 3,
               NEXUS_FEISHU_BINDINGS="{}")
    with subprocess.Popen([str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, cwd=sandbox, env=env) as process:
        try:
            if not select.select([process.stdout], [], [], 40)[0]:
                raise RuntimeError("应用在测试时未按时启动")
            line = process.stdout.readline().strip()
            if not line.startswith("NEXUS_READY"):
                log = data / "service.log"
                detail = log.read_text()[-2400:] if log.exists() else ""
                raise RuntimeError(f"{line} {process.stderr.read()} {detail}")
            _, reported_port, child = line.split()
            assert int(reported_port) not in (8731, 18732, 18735, 18738) and int(child) > 0
            yield int(reported_port), int(child)
        finally:
            if process.poll() is None:
                try:
                    _, err = process.communicate("quit\n", timeout=15)
                    assert process.returncode == 0, err
                except subprocess.TimeoutExpired:
                    process.terminate()
                    raise


def verify_office_parsers(app: Path, root: Path) -> None:
    # Minimal synthetic OOXML trees isolate each embedded parser. The default
    # launch already exercises all three sample PDFs via the same executable.
    service = app / "Contents/Resources/Service/NexusService"
    documents = {
        ".docx": ("word/document.xml", "<d><p><r><t>NexusWord</t></r></p></d>", "NexusWord"),
        ".xlsx": ("xl/worksheets/sheet1.xml", "<s><row><c><v>12537</v></c></row></s>", "12537"),
        ".pptx": ("ppt/slides/slide1.xml", "<s><p><r><t>NexusSlide</t></r></p></s>", "NexusSlide"),
    }
    for suffix, (entry, body, expected) in documents.items():
        filename = root / ("offline-parser" + suffix)
        with ZipFile(filename, "w") as fixture:
            fixture.writestr(entry, body)
        output = subprocess.check_output([str(service), "--parse-document", str(filename), suffix],
                                         cwd=root, stdin=subprocess.DEVNULL, timeout=15,
                                         env={"HOME": str(root), "TMPDIR": str(root), "PATH": "/usr/bin:/bin"})
        assert expected in output.decode("utf-8"), f"内置 {suffix} 解析失败"


def intake_upload(port: int, cookie: str, original: Path, route="/api/intake/upload", **fields):
    boundary = "nexus-mac-b-offline-check-5edc9"
    data = bytearray()
    for key, value in fields.items():
        data.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    data.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{original.name}"'
                 '\r\nContent-Type: application/octet-stream\r\n\r\n').encode())
    payload = original.read_bytes()
    data.extend(payload)
    data.extend(f"\r\n--{boundary}--\r\n".encode())
    headers = {"Cookie": cookie, "X-Nexus": "1", "Content-Type": "multipart/form-data; boundary=" + boundary}
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        conn.request("POST", route, bytes(data), headers)
        resp = conn.getresponse()
        raw = resp.read()
        assert resp.status == 200, (original.name, resp.status, raw[:400])
        result = json.loads(raw)
    finally:
        conn.close()
    if route != "/api/intake/upload":
        return result
    item = result["item"]
    assert item["sha256"] == hashlib.sha256(payload).hexdigest()
    assert request(port, "/api/intake/" + item["id"] + "/preview", cookie=cookie)[0] == payload
    return result


def check_intake(port: int, cookie: str, web: Path, scratch: Path) -> None:
    inbox = json_request(port, "intake", cookie)
    assert inbox["configured"] is False and inbox["ocr"] is False and inbox["reader"] is False
    source = dict(source="demo_dm", message="isolated-mac-b-dm-0001")
    pdf = web / "intake/invoice.pdf"
    first = intake_upload(port, cookie, pdf, **source)
    row = first["item"]
    assert not first["duplicate"] and row["status"] == "pending" and row["engine"] == "extract"
    match = row["proposal"]
    assert match["invoice"] == "FP-0128" and match["cents"] == 12960000
    assert match["project_id"] == "p-beimu" and match["entry"]["match"]
    delta = match["difference"]
    assert delta["linked"]["version"] == 2 and delta["latest"]["version"] == 3
    assert delta["delta_cents"] == -162000 and delta["delta_tons"] == "-1.50"
    original = next(e for e in json_request(port, "state", cookie)["entries"] if e["id"] == match["entry"]["id"])
    again = intake_upload(port, cookie, pdf, **source)
    assert again["duplicate"] and again["item"]["id"] == row["id"]
    result = json_request(port, "intake/" + row["id"] + "/review", cookie, {
        "action": "archive", "revision": row["revision"], "kind": "invoice",
        "project_id": match["project_id"], "entry_id": match["entry"]["id"],
        "entry_updated_at": match["entry"]["updated_at"],
    })
    assert result["entry_id"] == match["entry"]["id"] and result["version_id"]
    detail = json_request(port, "intake/" + row["id"], cookie)
    assert detail["status"] == "archived" and detail["version_id"] == result["version_id"]
    linked = next(e for e in json_request(port, "state", cookie)["entries"] if e["id"] == original["id"])
    assert linked["version_ids"] == [*original["version_ids"], result["version_id"]]
    assert all(linked[field] == original[field] for field in ("amount", "number", "date", "kind", "note"))
    print("通过 · 收件 FP-0128 原文匹配 129,600.00 元，V2 → V3 差额 -1,620.00 元、-1.50 吨，补存发票未改票款")
    group = intake_upload(port, cookie, web / "intake/delivery.png", source="demo_group",
                          group_project="p-beimu", caption="冬储羊草第二批交付现场，留存照片",
                          message="isolated-mac-b-group-0001")["item"]
    assert group["engine"] == "none" and group["status"] == "pending"
    assert group["locked_project_id"] == "p-beimu" and group["proposal"]["kind"] == "delivery"
    assert group["proposal"]["project_id"] == "p-beimu"
    # Exercise the other codecs in the *frozen* service via HTTP, using small
    # synthetic fixtures made by the independent build interpreter.
    from PIL import Image
    with Image.open(web / "intake/delivery.png") as source_image:
        source_image.thumbnail((768, 768))
        rgb = source_image.convert("RGB")
    for fmt in ("jpeg", "webp"):
        attachment = scratch / ("offline-demo." + fmt)
        rgb.save(attachment, format=fmt, quality=79)
        photo = intake_upload(port, cookie, attachment, caption="交付现场留档")["item"]
        assert photo["status"] == "pending" and photo["engine"] == "none"
    print("通过 · 独立浏览器会话、模拟私聊发票与去重、确认补存、项目群图片、PNG/JPEG/WebP 原件核验")


def check_busy_port(app: Path, root: Path) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        requested = listener.getsockname()[1]
        with launch(app, requested, root / "端口冲突演练") as (actual, _):
            assert actual != requested and json_request(actual, "health", "")["version"] == "1.3.1"
            assert not select.select([listener], [], [], 0.1)[0], "不应连接占用首选端口的服务"
        assert not select.select([listener], [], [], 0.1)[0]


def run(archive: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="nexus-v13-smoke-") as tmp:
        root = Path(tmp)
        destination = root / "独立测试 Mac"
        subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), str(destination)], check=True)
        app = destination / "脉络 Nexus 1.3.app"
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        assert info["CFBundleIdentifier"] == "local.nexusfiles.research.v13"
        assert info["CFBundleShortVersionString"] == "1.3.1"
        subprocess.run(["/usr/bin/xattr", "-d", "com.apple.FinderInfo", str(app)],
                       stderr=subprocess.DEVNULL, check=False)
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)], check=True)
        verify_office_parsers(app, root)
        workspace = root / "临时数据"
        port = free_port()
        with launch(app, port, workspace) as (assigned, child):
            assert assigned == port
            web = request(port, "/")[0].decode()
            assert "脉络 Nexus 1.3 · 文件关系" in web
            assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', web)
            assert any(asset.endswith(".js") for asset in assets)
            web_root = app / "Contents/Resources/web"
            assert all((web_root / asset.lstrip("/")).is_file() for asset in assets)
            checked = 0
            for file in web_root.rglob("*"):
                if file.is_file():
                    route = "/" + quote(file.relative_to(web_root).as_posix())
                    assert request(port, route)[0] == file.read_bytes(), f"前端资源内容不符 {route}"
                    checked += 1
            health = json_request(port, "health?menu=1", "")
            assert health["demo"] and health["version"] == "1.3.1" and health["mail_mode"] == "local"
            cookie = login(port)
            state = json_request(port, "state", cookie)
            assert not state["config"]["ai_enabled"] and state["config"]["mail_mode"] == "local"
            assert len(state["customers"]) >= 100 and len(state["projects"]) >= 5
            assert sum(p["amount"] for p in state["payment_plans"] if p["project_id"] == "p-energy") == 100000
            assert any(e.get("plan_id") == "term-energy-first" and e["amount"] == 20000 for e in state["entries"])
            assert any(t["project_id"] == "p-energy" and t["kind"] == "supplement" for t in state["work_tasks"])
            print("通过 · 星河牧场分期、指定回款流水与验收补件已在安装包中复核")
            v = next(x for x in state["versions"] if x["name"] == "第二批交付清单.pdf" and x["version"] == 2)
            assert "129,600.00" in v["summary"], "打包版本未能解析 PDF"
            sent = next(x for x in state["deliveries"] if v["id"] in x["version_ids"])
            assert json_request(port, f"deliveries/{sent['id']}/verify", cookie)["ok"]
            check_intake(port, cookie, web_root, root)
            demo = web_root / "research/revisit.txt"
            read = intake_upload(port, cookie, demo, route="/api/surveys/read")
            assert read["customer_id"] == "c-chengchuan" and read["fields"]["energy"] == "5 亿度"
            company = next(c for c in state["customers"] if c["id"] == read["customer_id"])
            review = dict(name=company["name"], customer_id=company["id"], project_id="p-chengchuan",
                          updated_at=company["updated_at"], visited_on=read["fields"]["visited_on"],
                          fields={"issue":read["fields"]["issue"]})
            saved = intake_upload(port, cookie, demo, route="/api/surveys/confirm",
                                  ticket=read["ticket"], review=json.dumps(review))
            resources = json_request(port, "resources", cookie)["items"]
            study = next(r for r in resources if r["external_id"] == "KJ-014")
            assert any(why["version_id"] == saved["version_id"] for m in study["matches"] for why in m["reasons"])
            print("通过 · macOS 应用复访归回四月项目，除垢成果可追溯至确认原件")
            uid = json_request(port, "customers", cookie, {"name": "持久化测试", "kind": "customer"})["id"]
            secret = {"passphrase": "本机隔离验证测试口令"}
            backup = json_request(port, "backups", cookie, secret)["id"]
            assert json_request(port, f"backups/{backup}/check", cookie, secret)["ok"]
            assert json_request(port, "audit/verify?blobs=1", cookie)["ok"]
            try:
                with launch(app, free_port(), workspace):
                    raise AssertionError("同一工作区不应同时启动两个服务")
            except RuntimeError as exc:
                assert "此 1.3 版演示目录已在使用" in str(exc), str(exc)
            assert json_request(port, "health", "")["ok"]
            other = root / "另一个隔离库"
            with launch(app, port, other) as (fallback, other_child):
                assert fallback != port and child != other_child
                parallel = json_request(fallback, "state", login(fallback))
                assert all(c["id"] != uid for c in parallel["customers"])
            assert json_request(port, "health", "")["ok"]
        with socket.socket() as sock:
            assert sock.connect_ex(("127.0.0.1", port)) != 0, "子进程仍在监听"
        with launch(app, port, workspace) as (restarted_port, restarted):
            assert restarted != child
            local = json_request(restarted_port, "state", login(restarted_port))
            assert any(c["id"] == uid for c in local["customers"])
        check_busy_port(app, root)
        print("通过 · ZIP 解压与签名、静默启动、目录持久化、PDF 解析、EML 复核、备份校验、工作区互斥、进程隔离、端口回退及退出")
        print(f"通过 · {checked} 项前端入口与静态资源逐字节一致，DOCX、XLSX、PPTX 解析可用")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    run(args.archive.resolve())
