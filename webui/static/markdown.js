// 只为支持的 Markdown 语法创建固定标签。回复中的 HTML、图片和未知语法均保留为文本。
function add(parent, tag, text = "") {
  const child = document.createElement(tag);
  child.textContent = text;
  parent.append(child);
  return child;
}

function link(parent, raw, label, target) {
  let url;
  try {
    url = new URL(target);
  } catch {
    parent.append(raw);
    return;
  }
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) {
    parent.append(raw);
    return;
  }
  const anchor = add(parent, "a");
  anchor.href = url.href;
  anchor.title = url.href;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
  inline(anchor, label, false);
}

// 转义符、行内代码、链接先整体匹配，避免里面的标点被当成强调标记。
const tokens = /\\([\\`*_[\]()~|#!>+-])|(?<!`)(``?)(?!`)(.+?)(?<!`)\2(?!`)|(!?)\[([^\[\]\n]+)\]\(((?:[^\s()]|\([^\s()]*\))+)(?: +"[^"]*")?\)|<(https?:\/\/[^\s<>]+)>|\*+|_+|~~/gi;
const emphasis = {"*": "em", "_": "em", "**": "strong", "__": "strong", "~~": "del"};

function inline(parent, text, links = true) {
  // 暂存未闭合的强调内容，找不到结束符时保留原标记。
  const stack = [];
  let pos = 0;
  for (const match of text.matchAll(tokens)) {
    const [raw, escaped, ticks, code, image, label, target, auto] = match;
    if (match.index > pos) parent.append(text.slice(pos, match.index));
    pos = match.index + raw.length;
    if (escaped) parent.append(escaped);
    else if (ticks) add(parent, "code", code);
    else if (target || auto) {
      if (links && !image) link(parent, raw, label || auto, target || auto);
      else parent.append(raw);
    } else {
      const before = text[match.index - 1] || "", after = text[pos] || "";
      if (raw[0] === "_" && /\w/.test(before) && /\w/.test(after)) {
        parent.append(raw);
        continue;
      }
      let marks = raw;
      while (stack.length && /\S/.test(before) && marks.startsWith(stack.at(-1).mark)) {
        const frame = stack.pop();
        add(frame.parent, emphasis[frame.mark]).append(parent);
        parent = frame.parent;
        marks = marks.slice(frame.mark.length);
      }
      if (marks.length <= 3 && /\S/.test(after) && stack.length < 8) {
        while (marks) {
          const mark = marks.slice(0, 2);
          stack.push({parent, mark});
          parent = document.createDocumentFragment();
          marks = marks.slice(mark.length);
        }
      } else if (marks) parent.append(marks);
    }
  }
  if (pos < text.length) parent.append(text.slice(pos));
  while (stack.length) {
    const frame = stack.pop();
    frame.parent.append(frame.mark, parent);
    parent = frame.parent;
  }
}

function cells(line) {
  return line.trim().replace(/^\||(?<!\\)\|$/g, "").split(/(?<!\\)\|/).map(s => s.trim());
}

function table(parent, lines, start) {
  const headings = cells(lines[start]), rules = cells(lines[start + 1]);
  if (headings.length !== rules.length || !rules.every(s => /^:?-+:?$/.test(s))) return start;
  const box = add(parent, "div");
  box.className = "table-wrap";
  const grid = add(box, "table");
  function row(group, tag, values) {
    const tr = add(group, "tr");
    values.forEach((text, column) => {
      const cell = add(tr, tag);
      const rule = rules[column] || "";
      if (rule.endsWith(":")) cell.className = rule.startsWith(":") ? "center" : "right";
      inline(cell, text);
    });
  }
  row(add(grid, "thead"), "th", headings);
  const body = add(grid, "tbody");
  let i = start + 2;
  while (i < lines.length && lines[i].includes("|")) row(body, "td", cells(lines[i++]));
  return i;
}

const item = /^( {0,3})([-+*]|\d{1,9}[.)]) +(.+)$/;

function list(parent, lines, start, depth) {
  const [, indent, marker] = lines[start].match(item);
  const ordered = marker.length > 1;
  const group = add(parent, ordered ? "ol" : "ul");
  if (ordered) group.start = parseInt(marker, 10);
  let i = start;
  while (i < lines.length) {
    const match = lines[i].match(item);
    if (!match || match[1] !== indent || (match[2].length > 1) !== ordered) break;
    const content = [match[3]];
    const offset = match[0].length - match[3].length;
    i++;
    while (i < lines.length && (!lines[i].trim() || lines[i].startsWith(indent + "  "))) {
      content.push(lines[i].slice(0, offset).trim() ? lines[i].trimStart() : lines[i].slice(offset));
      i++;
    }
    blocks(add(group, "li"), content, depth + 1);
  }
  return i;
}

function codeBlock(parent, lines, info = "") {
  const pre = add(parent, "pre");
  const lang = info.trim().split(/\s+/, 1)[0];
  if (/^[\w+.#-]{1,24}$/.test(lang)) pre.dataset.language = lang;
  add(pre, "code", lines.join("\n"));
}

function blocks(parent, lines, depth = 0) {
  if (depth >= 8) {
    add(parent, "p", lines.join("\n"));
    return;
  }
  const paragraph = [];
  function flush() {
    if (!paragraph.length) return;
    inline(add(parent, "p"), paragraph.join("\n"));
    paragraph.length = 0;
  }

  let i = 0;
  while (i < lines.length) {
    const line = lines[i], trimmed = line.trim();
    const fence = trimmed.match(/^(`{3,}|~{3,})(.*)$/);
    const heading = trimmed.match(/^(#{1,6}) +(.+)$/);
    if (!trimmed) {
      flush();
    } else if (!paragraph.length && line.startsWith("    ")) {
      const code = [];
      while (i < lines.length && (!lines[i].trim() || lines[i].startsWith("    "))) {
        code.push(lines[i++].slice(4));
      }
      while (code.length && !code.at(-1).trim()) code.pop();
      codeBlock(parent, code);
      continue;
    } else if (fence) {
      flush();
      const [, marker, info] = fence;
      const code = [];
      while (++i < lines.length) {
        const end = lines[i].trim();
        if (end.startsWith(marker) && /^(`+|~+)$/.test(end)) break;
        code.push(lines[i]);
      }
      codeBlock(parent, code, info);
    } else if (heading) {
      flush();
      inline(add(parent, "h" + heading[1].length), heading[2].replace(/ +#+$/, ""));
    } else if (paragraph.length === 1 && /^(=+|-+)$/.test(trimmed)) {
      // 仅把紧贴单行文字的下划线当标题，避免分隔线把整段回答放大。
      inline(add(parent, trimmed[0] === "=" ? "h1" : "h2"), paragraph.pop());
    } else if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      flush();
      add(parent, "hr");
    } else if (trimmed.startsWith(">")) {
      flush();
      const quote = [];
      while (i < lines.length && lines[i].trimStart().startsWith(">")) {
        quote.push(lines[i++].trimStart().replace(/^> ?/, ""));
      }
      blocks(add(parent, "blockquote"), quote, depth + 1);
      continue;
    } else if (item.test(line)) {
      flush();
      i = list(parent, lines, i, depth);
      continue;
    } else {
      if (line.includes("|") && lines[i + 1]?.includes("|") && /^[ |:-]+$/.test(lines[i + 1])) {
        flush();
        const next = table(parent, lines, i);
        if (next > i) {
          i = next;
          continue;
        }
      }
      paragraph.push(line);
    }
    i++;
  }
  flush();
}

export function renderMarkdown(text) {
  const content = document.createDocumentFragment();
  blocks(content, text.split(/\r?\n/));
  return content;
}
