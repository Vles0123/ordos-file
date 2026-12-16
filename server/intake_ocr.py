"""Optional local intake OCR. Images and OCR libraries stay in a short-lived worker."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading

_FORMAT = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".pdf": "PDF"}
_MAX_BYTES = 12 * 1024 * 1024
_MAX_PIXELS = 24_000_000
_MAX_SIDE = 10_000
_RENDER_SIDE = 1280
_MAX_TEXT = 16_000
_TIMEOUT = 20
_SLOT = threading.BoundedSemaphore(1)
# Pinned RapidOCR 1.4.4 artifacts. See docs/收件本地识别.md for upstream attribution.
_MODELS = {
    "ch_PP-OCRv4_det_infer.onnx": "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9",
    "ch_PP-OCRv4_rec_infer.onnx": "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b",
    "ch_ppocr_mobile_v2.0_cls_infer.onnx": "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c",
}


def read_text(path: Path, name: str) -> str:
    """Read one attachment without modifying it. Empty means no reliable preview."""
    if os.environ.get("NEXUS_INTAKE_OCR") != "1" or getattr(sys, "frozen", False):
        return ""
    if not isinstance(path, Path) or not isinstance(name, str) or not _SLOT.acquire(blocking=False):
        return ""
    try:
        fmt = _FORMAT.get(Path(name).suffix.lower())
        if not fmt or not sys.executable:
            return ""
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= _MAX_BYTES:
            return ""
        # The worker does not receive names, paths, application secrets or service URLs.
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR")
               if k in os.environ}
        env.update(NEXUS_INTAKE_OCR="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
                   MKL_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1", OPENCV_OPENCL_RUNTIME="disabled")
        cmd = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--read", fmt]
        with path.open("rb") as stream:
            result = subprocess.run(cmd, stdin=stream, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=_TIMEOUT, env=env, check=False)
        if result.returncode or len(result.stdout) > 6 * _MAX_TEXT + 2:
            return ""
        text = json.loads(result.stdout)
        return text.strip()[:_MAX_TEXT] if isinstance(text, str) else ""
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return ""
    finally:
        _SLOT.release()


def _dimensions(w: float, h: float) -> bool:
    return (math.isfinite(w) and math.isfinite(h) and min(w, h) >= 24
            and max(w, h) <= min(_MAX_SIDE, 10 * min(w, h)) and w * h <= _MAX_PIXELS)


def _image(data: bytes, fmt: str):
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data), formats=[fmt]) as src:
        if src.format != fmt or not _dimensions(*src.size) or getattr(src, "is_animated", False):
            return None
        # Resize before the orientation and transparency copies.
        src.thumbnail((_RENDER_SIDE, _RENDER_SIDE), Image.Resampling.LANCZOS)
        pic = ImageOps.exif_transpose(src)
        if "A" in pic.getbands() or "transparency" in pic.info:
            rgba = pic.convert("RGBA")
            pic = Image.new("RGB", rgba.size, "white")
            pic.paste(rgba, mask=rgba.getchannel("A"))
        return pic.convert("RGB")


def _first_page(data: bytes):
    if not data.startswith(b"%PDF-"):
        return None
    import pypdfium2 as pdfium
    from pypdfium2 import raw

    with pdfium.PdfDocument(data) as doc:
        if not len(doc):
            return None
        page = doc[0]
        try:
            w, h = page.get_size()
            if not _dimensions(w, h):
                return None
            pixels = 0
            for i, obj in enumerate(page.get_objects()):
                if i >= 4096:
                    return None
                if obj.type == raw.FPDF_PAGEOBJ_IMAGE:
                    iw, ih = obj.get_px_size()
                    pixels += iw * ih
                    if min(iw, ih) <= 0 or max(iw, ih) > _MAX_SIDE or pixels > _MAX_PIXELS:
                        return None
            bitmap = page.render(scale=min(3.0, _RENDER_SIDE / max(w, h)), draw_annots=False)
            try:
                return bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
        finally:
            page.close()


def _lines(boxes) -> str:
    # Group boxes by baseline proximity, then read each row from left to right.
    cells = []
    for polygon, value, score in boxes or []:
        if not value or not 0.63 <= float(score) <= 1.0:
            continue
        text = " ".join(str(value).split())
        text = re.sub(r"(?<=\d)，(?=\d)", ",", text)
        text = re.sub(r"(?<=\d)．(?=\d)", ".", text)
        text = re.sub(r"(?<=[\u3400-\u9fff])(?=[A-Za-z]{1,8}[-_/]\d)", " ", text)
        xs, ys = zip(*polygon)
        cells.append(((min(ys) + max(ys)) / 2, min(xs), max(xs), max(ys) - min(ys), text))
    rows = []
    for cell in sorted(cells):
        y, _, _, height, _ = cell
        if not rows or abs(y - rows[-1][0][0]) > 0.52 * min(height, rows[-1][0][3]):
            rows.append([])
        rows[-1].append(cell)
    out = []
    for row in rows:
        last = None
        for _, left, right, height, text in sorted(row, key=lambda c: c[1]):
            if last is None or left - last > 6 * height:
                out.append(text)
            else:
                out[-1] += " " + text
            last = right
    return "\n".join(out).strip()[:_MAX_TEXT]


def _recognize(data: bytes, fmt: str) -> str:
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = _MAX_PIXELS
    pic = _first_page(data) if fmt == "PDF" else _image(data, fmt)
    if pic is None:
        return ""
    import cv2
    import numpy as np
    import onnxruntime as ort
    import rapidocr_onnxruntime as rapid

    ort.disable_telemetry_events()
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    models = Path(rapid.__file__).resolve().parent / "models"
    for filename, expected in _MODELS.items():
        with (models / filename).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                return ""
    engine = rapid.RapidOCR(
        intra_op_num_threads=2, inter_op_num_threads=1, det_limit_type="max",
        det_max_candidates=250, text_score=0.63,
        det_model_path=str(models / "ch_PP-OCRv4_det_infer.onnx"),
        rec_model_path=str(models / "ch_PP-OCRv4_rec_infer.onnx"),
        cls_model_path=str(models / "ch_ppocr_mobile_v2.0_cls_infer.onnx"),
    )
    bgr = np.ascontiguousarray(np.asarray(pic)[:, :, ::-1])
    boxes, _ = engine(bgr)
    return _lines(boxes)


def _restrict_worker() -> None:
    # No Python network access. Native code should additionally be run on a host
    # with outbound connections disabled when network isolation is required.
    def offline(event, args):
        if event in {"socket.connect", "socket.bind", "socket.getaddrinfo", "socket.gethostbyname",
                     "socket.gethostbyaddr", "socket.sendto", "socket.sendmsg"}:
            raise PermissionError("Offline OCR only")

    sys.addaudithook(offline)
    if os.name == "posix":
        import resource
        limits = [(resource.RLIMIT_CORE, 0), (resource.RLIMIT_CPU, _TIMEOUT)]
        if sys.platform.startswith("linux"):
            limits.append((resource.RLIMIT_AS, 2 * 1024 ** 3))
        for key, cap in limits:
            soft, hard = resource.getrlimit(key)
            if soft == resource.RLIM_INFINITY or soft > cap:
                resource.setrlimit(key, (cap, hard))


def _worker() -> int:
    if (os.environ.get("NEXUS_INTAKE_OCR") != "1" or len(sys.argv) != 3
            or sys.argv[1] != "--read" or sys.argv[2] not in _FORMAT.values()):
        return 1
    try:
        _restrict_worker()
        data = sys.stdin.buffer.read(_MAX_BYTES + 1)
        if not 0 < len(data) <= _MAX_BYTES:
            return 1
        with contextlib.redirect_stdout(sys.stderr):
            value = _recognize(data, sys.argv[2])
        sys.stdout.buffer.write(json.dumps(value, ensure_ascii=False).encode("utf-8"))
        return 0
    except Exception:
        # Optional imports, malformed input and decoder failures all fail closed.
        return 1


if __name__ == "__main__":
    raise SystemExit(_worker())
