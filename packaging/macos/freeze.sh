#!/bin/bash
# Rebuild the private server executable in onedir mode, without a Python installation at runtime.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
OUT="$(cd "$ROOT/.." && pwd)/mac-build"
if [[ -n "${NEXUS_BUILD_DIR:-}" ]]; then OUT="${NEXUS_BUILD_DIR:-}"; fi
PYTHON_BIN="${NEXUS_BUILD_PYTHON:-}"
if [[ -z "$PYTHON_BIN" ]]; then PYTHON_BIN="$OUT/.venv/bin/python"; fi
if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "请先创建构建虚拟环境，NEXUS_BUILD_PYTHON 指向其 python 可执行文件。" >&2
  exit 1
fi
mkdir -p "$OUT"/{cache,pyi,python,tmp,logs}
OUT="$(cd "$OUT" && pwd)"
export NEXUS_BUILD_DIR="$OUT"
export PYINSTALLER_CONFIG_DIR="$OUT/cache/pyinstaller"
export TMPDIR="$OUT/tmp" PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
"$PYTHON_BIN" -I -B - <<'PY'
from importlib.metadata import version
from importlib.util import find_spec
import platform, sys
if sys.version_info[:2] != (3, 12) or platform.machine() != "arm64" or version("Pillow") != "13.0.0":
    raise SystemExit("需要 Apple Silicon 原生 CPython 3.12 和 Pillow 13.0.0")
for module in ("rapidocr", "rapidocr_onnxruntime", "onnxruntime", "cv2", "numpy", "pypdfium2"):
    if find_spec(module):
        raise SystemExit("请使用没有可选 OCR 依赖的独立构建环境")
PY
cd "$ROOT"
"$PYTHON_BIN" "$ROOT/packaging/notices/portable_config.py" "$OUT/sysconfig"
"$PYTHON_BIN" -B -m PyInstaller --noconfirm --distpath "$OUT/python" --workpath "$OUT/pyi" \
    "$HERE/NexusService.spec" >"$OUT/logs/freeze.log" 2>&1 || { tail -80 "$OUT/logs/freeze.log"; exit 1; }
"$OUT/python/NexusService/NexusService" --parse-document "$ROOT/server/samples/bm-delivery-v2.pdf" .pdf \
    | grep -F '129,600.00' >/dev/null || { echo '内置 PDF 解析校验未通过。' >&2; exit 1; }
echo "本地服务已构建，内置 PDF 解析通过。"
