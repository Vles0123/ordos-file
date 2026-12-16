"""Local intake OCR. Only synthetic data is passed to the worker."""
from __future__ import annotations

from importlib.util import find_spec
import io
import json
from pathlib import Path
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from server import intake_ocr as ocr


def _blocked(*args, **kwargs):
    pytest.fail("Unexpected OCR process")


@pytest.fixture
def blob(tmp_path):
    path = tmp_path / "attachment"
    path.write_bytes(b"synthetic")
    return path


def test_off_by_default_and_size_type_limits(blob, monkeypatch):
    monkeypatch.setattr(ocr.subprocess, "run", _blocked)
    monkeypatch.delenv("NEXUS_INTAKE_OCR", raising=False)
    assert ocr.read_text(blob, "演示.png") == ""
    for value in ("0", "true", "yes", " "):
        monkeypatch.setenv("NEXUS_INTAKE_OCR", value)
        assert ocr.read_text(blob, "演示.jpg") == ""
    monkeypatch.setenv("NEXUS_INTAKE_OCR", "1")
    for name in ("未知", "附件.docx", "双后缀.png.exe", "矢量图.svg"):
        assert ocr.read_text(blob, name) == ""
    assert ocr.read_text(blob.parent, "目录.png") == ""
    assert ocr.read_text(blob.with_name("absent"), "不存在.jpeg") == ""
    with blob.open("wb") as stream:
        stream.truncate(ocr._MAX_BYTES + 1)
    assert ocr.read_text(blob, "过大.png") == ""
    blob.write_bytes(b"")
    assert ocr.read_text(blob, "空文件.pdf") == ""
    blob.write_bytes(b"synthetic")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert ocr.read_text(blob, "独立包.jpg") == ""


def test_one_isolated_worker_and_busy_fallback(blob, monkeypatch):
    started, release = threading.Event(), threading.Event()
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        assert cmd[1:3] == ["-I", "-B"] and cmd[-2:] == ["--read", "JPEG"]
        assert "示例票据" not in str(cmd) and str(blob) not in str(cmd)
        assert "NEXUS_SMTP_PASSWORD" not in kwargs["env"]
        assert "NEXUS_OCR_URL" not in kwargs["env"]
        assert kwargs["stdin"].read() == b"synthetic"
        assert kwargs["timeout"] == ocr._TIMEOUT
        started.set()
        assert release.wait(timeout=4)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(" FP-0128 ").encode())

    monkeypatch.setenv("NEXUS_INTAKE_OCR", "1")
    monkeypatch.setenv("NEXUS_SMTP_PASSWORD", "synthetic-only")
    monkeypatch.setenv("NEXUS_OCR_URL", "https://example.invalid")
    monkeypatch.setattr(ocr.subprocess, "run", run)
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(ocr.read_text, blob, "示例票据.JPEG")
        try:
            assert started.wait(timeout=4)
            assert ocr.read_text(blob, "另一个附件.png") == ""
        finally:
            release.set()
        assert task.result(timeout=4) == "FP-0128"
    assert len(calls) == 1


def test_missing_import_timeout_process_failure_and_recovery(blob, monkeypatch):
    original = subprocess.run

    def without_packages(cmd, **kwargs):
        # Start a real interpreter without site-packages. Pillow must be unavailable.
        return original([cmd[0], "-S", *cmd[1:]], **kwargs)

    monkeypatch.setenv("NEXUS_INTAKE_OCR", "1")
    monkeypatch.setattr(ocr.subprocess, "run", without_packages)
    assert ocr.read_text(blob, "无依赖.jpg") == ""

    def slow(cmd, **kwargs):
        kwargs["timeout"] = 0.08
        return original([cmd[0], "-I", "-B", "-c", "import time; time.sleep(3)"], **kwargs)

    monkeypatch.setattr(ocr.subprocess, "run", slow)
    assert ocr.read_text(blob, "超时.png") == ""
    for code, out in [(1, b'"error"'), (0, b"bad-json"), (0, b"[]"), (0, b"x" * 100000)]:
        def failure(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, code, out)
        monkeypatch.setattr(ocr.subprocess, "run", failure)
        assert ocr.read_text(blob, "不可用.webp") == ""

    def success(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, b'"ready"')

    monkeypatch.setattr(ocr.subprocess, "run", success)
    assert ocr.read_text(blob, "恢复.png") == "ready"


def test_python_network_guard_in_worker():
    # Dispatch synthetic audit events in a disposable interpreter, never a connection.
    code = """
import runpy, sys
mod = runpy.run_path(sys.argv[1])
mod['_restrict_worker']()
for name in ['socket.connect', 'socket.getaddrinfo', 'socket.sendto']:
    try:
        sys.audit(name)
    except PermissionError:
        continue
    raise AssertionError(name)
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", code, ocr.__file__],
                   check=True, timeout=5, stdin=subprocess.DEVNULL)


def test_dimensions_and_reading_order():
    assert ocr._dimensions(6000, 4000)
    for dims in [(6001, 4000), (300, 22), (40, 800), (float("nan"), 20), (20, float("inf"))]:
        assert not ocr._dimensions(*dims)

    def cell(x, y, value, score=0.97):
        return ([(x, y), (x+85, y), (x+85, y+24), (x, y+24)], value, score)
    boxes = [cell(101, 102, "129，600．00"), cell(0, 100, "价税合计"), cell(0, 35, "合同编号YC-2025-018"),
             cell(500, 38, "发票号码FP-0128"), cell(0, 140, "错误猜测", 0.22)]
    assert ocr._lines(boxes) == "合同编号 YC-2025-018\n发票号码 FP-0128\n价税合计 129,600.00"
    assert ocr._lines([]) == ""
    assert len(ocr._lines([cell(0, 0, "牧" * 20000)])) == ocr._MAX_TEXT


def test_invalid_disguised_and_animated_input(blob, monkeypatch):
    image = pytest.importorskip("PIL.Image")
    monkeypatch.setenv("NEXUS_INTAKE_OCR", "1")
    assert ocr.read_text(blob, "破损.png") == ""
    assert ocr.read_text(blob, "破损.pdf") == ""
    frame = image.new("RGB", (120, 100), "white")
    frame.save(blob, "PNG")
    assert ocr.read_text(blob, "错误后缀.jpg") == ""
    second = image.new("RGB", (120, 100), "black")
    frame.save(blob, "PNG", save_all=True, append_images=[second])
    assert ocr.read_text(blob, "多帧.png") == ""
    image.new("RGB", (3000, 100), "white").save(blob, "PNG")
    assert ocr.read_text(blob, "异常长宽比.png") == ""


def test_pdf_uses_only_first_page():
    image = pytest.importorskip("PIL.Image")
    pytest.importorskip("pypdfium2")
    first = image.new("RGB", (420, 240), "white")
    next_page = image.new("RGB", (420, 240), "black")
    data = io.BytesIO()
    first.save(data, "PDF", save_all=True, append_images=[next_page])
    page = ocr._first_page(data.getvalue())
    assert page.getpixel((12, 12)) == (255, 255, 255)


@pytest.mark.parametrize(("ext", "fmt"), [("PNG", "PNG"), ("jpg", "JPEG"), ("webp", "WEBP"), ("pdf", "PDF")])
def test_synthetic_invoice_pixels_only(blob, monkeypatch, ext, fmt):
    if find_spec("rapidocr_onnxruntime") is None:
        pytest.skip("Install requirements-intake-ocr.txt to run CPU inference")
    pdfium = pytest.importorskip("pypdfium2")
    invoice = Path(__file__).resolve().parents[2] / "web" / "public" / "intake" / "invoice.pdf"
    if not invoice.exists():
        pytest.skip("The source-only demonstration invoice is absent")
    with pdfium.PdfDocument(invoice) as source:
        page = source[0]
        bitmap = page.render(scale=2.3, draw_annots=False)
        pixels = bitmap.to_pil().convert("RGB")
        bitmap.close()
        page.close()
    # A freshly encoded image or a raster-only PDF. Do not pass the text layer.
    options = {"JPEG": {"quality": 90}, "WEBP": {"quality": 89}, "PDF": {"resolution": 165.6}}
    pixels.save(blob, fmt, **options.get(fmt, {}))
    before = blob.read_bytes()
    monkeypatch.setenv("NEXUS_INTAKE_OCR", "1")
    text = ocr.read_text(blob, "纯演示." + ext)
    for value in ("北牧牧业", "FP-0128", "YC-2025-018", "2025-12-29", "129,600.00"):
        assert value in text
    assert blob.read_bytes() == before
