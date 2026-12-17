"""Inspect a finished ZIP. Optional host exercise uses host wheels, never Windows binaries."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

from build import (
    BATCH,
    LOCK,
    PTH,
    ROOT_NAME,
    SERVER_FILES,
    TARGET,
    batch,
    check_intake_page,
    require,
    safe_name,
)
from lock_sources import sha
from verify_binary import check_runtime


def validate(archive: Path, parent: Path) -> Path:
    expected, name = (
        (archive.parent / "SHA256SUMS").read_text(encoding="ascii").strip().split()
    )
    require(
        archive.name == name == TARGET and sha(archive) == expected,
        "Bad release archive",
    )
    with zipfile.ZipFile(archive) as z:
        require(z.testzip() is None, "Bad ZIP compression")
        for info in z.infolist():
            relative = safe_name(info.filename)
            require(relative.parts[0] == ROOT_NAME, "Unrecognized ZIP root")
            require(
                info.filename.isascii() or info.flag_bits & 0x800,
                "Invalid Unicode ZIP flags",
            )
            target = parent / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            require(not target.exists(), "Duplicate file")
            target.write_bytes(z.read(info))
    check_intake_page(parent / ROOT_NAME / "app/web/dist")
    return validate_tree(parent / ROOT_NAME)


def validate_tree(root: Path) -> Path:
    require(root.name == ROOT_NAME, "Unexpected B edition folder")
    manifest = json.loads((root / "checksums.json").read_text(encoding="utf-8"))
    records = {
        p.relative_to(root).as_posix(): sha(p) for p in root.rglob("*") if p.is_file()
    }
    records.pop("checksums.json")
    require(records == manifest, "Extracted manifest mismatch")
    require(
        not any(
            p.lower().endswith(
                (
                    ".env",
                    ".sqlite3",
                    ".sqlite",
                    ".db",
                    ".pem",
                    ".key",
                    ".dylib",
                    ".so",
                    ".pyc",
                )
            )
            for p in records
        ),
        "Unexpected user or host file",
    )
    require(
        json.loads((root / "licenses/sources.lock.json").read_text(encoding="utf-8"))
        == LOCK,
        "Wrong runtime source manifest",
    )
    for path, action in BATCH.items():
        require((root / path).read_bytes() == batch(action), "Unexpected launcher")
    runtime = root / "runtime"
    require(
        (runtime / "python314._pth").read_bytes() == PTH.encode("ascii"),
        "Invalid isolated interpreter paths",
    )
    for p in (
        runtime / "python.exe",
        runtime / "python314.dll",
        runtime / "python3.dll",
        runtime / "_sqlite3.pyd",
        runtime / "sqlite3.dll",
        runtime / "packages/uvicorn/__init__.py",
        runtime / "packages/defusedxml/ElementTree.py",
        runtime / "packages/pypdf/__init__.py",
        runtime / "packages/PIL/Image.py",
        runtime / "packages/PIL/_imaging.cp314-win_amd64.pyd",
        runtime / "packages/PIL/_webp.cp314-win_amd64.pyd",
        root / "app/web/dist/intake/invoice.pdf",
        root / "app/web/dist/intake/delivery.png",
        *(root / "app/server" / n for n in SERVER_FILES),
        root / "app/server/indexer.py",
        root / "app/server/research.py",
        root / "app/server/survey_reader.py",
        root / "app/server/radar.py",
        root / "app/web/dist/research/revisit.txt",
        root / "app/web/dist/research/first-visit.csv",
        root / "app/web/dist/research/visit-template.xlsx",
        root / "app/web/dist/research/resources.json",
        root / "app/checks/sample.docx",
        root / "app/server/schema.sql",
    ):
        require(p.is_file(), f"Missing required file: {p.name}")
    with zipfile.ZipFile(runtime / "python314.zip") as stdlib:
        for p in (
            "asyncio/__init__.pyc",
            "importlib/metadata/__init__.pyc",
            "json/__init__.pyc",
            "sqlite3/__init__.pyc",
            "encodings/utf_8.pyc",
            "zipfile/__init__.pyc",
            "subprocess.pyc",
        ):
            require(p in stdlib.namelist(), f"Interpreter module absent: {p}")
    require(
        any((root / "licenses/python/pillow").glob("*LICENSE*")),
        "Pillow license missing",
    )
    require(not list((root / "app").rglob(".env*")), "Unexpected environment files")
    count, _ = check_runtime(runtime)
    static = root / "app/web/dist"
    files = {p.relative_to(static).as_posix() for p in static.rglob("*") if p.is_file()}
    for p in static.rglob("*"):
        if p.suffix in {".js", ".html", ".css"}:
            content = p.read_text(encoding="utf-8")
            for dep in re.findall(
                r"""["'](?:\./|/?assets/)([a-zA-Z0-9_-]+-[a-zA-Z0-9_-]{6,}\.(?:js|css|mjs))["']""",
                content,
            ):
                require("assets/" + dep in files, f"Unresolved frontend chunk {dep}")
    print(
        f"Verified {len(records)} file checksums, {count} AMD64 binaries, three CMD wrappers, imports, licenses, paths and web chunks."
    )
    return root


def host_check(root: Path, temp: Path):
    # Run only with an isolated CPython build and host-native wheels matching
    # the locked versions. No Windows executable, PE DLL, emulator or installer runs.
    require(
        sys.version_info[:3] == (3, 14, 11), "Host exercise requires CPython 3.14.11"
    )
    import importlib.metadata

    for package in LOCK["wheels"]:
        require(
            importlib.metadata.version(package["name"]) == package["version"],
            f"Host library mismatch: {package['name']}",
        )
    local = temp / "临时用户数据"
    local.mkdir()
    os.environ.update(
        LOCALAPPDATA=str(local),
        NEXUS_MAIL_MODE="disabled-test",
        NEXUS_AI_ENABLED="1",
        NEXUS_DEMO="0",
        NEXUS_DATA_DIR=str(temp / "must-not-use"),
        NEXUS_STATIC_DIR=str(temp / "missing-web"),
        NEXUS_ALLOWED_HOSTS="bad.test",
        NEXUS_INTAKE_OCR="1",
        NEXUS_FEISHU_SECRET="synthetic-test-only-never-send-this",
        NEXUS_FEISHU_BINDINGS="{}",
    )
    app = str(root / "app")
    probe = (
        "import sys,runpy;sys.path.insert(0,sys.argv[1]);"
        "sys.argv=[sys.argv[1]+'/launcher.py','check'];runpy.run_path(sys.argv[0],run_name='__main__')"
    )
    subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c", probe, app],
        check=True,
        timeout=120,
    )
    require(not (local / "NexusFiles").exists(), "Self-check changed user data")
    sys.path.insert(0, app)
    launcher = importlib.import_module("launcher")
    require(
        launcher.PORT == 18738
        and launcher.SESSION == "nexus_research13_session"
        and launcher.EDITION == "1.3.1"
        and launcher.DATA_SUBDIR == "Demo13",
        "Wrong B edition defaults",
    )
    # A sentinel stands in for an A-edition user directory without touching any real data.
    old_data = local / "NexusFiles/Demo"
    old_data.mkdir(parents=True)
    sentinel = old_data / "nexus.sqlite3"
    sentinel.write_bytes(b"untouched-synthetic-v1")
    with launcher.bind(0) as s:
        launcher.PORT = s.getsockname()[1]
        launcher.URL = f"http://127.0.0.1:{launcher.PORT}/"
    signal = threading.Event()
    launcher.open_browser = signal.set

    def run():
        result = []

        def start():
            result.append(launcher.serve())

        owner = threading.Thread(target=start, daemon=True)
        owner.start()
        try:
            require(
                signal.wait(60) and launcher.health(launcher.PORT),
                "Missing ready signal",
            )
            require(
                os.environ["NEXUS_MAIL_MODE"] == "local"
                and os.environ["NEXUS_AI_ENABLED"] == "0"
                and os.environ["NEXUS_INTAKE_OCR"] == "0"
                and not any(key.startswith("NEXUS_FEISHU_") for key in os.environ),
                "Inherited unsafe configuration",
            )
            require(not (temp / "must-not-use").exists(), "Overrode data path")
            require(
                (local / "NexusFiles" / "Demo13" / "nexus.sqlite3").is_file()
                and launcher.marker().parent == local / "NexusFiles/Control13",
                "Wrong local database path",
            )
            signal.clear()
            require(
                launcher.serve() == 0 and signal.is_set(),
                "Duplicate start did not reuse the live demo",
            )
            signal.clear()
            old = launcher.IDENTITY
            launcher.IDENTITY = "a" * 20
            try:
                require(
                    launcher.stop() == 0 and launcher.health(launcher.PORT),
                    "Wrong package could stop this server",
                )
            finally:
                launcher.IDENTITY = old
        finally:
            launcher.stop()
            owner.join(timeout=26)
        require(result == [0] and not owner.is_alive(), "Service did not exit normally")
        require(
            not launcher.marker().exists() and not launcher.health(launcher.PORT),
            "Shutdown left a running instance",
        )

    run()
    import sqlite3

    db = local / "NexusFiles/Demo13/nexus.sqlite3"
    with sqlite3.connect(db) as conn:
        require(
            conn.execute("SELECT sum(amount) FROM payment_plans WHERE project_id='p-energy'").fetchone() == (10000000,)
            and conn.execute("SELECT amount FROM entries JOIN entry_allocations USING(id) "
                             "WHERE plan_id='term-energy-first'").fetchone() == (2000000,)
            and conn.execute("SELECT count(*) FROM work_tasks WHERE project_id='p-energy' AND kind='supplement'").fetchone() == (1,),
            "Missing demo payment schedule, receipt allocation or acceptance task",
        )
        signature = conn.execute(
            "SELECT id,hash FROM audit ORDER BY rowid LIMIT 1"
        ).fetchone()
    conn.close()
    run()
    with sqlite3.connect(db) as conn:
        require(
            conn.execute("SELECT id,hash FROM audit ORDER BY rowid LIMIT 1").fetchone()
            == signature
            and signature,
            "Existing seed was replaced",
        )
    conn.close()
    require(
        sentinel.read_bytes() == b"untouched-synthetic-v1", "A-edition data changed"
    )
    print(
        "Host exercise passed on",
        sys.platform,
        "with CPython",
        sys.version.split()[0],
        "including isolated B settings, intake, PDF/Office workers, duplicate launch, scoped shutdown and persisted SQLite.",
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "archive",
        type=Path,
        help="Windows ZIP, or its staged directory when using --stage",
    )
    parser.add_argument(
        "--stage", action="store_true", help="Check an unpacked preflight directory"
    )
    parser.add_argument(
        "--exercise-local",
        action="store_true",
        help="Test portable code on this interpreter using host-native packages",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="nexus-verify-") as tmp:
        root = (
            validate_tree(args.archive.resolve())
            if args.stage
            else validate(args.archive.resolve(), Path(tmp) / "带 空格的测试路径")
        )
        if args.exercise_local:
            host_check(root, Path(tmp))


if __name__ == "__main__":
    main()
