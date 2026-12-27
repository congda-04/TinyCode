"""访问本地工作区，写入文件和执行命令前请求用户确认。"""

import os
from pathlib import Path
import subprocess
import sys
from typing import Protocol

from tools.review import review_change, review_command


class Environment(Protocol):
    def list_dir(self, path: str) -> list[str]: ...
    def read(self, path: str) -> str: ...
    def write(self, path: str, content: str, *, create: bool, expected: str | None = None) -> None: ...
    def run(self, argv: list[str]) -> tuple[int, str]: ...


def private_name(name):
    # 同时保护 TinyCode 自身的模型配置，即使它也在所选工作区内。
    name = name.partition(":")[0].rstrip(" .").lower()
    return name in {".env", "tinycode.example.json"} or name.startswith(
        (".env.", "tinycode.json", "tinycode.local.json")
    )


class LocalEnvironment:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.confirm = None  # 网页会话绑定审批回调，未绑定时禁止写入和执行命令。

    def _resolve(self, path):
        relative = Path(path)
        if relative.anchor or ".." in relative.parts:
            raise ValueError("请使用工作目录内的相对路径")
        target = (self.root / relative).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError("请使用工作目录内的相对路径")
        if any(private_name(p) for p in (*relative.parts, *target.relative_to(self.root).parts)):
            raise PermissionError("不允许访问环境配置文件")
        return target

    def list_dir(self, path):
        return sorted(p.name for p in self._resolve(path).iterdir() if not private_name(p.name))

    def read(self, path):
        return self._resolve(path).read_bytes().decode("utf-8")

    def write(self, path, content, *, create, expected=None):
        target = self._resolve(path)
        data = content.encode("utf-8")
        if create:
            if target.exists():
                raise FileExistsError(f"{path} 已存在，请先读取再编辑")
            before = ""
        else:
            before = self.read(path)
            if expected != before:
                raise ValueError("文件已变化，请重新读取")
            if before == content:
                raise ValueError("文件内容没有变化")

        review_change(target.relative_to(self.root), before, content, create, self.confirm)
        # 审批期间用户也可能在编辑文件。遇到冲突就放弃本次写入。
        if self._resolve(path) != target:
            raise ValueError("路径已变化，请重新读取")
        if create:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as file:
                file.write(data)
        else:
            if self.read(path) != before:
                raise ValueError("审批期间文件已变化，请重新读取")
            target.write_bytes(data)

    def run(self, argv):
        if argv[0] == "python":
            argv = [sys.executable, *argv[1:]]
        review_command(self.root, argv, self.confirm)
        # 只传入常用运行变量。cwd 仅决定起始目录，无法隔离进程。
        names = ("PATH", "PATHEXT", "SystemRoot", "COMSPEC", "HOME", "USERPROFILE",
                 "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "VIRTUAL_ENV")
        env = {name: os.environ[name] for name in names if name in os.environ}
        try:
            result = subprocess.run(
                argv, cwd=self.root, env=env, timeout=20, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace",
            )
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("命令超过 20 秒") from exc
        return result.returncode, result.stdout
