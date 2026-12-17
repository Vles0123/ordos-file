"""Prepare and verify only the B bundle. Reuse the shared read-only release checks."""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import plistlib
import re
import stat
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notices"))
import inspect_release as common

APP_NAME = "脉络 Nexus 1.3.app"
ARCHIVE_NAME = "Nexus-1.3.1-macOS-arm64.zip"
TITLE = "脉络 Nexus 1.3 · 文件关系"
REQUIRED = {"server.research", "server.radar", "server.survey_reader", "server.intake", "server.intake_bridge", "server.intake_match", "server.intake_reader", "PIL.Image",
            "PIL.PngImagePlugin", "PIL.JpegImagePlugin", "PIL.WebPImagePlugin"}
EXCLUDED = {"server.intake_ocr", "rapidocr", "rapidocr_onnxruntime", "onnxruntime", "pypdfium2",
            "pypdfium2_raw", "numpy", "cv2", "torch", "pytest", "pip", "httpx", "httpx2", "tkinter"}
check = common.check


def prepare(app: Path, notices: Path) -> None:
    check(app.name == APP_NAME and app.parent.name.startswith("nexus-v13-sign."), "Bad B staging path")
    contents = app / "Contents"
    service = contents / "Resources/Service/_internal"
    check(service.is_dir() and not (contents / "_CodeSignature").exists(), "Expected an unsigned staging copy")
    for path in contents.rglob("*"):
        check(not path.is_symlink(), "Unexpected payload symlink: " + path.name)
        if path.name == ".DS_Store":
            path.unlink()
    for folder in service.glob("*.dist-info"):
        for name in common.DIST_BUILD_FILES:
            (folder / name).unlink(missing_ok=True)
        for path in (folder / "sboms").glob("*.json"):
            path.unlink()
    common.notices(notices, contents / "Resources/NOTICE")
    # Keep the project's unmodified attribution text next to its NOTICE directory.
    (contents / "Resources/BRANDS.md").write_bytes((common.ROOT / "BRANDS.md").read_bytes())
    entry = contents / "Resources/web/index.html"
    source = entry.read_text("utf-8")
    revised, n = re.subn(r"<title>[^<]*</title>", f"<title>{TITLE}</title>", source)
    check(n == 1, "Missing browser title in B build")
    entry.write_text(revised, "utf-8")


def verify_copy(app: Path) -> None:
    """Run all Mach-O signature checks on a disposable ZIP copy."""
    check(app.name == APP_NAME and app.parent.name.startswith("nexus-v13-verify-"), "Bad verification path")
    contents = app / "Contents"
    launcher = contents / "MacOS/NexusLauncher"
    service = contents / "Resources/Service/NexusService"
    # A synced Documents location can attach FinderInfo to an .app root just
    # after extraction. Only remove that newly created desktop display metadata
    # from this temporary copy before checking the launcher and entire bundle.
    for path in contents.rglob("*"):
        if path.suffix in (".so", ".dylib") or path == service:
            common.link_check(path)
            subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(path)], check=True)
    common.link_check(launcher)
    for path in (launcher, app):
        subprocess.run(["/usr/bin/xattr", "-d", "com.apple.FinderInfo", str(app)],
                       stderr=subprocess.DEVNULL, check=False)
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(path)], check=True)
    print("通过 · 应用、启动器、服务及动态库的严格签名与链接检查")


def inspect(app: Path, *, signed: bool = True) -> None:
    check(app.name == APP_NAME, "Unexpected B application name")
    common.inspect(app, signed=signed)
    contents = app / "Contents"
    resources = contents / "Resources"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    check((info["CFBundleIdentifier"], info["CFBundleDisplayName"], info["CFBundleShortVersionString"],
           info["CFBundleVersion"]) == ("local.nexusfiles.research.v13", "脉络 Nexus 1.3", "1.3.1", "131"),
          "Incorrect application identity")
    check((resources / info["CFBundleIconFile"]).stat().st_size > 16384, "Missing application icon")
    check("飞书" in (resources / "BRANDS.md").read_text("utf-8") and
          (resources / "web/feishu.png").stat().st_size > 1024, "Missing attribution or demo entry icon")
    check(f"<title>{TITLE}</title>" in (resources / "web/index.html").read_text("utf-8"),
          "Incorrect B browser title")
    for name in ("first-visit.csv", "revisit.txt", "resources.json"):
        check((resources / "web/research" / name).stat().st_size > 180, "Missing research sample: " + name)
    for name in ("invoice.pdf", "delivery.png"):
        check((resources / "web/intake" / name).stat().st_size > 1024, "Missing intake sample: " + name)
    check(not any(f.suffix.lower() in {".onnx", ".mlmodel", ".pt", ".pth", ".gguf", ".safetensors"}
                  for f in resources.rglob("*")), "OCR or model data should not be in this distribution")
    manifest = json.loads((resources / "NOTICE/manifest.json").read_bytes())
    check(any(c["name"].lower() == "pillow" and c["version"] == "13.0.0"
              for c in manifest["components"]), "Pillow 13.0.0 license is missing")
    service = resources / "Service/NexusService"
    modules = set(common.CArchiveReader(str(service)).open_embedded_archive("PYZ.pyz").toc)
    check(REQUIRED <= modules, f"Missing frozen code: {REQUIRED - modules}")
    blocked = {m for m in modules if m in EXCLUDED or m.split(".")[0] in EXCLUDED}
    check(not blocked, f"Unexpected development or optional dependency: {blocked}")
    for binary in (service, contents / "MacOS/NexusLauncher"):
        arch = subprocess.check_output(["/usr/bin/lipo", "-archs", str(binary)], text=True).strip()
        check(arch == "arm64", "Unexpected architecture for " + binary.name)
    print("B 1.3.1 · 本地收件、Pillow、演示附件、品牌及 arm64 已确认，未含可选 OCR 模型和引擎")


def archive(app: Path, destination: Path) -> None:
    # Explicit UTF-8 entry metadata preserves the Chinese application name when
    # extracted by Finder, ditto and off-Mac ZIP readers. Keep executable modes.
    check(app.name == APP_NAME and destination.name == ARCHIVE_NAME, "Unexpected B artifact")
    with ZipFile(destination, "x", ZIP_DEFLATED, compresslevel=6) as z:
        for entry in (app, *sorted(app.rglob("*"))):
            check(not entry.is_symlink(), "Unexpected bundle symlink")
            z.write(entry, entry.relative_to(app.parent))


def validate_zip(path: Path) -> None:
    with ZipFile(path) as z:
        check(z.testzip() is None, "ZIP CRC verification failed")
        seen = set()
        for entry in z.infolist():
            name = PurePosixPath(entry.filename)
            check(name not in seen and name.parts and name.parts[0] == APP_NAME
                  and ".." not in name.parts and not name.is_absolute()
                  and not stat.S_ISLNK(entry.external_attr >> 16), "Unexpected ZIP entry")
            seen.add(name)
    with tempfile.TemporaryDirectory(prefix="nexus-v13-verify-") as tmp:
        subprocess.run(["/usr/bin/ditto", "-x", "-k", str(path), tmp], check=True)
        check([p.name for p in Path(tmp).iterdir()] == [APP_NAME], "Unexpected ZIP payload")
        app = Path(tmp) / APP_NAME
        inspect(app, signed=False)
        verify_copy(app)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--prepare", type=Path, metavar="NOTICE")
    parser.add_argument("--archive", type=Path, metavar="ZIP")
    args = parser.parse_args()
    path = args.artifact.resolve()
    if args.prepare:
        prepare(path, args.prepare.resolve())
        inspect(path, signed=False)
    elif args.archive:
        archive(path, args.archive.resolve())
        validate_zip(args.archive.resolve())
    elif path.is_dir():
        inspect(path)
    else:
        validate_zip(path)


if __name__ == "__main__":
    main()
