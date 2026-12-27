"""TinyCode 本地网页服务入口。"""

import argparse
from functools import partial
from pathlib import Path
import sys

from core.services import assemble
from llm.client import chat
from llm.config import load_config
from tools.builtin import command_tool, file_tools
from tools.environment import LocalEnvironment
from webui.presentation import safe
from webui.server import serve


def main(argv=None, *, model=None):
    parser = argparse.ArgumentParser(description="TinyCode 本地网页编程助手", allow_abbrev=False)
    parser.add_argument("--workspace", type=Path, default=Path("workspace"), help="工作目录")
    parser.add_argument("--port", type=int, default=0, help="本机端口，默认由系统分配")
    parser.add_argument("--read-only", action="store_true", help="只允许列目录和读取文件")
    parser.add_argument("--no-command", action="store_true", help="禁用命令工具")
    parser.add_argument("--web", action="store_true", help=argparse.SUPPRESS)  # 兼容原网页启动命令
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("--port 范围为 0 到 65535")
    if args.read_only and not args.workspace.is_dir():
        parser.error("只读模式需要一个已有的工作目录")

    plugins = [file_tools]
    if not (args.read_only or args.no_command):
        plugins.append(command_tool)
    # 一次启动固定使用一组配置，避免跨服务商发送旧对话。注入模拟模型时不读配置。
    if model is None:
        model = partial(chat, config=load_config())
    env = LocalEnvironment(args.workspace)
    services = assemble(env, model, plugins)
    serve(services, read_only=args.read_only, port=args.port)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as exc:
        sys.exit(safe(f"启动失败：{exc}"))
    except KeyboardInterrupt:
        sys.exit("操作已中断")
