"""一个服务进程一段对话。浏览器只提交任务和决定，不直接分发工具。"""

from collections import deque
from secrets import token_urlsafe
from threading import Condition, Event, Thread

from core.agent import run
from core.session import Session
from webui.presentation import safe, summary, tool_label


READ_ONLY_TOOLS = {"list_dir", "read_file"}


def check_read_only(name, args):
    if name not in READ_ONLY_TOOLS:
        return f"只读模式禁止 {name}"


class Conflict(Exception):
    """任务或审批状态已变化。"""


class WebSession:
    def __init__(self, services, read_only):
        self.services = services
        self.history = Session()
        self.entries = deque(maxlen=200)
        self.condition = Condition()
        self.cancelled = Event()
        self.version = 0
        self.conversation = token_urlsafe(9)
        self.task = self.review = self.active = None
        self.approval_mode = "ask"
        self.phase = ""
        self.closed = False
        self.workspace = safe(services.env.root.name or ".")
        self.read_only = read_only
        if read_only:
            services.hooks.before_tool.append(check_read_only)
        self.tools = [s["function"] for s in services.registry.schemas()
                      if not read_only or s["function"]["name"] in READ_ONLY_TOOLS]

        services.env.confirm = self.confirm
        services.events.on("model_started", self.model_started)
        services.events.on("tool_started", self.tool_started)
        services.events.on("tool_finished", self.tool_finished)

    def changed(self):
        self.version += 1
        self.condition.notify_all()

    def snapshot(self, version=None):
        # 长轮询等待真实事件。等待期间释放锁，审批和取消可随时进入。
        with self.condition:
            if version == self.version:
                self.condition.wait_for(lambda: version != self.version or self.closed, timeout=12)
            if version == self.version:
                return {"version": self.version}
            return dict(version=self.version, conversation=self.conversation,
                        workspace=self.workspace, readOnly=self.read_only,
                        tools=self.tools, entries=list(self.entries), task=self.task,
                        phase=self.phase, review=self.review, approvalMode=self.approval_mode,
                        stopping=bool(self.task and self.cancelled.is_set()))

    def start(self, text, approval_mode="ask", conversation=None):
        with self.condition:
            if self.closed or self.task:
                raise Conflict("已有任务正在运行")
            if approval_mode not in ("ask", "auto"):
                raise ValueError("审批模式无效")
            if self.read_only and approval_mode == "auto":
                raise Conflict("只读模式下无法开启自动批准")
            if approval_mode == "auto" and conversation != self.conversation:
                raise Conflict("对话已更新，请重新选择审批模式后再发送")
            # 模式随本次任务提交，其他标签页无法改变运行中任务的授权。
            self.approval_mode = approval_mode
            self.task = token_urlsafe(12)
            self.cancelled.clear()
            self.phase = "正在准备"
            self.entries.append(dict(kind="user", text=safe(text)))
            self.changed()
            Thread(target=self.execute, args=(text,), daemon=True).start()

    def execute(self, text):
        try:
            answer = run(text, self.services, self.history, cancelled=self.cancelled.is_set)
            entry = dict(kind="answer", text=safe(answer.replace("\r\n", "\n")))
        except (RuntimeError, OSError) as exc:
            entry = dict(kind="error", text=safe(str(exc)))
        except Exception as exc:
            entry = dict(kind="error", text=f"任务异常（{type(exc).__name__}）")
        with self.condition:
            if self.active:
                self.entries[-1] = dict(self.active, status="failed", brief="未获得工具结果")
            self.entries.append(entry)
            self.active = self.task = self.review = None
            self.approval_mode = "ask"
            self.phase = ""
            self.changed()

    def model_started(self, step):
        with self.condition:
            self.phase = f"第 {step} 轮 · 正在请求模型"
            self.changed()

    def tool_started(self, **event):
        with self.condition:
            self.active = dict(kind="tool", id=token_urlsafe(9), label=tool_label(**event),
                               status="running", brief="执行中")
            self.entries.append(self.active)
            self.phase = "正在调用工具"
            self.changed()

    def tool_finished(self, step, index, name, status, output, error):
        with self.condition:
            # 参数解析失败时没有开始事件，也要显示这一条失败回执。
            item = self.active or dict(kind="tool", id=token_urlsafe(9),
                                       label=tool_label(step, index, name))
            if self.active:
                self.entries.pop()
            self.active = None
            brief = summary(name, status, output, error)
            if error == "InterruptedError" and self.cancelled.is_set():
                status, brief = "stopped", "任务已停止，未执行"
            if output.endswith("\n[结果已截断]"):
                brief += " · 已截断"
            self.entries.append(dict(item, status=status, brief=brief,
                                     output=safe(output.replace("\r\n", "\n")) or "（空结果）"))
            self.phase = "正在处理工具结果"
            self.changed()

    def confirm(self, action, preview):
        with self.condition:
            if self.closed or self.cancelled.is_set():
                raise InterruptedError("任务已停止")
            if self.read_only or not self.task or not self.active:
                raise PermissionError("当前状态不允许写入或执行命令")
            if self.approval_mode == "auto":
                # 仅在工具实际请求审批时标记，执行结果仍由 tool_finished 更新。
                self.active = dict(self.active, autoApproved=True)
                self.entries[-1] = self.active
                self.changed()
                return True
            self.allowed = None
            self.review = dict(id=token_urlsafe(18), action=action, preview=preview)
            self.changed()
            # 未选择就继续等待。停止任务或关闭服务不等于用户点击了拒绝。
            self.condition.wait_for(lambda: self.review is None)
            if self.cancelled.is_set():
                raise InterruptedError("审批期间任务已停止")
            return self.allowed

    def decide(self, review_id, allow):
        with self.condition:
            if type(allow) is not bool:
                raise ValueError("必须明确允许或拒绝")
            if not self.review or self.review["id"] != review_id:
                raise Conflict("该审批已失效")
            self.allowed = allow
            self.review = None
            self.changed()

    def stop(self, task_id):
        with self.condition:
            if not self.task or task_id != self.task:
                raise Conflict("该任务已结束")
            self.cancelled.set()
            self.review = None
            self.changed()

    def clear(self):
        with self.condition:
            if self.task:
                raise Conflict("请先停止当前任务")
            self.history.clear()
            self.entries.clear()
            self.conversation = token_urlsafe(9)
            self.changed()

    def close(self):
        with self.condition:
            self.closed = True
            self.cancelled.set()
            self.review = None
            self.changed()
