# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for the private B service. Keep an onedir layout."""
from pathlib import Path
import os

here = Path(SPECPATH).resolve()
root = here.parents[1]
out = Path(os.environ["NEXUS_BUILD_DIR"]).resolve()
a = Analysis(
    [str(here / "service.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(root / "server/schema.sql"), "server"),
           (str(root / "server/samples"), "server/samples")],
    hiddenimports=[
        "server.controls", "server.workflow",
        "uvicorn.logging", "uvicorn.loops.asyncio", "uvicorn.protocols.http.h11_impl",
        "uvicorn.lifespan.on", "server.seed", "server.indexer", "server.intake", "server.research", "server.radar", "server.survey_reader", "server.nas",
        "server.intake_match", "server.intake_bridge", "server.intake_reader", "PIL.PngImagePlugin",
        "PIL.JpegImagePlugin", "PIL.WebPImagePlugin",
    ],
    hookspath=[str(out / "sysconfig/hooks")],
    excludes=[
        "server.intake_ocr", "onnxruntime", "rapidocr", "rapidocr_onnxruntime",
        "cv2", "numpy", "pypdfium2", "pypdfium2_raw", "torch", "PIL.ImageTk",
        "PIL._tkinter_finder", "server.verify_export", "sqlite3.__main__",
        "uvicorn.__main__", "pytest", "tkinter", "httpx", "httpx2", "pip", "setuptools",
    ],
    noarchive=False,
    optimize=0,
)
# Resolve Pillow's onedir aliases *before* COLLECT rewrites Mach-O @rpath entries.
# Keep one signed copy of each dylib and reject ambiguous or unrelated aliases.
payload = [*a.binaries, *a.datas]
aliases = {target: name for name, target, kind in payload if kind == "SYMLINK"
           and target.startswith("PIL/.dylibs/") and name == Path(target).name}
resolved = []
names = set()
for name, source, kind in payload:
    if kind == "SYMLINK":
        if aliases.get(source) != name:
            raise ValueError("Unexpected dynamic-library alias: " + name)
        continue
    if name in aliases:
        name = aliases[name]
    if name in names:
        raise ValueError("Duplicate dynamic-library destination: " + name)
    names.add(name)
    resolved.append((name, source, kind))
if set(aliases.values()) - names:
    raise ValueError("Pillow dynamic library missing")

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="NexusService", console=True,
          target_arch="arm64", strip=False, upx=False, codesign_identity=None)
coll = COLLECT(exe, resolved, strip=False, upx=False, name="NexusService")
