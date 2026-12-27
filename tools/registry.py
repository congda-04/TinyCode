"""声明和执行函数共用一个名字，循环只需查询这张表。"""


class ToolRegistry:
    def __init__(self):
        self._tools = {}

    def register(self, name, description, handler, **fields):
        if name in self._tools:
            raise ValueError(f"工具重名：{name}")
        spec = {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {"type": "object", "properties": fields, "required": list(fields)},
            },
        }
        self._tools[name] = (spec, handler)

    def schemas(self):
        return [spec for spec, handler in self._tools.values()]

    def call(self, name, args):
        if name not in self._tools:
            raise ValueError(f"未知工具 {name}")
        _, handler = self._tools[name]
        return handler(**args)
