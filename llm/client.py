"""调用兼容 OpenAI Chat Completions 的接口，向 Agent 返回一条 assistant 消息。"""

from http.client import HTTPException
import json
import urllib.error
import urllib.request

from llm.config import ModelConfig


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # 请求携带密钥、会话和工具结果，不转发到配置之外的地址。
    def redirect_request(self, *args):
        return None


def chat(messages, tools, *, config: ModelConfig):
    body = {"model": config.model, "messages": messages, "tools": tools}
    if config.thinking is not None:
        body["thinking"] = {"type": config.thinking}
    key = config.key()
    try:
        request = urllib.request.Request(
            config.api_url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        if key:
            request.add_unredirected_header("Authorization", f"Bearer {key}")
        opener = urllib.request.build_opener(NoRedirect)
        with opener.open(request, timeout=config.timeout) as response:
            choice = json.load(response)["choices"][0]
    except urllib.error.HTTPError as exc:
        exc.close()
        if 300 <= exc.code < 400:
            raise RuntimeError("模型接口返回重定向，请在 api_url 中填写最终地址") from None
        raise RuntimeError(f"模型接口 HTTP {exc.code}，请检查地址、模型、密钥与额度") from None
    except (OSError, HTTPException):
        raise RuntimeError("无法连接模型接口或请求超时，请检查地址和网络") from None
    except (KeyError, IndexError, TypeError, ValueError, RecursionError):
        raise RuntimeError("无法解析模型响应，请确认接口兼容 Chat Completions") from None
    if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
        raise RuntimeError("模型响应缺少消息")
    if choice.get("finish_reason") not in ("stop", "tool_calls"):
        raise RuntimeError("模型回复未完成，请检查输出长度与接口限制")
    # 整批先校验，避免工具执行后才发现无法回传结果。
    reply = choice["message"]
    calls = reply.get("tool_calls", [])
    if calls is None:
        calls = []
    if not isinstance(calls, list) or (choice["finish_reason"] == "tool_calls" and not calls):
        raise RuntimeError("模型工具请求格式错误")
    for call in calls:
        if not isinstance(call, dict) or not isinstance(call.get("id"), str) or not call["id"]:
            raise RuntimeError("工具请求缺少调用 ID")
        fn = call.get("function")
        if (not isinstance(fn, dict) or not isinstance(fn.get("name"), str)
                or not fn["name"] or not isinstance(fn.get("arguments"), str)):
            raise RuntimeError("工具请求缺少函数名或 JSON 参数")
    return reply
