"""网页消息脱敏、工具名称和结果摘要。"""

import re

from tools.review import visible


# 仅用于显示。原始工具回执仍按原协议传给模型。
_SECRET = re.compile(
    r"(?i)-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?(?:-----END [^-]*PRIVATE KEY-----|\Z)"
    r"|(?:\b[\w-]*(?:api[_-]?key|token|password|passwd|secret|authorization|cookie)"
    r"""['"]?\s*[:=]|--(?:key|token|password|secret)\s+|bearer\s+)[^\n]*"""
    r"|(?:sk-|gh[pousr]_|github_pat_|AKIA|xox[baprs]-)[\w-]{8,}"
    r"|://[^/\s]+:[^/\s]+@"
)


def safe(text):
    return visible(_SECRET.sub("[已隐藏]", text))


def tool_label(step, index, name, path=None, program=None):
    target = ""
    if isinstance(path, str):
        target = path
    elif isinstance(program, str):
        target = re.split(r"[/\\]", program)[-1].split(" ", 1)[0]
    label = safe(f"{step}.{index}  {name}  {target}").replace("\n", r"\n").rstrip()
    return label[:100] + ("…" if len(label) > 100 else "")


def summary(name, status, output, error):
    # 不自动显示源码、命令输出、异常正文或写入内容。
    if status == "denied":
        return "权限或审批拒绝，未执行"
    if name == "run_command":
        first, _, body = output.partition("\n")
        code = re.search(r"退出码 (-?\d+)", first)
        if code:
            return f"退出码 {code[1]} · 输出 {len(body)} 字符"
    if status == "failed":
        reason = {"FileNotFoundError": "文件或目录不存在", "FileExistsError": "文件已存在",
                  "TimeoutError": "超时", "JSONDecodeError": "参数格式错误"}.get(error, error)
        return f"{reason} · 点击查看错误"
    if name in ("write_file", "edit_file"):
        return "已新建" if name == "write_file" else "已替换一处"
    return f"{len(output.splitlines())} 行 · {len(output)} 字符"
