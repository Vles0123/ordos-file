"""Only server-approved, tightly bounded plain-text receipts. No free-form messages."""

from __future__ import annotations

import re
from dataclasses import dataclass

SIMPLE = frozenset(
    {
        "已收到材料。请补充公司名称和材料类型，或在收件助手核对。",
        "已收到材料。请在收件助手核对归属后再归档。",
        "票号和金额与台账相符，关联的交付清单已有变化。请在收件助手核对两版差异，台账未改动。",
        "票号已登记，金额未能核对一致。请在收件助手查看原件，台账未改动。",
        "该项目已有相同文件。请在收件助手核对，确认后可复用原件。",
        "发票与台账相符，清单有新版。请对照留档版和最新版的数量、金额。台账未改动。",
        "项目中已有相同交付照片。请核对材料来源，确认后可复用原件。",
        "原件已归档，未改动台账。",
        "已暂存，不会归入项目。",
        "请直接回复对应的附件，或在收件助手核对。",
        "确认已过期或信息已变化，请在收件助手重新核对。",
    }
)
PROPOSAL = re.compile(
    r"建议将(?:发票|交付照片)存到合同尾号 [A-Za-z0-9]{3} 的项目。请核对原件，10 分钟内回复"
    r"“确认归档 ([a-f0-9]{10})”或“暂不归档 \1”。仅存文件，不改账。"
)


def safe_reply(value: object) -> str:
    if not isinstance(value, str) or not 0 < len(value) <= 250:
        return ""
    text = value.replace("\r", "").replace("\n", "")
    return text if text in SIMPLE or PROPOSAL.fullmatch(text) else ""


@dataclass(frozen=True, repr=False)
class Receipt:
    status: str
    reply: str = ""
    # Opaque local record identifier. Never returned to Feishu.
    record: str = ""
