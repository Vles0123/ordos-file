"""Optional lab-only, feature-based review. Only fixed categories reach the network helper.
The helper reads its credential from the local Keychain. No server route accepts a host or key.
"""
from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time

from .intake_reader import _HINTS, _prepare, _supported, _unique

_SOURCES = {"原件文字": "file", "图片识别": "ocr", "转发说明": "caption", "补充说明": "note"}
_ACTION = {
    "review": "材料有歧义，请对照原件人工核对。",
    "amount": "台账金额与原件未能核对一致，请复核票号与金额。",
    "version": "票款相符，关联清单有修订。请先对照留档版和最新版的数量、金额。",
    "duplicate": "项目中已有相同文件，归档前请核对来源和版本。",
    "delivery": "请核对交付批次。照片不能代替签收或回款凭证。",
    "invoice": "请用原件上的票号和金额核对台账。",
    "project": "请按合同编号或客户名称核对项目。",
}
DM_VERSION = "发票与台账相符，清单有新版。请对照留档版和最新版的数量、金额。台账未改动。"
DM_DELIVERY = "项目中已有相同交付照片。请核对材料来源，确认后可复用原件。"
_HISTORY = OrderedDict()
_GUARD = threading.Lock()
_STATUS = None
_FLIGHT = threading.BoundedSemaphore(1)


def _helper() -> str:
    if os.getenv("NEXUS_INTAKE_CLOUD") != "masked-feishu" or os.getenv("NEXUS_AI_ENABLED") != "1":
        return ""
    path = Path(os.getenv("NEXUS_INTAKE_GATEWAY", ""))
    if (not path.is_absolute() or path.name != "NexusGateway" or path.is_symlink()
            or not path.is_file() or not os.access(path, os.X_OK)):
        return ""
    return str(path)


def _invoke(path: str, args: list[str], payload: bytes, timeout: float) -> str:
    env = {"LANG": "zh_CN.UTF-8", "PATH": "/usr/bin:/bin", "HOME": str(Path.home())}
    response = subprocess.run([path, *args], input=payload, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=timeout, env=env, close_fds=True, check=False)
    if response.returncode or len(response.stdout) > 512:
        raise ValueError("unavailable")
    return response.stdout.decode("ascii").strip()


def active() -> str:
    """Status reads attributes only. A fresh installation never sends any request."""
    global _STATUS
    path = _helper()
    if not path:
        return ""
    with _GUARD:
        if _STATUS and _STATUS[0] == path and time.monotonic() < _STATUS[1]:
            return _STATUS[2]
    try:
        result = _invoke(path, ["status"], b"", 1.2)
        model = result if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9._/-]{1,79}", result) and (
            "/" not in result or result.count("/") == 1) and ".." not in result and result != "OFF" else ""
    except (ValueError, OSError, subprocess.SubprocessError, UnicodeError):
        model = ""
    with _GUARD:
        _STATUS = (path, time.monotonic() + 2, model)
    return model


def _facts(item, proposal, projects):
    if item.get("source") not in ("feishu_dm", "feishu_group") or item.get("status") != "pending":
        raise ValueError("scope")
    lines, visible, uncertain = _prepare(item, projects)
    if uncertain:
        raise ValueError("uncertain")
    rows = []
    for line in lines:
        types = sorted(x for x in line.kinds if x in _HINTS)
        if not types or len(types) != len(line.kinds):
            raise ValueError("unknown")
        rows.append(dict(src=_SOURCES[line.source], kinds=types, linked=bool(_supported(line, visible)),
                         batch=bool(re.search(r"第[一二三四五六七八九十百0-9]{1,5}批", line.quote))))
    material = proposal["kind"]
    if material not in ("invoice", "delivery", "other"):
        raise ValueError("unknown")
    # No quote fragments, no amounts, numbers, names, filenames, project IDs or links.
    facts = dict(rows=rows, material=material, multiple=bool(proposal.get("mixed") or proposal.get("multiple")),
                 conflict=bool(proposal.get("conflict")), diff=bool(proposal.get("difference")),
                 mismatch=bool(proposal.get("entry") and not proposal["entry"].get("match")),
                 duplicate=bool(proposal.get("same")))
    return lines, visible, facts


def _actions(facts, proposal):
    if facts["multiple"] or facts["conflict"]:
        return {"review"}
    if facts["mismatch"]:
        return {"amount", "review"}
    if proposal.get("warnings"):
        return {"review"}
    if facts["diff"]:
        return {"version", "review"}
    if facts["duplicate"]:
        return {"duplicate", "review"}
    return {"project", "review"} | ({facts["material"]} if facts["material"] in ("delivery", "invoice") else set())


def _classify(model, payload):
    path = _helper()
    if not path:
        raise ValueError("disabled")
    # Cache only the decision for a fixed-vocabulary pattern. Re-resolve the original locally.
    tag = hashlib.sha256(model.encode() + b":" + payload).digest()
    if not _FLIGHT.acquire(timeout=0.3):
        raise ValueError("busy")
    try:
        cached = _HISTORY.get(tag)
        if cached and time.monotonic() < cached[0]:
            return cached[1]
        answer = _invoke(path, ["analyze", model], payload, 10.0)
        decision = json.loads(answer, object_pairs_hook=_unique)
        if (not isinstance(decision, dict) or set(decision) != {"line", "kind", "focus"}
                or type(decision["line"]) is not int or not 1 <= decision["line"] <= 20
                or not isinstance(decision["kind"], str) or decision["kind"] not in _HINTS
                or not isinstance(decision["focus"], str) or decision["focus"] not in _ACTION):
            raise ValueError("bad decision")
        _HISTORY[tag] = (time.monotonic() + 90, decision)
        if len(_HISTORY) > 64:
            _HISTORY.popitem(last=False)
        return decision
    finally:
        _FLIGHT.release()


def evidence(item, proposal, projects):
    """Only a validated line number may resolve to an access-checked, unmodified local quote."""
    if item.get("source") not in ("feishu_dm", "feishu_group") or not (model := active()):
        return None
    try:
        lines, visible, facts = _facts(item, proposal, projects)
        payload = json.dumps(facts, sort_keys=True, separators=(",", ":")).encode("ascii")
        if len(payload) > 6000:
            return None
        choice = _classify(model, payload)
        n = choice["line"]
        if type(n) is not int or not 1 <= n <= len(lines):
            return None
        line = lines[n - 1]
        kind, focus = choice["kind"], choice["focus"]
        if kind not in line.kinds or focus not in _actions(facts, proposal):
            return None
        pid = _supported(line, visible)
        if (not pid or pid != proposal.get("project_id") or proposal.get("conflict") or
                proposal.get("warnings") or proposal.get("multiple") or proposal.get("mixed") or
                (item.get("locked_project_id") and item["locked_project_id"] != pid)):
            pid = ""
        hint = _ACTION[focus]
        if not pid:
            hint += " 请另行核实归属项目。"
        if line.source == "图片识别":
            hint = "请对照照片确认识别结果。" + hint
        return dict(quote=line.quote, source=line.source, project_id=pid, model=model,
                    hint=hint, channel="masked", focus=focus)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError,
            OverflowError, RuntimeError, UnicodeError, subprocess.SubprocessError):
        return None


def reply_text(prior, advice, proposal):
    """A model cannot create a recipient, text, link, confirmation or financial operation."""
    if not advice or advice.get("channel") != "masked" or not advice.get("project_id"):
        return prior
    if (advice.get("focus") == "version" and prior.startswith("票号和金额与台账相符，") and
            proposal.get("kind") == "invoice" and proposal.get("difference") and
            (proposal.get("entry") or {}).get("match") is True):
        return DM_VERSION
    if (advice.get("focus") == "duplicate" and prior.startswith("该项目已有相同文件。")
            and proposal.get("kind") == "delivery" and proposal.get("same")):
        return DM_DELIVERY
    return prior
