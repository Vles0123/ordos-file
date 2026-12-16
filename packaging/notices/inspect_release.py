"""Pre-sign payload preparation and read-only inspection of a locally built macOS release."""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[2]
DIST_BUILD_FILES = {"RECORD", "WHEEL", "INSTALLER", "REQUESTED", "direct_url.json"}
DEV_MODULES = {"server.verify_export", "sqlite3.__main__", "uvicorn.__main__"}
PRIVATE_SUFFIXES = {
    ".py", ".pyc", ".pyo", ".sh", ".command", ".swift", ".go", ".tsx", ".ts", ".map", ".spec",
    ".key", ".pfx", ".p12", ".pem", ".sqlite", ".sqlite3", ".sqlite3-shm", ".sqlite3-wal", ".db",
    ".nxb", ".log", ".eml", ".bak",
}
PATTERNS = {
    "local user or work path": re.compile(
        rb"/Users/(?!runner/|Barney')|/var/folders/|/private/tmp/|\.cache/codex-runtimes/|/Documents/Codex/"
    ),
    "private key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED |DSA )?PRIVATE KEY-----"),
    "token-shaped text": re.compile(
        rb"(?<![a-zA-Z0-9])(?:gh[pours]_[a-zA-Z0-9]{36,}|github_pat_[a-zA-Z0-9_]{60,}|"
        rb"AIza[a-zA-Z0-9_-]{35}|sk-(?:proj-|svcacct-)?[a-zA-Z0-9_-]{40,}|[AWS]KIA[A-Z0-9]{16})"
    ),
}


def check(accepted: bool, why: str) -> None:
    if not accepted:
        raise ValueError(why)


def notices(source: Path, destination: Path | None = None) -> int:
    """Copy only declared files. Recheck every license byte and every local manifest path."""
    checksum = source / "SHA256SUMS"
    check(checksum.is_file() and not checksum.is_symlink(), "NOTICE/SHA256SUMS is required")
    lines = checksum.read_text("utf-8").splitlines()
    names = set()
    if destination:
        destination.mkdir(parents=True, exist_ok=False)
        (destination / "SHA256SUMS").write_bytes(checksum.read_bytes())
    for line in lines:
        digest, separator, name = line.partition("  ")
        file = source / name
        check(bool(separator) and name not in names and not Path(name).is_absolute()
              and ".." not in Path(name).parts and not file.is_symlink()
              and file.resolve().is_relative_to(source.resolve()), "Invalid license path")
        raw = file.read_bytes()
        check(hashlib.sha256(raw).hexdigest() == digest, f"Changed license file: {name}")
        names.add(name)
        if destination:
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
    check({"manifest.json", "native-components.json", "README.md"} <= names,
          "Component inventory is incomplete")
    return len(names)


def prepare(app: Path) -> None:
    """Only change the newly generated temporary tree, always before signing."""
    check(app.parent.name.startswith("nexus-sign.") and app.name == "脉络 Nexus.app",
          "Preparation is restricted to the build script's staging directory")
    contents = app / "Contents"
    service = contents / "Resources/Service/_internal"
    check(service.is_dir() and not (contents / "_CodeSignature").exists(), "Expected an unsigned staging copy")
    for folder in service.glob("*.dist-info"):
        check(not folder.is_symlink() and folder.resolve().is_relative_to(service.resolve()),
              "Unexpected metadata symlink")
        for name in DIST_BUILD_FILES:
            (folder / name).unlink(missing_ok=True)
        # Original SBOM carries CI-local build paths. The NOTICE inventory
        # retains the package identities, upstream license declarations and sources.
        for path in (folder / "sboms").glob("*.json"):
            check(not path.is_symlink() and path.resolve().is_relative_to(service.resolve()),
                  "Unexpected SBOM symlink")
            path.unlink()
    for file in contents.rglob(".DS_Store"):
        check(not file.is_symlink() and file.resolve().is_relative_to(contents.resolve()),
              "Unexpected Finder metadata")
        file.unlink()
    notices(ROOT / "NOTICE", contents / "Resources/NOTICE")


def inspect_bytes(label: str, data: bytes) -> None:
    for category, pattern in PATTERNS.items():
        check(not pattern.search(data), f"Unexpected {category} in {label}")
    # Do not print matched material, even on failure.
    check(str(ROOT).encode() not in data, f"Local checkout path found in {label}")


def inspect_python(executable: Path) -> int:
    # These are our own PyInstaller output files. Scan uncompressed bytes
    # without importing or executing any frozen application module.
    exe = CArchiveReader(str(executable))
    for name in exe.toc:
        if name != "PYZ.pyz":
            inspect_bytes(name, exe.extract(name))
    archive = exe.open_embedded_archive("PYZ.pyz")
    for name in archive.toc:
        check(name not in DEV_MODULES and not name.startswith(("pytest.", "tests.", "pip.")),
              f"Unexpected development module {name}")
        raw = archive.extract(name, raw=True)
        if raw:
            inspect_bytes(name, raw)
    check({"server.main", "server.indexer", "server.backup", "server.seed"} <= set(archive.toc),
          "Required runtime code missing")
    return len(archive.toc)


def link_check(binary: Path) -> None:
    listing = subprocess.check_output(["/usr/bin/otool", "-L", str(binary)], text=True)
    for line in listing.splitlines()[1:]:
        path = line.strip().partition(" (compatibility")[0]
        check(path.startswith(("@loader_path/", "@rpath/", "@executable_path/", "/System/Library/", "/usr/lib/")),
              f"Non-portable dynamic-library reference in {binary.name}")


def inspect(app: Path, *, signed: bool = True) -> None:
    if signed:
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)], check=True)
    contents = app / "Contents"
    resources = contents / "Resources"
    service = resources / "Service/NexusService"
    boot = contents / "MacOS/NexusLauncher"
    count = notices(resources / "NOTICE")
    check((resources / "web/index.html").is_file(), "Missing web UI")
    modules = inspect_python(service)
    native = 0
    total = 0
    for path in contents.rglob("*"):
        check(not path.is_symlink(), f"Unexpected bundle symlink: {path.name}")
        if not path.is_file():
            continue
        total += 1
        rel = path.relative_to(contents).as_posix()
        check(path.suffix.lower() not in PRIVATE_SUFFIXES and not path.name.startswith(".env")
              and path.name not in DIST_BUILD_FILES | {".DS_Store", "Thumbs.db"}
              and not set(path.parts).intersection({".git", ".venv", "node_modules", "__pycache__"}),
              f"Unexpected file: {rel}")
        inspect_bytes(rel, path.read_bytes())
        if path.suffix in (".so", ".dylib") or path in (service, boot):
            native += 1
            if signed:
                link_check(path)
                subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(path)], check=True)
        elif path.name == "base_library.zip":
            with zipfile.ZipFile(path) as lib:
                for entry in lib.namelist():
                    inspect_bytes(entry, lib.read(entry))
    print(f"{'Signed' if signed else 'Staged'} bundle verified: {total} files, {modules} frozen modules, "
          f"{native} Mach-O files, {count} NOTICE checksums")


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect the locally built macOS app or ZIP")
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--prepare", action="store_true", help="Only for the unsigned temporary bundle")
    args = parser.parse_args()
    artifact = args.artifact.resolve()
    if args.prepare:
        prepare(artifact)
        inspect(artifact, signed=False)
    elif artifact.is_dir():
        inspect(artifact)
    else:
        with zipfile.ZipFile(artifact) as archive:
            check(archive.testzip() is None, "ZIP CRC verification failed")
            for path in archive.namelist():
                check(not PurePosixPath(path).is_absolute() and ".." not in PurePosixPath(path).parts,
                      "Unexpected ZIP path")
        scratch = subprocess.check_output(["/usr/bin/getconf", "DARWIN_USER_TEMP_DIR"], text=True).strip()
        with tempfile.TemporaryDirectory(prefix="nexus-release-check-", dir=scratch) as tmp:
            subprocess.run(["/usr/bin/ditto", "-x", "-k", str(artifact), tmp], check=True)
            check(sorted(p.name for p in Path(tmp).iterdir()) == ["脉络 Nexus.app"], "Unexpected archive payload")
            inspect(Path(tmp) / "脉络 Nexus.app")


if __name__ == "__main__":
    main()
