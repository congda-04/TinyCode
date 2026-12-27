"""从 TinyCode 根目录选取一组模型配置，不读取目标工作区提供的配置。"""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shlex
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
KEY_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*_API_KEY")
# 预设的密钥变量只允许发往对应平台。自定义网关使用独立变量。
OFFICIAL_HOSTS = {
    "DEEPSEEK_API_KEY": "api.deepseek.com",
    "MOONSHOT_API_KEY": "api.moonshot.cn",
    "ZHIPUAI_API_KEY": "open.bigmodel.cn",
    "MINIMAX_API_KEY": "api.minimax.cn",
    "DASHSCOPE_API_KEY": "dashscope.aliyuncs.com",
    "OPENAI_API_KEY": "api.openai.com",
}


@dataclass(frozen=True)
class ModelConfig:
    api_url: str = field(repr=False)
    model: str
    api_key: str = field(repr=False)
    thinking: str | None
    timeout: int

    def key(self):
        # 仅在真正调用模型时查找当前配置指定的密钥。
        key = self.api_key
        if key.startswith("${"):
            variable = key[2:-1]
            key = os.getenv(variable, "").strip() or _dotenv(variable)
            if not key:
                raise RuntimeError("未找到模型密钥，请检查 api_key 引用的环境变量或 .env")
        if key and (not key.isascii() or not key.isprintable() or " " in key):
            raise RuntimeError("API Key 格式无效，请检查空格或特殊字符")
        return key


def _dotenv(variable):
    try:
        for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
            name, sep, raw = line.strip().removeprefix("export ").partition("=")
            if sep and name.strip() == variable:
                values = shlex.split(raw, comments=True)
                if len(values) > 1:
                    raise ValueError
                return values[0].strip() if values else ""
    except FileNotFoundError:
        return ""
    except (OSError, ValueError):
        raise RuntimeError("无法读取 TinyCode 根目录的 .env，请检查权限、编码和引号") from None
    return ""


def _profile():
    try:
        try:
            text = (ROOT / "tinycode.local.json").read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            text = (ROOT / "tinycode.example.json").read_text(encoding="utf-8-sig")
        config = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"模型配置 JSON 格式错误，第 {exc.lineno} 行第 {exc.colno} 列") from None
    except (OSError, ValueError, RecursionError):
        raise RuntimeError("无法读取模型配置，请检查 TinyCode 根目录中的配置文件和 UTF-8 编码") from None
    if not isinstance(config, dict) or not isinstance(config.get("models"), dict):
        raise RuntimeError("模型配置需要 models 对象")
    active = config.get("active")
    if not isinstance(active, str) or not active.strip() or not isinstance(config["models"].get(active), dict):
        raise RuntimeError("请将 active 设为 models 中已有的配置名")
    return config["models"][active]


def load_config():
    profile = _profile()

    def string(name):
        value = profile.get(name, "")
        if not isinstance(value, str):
            raise RuntimeError(f"模型配置中的 {name} 必须是字符串")
        return value.strip()

    url, model = string("api_url"), string("model")
    if not model:
        raise RuntimeError("请在当前模型配置中填写 model")

    # 兼容旧版密钥配置，加载时统一为 api_key 中的变量引用。
    key, legacy_env = string("api_key"), string("api_key_env")
    if not key and legacy_env:
        key = "${" + legacy_env + "}"
    key_env = ""
    if "${" in key or key.startswith("$"):
        if not (key.startswith("${") and key.endswith("}") and KEY_NAME.fullmatch(key[2:-1])):
            raise RuntimeError("api_key 请填写密钥或完整的 ${NAME_API_KEY} 引用")
        key_env = key[2:-1]
        if legacy_env and legacy_env != key_env:
            raise RuntimeError("api_key 与 api_key_env 指向了不同变量，请只保留 api_key")

    try:
        endpoint = urlsplit(url)
        local = endpoint.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not endpoint.hostname or endpoint.username is not None or endpoint.port == 0
                or not url.isascii() or re.search(r"[\s\\?#]", url)
                or not (endpoint.scheme == "https" or (local and endpoint.scheme == "http"))):
            raise ValueError
    except ValueError:
        raise RuntimeError("api_url 需为完整 HTTPS 接口地址，本机回环可用 HTTP。请勿包含凭据、查询参数或片段") from None
    if not local and not key:
        raise RuntimeError("远程模型需要填写 api_key 或引用密钥变量")
    # Windows 环境变量名不区分大小写。
    host = OFFICIAL_HOSTS.get(key_env.upper())
    if host and endpoint.hostname != host:
        raise RuntimeError("自定义接口请使用独立的 api_key，不能沿用官方接口的密钥变量")

    timeout, thinking = profile.get("timeout", 90), profile.get("thinking")
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise RuntimeError("timeout 必须是 1 到 3600 之间的整数秒数")
    if thinking not in (None, "disabled", "enabled"):
        raise RuntimeError("thinking 仅支持 disabled、enabled 或省略")
    return ModelConfig(url, model, key, thinking, timeout)
