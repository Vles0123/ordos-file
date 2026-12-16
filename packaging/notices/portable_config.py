"""Stage CPython's build metadata for freezing with temporary compiler paths removed.

No files in the interpreter's installation are changed. PyInstaller resolves
the usual sysconfig module to a release copy through its build-time hook API.
"""
from __future__ import annotations

import importlib
import re
import sys
import sysconfig
from pathlib import Path


def stage(destination: Path) -> None:
    name = sysconfig._get_sysconfigdata_name()
    if not re.fullmatch(r"_sysconfigdata_[A-Za-z0-9_-]+", name):
        raise ValueError("Unexpected CPython build-metadata module name")
    upstream = importlib.import_module(name)
    # Discard non-portable build commands. The original runtime fields,
    # including zoneinfo's TZPATH and the CPython ABI, stay intact.
    removed = [key for key, value in upstream.build_time_vars.items()
               if isinstance(value, str) and any(p in value for p in
                  ("/private/tmp/", "/var/folders/", "/Users/", "/tmp/", "/home/"))]
    settings = {key: ("" if key in removed else value) for key, value in upstream.build_time_vars.items()}
    if "TZPATH" in removed or "SOABI" in removed:
        raise ValueError("Interpreter embeds non-portable run-time paths")
    hooks = destination / "hooks/pre_find_module_path"
    hooks.mkdir(parents=True, exist_ok=True)
    (destination / (name + ".py")).write_text("build_time_vars = " + repr(settings) + "\n", "utf-8")
    (hooks / ("hook-" + name + ".py")).write_text(
        "def pre_find_module_path(api):\n    api.search_dirs = [" + repr(str(destination.resolve())) + "]\n", "utf-8")
    print(f"CPython runtime configuration preserved, {len(removed)} development path fields omitted.")


if __name__ == "__main__":
    stage(Path(sys.argv[1]))
