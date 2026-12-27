"""把 Agent 的消息与工具格式转换为 OpenAI Responses 和 Claude Messages。"""

import json


def responses_body(messages, tools, config):
    items = []
    for msg in messages:
        if msg["role"] == "tool":
            items.append({"type": "function_call_output", "call_id": msg["tool_call_id"],
                          "output": msg["content"]})
        elif msg["role"] == "assistant" and isinstance(msg["content"], list):
            # 完整回传上一轮 output，包括推理项与消息的 phase。
            items.extend(msg["content"])
        else:
            items.append(msg)
    body = {"model": config.model, "store": False, "input": items,
            "include": ["reasoning.encrypted_content"],
            "tools": [{"type": "function", **t["function"], "strict": False} for t in tools]}
    if config.reasoning_effort is not None:
        body["reasoning"] = {"effort": config.reasoning_effort}
    return body


def messages_body(messages, tools, config):
    history = []
    body = {"model": config.model, "max_tokens": 16384, "messages": history, "tools": []}
    if config.reasoning_effort is not None:
        body["output_config"] = {"effort": config.reasoning_effort}
    for tool in tools:
        fn = tool["function"]
        body["tools"].append({"name": fn["name"], "description": fn["description"],
                              "input_schema": fn["parameters"]})
    for msg in messages:
        if msg["role"] == "system":
            body["system"] = msg["content"]
        elif msg["role"] == "tool":
            # 同一批 tool_use 必须紧跟一条包含全部 tool_result 的 user 消息。
            if history[-1]["role"] == "assistant":
                history.append({"role": "user", "content": []})
            history[-1]["content"].append({
                "type": "tool_result", "tool_use_id": msg["tool_call_id"],
                "content": msg["content"], "is_error": msg.get("is_error", False),
            })
        else:
            history.append(msg)
    return body


def _call(call_id, name, arguments):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


def _reply(blocks, texts, calls):
    # 签名和推理块仅用于回传，网页只显示最终文字。
    return {"role": "assistant", "content": "\n".join(texts), "tool_calls": calls, "_native": blocks}


def responses_reply(data):
    if data["status"] != "completed":
        raise RuntimeError("OpenAI 回复未完成，未执行本轮工具")
    blocks, texts, calls = data["output"], [], []
    for item in blocks:
        if item["type"] == "function_call":
            if item.get("status", "completed") != "completed":
                raise RuntimeError("OpenAI 工具请求未完成")
            calls.append(_call(item["call_id"], item["name"], item["arguments"]))
        elif item["type"] == "message" and item.get("phase") != "commentary":
            for part in item["content"]:
                if part["type"] == "output_text":
                    texts.append(part["text"])
                elif part["type"] == "refusal":
                    texts.append(part["refusal"])
    return _reply(blocks, texts, calls)


def messages_reply(data):
    stop = data["stop_reason"]
    if stop not in ("end_turn", "tool_use"):
        raise RuntimeError("Claude 回复未正常完成，未执行本轮工具")
    blocks, texts, calls = data["content"], [], []
    for item in blocks:
        if item["type"] == "tool_use":
            if not isinstance(item["input"], dict):
                raise RuntimeError("Claude 工具参数必须是对象")
            args = json.dumps(item["input"], ensure_ascii=False)
            calls.append(_call(item["id"], item["name"], args))
        elif item["type"] == "text":
            texts.append(item["text"])
    if bool(calls) != (stop == "tool_use"):
        raise RuntimeError("Claude 工具请求与结束状态不一致")
    return _reply(blocks, texts, calls)
