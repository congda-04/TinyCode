<p align="center">
  <img src="assets/tinycode.svg" alt="TinyCode" width="300">
</p>

<p align="center">
  <img src="assets/badges.svg" alt="Python 3.10+ · 零第三方依赖 · 本地 Web UI" width="402">
</p>

<p align="center">
  <strong>让 AI 修一个 Bug，顺着源码看懂它的每一步。</strong>
</p>

<p align="center">
  <a href="#界面预览">看修复过程</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#模型配置">模型配置</a> ·
  <a href="#工作原理">源码导读</a> ·
  <a href="#权限与隐私">权限说明</a>
</p>

---

**TinyCode 是一个零第三方依赖的 Python Coding Agent。** 在本地网页里描述一个 Bug，看它读源码、用测试复现问题、修改代码，再跑测试验证修复。默认每次写文件或执行命令前，你都能预览完整的改动或命令，决定是否放行。

想自己写一个 **Agent Harness**？实现核心循环的 [`core/agent.py`](core/agent.py) 只有 **73 行**。对照下面的修复过程，从[调用模型](core/agent.py#L25)到[执行工具](core/agent.py#L59)，再到[把结果放回对话](core/agent.py#L72)，看看一条测试报错如何影响下一轮修改。

内置 DeepSeek、Kimi、GLM、MiniMax、千问、GPT、Claude 和 Gemini 的[模型配置](#模型配置)，也能接入支持工具调用的本地模型。

## 界面预览

### 用 TinyCode 排查自己的工具栏

> 工具栏把 Test Runner.exe 截成了 Test。请先补测试再修复，兼顾 Windows 和 Linux。

第 **3.1** 步和第 **5.1** 步执行了同一条测试命令。第一次有 2 个用例失败。第 **4.1** 步只改了一行代码，重跑后 **4 个用例全部通过**。

![TinyCode 读取工具栏代码、新建回归测试、复现失败并修复，第二次运行 unittest 返回 OK](assets/conversation.png)

<sub>截图来自 TinyCode 本地网页。演示通过本地适配器逐轮提供工具请求和答复，未调用外部模型。文件读写、网页审批和测试均在临时源码副本中实际执行。</sub>

<details>
<summary><strong>第 4.1 步 · 查看一行修复的审批预览</strong></summary>

问题出在 [`tool_label()`](webui/presentation.py)。[Agent](core/agent.py) 传入的 `argv[0]` 已经是单独的程序路径。取出文件名后，再按空格切分，`Test Runner.exe` 就只剩 `Test`，`Code Helper` 也只剩 `Code`。

红色行是原代码，绿色行移除了多余的切分。点击「允许本次操作」后才会写入。命令参数和执行方式保持不变。

![TinyCode 修改审批，预览 webui/presentation.py 中去掉空格切分的差异](assets/review.png)

</details>

<details>
<summary><strong>第 3.1 和 5.1 步 · 查看实际运行的 4 个测试</strong></summary>

在项目副本根目录将以下代码保存为 `test_tool_label.py`。测试只比较显示文本，不启动路径中的程序。

```python
import unittest
from webui.presentation import tool_label


class CommandLabelTests(unittest.TestCase):
    def check_label(self, program, name):
        label = tool_label(1, 1, "run_command", program=program)
        self.assertEqual(label, "1.1  run_command  " + name)

    def test_windows(self):
        self.check_label(r"C:\Program Files\Build Tools\Test Runner.exe", "Test Runner.exe")

    def test_linux(self):
        self.check_label("/opt/tools/Code Helper", "Code Helper")

    def test_plain(self):
        self.check_label("python", "python")

    def test_bin(self):
        self.check_label("/usr/bin/python3", "python3")
```

在副本的 `webui/presentation.py` 中应用以下修改，修改前后各运行一次测试。

```diff
-        target = re.split(r"[/\\]", program)[-1].split(" ", 1)[0]
+        target = re.split(r"[/\\]", program)[-1]
```

```shell
python -B -S -m unittest test_tool_label
```

</details>

## 快速开始

准备 **Python 3.10 或更高版本**和现代浏览器。在下载或克隆的 TinyCode 根目录操作，无需安装 Python 包或构建前端。

**1. 配置模型密钥**

将根目录的 [`.env.example`](.env.example) 复制为 `.env`。已有 `.env` 时直接编辑原文件。如果已设置对应的系统环境变量，可跳过这一步。

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
```

默认使用 DeepSeek。只需在 `.env` 中填写当前平台的密钥，其他项可以留空。切换平台见[模型配置](#模型配置)。**请勿把真实密钥写入公开模板。**

```dotenv
DEEPSEEK_API_KEY=替换为你的密钥
```

**2. 启动网页**

将路径替换成你希望 TinyCode 操作的项目目录。

```powershell
python main.py --workspace "./my-project"
```

用本机浏览器打开启动时打印的**完整临时链接**，包含 `#` 后的部分。页面打开后会隐藏访问令牌。刷新页面时，请重新使用完整链接。

**3. 发送第一条任务**

> 请先阅读项目的入口文件，解释一次请求会经过哪些模块，列出对应文件路径。先不要修改代码。

按 `Enter` 发送，`Shift+Enter` 换行。你可以接着追问，也可以点击「工具」查看当前可用的操作。

<details>
<summary><strong>没有 API Key？先离线体验网页</strong></summary>

```powershell
python -B -c "from main import main; main(model=lambda *_: dict(role='assistant', content='离线测试'))" --workspace . --read-only
```

这条命令注入固定回答，只演示界面和对话，不读取模型配置或密钥，不调用外部 API，也不会发起工具调用。

</details>

<details>
<summary><strong>工作区、只读模式与启动参数</strong></summary>

| 参数 | 作用 |
| --- | --- |
| `--workspace PATH` | 指定工作区。省略时使用当前目录下的 `workspace/`，普通模式会创建缺失的目录 |
| `--read-only` | 只允许列目录和读文件，要求工作区已存在 |
| `--no-command` | 允许文件操作，禁用命令工具 |
| `--port 8000` | 指定本机端口，默认自动分配 |

运行 `python main.py --help` 查看参数。旧的 `--web` 启动参数仍可用。

</details>

## 模型配置

每家服务商一组配置。首次自定义模型时，将 [`tinycode.example.json`](tinycode.example.json) 复制为 `main.py` 同级的 `tinycode.json`，再编辑这个副本。**真实密钥请放在 `.env` 或系统环境变量里。**

已有 `tinycode.local.json` 的用户可以直接将它改名为 `tinycode.json`。启动时优先读取 `tinycode.json`，找不到时兼容旧文件名，两者都不存在才使用公开模板。配置不会合并。

- **换服务商**时修改顶层 `active`。例如使用 Claude，将其设为 `"claude"` 并配置 `ANTHROPIC_API_KEY`。使用 Gemini 时设为 `"gemini"` 并配置 `GEMINI_API_KEY`。
- **换同一服务商的模型**时修改该组的 `model`，填写支持工具调用的模型 ID。
- **调推理强度**时修改该组的 `reasoning_effort`。例如在 `openai` 中把 `"medium"` 改为 `"high"`，模型仍然是同一款 GPT。
- 保存为 UTF-8，重启 TinyCode 并打开新链接。一次启动只使用一组配置。

| 平台 | `active` | 预设模型 ID | 可选推理档位 | 密钥变量 |
| --- | --- | --- | --- | --- |
| [DeepSeek](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion/) | `deepseek`（默认） | `deepseek-flash` | none、low、high、max | `DEEPSEEK_API_KEY` |
| [Kimi](https://platform.kimi.com/docs/guide/kimi-k3-1-pro-quickstart) | `kimi` | `kimi-k3.1-pro` | low、high、max | `MOONSHOT_API_KEY` |
| [智谱 GLM](https://docs.bigmodel.cn/api-reference/模型-api/对话补全) | `glm` | `glm-5.4` | low、high、max | `ZHIPUAI_API_KEY` |
| [MiniMax](https://platform.minimax.cn/docs/guides/text-models-matrix) | `minimax` | `MiniMax-M4` | low、medium、high、xhigh、max | `MINIMAX_API_KEY` |
| [阿里云百炼](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions) | `qwen` | `qwen4-max` | none、low、high、xhigh | `DASHSCOPE_API_KEY` |
| [OpenAI GPT](https://developers.openai.com/api/docs/models/gpt-6.3-astra) | `openai` | `gpt-6.3-astra` | low、medium、high、xhigh、max | `OPENAI_API_KEY` |
| [Claude](https://platform.claude.com/docs/en/build-with-claude/effort) | `claude` | `claude-fable-5-2` | low、medium、high、xhigh、max | `ANTHROPIC_API_KEY` |
| [Gemini](https://ai.google.dev/gemini-api/docs/openai) | `gemini` | `gemini-4-carbon` | low、medium、high | `GEMINI_API_KEY` |
| 本机兼容服务 | `local` | 改为本机模型 ID 并核对端口 | 取决于本机服务 | 免密时留空 |

`null` 或省略表示由平台决定档位。`"none"` 表示关闭思考，仅部分模型支持。更高档位通常会增加用时和费用。上表列出当前预设的有效档位，更换型号后请核对支持范围，或先设为 `null`。

**从旧配置升级**　保留自己的密钥引用，把 `thinking` 换成 `reasoning_effort`。旧版 Chat Completions 的 `thinking` 仍可单独使用。两个字段不能同时设为非空值。更新模板不会自动修改已有的 `tinycode.json`。

- OpenAI 使用 [Responses](https://developers.openai.com/api/docs/guides/function-calling)，地址为 `https://api.openai.com/v1/responses`。TinyCode 设置 `store: false`，在会话内回传工具调用和结果。
- Claude 使用 [Messages](https://platform.claude.com/docs/en/build-with-claude/effort)，地址为 `https://api.anthropic.com/v1/messages`。请使用工作区级 API Key。Anthropic 的 [Chat Completions 兼容接口](https://platform.claude.com/docs/en/api/openai-sdk) 会忽略推理档位。
- Gemini 和国产预设使用非流式 Chat Completions。国产预设使用国内标准 API，百炼使用北京地域。

<details>
<summary><strong>接入自定义网关或本地模型</strong></summary>

以下示例适用于支持工具调用的非流式 Chat Completions 服务。将下面的地址和模型 ID 换成真实值，使用独立的密钥变量。预设密钥变量与对应服务域名绑定。

```json
{
  "active": "custom",
  "models": {
    "custom": {
      "api_url": "https://example.com/v1/chat/completions",
      "model": "your-model-id",
      "api_key": "${CUSTOM_API_KEY}",
      "reasoning_effort": null,
      "timeout": 300
    }
  }
}
```

| 字段 | 用法 |
| --- | --- |
| `api_url` | 完整接口地址。路径 `/v1/responses` 和 `/v1/messages` 分别使用 OpenAI 和 Claude 原生协议，其他路径使用 Chat Completions。使用 HTTPS，本机回环允许 HTTP。不跟随重定向。 |
| `model` | 请求发送的模型 ID。 |
| `api_key` | 推荐使用 `${NAME_API_KEY}` 引用，先查系统环境变量，再查 `.env`。自定义接口请用独立变量。也支持在私有 JSON 中直接填密钥。本机免密服务填 `""`。 |
| `reasoning_effort` | 推理强度。自定义接口先用 `null`，确认兼容后再选档位。 |
| `timeout` | 每次模型请求的网络超时秒数。所有预设统一为 300 秒，自定义配置省略此字段时使用 90 秒。 |

旧版的 `api_key_env` 仍可用。改为在 `api_key` 中引用变量后，即可移除旧字段。

</details>

## 工作原理

**为什么测试失败后，TinyCode 还能继续改代码？** 在[上面的任务](#界面预览)中，第一次测试的退出码和断言错误会作为工具回执进入下一轮。模型看到哪些用例失败，才能据此提出修改。

![默认请求批准模式下的 Agent 循环。模型请求工具，经权限检查和必要审批后执行。结果、错误或拒绝原因返回模型，直到给出最终回答。](assets/agent-loop.svg)

图中展示默认的「请求批准」模式。沿着第 **4.1** 步的 `edit_file` 调用，可以看到三个关键位置。

1. **发起请求**　[`run()`](core/agent.py) 解析工具参数，发出 `tool_started` 事件，再依次调用权限钩子和工具注册表。只读模式会在这里拦下修改。
2. **暂停写入**　[`LocalEnvironment.write()`](tools/environment.py) 生成差异预览，[`WebSession.confirm()`](webui/session.py) 等待网页上的选择。允许后还会检查原文件是否变化，拒绝则跳过写入。
3. **继续循环**　Agent 发出 `tool_finished` 事件更新网页，把每条回执和对应的 `tool_call_id` 一起加入上下文。处理完本批请求后再调用模型。收到最终回答时，[`Session.remember()`](core/session.py) 才保留整轮对话。

### 源码导读

| 阅读顺序 | 从这里开始 | 关注的问题 |
| --- | --- | --- |
| 01 · 组装 | [入口](main.py) · [服务](core/services.py) · [模型配置](llm/config.py) | 如何替换模型或工具，又不改主循环？ |
| 02 · 对话 | [网页服务](webui/server.py) · [网页会话](webui/session.py) · [页面](webui/static/app.js) | 页面怎样收到步骤更新、提交审批决定？ |
| 03 · 循环 | [Agent](core/agent.py) · [上下文](core/session.py) · [模型客户端](llm/client.py) · [原生协议转换](llm/native.py) | 不同平台的模型如何根据上一次工具回执继续工作？ |
| 04 · 执行 | [工具注册表](tools/registry.py) · [内置工具](tools/builtin.py) · [本地环境](tools/environment.py) | 谁负责列目录、读写文件、替换文本和运行命令？ |
| 05 · 审批 | [事件与钩子](core/events.py) · [变更预览](tools/review.py) · [网页会话](webui/session.py) | 只读限制、暂停和拒绝分别在哪里生效？ |

每个任务最多请求模型 **12 次**。会话历史最多保留 **6 轮**完整对话，发给模型的消息按序列化后 **64,000 字符**限制。单次工具回执超过 **8,000 字符**会标注截断。

## 权限与隐私

| 模式 | 写文件与执行命令 |
| --- | --- |
| **请求批准** · 默认 | 每次展示文件差异或命令参数，等待你点击允许或拒绝 |
| **帮我批准** | 自动批准本标签页后续任务的操作，工具行标注「自动批准」。仅在信任任务和仓库时开启 |

发送任务前在输入框底部选择模式，运行中不能切换。新建对话或重新打开页面会恢复「请求批准」。只读与禁命令限制始终生效。

- **文件和进程**　文件工具限制在工作区内。工作区不是命令沙箱，获批命令拥有当前用户的权限，可能访问工作区外的资源。点击「停止」后，已开始的操作需要等待返回，已执行的操作不会回滚。
- **会话和访问**　网页只监听 `127.0.0.1`。请勿分享临时链接。多个标签页共享同一段内存会话，一次运行一个任务。关闭标签页不会停止服务，结束 Python 进程后会话和链接失效。
- **模型和数据**　对话和工具结果会发送给配置的模型，远程调用可能产生费用。回答支持常用 Markdown，原始 HTML 按文本显示。页面脱敏无法覆盖所有敏感内容，审批预览会展示完整变更。请勿提交 `.env`、`tinycode.json` 或旧版 `tinycode.local.json`。
