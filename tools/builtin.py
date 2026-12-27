"""两个独立插件，分别提供文件工具和命令工具。"""

from core.services import Services


TEXT = {"type": "string"}


def file_tools(services: Services):
    env, registry = services.env, services.registry

    def list_dir(path):
        return "\n".join(env.list_dir(path)) or "空目录"

    def read_file(path):
        return env.read(path)

    def write_file(path, content):
        if not isinstance(content, str):
            raise ValueError("content 应为字符串")
        env.write(path, content, create=True)
        return "已新建文件"

    def edit_file(path, old, new):
        text = env.read(path)
        if not isinstance(new, str) or not old or old not in text or text.find(old) != text.rfind(old):
            raise ValueError("old 必须非空且只出现一次，请重新读取并扩大匹配片段")
        env.write(path, text.replace(old, new), create=False, expected=text)
        return "已替换一处"

    registry.register("list_dir", "列出目录内容，根目录用 .", list_dir, path=TEXT)
    registry.register("read_file", "读取 UTF-8 文本", read_file, path=TEXT)
    registry.register("write_file", "新建 UTF-8 文件，拒绝覆盖", write_file, path=TEXT, content=TEXT)
    registry.register("edit_file", "把唯一匹配的非空 old 替换成 new", edit_file,
                      path=TEXT, old=TEXT, new=TEXT)


def command_tool(services: Services):
    env, registry = services.env, services.registry

    def run_command(argv):
        if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv):
            raise ValueError("argv 必须是非空字符串数组")
        code, output = env.run(argv)
        if code:
            raise ValueError(f"命令失败，退出码 {code}\n{output}")
        return f"退出码 {code}\n{output}"

    registry.register("run_command", "直接执行参数数组，如 ['python', 'calc.py']，需要用户确认",
                      run_command, argv={"type": "array", "items": TEXT, "minItems": 1})
