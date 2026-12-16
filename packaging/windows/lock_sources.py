"""Refresh the closed set of Windows wheels only after reviewing a dependency update."""

from __future__ import annotations

import argparse
import email
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
RUNTIME = {
    "version": "3.14.11",
    "filename": "python-3.14.11-embed-amd64.zip",
    "url": "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip",
    "release": "https://www.python.org/downloads/release/python-31411/",
    "sha256": "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964",
}


def fetch(url: str, dest: Path) -> None:
    host = urlparse(url).hostname
    if host not in {
        "pypi.org",
        "files.pythonhosted.org",
        "www.python.org",
    } or not url.startswith("https://"):
        raise ValueError(f"Unexpected package source {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".partial")
    subprocess.run(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--retry",
            "2",
            "--proto",
            "=https",
            "--max-time",
            "180",
            "--output",
            str(tmp),
            url,
        ],
        check=True,
    )
    tmp.replace(dest)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_runtime(cache: Path) -> None:
    release = cache / "python-31411.html"
    if not release.exists():
        fetch(RUNTIME["release"], release)
    body = (
        release.read_text(encoding="utf-8")
        .split('href="' + RUNTIME["url"] + '"', 1)[1]
        .split("</tr>", 1)[0]
    )
    if RUNTIME["sha256"] not in re.sub(r"<[^>]*>|\s+", "", body):
        raise ValueError("Official Python release checksum does not match")
    runtime = cache / RUNTIME["filename"]
    if not runtime.exists():
        fetch(RUNTIME["url"], runtime)
    if sha(runtime) != RUNTIME["sha256"]:
        raise ValueError("Python binary checksum does not match")


def check_wheel(wheel: Path) -> dict:
    with zipfile.ZipFile(wheel) as z:
        meta = email.message_from_bytes(
            z.read(next(n for n in z.namelist() if n.endswith(".dist-info/METADATA")))
        )
    name = meta["Name"]
    version = meta["Version"]
    if not re.fullmatch("[A-Za-z0-9._-]+", name) or not re.fullmatch(
        "[A-Za-z0-9._+-]+", version
    ):
        raise ValueError("Unexpected package name")
    source = f"https://pypi.org/pypi/{name}/{version}/json"
    metadata = wheel.parents[1] / "pypi" / f"{name}-{version}.json"
    if not metadata.exists():
        fetch(source, metadata)
    candidates = json.loads(metadata.read_text(encoding="utf-8"))["urls"]
    (artifact,) = [
        item
        for item in candidates
        if item["filename"] == wheel.name and item["packagetype"] == "bdist_wheel"
    ]
    if (
        artifact["yanked"]
        or urlparse(artifact["url"]).hostname != "files.pythonhosted.org"
    ):
        raise ValueError("Wheel is yanked or hosted elsewhere")
    if (
        sha(wheel) != artifact["digests"]["sha256"]
        or wheel.stat().st_size != artifact["size"]
    ):
        raise ValueError(f"Bad wheel {wheel.name}")
    return {
        "name": name,
        "version": version,
        "filename": wheel.name,
        "sha256": artifact["digests"]["sha256"],
        "url": artifact["url"],
        "source": source,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument(
        "--existing-wheels",
        action="store_true",
        help="Check and lock wheels already in the wheels subfolder",
    )
    args = parser.parse_args()
    cache = args.cache.resolve()
    check_runtime(cache)
    dest = cache / "wheels"
    if not args.existing_wheels:
        dest.mkdir(parents=True, exist_ok=True)
        if any(dest.glob("*.whl")):
            raise SystemExit("Choose a new empty wheel cache when updating the lock")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "--isolated",
                "download",
                "--only-binary=:all:",
                "--platform",
                "win_amd64",
                "--implementation",
                "cp",
                "--abi",
                "cp314",
                "--python-version",
                RUNTIME["version"],
                "--index-url",
                "https://pypi.org/simple",
                "--dest",
                str(dest),
                "--disable-pip-version-check",
                "--no-cache-dir",
                "-r",
                str(BASE / "server/requirements.txt"),
            ],
            check=True,
        )
    wheels = sorted(dest.glob("*.whl"))
    if not wheels:
        raise SystemExit("No wheels retrieved")
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(check_wheel, wheels))
    (HERE / "sources.lock.json").write_text(
        json.dumps({"python": RUNTIME, "wheels": records}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"Checked official CPython runtime and {len(records)} wheels against their published SHA-256 digests"
    )


if __name__ == "__main__":
    main()
