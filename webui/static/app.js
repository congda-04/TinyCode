import {renderMarkdown} from "./markdown.js";

// 访问令牌只放在本页内存，移除地址栏的片段，所有 API 请求均为同源 JSON。
const token = location.hash.slice(1);
history.replaceState(null, "", "/");
// 在已打开的同一标签页中重新粘贴启动链接时，浏览器只触发片段变化。
window.addEventListener("hashchange", () => {
  if (/^#[\w-]{43}$/.test(location.hash)) location.reload();
});
const el = id => document.getElementById(id);
const input = el("input"), review = el("review"), feed = el("conversation");
const info = el("info"), reset = el("confirm-clear");
const approval = el("approval"), menu = el("approval-menu");
let preference = "ask";
let state = {version: -1, entries: [], tools: []};
let ready = false, submitting = false, deciding = false;

async function api(action, body = {}) {
  const response = await fetch("/api/" + action, {
    method: "POST", credentials: "omit", redirect: "error", cache: "no-store",
    headers: {"Content-Type": "application/json", "X-TinyCode": token},
    body: JSON.stringify(body)
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

function node(tag, text, style) {
  const item = document.createElement(tag);
  item.textContent = text;
  if (style) item.className = style;
  return item;
}

function notice(text = "") {
  el("notice").textContent = text;
  el("notice").hidden = !text;
}

function controls() {
  const busy = Boolean(state.task);
  input.disabled = !ready && state.version < 0;
  el("send").hidden = busy;
  el("send").disabled = !ready || submitting || !input.value.trim();
  el("stop").hidden = !busy;
  el("stop").disabled = !ready || state.stopping;
  el("new").disabled = !ready || busy || !state.entries.length;
  el("tools").disabled = !ready;
  approval.disabled = !ready || submitting || busy || state.readOnly;
  if (approval.disabled) toggleMenu(false);
  el("deny").disabled = el("allow").disabled = deciding || !ready;
  document.querySelectorAll("[data-prompt]").forEach(b => b.disabled = !ready);
  el("network").textContent = ready ? "本机已连接" : "未连接";
  el("network").classList.toggle("live", ready);
}

function toggleMenu(open) {
  menu.hidden = !open;
  approval.setAttribute("aria-expanded", String(open));
}

function displayMode() {
  // 运行时显示服务端锁定的模式，空闲时使用本标签页的选择。
  const mode = state.task ? state.approvalMode : preference;
  const commands = state.tools.some(tool => tool.name === "run_command");
  el("mode").textContent = state.readOnly ? "只读模式" : mode === "auto" ? "帮我批准" : "请求批准";
  approval.title = state.readOnly ? "已限制为只读" : state.task ? "任务结束后可切换审批模式" : "选择审批模式";
  approval.classList.toggle("readonly", state.readOnly);
  approval.classList.toggle("auto", mode === "auto");
  el("no-command").hidden = state.readOnly || commands;
  for (const button of menu.querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
  }
  if (!commands) {
    el("ask-hint").textContent = "写入文件前逐次询问，命令已禁用。";
    el("auto-hint").textContent = "本页后续任务自动批准写入，命令仍禁用。";
  }
}

approval.onclick = () => toggleMenu(menu.hidden);
for (const button of menu.querySelectorAll("button")) {
  button.onclick = () => {
    if (approval.disabled || menu.hidden) return;
    preference = button.dataset.mode;
    toggleMenu(false);
    displayMode();
    input.focus();
  };
}
document.addEventListener("click", event => {
  if (!approval.contains(event.target) && !menu.contains(event.target)) toggleMenu(false);
});

function entry(item, pending) {
  if (item.kind === "answer") {
    // 仅排版模型回答，用户输入、工具回执和审批预览仍显示原文。
    const reply = node("div", "", "message answer");
    reply.append(renderMarkdown(item.text));
    return reply;
  }
  if (item.kind !== "tool") return node("div", item.text, "message " + item.kind);
  const labels = {running: "运行中", success: "成功", denied: "拒绝", stopped: "已停止", failed: "失败", pending: "待审批"};
  const status = pending && item.status === "running" ? "pending" : item.status;
  const row = node("details", "", "tool " + status);
  const summary = node("summary", "");
  const brief = status === "pending" ? "等待你的决定" : item.brief;
  summary.append(node("strong", labels[status]), node("code", item.label),
                 node("small", item.autoApproved ? "自动批准 · " + brief : brief));
  row.append(summary);
  if (item.output !== undefined) {
    const output = node("pre", item.output);
    output.tabIndex = 0;
    row.append(output);
  }
  return row;
}

function showReview(next) {
  if (next?.id === state.review?.id) return;
  if (review.open) review.close();
  el("preview").replaceChildren();
  deciding = false;
  if (!next) return;
  info.close();
  reset.close();
  el("review-title").textContent = "允许" + next.action + "？";
  // 预览保留原始行、缩进与参数，不用 HTML 解析器处理任何工具内容。
  const lines = next.preview.split("\n");
  const fragment = document.createDocumentFragment();
  lines.forEach((line, index) => {
    const tone = line.startsWith("+") ? "add" : line.startsWith("-") ? "remove" : "";
    fragment.append(node("span", line + (index < lines.length - 1 ? "\n" : ""), tone));
  });
  el("preview").append(fragment);
  el("preview").scrollTop = 0;
  openDialog(review);
}

function render(next) {
  const initial = state.version < 0;
  const follow = !state.entries.length || feed.scrollHeight - feed.scrollTop - feed.clientHeight < 80;
  const messages = el("messages");
  document.body.classList.toggle("empty", !next.entries.length);
  el("folder-name").textContent = next.workspace;
  el("count").textContent = next.tools.length;
  // 其他标签页可能清空后立即发起任务，轮询未必会看到空消息列表。
  if (next.conversation !== state.conversation) preference = "ask";
  // 仅替换发生变化的记录，保留已展开的详情、滚动位置和键盘焦点。
  next.entries.forEach((item, index) => {
    const old = messages.children[index];
    const changed = JSON.stringify(item) !== JSON.stringify(state.entries[index]);
    if (!old) messages.append(entry(item, next.review));
    else if (changed || (item.status === "running" && next.review?.id !== state.review?.id))
      old.replaceWith(entry(item, next.review));
  });
  while (messages.children.length > next.entries.length) messages.lastChild.remove();
  el("phase").hidden = !next.task;
  el("phase").textContent = next.stopping ? "正在停止，等待当前操作返回…" : next.phase;
  showReview(next.review);
  state = next;
  displayMode();
  controls();
  if (follow) feed.scrollTop = feed.scrollHeight;
  if (initial && !review.open) input.focus();
}

async function watch() {
  if (!/^[\w-]{43}$/.test(token)) {
    controls();
    notice("请使用服务启动时显示的完整临时链接打开页面，刷新后也需要重新打开链接。");
    return;
  }
  while (true) {
    try {
      const next = await api("state", {version: state.version});
      if (!ready) notice();
      ready = true;
      if (next.version > state.version) render(next);
      else controls();
    } catch (error) {
      ready = false;
      controls();
      notice(error instanceof TypeError ? "本机连接已断开，正在重试…" : error.message);
      if (review.open) {
        review.close();
        el("preview").replaceChildren();
      }
      state.version = -1;
      state.review = null;
      await new Promise(resolve => setTimeout(resolve, 2000));
    }
  }
}

async function action(name, params) {
  notice();
  try {
    await api(name, params);
    return true;
  } catch (error) {
    notice(error instanceof TypeError ? "无法确认操作结果，请检查本机连接。" : error.message);
    return false;
  }
}

function openDialog(dialog) {
  dialog.showModal();
  // 初始焦点只落在标题上，避免用户尚未选择就触发某个按钮。
  dialog.querySelector("h2").focus({preventScroll: true});
}
for (const dialog of [review, reset, info]) {
  dialog.addEventListener("cancel", event => event.preventDefault());
}

function showTools() {
  const body = el("info-body");
  body.replaceChildren();
  for (const tool of state.tools) {
    const row = node("div", "");
    row.append(node("b", tool.name), document.createTextNode(tool.description));
    body.append(row);
  }
  body.append(node("p", "对话和工具结果会发给配置的模型。获批的命令拥有当前用户的权限，工作区不是沙箱。"));
  openDialog(info);
}

function resize() {
  input.rows = 2;
  input.rows = Math.max(2, Math.min(7, Math.ceil((input.scrollHeight - 8) / 25)));
  controls();
}

async function sendMessage() {
  const draft = input.value, text = draft.trim();
  if (!ready || !text || submitting || state.task || review.open) return;
  submitting = true;
  controls();
  input.focus();
  const ok = await action("task", {text, approvalMode: preference, conversation: state.conversation});
  submitting = false;
  if (ok && input.value === draft) input.value = "";
  resize();
}

input.addEventListener("input", resize);
input.addEventListener("keydown", event => {
  // 输入法确认候选词和 Shift+Enter 换行都交给浏览器处理。
  if (event.key !== "Enter" || event.isComposing || event.keyCode === 229) return;
  if (event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return;
  event.preventDefault();
  if (!event.repeat) sendMessage();
});
el("send").onclick = sendMessage;

async function decide(allow) {
  if (!state.review || !review.open || deciding || !ready) return;
  deciding = true;
  controls();
  const id = state.review.id;
  if (!await action("decision", {id, allow}) && id === state.review?.id) {
    deciding = false;
    controls();
  }
}

el("deny").onclick = () => decide(false);
el("allow").onclick = () => decide(true);
el("stop").onclick = () => action("stop", {id: state.task});
el("tools").onclick = showTools;
el("close").onclick = () => info.close();
el("new").onclick = () => openDialog(reset);
el("keep").onclick = () => reset.close();
el("clear").onclick = async () => {
  if (await action("clear")) { reset.close(); input.focus(); }
};
document.querySelectorAll("[data-prompt]").forEach(button => {
  button.onclick = () => { input.value = button.dataset.prompt; resize(); input.focus(); };
});
watch();
