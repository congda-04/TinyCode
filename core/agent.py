"""一个用户任务内可以有多次模型请求，只有拿到最终回答才提交会话。"""

import json

from core.services import Services
from core.session import Session


MAX_STEPS = 12


def run(task, services: Services, session=None, *, cancelled=None):
    # 在同步操作之间停止。已开始的请求、命令和文件写入需要先返回。
    def check_cancelled():
        if cancelled and cancelled():
            raise InterruptedError("任务已中断，已执行的操作不会回滚。")

    if session is None:
        session = Session()
    turn = [{"role": "user", "content": task}]
    for step in range(1, MAX_STEPS + 1):
        check_cancelled()
        messages = session.messages(turn)
        services.events.emit("model_started", step=step)
        reply = services.chat(messages, services.registry.schemas())
        check_cancelled()
        # 原生响应块已包含文本和工具参数，转换后的副本只用于本次执行。
        if "_native" in reply:
            turn.append({"role": "assistant", "content": reply["_native"]})
        else:
            turn.append(reply)
        calls = reply.get("tool_calls")
        if not calls:
            answer = reply.get("content")
            if not isinstance(answer, str) or not answer.strip():
                raise RuntimeError("模型没有返回回答或工具请求")
            session.remember(turn)
            return answer

        # 先验证整批请求的关联 ID，再执行可能产生副作用的工具。
        ids = [c["id"] for c in calls]
        if len(set(ids)) != len(ids):
            raise RuntimeError("同一轮的工具调用 ID 重复")
        for index, call in enumerate(calls, 1):
            check_cancelled()
            fn = call["function"]
            name = fn["name"]
            status = "success"
            error = None
            try:
                args = json.loads(fn["arguments"])
                if not isinstance(args, dict):
                    raise ValueError("工具参数必须是 JSON 对象")
                argv = args.get("argv")
                program = argv[0] if isinstance(argv, list) and argv else None
                services.events.emit("tool_started", step=step, index=index, name=name,
                                     path=args.get("path"), program=program)
                services.hooks.check(name, args)
                output = services.registry.call(name, args)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                status = "denied" if isinstance(exc, PermissionError) else "failed"
                error = type(exc).__name__
                output = f"错误：{name} · {exc}"
            if len(output) > 8000:
                output = output[:8000] + "\n[结果已截断]"
            services.events.emit("tool_finished", step=step, index=index, name=name,
                                 status=status, output=output, error=error)
            check_cancelled()
            result = {"role": "tool", "tool_call_id": call["id"], "content": output}
            if status != "success":
                result["is_error"] = True
            turn.append(result)
    raise RuntimeError(f"已达 {MAX_STEPS} 轮上限，任务可能未完成")
