"""Generate release notices directly from the local build environment, without network access.

Run with the same Python used for packaging after npm ci. Read-only --check
compares every expected license byte and manifest entry with the release tree.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import json
import platform
import re
import sqlite3
import ssl
import sys
import sysconfig
import zlib
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
GROUPS = {
    "interpreter": "Python 解释器与标准库",
    "python": "服务端运行依赖",
    "freezer": "macOS 封装工具与随附运行组件",
    "web": "浏览器生产依赖",
    "web-optional": "PDF.js 的可选 Node.js 平台组件",
    "web-tools": "网页构建工具补充说明",
}
WEB_TOOLS = {"vite", "rollup"}
LEGAL_NAME = re.compile(r"^(?:LICEN[CS]E|COPYING|COPYRIGHT|NOTICE)(?:[._-](?:[A-Z0-9_]+|txt|md|rst))?$")
FILES: dict[str, bytes] = {}


def check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encode(data) -> bytes:
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def add(path: str, data: bytes) -> str:
    check(not Path(path).is_absolute() and ".." not in Path(path).parts, f"Invalid path {path}")
    check(bool(data.strip()), f"Empty license {path}")
    check(path not in FILES or FILES[path] == data, f"Conflicting files {path}")
    FILES[path] = data
    return path


def clean_url(url: str) -> str:
    value = url.removeprefix("git+").removesuffix(".git")
    parsed = urlsplit(value)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.query:
        return ""
    return value


def component(name: str, version: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.+-]", "-", name.lstrip("@"))
    check(bool(re.fullmatch("[a-zA-Z0-9_.+-]+", version)), f"Unexpected version {version}")
    return f"{slug}-{version}"


def requirement_lines(filename: Path):
    for line in filename.read_text("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("-r "):
            yield from requirement_lines((filename.parent / line[3:].strip()).resolve())
        else:
            yield Requirement(line)


def closure(filename: Path) -> dict[str, metadata.Distribution]:
    result: dict[str, metadata.Distribution] = {}
    queue = list(requirement_lines(filename))
    while queue:
        req = queue.pop()
        if req.marker and not req.marker.evaluate({"extra": ""}):
            continue
        key = canonicalize_name(req.name)
        pkg = metadata.distribution(key)
        check(pkg.version in req.specifier, f"Installed version {pkg.version} does not meet {req}")
        if key not in result:
            result[key] = pkg
            queue.extend(Requirement(item) for item in pkg.requires or [])
    return result


def interpreter() -> dict:
    version = platform.python_version()
    check(platform.python_implementation() == "CPython", "Build with CPython for this application")
    license_path = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
    check(license_path.is_file(), "CPython standard-library LICENSE.txt is missing")
    file = add(f"licenses/interpreter/CPython-{version}/LICENSE.txt", license_path.read_bytes())
    return dict(name="CPython", version=version, group="interpreter", license="PSF-2.0 + historical notices",
                source=f"https://github.com/python/cpython/tree/v{version}", files=[file],
                origin="CPython stdlib/LICENSE.txt")


def python_notice(pkg: metadata.Distribution, group: str) -> dict:
    key = canonicalize_name(pkg.name)
    labels = {
        "pyinstaller": "GPL-2.0-or-later + Bootloader Exception, Apache-2.0 runtime hooks",
        "pyinstaller-hooks-contrib": "GPL-2.0-or-later, Apache-2.0 runtime hooks",
    }
    license_name = labels.get(key) or pkg.metadata.get("License-Expression") or pkg.metadata.get("License")
    check(isinstance(license_name, str) and "\n" not in license_name, f"Missing license label for {pkg.name}")
    folder = f"licenses/{group}/{component(key, pkg.version)}"
    saved = []
    origins = []
    for file in sorted(pkg.files or [], key=str):
        if not file.parts or not file.parts[0].endswith(".dist-info"):
            continue
        if not LEGAL_NAME.fullmatch(file.name) and (len(file.parts) < 3 or file.parts[1] != "licenses"):
            continue
        relative = "/".join(file.parts[2:] if file.parts[1] == "licenses" else file.parts[1:])
        if not relative:
            continue
        saved.append(add(f"{folder}/{relative}", Path(pkg.locate_file(file)).read_bytes()))
        origins.append(str(file))
    check(bool(saved), f"No license text shipped with {pkg.name}")
    source = f"https://pypi.org/project/{key}/{pkg.version}/"
    urls = {}
    for entry in pkg.metadata.get_all("Project-URL", []):
        title, _, url = entry.partition(",")
        if value := clean_url(url.strip()):
            urls[title.strip().lower()] = value
    homepage = next((urls[k] for k in ("source", "source code", "repository", "homepage", "documentation")
                     if k in urls), "")
    return dict(name=pkg.name, version=pkg.version, group=group, license=license_name,
                files=saved, origin=origins, source=source, project=homepage)


def web_notices() -> list[dict]:
    entries = json.loads((WEB / "package-lock.json").read_text("utf-8"))["packages"]
    root = WEB / "node_modules"
    check(root.is_dir(), "Run npm ci under web/ before regenerating notices")
    saved = []
    for lockpath, meta in sorted(entries.items()):
        if not lockpath:
            continue
        package = lockpath.rsplit("node_modules/", 1)[-1]
        if meta.get("dev") and package not in WEB_TOOLS:
            continue
        group = "web-tools" if package in WEB_TOOLS else "web-optional" if meta.get("optional") else "web"
        version = meta["version"]
        selected = package
        pkg_path = WEB / lockpath
        original = lockpath
        if package.startswith("@napi-rs/canvas-"):
            # The lock names all variants. Their publisher supplies one shared
            # license file at the root of the matching parent distribution.
            selected = "@napi-rs/canvas"
            pkg_path = root / selected
            original = "node_modules/" + selected
        pkg = json.loads((pkg_path / "package.json").read_text("utf-8"))
        check(pkg["version"] == version and pkg["name"] == selected, f"Version or name conflict {lockpath}")
        check(meta["license"] == pkg["license"], f"License mismatch {package}")
        folder = f"licenses/{group}/{component(selected, version)}"
        files = []
        origin = []
        for path in sorted(pkg_path.rglob("*")):
            if not path.is_file() or not LEGAL_NAME.fullmatch(path.name):
                continue
            rel = path.relative_to(pkg_path).as_posix()
            if "node_modules" in Path(rel).parts:
                continue
            files.append(add(f"{folder}/{rel}", path.read_bytes()))
            origin.append(f"{original}/{rel}")
        check(bool(files), f"No license text shipped with {package}")
        source = clean_url(meta["resolved"])
        check(source.startswith("https://registry.npmjs.org/"), f"Non-public npm registry for {package}")
        repo = pkg.get("repository", "")
        if isinstance(repo, dict):
            repo = repo.get("url", "")
        label = meta["license"] if package != "lucide-react" else "ISC + MIT (Feather portions)"
        saved.append(dict(name=package, version=version, group=group, license=label, source=source,
                          project=clean_url(repo), integrity=meta["integrity"], files=files, origin=origin,
                          lock=lockpath, shared_parent=selected if selected != package else ""))
    return saved


def supplemental(crypto: metadata.Distribution) -> list[dict]:
    """Publish upstream native component declarations, excluding build paths and CI hostnames."""
    found = []
    for f in sorted(crypto.files or [], key=str):
        if "/sboms/" not in str(f) or not f.name.endswith(".json"):
            continue
        doc = json.loads(Path(crypto.locate_file(f)).read_text("utf-8"))
        for item in doc.get("components", []):
            name, version = item["name"], item["version"]
            purl = item.get("purl", "")
            if purl.startswith("pkg:cargo/"):
                source = (f"https://pypi.org/project/cryptography/{crypto.version}/"
                          if name.startswith("cryptography-") else
                          f"https://crates.io/crates/{name}/{version}")
                ecosystem = "cargo"
            else:
                source = next((clean_url(ref["url"]) for ref in item.get("externalReferences", [])
                               if ref.get("type") == "distribution"), "")
                ecosystem = "native"
            found.append(dict(name=name, version=version, ecosystem=ecosystem, source=source,
                              license_declarations=item.get("licenses", []),
                              origin=f"cryptography {crypto.version} / {f.name}"))
    for name, version, url in (
        ("OpenSSL", ssl.OPENSSL_VERSION.split()[1], "https://openssl-library.org/"),
        ("SQLite", sqlite3.sqlite_version, "https://sqlite.org/"),
        ("zlib", zlib.ZLIB_RUNTIME_VERSION, "https://zlib.net/"),
    ):
        found.append(dict(name=name, version=version, ecosystem="native", source=url,
                          origin=f"CPython {platform.python_version()} runtime"))
    return found


def generate() -> dict[str, bytes]:
    FILES.clear()
    runtime = closure(ROOT / "server/requirements.txt")
    build = closure(ROOT / "packaging/macos/build-requirements.txt")
    items = [interpreter()]
    for key, pkg in sorted(build.items()):
        items.append(python_notice(pkg, "python" if key in runtime else "freezer"))
    items += web_notices()
    items.sort(key=lambda p: (list(GROUPS).index(p["group"]), p["name"].casefold(), p["version"]))
    native = supplemental(runtime["cryptography"])
    counts = Counter(p["group"] for p in items)
    add("native-components.json", encode(native))
    add("manifest.json", encode(dict(schema=1, groups=GROUPS, counts=counts, components=items)))
    intro = [
        "# 脉络 Nexus 第三方组件声明",
        "",
        "此目录随当前发行版提供。许可证正文按上游发行包原始字节复制，保留作者、版权、例外与许可选项。",
        "每个表格中的组件名链接到对应版本的发行来源。完整文件清单、上游项目链接和 npm 包完整性值见 [manifest.json](manifest.json)。",
        "",
        f"本次清点包含 {counts['python']} 个 Python 服务运行依赖、{counts['web']} 个浏览器生产依赖，以及 CPython、封装工具和下列补充条目。",
        "Python 清单按构建环境中的实际安装版本及依赖条件解析。前端版本和来源取自 web/package-lock.json。",
        "macOS 封装使用一份 CPython 构建参数副本，清空含有临时编译路径的字段，保留运行所需的 ABI 和时区配置。原解释器安装保持不变。",
        "",
        "PyInstaller 的引导程序例外、运行时钩子条款及完整许可正文见其 COPYING.txt。Lucide 的原文还包含源自 Feather 的 MIT 声明。",
        "PDF.js 随包提供的附加许可一同保留。可选 Node.js 原生画布包和各平台变体按锁文件列出，变体共用同版本母包提供的 MIT 正文。浏览器构建未分发这些平台二进制。",
        "",
        "[原生组件补充清单](native-components.json) 记录 cryptography 发行包所附的软件物料表中的版本、来源与许可声明，以及本次 Python 运行时报告的部分原生库版本。该清单未逐个收录所有嵌入式 C 或 Rust 上游项目的独立源码许可文件。",
        "所有许可文件与清单的 SHA-256 可在 [SHA256SUMS](SHA256SUMS) 中核对。",
    ]
    for group, title in GROUPS.items():
        intro.extend(["", f"## {title}", "", "| 组件与发行来源 | 版本 | 上游许可标识 | 原文 |", "| --- | --- | --- | --- |"])
        for item in items:
            if item["group"] != group:
                continue
            by_root = sorted(item["files"], key=lambda name: (name.count("/"), name))
            links = " · ".join(f"[{Path(f).name}]({f})" for f in by_root)
            intro.append(f"| [{item['name']}]({item['source']}) | {item['version']} | {item['license']} | {links} |")
    add("README.md", ("\n".join(intro) + "\n").encode("utf-8"))
    sums = "".join(f"{sha(data)}  {path}\n" for path, data in sorted(FILES.items()))
    add("SHA256SUMS", sums.encode("utf-8"))
    print(f"{len(items)} components, {sum(p.startswith('licenses/') for p in FILES)} original license files, "
          f"{len(native)} native component declarations")
    return FILES


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate local package notices, using no external requests")
    parser.add_argument("--output", type=Path, default=ROOT / "NOTICE")
    parser.add_argument("--check", action="store_true", help="Compare existing outputs without rewriting them")
    args = parser.parse_args()
    files = generate()
    dest = args.output.resolve()
    old = dest / "SHA256SUMS"
    unmanaged_changes = []
    if old.is_file():
        for line in old.read_text("utf-8").splitlines():
            expected, _, name = line.partition("  ")
            if name not in files and name.startswith("licenses/"):
                path = dest / name
                if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(dest):
                    if not args.check and sha(path.read_bytes()) == expected:
                        path.unlink()
                    else:
                        unmanaged_changes.append(name)
    for name, data in files.items():
        path = dest / name
        check(path.resolve().is_relative_to(dest) and not path.is_symlink(), "Unexpected output symlink")
        if path.is_file() and path.read_bytes() == data:
            continue
        if args.check:
            unmanaged_changes.append(name)
        else:
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
    if unmanaged_changes:
        sys.exit("License set is out of date: " + ", ".join(unmanaged_changes))
    print("NOTICE verified" if args.check else "NOTICE generated")


if __name__ == "__main__":
    main()
