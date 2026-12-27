"""事件告诉观察者发生了什么，钩子决定接下来能不能执行。"""


class EventBus:
    def __init__(self):
        self._listeners = {}

    def on(self, event, listener):
        self._listeners.setdefault(event, []).append(listener)

    def emit(self, event, **data):
        for listener in self._listeners.get(event, []):
            listener(**data)  # 只通知，忽略返回值。


class Hooks:
    def __init__(self):
        self.before_tool = []

    def check(self, name, args):
        for hook in self.before_tool:
            reason = hook(name, args)
            if reason:
                raise PermissionError(reason)  # 首个拒绝即停止，不再调用工具。
