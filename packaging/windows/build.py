"""Build a checksummed offline Windows x64 demo ZIP on any development machine."""

from __future__ import annotations

import argparse
import base64
import csv
import email
import hashlib
import io
import json
import re
import shutil
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from lock_sources import RUNTIME, fetch, sha
from verify_binary import check_runtime

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
ROOT_NAME = "NexusDemo-1.3"
TARGET = f"{ROOT_NAME}-windows-amd64.zip"
GUIDE = "Windows 1.3 版演示服务使用说明.txt"
LOCK = json.loads((HERE / "sources.lock.json").read_text(encoding="utf-8"))
SERVER_FILES = (
    "__init__.py",
    "access.py",
    "backup.py",
    "business.py",
    "controls.py",
    "workflow.py",
    "config.py",
    "indexer.py",
    "integrity.py",
    "intake.py",
    "intake_bridge.py",
    "intake_match.py",
    "intake_ocr.py",
    "intake_reader.py",
    "intake_cloud.py",
    "library.py",
    "mail.py",
    "nas.py",
    "main.py",
    "objects.py",
    "research.py",
    "radar.py",
    "survey_reader.py",
    "seed.py",
    "store.py",
    "sync.py",
    "schema.sql",
    "requirements.txt",
    "requirements-indexer.txt",
)
PTH = "python314.zip\r\n.\r\npackages\r\n..\\app\r\n"
BATCH = {
    "01-启动演示.cmd": "start",
    "02-停止演示.cmd": "stop",
    "03-运行自检.cmd": "check",
}


def require(condition, message: str) -> None:
    if not condition:
        raise ValueError(message)


def safe_name(name: str) -> Path:
    parts = PurePosixPath(name).parts
    bad = {"aux", "prn", "con", "nul"} | {
        s + str(i) for s in ("com", "lpt") for i in range(1, 10)
    }
    require(
        bool(parts)
        and not name.startswith("/")
        and all(
            p not in (".", "..")
            and not p.endswith((".", " "))
            and p.lower().split(".")[0] not in bad
            and not re.search(r'[\x00-\x1f<>:"|?*\\]', p)
            for p in parts
        ),
        f"Unsupported path {name}",
    )
    return Path(*parts)


def materialize(cache: Path, offline: bool):
    require(
        LOCK["python"] == RUNTIME,
        "Runtime lock differs from the reviewed Python release",
    )

    def artifact(item):
        file = item["filename"]
        require(
            Path(file).name == file
            and file
            in (RUNTIME["filename"], urlparse(item["url"]).path.split("/")[-1]),
            "Unexpected artifact name",
        )
        if item != RUNTIME:
            require(
                urlparse(item["url"]).hostname == "files.pythonhosted.org"
                and file.endswith(".whl"),
                "Unexpected wheel host",
            )
        dest = cache / file if item == RUNTIME else cache / "wheels" / file
        if not dest.is_file():
            require(not offline, f"Not in offline cache: {file}")
            fetch(item["url"], dest)
        require(sha(dest) == item["sha256"], f"SHA-256 mismatch: {file}")
        return dest

    with ThreadPoolExecutor(max_workers=4) as pool:
        files = list(pool.map(artifact, [LOCK["python"], *LOCK["wheels"]]))
    return files[0], files[1:]


def extract_zip(source: Path, destination: Path, wheel: bool = False):
    with zipfile.ZipFile(source) as archive:
        if wheel:
            (record,) = [
                n for n in archive.namelist() if n.endswith(".dist-info/RECORD")
            ]
            rows = csv.reader(io.StringIO(archive.read(record).decode("utf-8")))
            digests = {n: (h, s) for n, h, s in rows}
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            rel = safe_name(entry.filename)
            require(
                (entry.external_attr >> 16) & 0o170000 != 0o120000,
                "Links are not supported",
            )
            require(
                not any(p.endswith(".data") for p in rel.parts)
                and not (
                    wheel and rel.suffix in (".pth", ".so", ".dylib", ".exe", ".pyc")
                ),
                f"Unexpected wheel layout: {rel}",
            )
            content = archive.read(entry)
            if wheel and entry.filename != record:
                h, n = digests[entry.filename]
                actual = (
                    base64.urlsafe_b64encode(hashlib.sha256(content).digest())
                    .rstrip(b"=")
                    .decode()
                )
                require(
                    h == "sha256=" + actual and int(n) == len(content),
                    f"RECORD mismatch: {rel}",
                )
            out = destination / rel
            require(not out.exists(), f"Conflicting file {rel}")
            out.parent.mkdir(exist_ok=True, parents=True)
            out.write_bytes(content)


def verify_requirements(wheels: list[Path], packages: Path, licenses: Path):
    try:
        from packaging.markers import default_environment
        from packaging.requirements import Requirement
        from packaging.specifiers import SpecifierSet
        from packaging.tags import compatible_tags, cpython_tags
        from packaging.utils import canonicalize_name, parse_wheel_filename
    except ImportError:
        from pip._vendor.packaging.markers import default_environment
        from pip._vendor.packaging.requirements import Requirement
        from pip._vendor.packaging.specifiers import SpecifierSet
        from pip._vendor.packaging.tags import compatible_tags, cpython_tags
        from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename

    ENV = default_environment()
    ENV.update(
        os_name="nt",
        sys_platform="win32",
        platform_system="Windows",
        platform_machine="AMD64",
        platform_release="10",
        platform_version="10.0.0",
        python_version="3.14",
        python_full_version=RUNTIME["version"],
        implementation_name="cpython",
        platform_python_implementation="CPython",
        implementation_version=RUNTIME["version"],
        extra="",
    )
    ARCH = ["win_amd64"]
    TAGS = set(cpython_tags((3, 14), abis=["cp314"], platforms=ARCH))
    TAGS.update(compatible_tags((3, 14), interpreter="cp314", platforms=ARCH))

    versions = {canonicalize_name(m["name"]): m["version"] for m in LOCK["wheels"]}
    require(
        len(versions) == len(wheels) == len(LOCK["wheels"]),
        "Missing or duplicate wheels",
    )
    direct = []
    for req in (
        BASE / "server/requirements.txt",
        BASE / "server/requirements-indexer.txt",
    ):
        for line in req.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "-r ")):
                direct.append(Requirement(line))
    dependencies = {}
    for file, item in zip(wheels, LOCK["wheels"]):
        name, version, _, tags = parse_wheel_filename(file.name)
        require(
            bool(tags & TAGS)
            and name == canonicalize_name(item["name"])
            and str(version) == item["version"],
            f"Different target platform or version: {file.name}",
        )
        extract_zip(file, packages, wheel=True)
        with zipfile.ZipFile(file) as archive:
            (metadata,) = [
                k for k in archive.namelist() if k.endswith(".dist-info/METADATA")
            ]
            meta = email.message_from_bytes(archive.read(metadata))
            require(
                canonicalize_name(meta["Name"]) == name
                and meta["Version"] == str(version),
                "Bad wheel metadata",
            )
            require(
                RUNTIME["version"] in SpecifierSet(meta.get("Requires-Python", "")),
                f"Python mismatch: {name}",
            )
            all_reqs = [Requirement(s) for s in meta.get_all("Requires-Dist", [])]
            dependencies[name] = [
                req
                for req in all_reqs
                if req.marker is None or req.marker.evaluate(ENV)
            ]
            notices = [
                k
                for k in archive.namelist()
                if not k.endswith("/")
                and re.search(
                    r"(^|/)(license|licence|copying|notice)", k, re.IGNORECASE
                )
            ]
            require(notices, f"License missing: {name}")
            for n, entry in enumerate(notices):
                target = licenses / "python" / name / f"{n + 1}-{Path(entry).name}"
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(archive.read(entry))
    found = set()
    queue = direct[:]
    while queue:
        req = queue.pop()
        key = canonicalize_name(req.name)
        require(
            key in versions and versions[key] in req.specifier,
            f"Unsatisfied Windows dependency: {req}",
        )
        if key in found:
            continue
        found.add(key)
        queue.extend(dependencies[key])
    require(found == set(versions), f"Unneeded dependencies: {set(versions) - found}")
    return {n: versions[n] for n in sorted(versions)}


def web_assets(app: Path, licenses: Path):
    web = BASE / "web"
    out = app / "web/dist"
    for p in (web / "dist").rglob("*"):
        if p.is_file():
            require(
                not p.is_symlink()
                and not any(
                    part.startswith(".") for part in p.relative_to(web / "dist").parts
                )
                and p.suffix.lower()
                not in (".map", ".env", ".key", ".pem", ".db", ".sqlite3", ".pyc"),
                f"Unexpected web file: {p.name}",
            )
            copy(p, out / p.relative_to(web / "dist"))
    index = (out / "index.html").read_text(encoding="utf-8")
    for url in re.findall(r'(?:src|href)="(/[^"]+)"', index):
        require((out / safe_name(url[1:])).is_file(), f"Web asset missing: {url}")
    require(any((out / "assets").glob("pdf.worker*.mjs")), "PDF worker missing")
    manifest = json.loads((web / "package.json").read_text(encoding="utf-8"))
    package_lock = json.loads((web / "package-lock.json").read_text(encoding="utf-8"))[
        "packages"
    ]
    notice_root = BASE / "NOTICE"
    records = json.loads((notice_root / "manifest.json").read_text(encoding="utf-8"))[
        "components"
    ]
    hashes = {}
    for line in (notice_root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        if line:
            digest, rel = line.split("  ", 1)
            hashes[rel] = digest
    require(
        sha(notice_root / "manifest.json") == hashes["manifest.json"],
        "NOTICE manifest hash mismatch",
    )
    components = {
        item["name"]: item for item in records if item["group"] in {"web", "web-tools"}
    }
    queue = list(manifest["dependencies"]) + ["vite", "rollup"]
    notices = {}
    while queue:
        name = queue.pop()
        if name in notices:
            continue
        info = package_lock["node_modules/" + name]
        record = components[name]
        require(
            info["version"] == record["version"]
            and info.get("integrity") == record.get("integrity"),
            f"Web license version differs: {name}",
        )
        if record["group"] == "web":
            queue.extend(info.get("dependencies", {}))
        require(record["files"], f"No web license for {name}")
        for ref in record["files"]:
            rel = safe_name(ref)
            require(
                rel.parts[0] == "licenses" and rel.parts[1] == record["group"],
                "Unexpected license path",
            )
            require(
                sha(notice_root / rel) == hashes[ref], f"License digest differs: {ref}"
            )
            copy(notice_root / rel, licenses.parent / rel)
        notices[name] = record
    return {name: notices[name] for name in sorted(notices)}


def check_intake_page(web_dist: Path, *, preflight: bool = False):
    """Reject a leftover A web build before creating a B release."""
    for sample in ("intake/delivery.png", "intake/invoice.pdf", "research/revisit.txt", "research/first-visit.csv", "research/visit-template.xlsx", "research/resources.json"):
        require((web_dist / sample).is_file(), f"Missing B demo sample: {sample}")
    scripts = [
        p.read_text(encoding="utf-8")
        for p in web_dist.rglob("*.js")
        if not p.name.startswith("pdf.worker")
    ]
    if not all(any(key in s for s in scripts) for key in ("/surveys/read","/resources/import","/intake")) or not any(
        "/upload" in s and "demo_dm" in s for s in scripts
    ):
        warning = (
            "The web build does not yet include research, opportunity and inbox controls."
        )
        if preflight:
            print(f"Preflight warning: {warning}")
        else:
            raise ValueError(warning + " Rebuild web/dist and verify the upload flow.")


def copy(source: Path, dest: Path):
    require(
        source.is_file() and not source.is_symlink(),
        f"Absent source file: {source.name}",
    )
    dest.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(source, dest)


def batch(action: str):
    pause = "pause\n" if action in ("check", "stop") else ""
    lines = f"""@echo off
setlocal DisableDelayedExpansion
title Nexus 1.3 - Local Intake Demo - {action}
if not exist "%~dp0runtime\\python.exe" goto missing
if not exist "%~dp0app\\launcher.py" goto missing
"%~dp0runtime\\python.exe" -I -B -X utf8 "%~dp0app\\launcher.py" {action}
if errorlevel 1 goto failed
{pause}exit /b 0
:missing
echo Please extract the entire {ROOT_NAME} ZIP to a local folder before running.
:failed
pause
exit /b 1
"""
    return lines.replace("\n", "\r\n").encode("ascii")


def build(root: Path, cache: Path, offline: bool):
    runtime = root / "runtime"
    packages = runtime / "packages"
    licenses = root / "licenses"
    app = root / "app"
    py, wheels = materialize(cache, offline)
    extract_zip(py, runtime)
    (runtime / "python314._pth").write_bytes(PTH.encode("ascii"))
    copy(runtime / "LICENSE.txt", licenses / "CPython-LICENSE.txt")
    copy(HERE / "sources.lock.json", licenses / "sources.lock.json")
    versions = verify_requirements(wheels, packages, licenses)
    count, system = check_runtime(runtime)
    print(
        f"{len(versions)} wheels fully resolved. {count} native x64 binaries. System DLLs: {system}"
    )
    web_notices = web_assets(app, licenses)
    (licenses / "web-packages.json").write_text(
        json.dumps(web_notices, indent=2) + "\n", encoding="utf-8"
    )
    sources = {f.name for f in (BASE / "server").glob("*.py")}
    extra = sources - set(SERVER_FILES) - {"verify_export.py"}
    require(not extra, f"Review new server modules before packaging: {sorted(extra)}")
    for name in SERVER_FILES:
        copy(BASE / "server" / name, app / "server" / name)
    for n in (1, 2, 3):
        sample = f"samples/bm-delivery-v{n}.pdf"
        copy(BASE / "server" / sample, app / "server" / sample)
    copy(
        BASE / "desktop/示例工作目录/青禾牧场到货计划.docx", app / "checks/sample.docx"
    )
    copy(HERE / "launcher.py", app / "launcher.py")
    for cmd, action in BATCH.items():
        (root / cmd).write_bytes(batch(action))
    text = (HERE / "使用说明.txt").read_text(encoding="utf-8").replace("\n", "\r\n")
    (root / "先读我.txt").write_bytes(text.encode("utf-8-sig"))
    files = {
        p.relative_to(root).as_posix(): sha(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }
    require(
        len(files) == len({n.casefold() for n in files}), "Windows filename collisions"
    )
    for name in files:
        safe_name(name)
    longest = max(files, key=len)
    require(len(longest) < 190, f"Excessive relative path: {longest}")
    print(f"Maximum relative path length: {len(longest)}")
    (root / "checksums.json").write_text(
        json.dumps(files, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return files


def pack(root: Path, dest: Path, manifest: dict):
    source = {**manifest, "checksums.json": sha(root / "checksums.json")}
    with zipfile.ZipFile(dest, "x") as out:
        for rel in sorted(source):
            entry = zipfile.ZipInfo(f"{ROOT_NAME}/{rel}", (2026, 12, 16, 12, 0, 0))
            entry.create_system = 0
            entry.external_attr = 0x20
            out.writestr(
                entry,
                (root / rel).read_bytes(),
                compress_type=zipfile.ZIP_DEFLATED,
                compresslevel=7,
            )
    with zipfile.ZipFile(dest) as check:
        require(
            check.testzip() is None and len(check.namelist()) == len(source),
            "Archive checksum failed",
        )
        for name, digest in source.items():
            entry = check.getinfo(f"{ROOT_NAME}/{name}")
            require(
                name.isascii() or entry.flag_bits & 0x800,
                "Missing Unicode filename flag",
            )
            require(
                hashlib.sha256(check.read(entry)).hexdigest() == digest,
                "Release file changed: " + name,
            )
    print(f"Checked {len(source)} files inside the final archive.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output", type=Path, required=True, help="Build working directory"
    )
    parser.add_argument(
        "--offline", action="store_true", help="Never download a missing package"
    )
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="Validate and stage all files without creating or changing a release ZIP",
    )
    args = parser.parse_args()
    work = args.output.resolve()
    release = work / "release"
    work.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="staging-", dir=work))
    root = stage / ROOT_NAME
    print(f"Stage: {root}", flush=True)
    manifest = build(root, work / "cache", args.offline)
    check_intake_page(root / "app/web/dist", preflight=args.preflight)
    if args.preflight:
        (work / "preflight-stage.txt").write_text(str(root) + "\n", encoding="utf-8")
        print("Preflight complete. No release archive was written.")
        return
    release.mkdir(parents=True, exist_ok=True)
    pack(root, stage / TARGET, manifest)
    (stage / TARGET).replace(release / TARGET)
    digest = sha(release / TARGET)
    (release / "SHA256SUMS").write_text(f"{digest}  {TARGET}\n", encoding="ascii")
    copy(root / "先读我.txt", release / GUIDE)
    (work / "last-stage.txt").write_text(str(root) + "\n", encoding="utf-8")
    print(f"Released {release / TARGET}\nSHA-256 {digest}")


if __name__ == "__main__":
    main()
