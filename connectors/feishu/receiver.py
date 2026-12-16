"""Quick SDK acknowledgement and serial, bounded in-memory delivery."""

from __future__ import annotations

import hashlib
import queue
import threading
import time
from collections import OrderedDict
from dataclasses import replace

from .config import Credentials, Invalid, Policy
from .listener import listen
from .messages import Submission, from_reply, parse_event
from .replies import Receipt, SIMPLE, safe_reply
from .transport import Bridge, Feishu, Refused, Unavailable


class Receiver:
    def __init__(self, policy: Policy, api: Feishu, bridge: Bridge, *, coalesce: bool = False):
        self.policy = policy
        self.api = api
        self.bridge = bridge
        self.coalesce = coalesce
        self._held = OrderedDict()

    def _send(self, item: Submission, part: str, receipt: Receipt) -> None:
        if not (self.policy.direct_replies and item.mode == "direct" and item.allowed(self.policy)
                and receipt.status != "duplicate" and safe_reply(receipt.reply)):
            return
        try:
            self.api.reply(self.policy, item, part, receipt)
        except (Refused, Unavailable):
            print("私信回执未送达，请在收件助手核对。", flush=True)

    def _answer(self, item: Submission, part: str, receipt: Receipt) -> None:
        # Feishu can emit a file and its forwarding note as two distinct events.
        # Only a later server-approved receipt for this exact record may replace the first.
        if self.coalesce and receipt.record and safe_reply(receipt.reply):
            key = (item.who, receipt.record)
            self._held.pop(key, None)
            if (receipt.status == "pending" and receipt.reply in SIMPLE
                    and len(item.resources) == 1 and not item.text):
                if len(self._held) >= 128:
                    _, (_, *old) = self._held.popitem(last=False)
                    self._send(*old)
                # Neither file keys nor message contents are retained for the timer.
                target = replace(item, resources=(), text="", reply_to="")
                self._held[key] = (time.monotonic() + 2.0, target, part, receipt)
                return
        self._send(item, part, receipt)

    def flush(self, *, closing: bool = False) -> None:
        # Invoked only by the serial worker, so token access and rate limits stay serialized.
        while self._held:
            key, (due, target, part, receipt) = next(iter(self._held.items()))
            if not closing and time.monotonic() < due:
                break
            del self._held[key]
            self._send(target, part, receipt)

    def process(self, item: Submission) -> bool:
        """False means a later platform redelivery may retry a transient failure."""
        if not item.allowed(self.policy):
            return True
        try:
            if item.mode == "group" and not self.api.internal(item.who.chat, item.who.tenant):
                return True
            resources = item.resources
            if item.fetch_reply:
                resources = from_reply(item, self.api.replied(item.reply_to))
                if not resources:
                    return True
        except Refused:
            print("群信息或被回复材料无法核验，已跳过。", flush=True)
            return True
        except Unavailable:
            print("群核验暂不可用，未获取附件。", flush=True)
            return False

        complete = True
        answered = set()
        for resource in resources or (None,):
            if not item.allowed(self.policy):
                return True
            try:
                if resource:
                    data = self.api.download(resource)
                    receipt = self.bridge.post(item, resource, data)
                    del data
                else:
                    receipt = self.bridge.post(item)
            except Refused:
                print("材料或请求未获接收，请检查格式、大小、权限和本机配置。", flush=True)
                continue
            except Unavailable:
                complete = False
                print("重试后仍未送达，请在收件助手核对，缺失时重新发送。", flush=True)
                continue
            if receipt.status == "pending":
                print("新增待核对材料。", flush=True)
            if (
                self.policy.direct_replies
                and item.mode == "direct"
                and receipt.status != "duplicate"
                and receipt.reply
                and receipt.reply not in answered
            ):
                self._answer(item, resource.part if resource else "text", receipt)
                answered.add(receipt.reply)
        return complete


class Inbox:
    """Single worker preserves arrival order without blocking the WebSocket callback."""

    def __init__(self, receiver: Receiver, app_id: str, bot_id: str, capacity: int = 128):
        self.receiver = receiver
        self.app_id = app_id
        self.bot_id = bot_id
        self.queue = queue.Queue(maxsize=capacity)
        self._lock = threading.Lock()
        self._active: set[bytes] = set()
        self._done: OrderedDict[bytes, None] = OrderedDict()
        self._closing = threading.Event()
        self._thread = threading.Thread(target=self._work, name="feishu-intake", daemon=True)

    def start(self):
        self._thread.start()

    def __call__(self, event):
        item = parse_event(event, self.receiver.policy, self.app_id, self.bot_id)
        if not item:
            return
        key = hashlib.sha256(
            f"{item.who.tenant}:{item.who.chat}:{item.who.sender}:{item.message_id}".encode()
        ).digest()
        with self._lock:
            if key in self._active or key in self._done:
                return
            if self._closing.is_set() or self.queue.full():
                # Let the official SDK return a non-success acknowledgement.
                raise RuntimeError("Receiver busy")
            self._active.add(key)
            self.queue.put_nowait((key, item))

    def _work(self):
        while not self._closing.is_set() or not self.queue.empty():
            try:
                key, item = self.queue.get(timeout=0.25)
            except queue.Empty:
                self.receiver.flush()
                continue
            complete = False
            try:
                complete = self.receiver.process(item)
            except Exception:
                # Never dump a message, a traceback, or exception text here.
                print("本次处理异常，请在收件助手核对。", flush=True)
            finally:
                del item
                with self._lock:
                    self._active.discard(key)
                    if complete:
                        self._done[key] = None
                        if len(self._done) > 4096:
                            self._done.popitem(last=False)
                self.queue.task_done()
            self.receiver.flush()
        self.receiver.flush(closing=True)

    def stop(self, timeout=30) -> bool:
        with self._lock:
            self._closing.set()
        self._thread.join(timeout)
        return not self._thread.is_alive()


def serve(policy: Policy, creds: Credentials) -> int:
    api = Feishu(creds)
    try:
        bot = api.bot_id() if policy.groups else ""
    except (Refused, Unavailable):
        raise Invalid("无法验证当前机器人身份。请核对应用配置，纯私信部署可关闭群入口。") from None
    receiver = Receiver(policy, api, Bridge(policy.loopback_port, creds.bridge_secret), coalesce=True)
    inbox = Inbox(receiver, creds.app_id, bot)
    inbox.start()
    try:
        print("已启用受限收件模式。", flush=True)
        return listen(creds, inbox)
    finally:
        if not inbox.stop():
            print("关闭时仍有未完成任务，请在收件助手核对后重新发送缺失材料。", flush=True)
