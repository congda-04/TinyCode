"""启动时组装服务并加载插件，交互会话中的各次任务共用这套服务。"""

from collections.abc import Callable
from dataclasses import dataclass, field

from core.events import EventBus, Hooks
from tools.environment import Environment
from tools.registry import ToolRegistry


@dataclass
class Services:
    env: Environment
    chat: Callable[[list, list], dict]
    registry: ToolRegistry = field(default_factory=ToolRegistry)
    events: EventBus = field(default_factory=EventBus)
    hooks: Hooks = field(default_factory=Hooks)


Plugin = Callable[[Services], None]


def assemble(env: Environment, chat: Callable, plugins: list[Plugin]) -> Services:
    services = Services(env, chat)
    for install in plugins:
        install(services)
    return services
