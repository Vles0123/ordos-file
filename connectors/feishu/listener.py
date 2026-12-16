"""The SDK owns the authenticated WebSocket. Never expose an HTTP event handler."""

from __future__ import annotations

import hmac
import json
import logging
import secrets
import sys
from collections.abc import Callable
from dataclasses import dataclass

from .config import Credentials, Invalid, is_id


@dataclass(frozen=True, repr=False)
class Identity:
    tenant: str
    sender: str
    chat: str


def identify(event, app_id: str) -> Identity | None:
    """Match v2 identities before looking at content or requesting any resource."""
    try:
        header = event.header
        sender, msg = event.event.sender, event.event.message
        if (
            event.schema == "2.0"
            and header.event_type == "im.message.receive_v1"
            and header.app_id == app_id
            and is_id(header.tenant_key)
            and sender.tenant_key == header.tenant_key
            and sender.sender_type == "user"
            and is_id(sender.sender_id.open_id, "ou_")
            and is_id(msg.chat_id, "oc_")
            and is_id(msg.message_id, "om_")
            and msg.chat_type in ("p2p", "group")
        ):
            return Identity(header.tenant_key, sender.sender_id.open_id, msg.chat_id)
    except (AttributeError, TypeError):
        pass
    return None


class Pair:
    """A short-lived, in-memory challenge, accepted from a private sender only."""

    def __init__(self, app_id: str, stop: Callable[[], None]) -> None:
        self.app_id = app_id
        self.stop = stop
        self.challenge = "NEXUS-" + secrets.token_hex(12)
        self.identity: Identity | None = None

    def __call__(self, event) -> None:
        who = identify(event, self.app_id)
        if not who or self.identity is not None:
            return
        msg = event.event.message
        if msg.chat_type != "p2p" or msg.message_type != "text":
            return
        try:
            if not isinstance(msg.content, str) or len(msg.content) > 1024:
                return
            value = json.loads(msg.content).get("text")
            if isinstance(value, str) and hmac.compare_digest(
                value.strip().encode(), self.challenge.encode()
            ):
                self.identity = who
                self.stop()
        except (AttributeError, ValueError, RecursionError):
            return


def dispatcher(handler):
    import lark_oapi as lark

    return lark.EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(handler).build()


def listen(creds: Credentials, handler=None, *, pair: bool = False) -> int:
    # The official SDK may log the full handshake URL, an event body or a
    # server-provided error. The CLI runs as its own process and emits only
    # fixed progress lines. Never enable SDK / asyncio debug logging here.
    logging.disable(logging.CRITICAL)
    if pair and not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Invalid("身份发现只能在交互终端运行，禁止重定向到文件。")
    import lark_oapi as lark
    from lark_oapi.ws.client import loop

    challenge = None
    timer = None
    expired = False

    def timeout():
        nonlocal expired
        expired = True
        loop.stop()

    if pair:
        challenge = Pair(creds.app_id, lambda: loop.call_soon(loop.stop))
        handler = challenge

    class QuietClient(lark.ws.Client):
        async def _connect(self):
            nonlocal timer
            await super()._connect()
            print("飞书长连接已建立。", flush=True)
            if challenge is not None and timer is None:
                timer = loop.call_later(300, timeout)
                print("请本人在五分钟内私聊此机器人，单独发送以下一次性口令。", flush=True)
                print(challenge.challenge, flush=True)

    client = QuietClient(
        creds.app_id,
        creds.app_secret,
        log_level=lark.LogLevel.CRITICAL,
        event_handler=dispatcher(handler or (lambda _event: None)),
    )
    client.on_reconnecting = lambda: print("飞书正在重新连接。", flush=True)
    try:
        client.start()
    except RuntimeError:
        # loop.stop() interrupts the SDK's otherwise unbounded run_until_complete.
        if not expired and not (challenge and challenge.identity):
            raise
    finally:
        if timer is not None:
            timer.cancel()
    if challenge is not None:
        who = challenge.identity
        if who is None:
            print("身份发现超时，未存储任何内容。", flush=True)
            return 3
        print("仅供本机核对，请勿分享终端截图。", flush=True)
        print(json.dumps({"tenant": who.tenant, "direct_users": [who.sender], "groups": {}}), flush=True)
        print("私聊 chat_id =", who.chat, flush=True)
    return 0
