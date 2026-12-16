"""Explicit modes only. Without --run no attachments ever leave Feishu."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from pathlib import Path

from .config import Credentials, Invalid, Policy
from .listener import listen


def main(argv=None) -> int:
    cli = argparse.ArgumentParser(description="脉络 · 飞书自建应用收件器")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="仅离线检查白名单，不读凭据")
    mode.add_argument("--connect-only", action="store_true", help="仅为配置事件订阅建立长连接，丢弃全部事件")
    mode.add_argument("--pair", action="store_true", help="本机终端私聊口令发现身份，限五分钟")
    mode.add_argument("--run", action="store_true", help="按白名单开始收件")
    cli.add_argument("--policy", type=Path, help="白名单 JSON 文件路径")
    args = cli.parse_args(argv)
    if bool(args.policy) != bool(args.check or args.run):
        cli.error("--check、--run 需指定 --policy，其他模式不接收白名单。")
    try:
        policy = Policy.load(args.policy) if args.policy else None
        if args.check:
            print("白名单有效。未读取凭据，未建立连接。")
            return 0
        creds = Credentials.read(os.environ, bridge=args.run)
        if args.run:
            from .receiver import serve

            return serve(policy, creds)
        if args.connect_only:
            print("仅配置订阅。此进程收到的所有事件都会被丢弃，请勿与正式收件器并行。", flush=True)
        return listen(creds, pair=args.pair)
    except KeyboardInterrupt:
        print("飞书连接器已停止。")
        return 0
    except Invalid as exc:
        print(str(exc), file=sys.stderr)
    except ImportError:
        print("请使用独立环境安装 requirements.txt 中的依赖。", file=sys.stderr)
    except Exception:
        print("连接器未能继续，请核查飞书凭据、权限、网络与本机配置。", file=sys.stderr)
    return 2


if __name__ == "__main__":
    # Give service managers the same bounded queue drain as Ctrl+C.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    raise SystemExit(main())
