"""Offline review of a downloaded Nexus audit JSON, Python standard library only.

Run this file on a separate workstation with an independently retained old
chain head. A locally consistent chain alone does not establish authorship.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

KEYS = {"id", "created_at", "user_id", "action", "entity", "entity_id", "detail", "prev_hash", "hash"}


def verify(report: dict, head: str = "") -> tuple[int, str]:
    if (not isinstance(report, dict) or report.get("format") != "nexus.audit.v1"
            or report.get("algorithm") != "SHA-256" or not isinstance(report.get("events"), list)):
        raise ValueError("请选择由脉络导出的审计 JSON")
    events = report["events"]
    if type(report.get("count")) is not int or report["count"] != len(events) or not events:
        raise ValueError("事件数量与清单不符")
    head = head.strip().lower()
    if head and not re.fullmatch("[0-9a-f]{64}", head):
        raise ValueError("历史摘要应为 64 位十六进制文本")
    previous = "0" * 64
    found = False
    seen = set()
    for i, event in enumerate(events, 1):
        if (not isinstance(event, dict) or KEYS != set(event)
                or any(not isinstance(v, str) for v in event.values())):
            raise ValueError(f"第 {i} 条的字段格式不符")
        if not event["id"] or event["id"] in seen or event["prev_hash"] != previous:
            raise ValueError(f"第 {i} 条的顺序或前序摘要不符")
        seen.add(event["id"])
        payload = {k: v for k, v in event.items() if k != "hash"}
        text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        previous = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if event["hash"] != previous:
            raise ValueError(f"第 {i} 条重新计算的摘要与记录不符")
        if previous == head:
            found = True
    if previous != report.get("head") or report.get("ok") is not True:
        raise ValueError("末尾摘要或导出时的核验结果异常")
    if head and not found:
        raise ValueError("完整链中找不到独立保管的历史摘要")
    return len(events), previous


def main() -> int:
    parser = argparse.ArgumentParser(description="离线核验脉络导出的 JSON 审计记录")
    parser.add_argument("path", type=Path, help="审计页面导出的 JSON 文件路径")
    parser.add_argument("--head", default="", help="由另一台设备保管的历史摘要")
    args = parser.parse_args()
    try:
        count, head = verify(json.loads(args.path.read_text("utf-8")), args.head)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"未通过核验 · {exc}", file=sys.stderr)
        return 1
    print(f"审计链连续且内容一致 · {count} 条事件")
    print(f"末尾 SHA-256  {head}")
    if args.head:
        print("已匹配独立保管的历史摘要。")
    else:
        print("本次未提供独立保管的历史摘要，仅检验文件内部一致性。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
