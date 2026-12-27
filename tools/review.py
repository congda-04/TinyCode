"""生成文件和命令的完整预览，只有明确允许才继续执行。"""

import difflib
import json


def visible(text):
    # 文件、模型和命令输出都可能包含控制字符。
    return "".join(c if c.isprintable() or c == "\n" else repr(c)[1:-1] for c in text)


def require(action, preview, ask):
    if ask is None:
        raise PermissionError("未连接审批界面，无法执行操作")
    decision = ask(action, visible(preview))
    if decision is False:
        raise PermissionError(f"用户拒绝{action}")
    if decision is not True:
        raise PermissionError("未收到有效的审批决定")


def review_change(path, before, after, create, ask):
    action = "新建" if create else "修改"
    label = json.dumps(str(path), ensure_ascii=False)
    lines = [f"{action}文件 {label}"]
    if create and not after:
        lines.append("（空文件）")
    diff = difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile="/dev/null" if create else label, tofile=label,
    )
    for line in diff:
        lines.append(line.removesuffix("\n"))
        if not line.endswith("\n"):
            lines.append(r"\ 末行无换行符")
    require(action + "文件", "\n".join(lines), ask)


def review_command(root, argv, ask):
    preview = (f"工作目录 {root}\n执行参数 {json.dumps(argv, ensure_ascii=False)}\n"
               "命令拥有当前用户的权限，可以访问工作区外的资源。")
    require("执行命令", preview, ask)
