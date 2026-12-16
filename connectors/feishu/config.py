"""Fail-closed configuration for one enterprise application and one tenant."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


class Invalid(ValueError):
    """Only fixed error messages are safe to show to the operator."""


def is_id(value: object, prefix: str = "") -> bool:
    return (
        isinstance(value, str)
        and len(prefix) < len(value) <= 240
        and value.startswith(prefix)
        and re.fullmatch(r"[a-zA-Z0-9_-]+", value) is not None
    )


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Invalid("配置含重复字段。")
        result[key] = value
    return result


def _users(items) -> frozenset[str]:
    if (
        not isinstance(items, list)
        or not all(is_id(x, "ou_") for x in items)
        or len(items) != len(set(items))
    ):
        raise Invalid("白名单必须是去重的飞书 open_id 数组，不允许通配符。")
    return frozenset(items)


@dataclass(frozen=True, repr=False)
class Credentials:
    app_id: str
    app_secret: str
    bridge_secret: bytes = field(default=b"", repr=False)

    @classmethod
    def read(cls, env: Mapping[str, str], *, bridge: bool) -> Credentials:
        app_id = env.get("NEXUS_FEISHU_APP_ID", "")
        app_secret = env.get("NEXUS_FEISHU_APP_SECRET", "")
        if not is_id(app_id, "cli_") or not app_secret or any(c.isspace() for c in app_secret):
            raise Invalid("请设置 NEXUS_FEISHU_APP_ID 和 NEXUS_FEISHU_APP_SECRET。")
        key = env.get("NEXUS_FEISHU_SECRET", "") if bridge else ""
        if bridge and (len(key.encode()) < 32 or not key.strip() or key == app_secret):
            raise Invalid("NEXUS_FEISHU_SECRET 至少 32 字节，且必须独立于飞书 App Secret。")
        return cls(app_id, app_secret, key.encode())


@dataclass(frozen=True, repr=False)
class Group:
    mode: str
    users: frozenset[str]
    read_replied_file: bool


@dataclass(frozen=True, repr=False)
class Policy:
    tenant: str
    direct_users: frozenset[str]
    groups: dict[str, Group]
    loopback_port: int
    direct_replies: bool = False

    @classmethod
    def load(cls, path: Path) -> Policy:
        try:
            with path.open("rb") as f:
                raw = f.read(262_145)
            if len(raw) > 262_144:
                raise Invalid("白名单文件超出 256 KiB。")
            data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
        except Invalid:
            raise
        except (OSError, ValueError, RecursionError):
            raise Invalid("无法读取白名单，请检查路径和 JSON 格式。") from None
        return cls.parse(data)

    @classmethod
    def parse(cls, data) -> Policy:
        if not isinstance(data, dict) or set(data) - {
            "tenant",
            "direct_users",
            "groups",
            "loopback_port",
            "direct_replies",
        }:
            raise Invalid("白名单格式或字段名错误。")
        port = data.get("loopback_port", 18736)
        if type(port) is not int or not 1 <= port <= 65535:
            raise Invalid("loopback_port 应为有效端口号。")
        tenant = data.get("tenant")
        if not is_id(tenant) or tenant == "REPLACE_TENANT_KEY":
            raise Invalid("tenant 必须填写本企业的 tenant_key。")
        direct = _users(data.get("direct_users", []))
        direct_replies = data.get("direct_replies", False)
        if type(direct_replies) is not bool or (direct_replies and not direct):
            raise Invalid("direct_replies 必须是布尔值，开启前需指定私聊用户。")
        raw_groups = data.get("groups", {})
        if not isinstance(raw_groups, dict):
            raise Invalid("groups 应是按 chat_id 索引的对象。")
        groups = {}
        for chat, row in raw_groups.items():
            if (
                not is_id(chat, "oc_")
                or not isinstance(row, dict)
                or set(row) - {"mode", "users", "read_replied_file"}
            ):
                raise Invalid("群白名单必须指定具体 chat_id、mode 和 users。")
            mode = row.get("mode")
            users = _users(row.get("users"))
            replied = row.get("read_replied_file", False)
            if mode not in ("mention", "auto") or not users:
                raise Invalid("每个群必须写明 mention 或 auto，并至少授权一个用户。")
            if type(replied) is not bool or (replied and mode != "mention"):
                raise Invalid("read_replied_file 只能在 mention 群中显式启用。")
            groups[chat] = Group(mode, users, replied)
        if not groups and not direct:
            raise Invalid("所有入口均已关闭，未建立连接。")
        return cls(tenant, direct, groups, port, direct_replies)
