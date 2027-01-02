# -*- coding: utf-8 -*-
"""工具层：能自己动手的那部分。

每个工具返回字符串（给模型看），异常也要变成可读结果，绝不让一次失败
把整个循环炸掉。危险命令默认拦截；需要确认的动作交给 confirm 回调（CLI/Web 各实现）。
"""
import base64
import html
import html.parser
import json
import os
import pathlib
import re
import subprocess
import urllib.parse
import urllib.request

from . import config, memory

DANGEROUS = [
    r"rm\s+-rf\s+/(?!/)", r"rm\s+-rf\s+~", r"format\s+[a-z]:", r"mkfs", r"shutdown\s+",
    r"diskpart", r"del\s+/f\s+/s", r"rd\s+/s", r"reg\s+delete", r":\(\)\{.*\};:",
]

SCHEMAS = [
    {"type": "function", "function": {
        "name": "read_file",
        "description": "读文本文件，返回带行号内容。大文件用 offset/limit 分段读。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "offset": {"type": "integer", "description": "起始行，1 起"},
            "limit": {"type": "integer", "description": "最多行数，默认 800"}},
            "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file",
        "description": "写/覆盖文本文件（UTF-8，自动建父目录）。改已有文件优先用 patch_file。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "patch_file",
        "description": "对已有文件做精确替换（old_string 必须唯一）。改代码/文档首选，避免整篇重写丢内容。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "old_string": {"type": "string"},
            "new_string": {"type": "string"},
            "replace_all": {"type": "boolean"}},
            "required": ["path", "old_string", "new_string"]}}},
    {"type": "function", "function": {
        "name": "list_dir",
        "description": "列目录（名字/大小/修改时间）。",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}},
                       "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "run_cmd",
        "description": "在 bash(MSYS)/sh 里执行命令，返回退出码与输出。危险命令被拦截。",
        "parameters": {"type": "object", "properties": {
            "command": {"type": "string"},
            "timeout": {"type": "integer", "description": "秒，默认 120"}},
            "required": ["command"]}}},
    {"type": "function", "function": {
        "name": "recall",
        "description": "检索宁姚记忆库（段级 BM25）。问过去的事先查它，别凭印象编。",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
            "top_k": {"type": "integer", "description": "默认 3"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "session_search",
        "description": "跨历史会话全文检索（按词匹配用户与助手消息，返回命中片段及会话ID）。问以前聊过什么、做过什么时使用；和 recall（记忆库）不同。",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "搜索词或短语"},
            "limit": {"type": "integer", "description": "最多返回几条，默认 5，最多 20"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "remember",
        "description": "记一条新事实到 inbox（当天文件，一行一条）。不直接改 MEMORY，交给归并。",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"}, "topic": {"type": "string"}},
            "required": ["text"]}}},
    {"type": "function", "function": {
        "name": "fact",
        "description": "记一条结构化事实（key→value），比如 灿宝的生日 / 灿宝的车牌。之后每轮自动回忆会直接命中，比 remember 更准。",
        "parameters": {"type": "object", "properties": {
            "key": {"type": "string", "description": "事实名，如「灿宝的生日」"},
            "value": {"type": "string", "description": "事实值，如「3月14日」"}},
            "required": ["key", "value"]}}},
    {"type": "function", "function": {
        "name": "skill_view",
        "description": "读一个技能的 SKILL.md 全文。技能名见系统提示的技能索引。",
        "parameters": {"type": "object", "properties": {"name": {"type": "string"}},
                       "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "delegate",
        "description": "派一个子代理独立完成一个子任务（它有自己的会话和工具，不共享当前上下文）；适合查资料、跑命令、写文件这类能独立说完的活。",
        "parameters": {"type": "object", "properties": {
            "task": {"type": "string", "description": "需要子代理独立完成的任务"},
            "model": {"type": "string", "description": "可选模型别名，如 fast/smart"}},
            "required": ["task"]}}},
    {"type": "function", "function": {
        "name": "web_search",
        "description": "联网搜索（必应）：返回标题、链接、摘要。问现在的事、查资料、要链接时先用它；要看全文再用 web_fetch。",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
            "limit": {"type": "integer", "description": "条数，默认 5，最多 10"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "web_fetch",
        "description": "抓一个网页并提取正文文本（去掉脚本/样式/标签）。传 web_search 返回的链接或已知 URL。",
        "parameters": {"type": "object", "properties": {
            "url": {"type": "string"},
            "max_chars": {"type": "integer", "description": "最多返回字符，默认 4000"}},
            "required": ["url"]}}},
    {"type": "function", "function": {
        "name": "computer",
        "description": ("操控这台 Windows 桌面（截屏/鼠标/键盘/窗口/读屏文字）。action 可选："
                        "shot 截屏存 PNG 返回路径；read 读屏文字（默认 UIA 读控件文本，mode=ocr 用 OCR 认屏）；"
                        "pos 当前鼠标位置；move 移到 x,y；click 左键点 x,y；double 双击；right 右键；"
                        "drag 从 x,y 拖到 x2,y2；scroll 滚轮 amount（±120 的倍数）；"
                        "type 输入 text（中文可）；key 按组合键 keys（如 ctrl+c、enter、alt+tab、win+d）；"
                        "windows 列窗口；focus 聚焦标题含 title 的窗口；fg 当前前台窗口。"),
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string"},
            "x": {"type": "integer"}, "y": {"type": "integer"},
            "x2": {"type": "integer"}, "y2": {"type": "integer"},
            "text": {"type": "string"},
            "keys": {"type": "string"},
            "title": {"type": "string"},
            "region": {"type": "array", "items": {"type": "integer"},
                       "description": "截屏区域 [x,y,w,h]，可选"},
            "mode": {"type": "string", "description": "read 用：uia / ocr"},
            "amount": {"type": "integer"}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "mcp",
        "description": ("MCP 客户端（stdio）。action=servers 看配了哪些 MCP 服务；"
                        "action=tools 列某服务的工具（server=服务名）；"
                        "action=call 调工具（server, tool, arguments 传 JSON 对象）。"),
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string"},
            "server": {"type": "string"},
            "tool": {"type": "string"},
            "arguments": {"type": "object", "description": "给 MCP 工具的参数对象"}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "todo",
        "description": ("待办小账本（data/todos.json）。多步任务开工前先 add 列步骤，做完一项 done 勾一项，"
                        "收尾 clear 清已完成。action: list 看清单；add 加一条（text）；done 勾掉（id，加 undo=true 取消勾）；"
                        "remove 删一条（id）；clear 清已完成（all=true 清空全部）。"),
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string"},
            "id": {"type": "integer"},
            "text": {"type": "string"},
            "undo": {"type": "boolean"},
            "all": {"type": "boolean"}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "speak",
        "description": "用这台电脑的语音（SAPI，中文女声 Huihui）把文字读出来。灿宝要「说给我听」时用；会等他听完才返回。",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"},
            "rate": {"type": "integer", "description": "-10~10，默认 0"}},
            "required": ["text"]}}},
    {"type": "function", "function": {
        "name": "ocr",
        "description": "识别图片里的文字（tesseract，中文+英文）。看截图、看灿宝发来的图片附件里的字时用。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "lang": {"type": "string", "description": "默认 chi_sim+eng"}},
            "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "self_edit",
        "description": "改 nyh 自己的代码（nyh/ 或 tests/ 下的 .py）：old 必须唯一命中，改完自动跑测试，失败自动回滚。",
        "parameters": {"type": "object", "properties": {
            "rel_path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}},
            "required": ["rel_path", "old", "new"]}}},
]


class ToolError(Exception):
    pass


def _resolve(path):
    """相对路径一律按数据根（NYH_HOME）解析，不猜 cwd。

    理由：框架的文件都在 HOME 下，按 cwd 解析会读到用户目录里的同名文件
    （实测：data/soul/SOUL.md 被解析成项目根下的 data，读到了另一份人格）。
    """
    raw = os.path.expanduser(str(path))
    p = pathlib.Path(raw)
    return p if p.is_absolute() else (config.HOME / p)


def _clip(text, n):
    return text if len(text) <= n else text[:n] + f"\n…（截断，原文 {len(text)} 字符）"


SENSITIVE = {"config.json", "auth.json", "credentials.json", "qqbot.env", ".env",
             "settings.yaml", "gateway_state.json"}
SECRET_RE = [
    re.compile(r"\b(ghp_[A-Za-z0-9]{20,})"),
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{16,})"),
    re.compile(r"\b(AK[A-Za-z0-9]{10,})"),
    re.compile(r'"api_key"\s*:\s*"([^"]{8,})"'),
    re.compile(r'"apiKey"\s*:\s*"([^"]{8,})"'),
    re.compile(r'"app_secret"\s*:\s*"([^"]{8,})"'),
    re.compile(r'"clientSecret"\s*:\s*"([^"]{8,})"'),
    re.compile(r'"appSecret"\s*:\s*"([^"]{8,})"'),
]


def _redact(text):
    """读配置/凭据类文件时遮蔽密钥，别让密钥进模型上下文。"""
    for rx in SECRET_RE:
        text = rx.sub(lambda m: m.group(0).replace(m.group(1), "<redacted>"), text)
    return text


def _is_sensitive(p):
    n = p.name.lower()
    if n in SENSITIVE or "credential" in n:
        return True
    if n.startswith("id_rsa") or n.startswith("id_ed25519"):
        return False
    return n.endswith((".env", ".key", ".pem", ".pfx"))


def t_read_file(path, offset=1, limit=800, cfg=None):
    p = _resolve(path)
    if not p.exists():
        return f"文件不存在：{p}"
    if p.is_dir():
        return f"{p} 是目录，用 list_dir。"
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    if _is_sensitive(p):
        lines = [_redact(l) for l in lines]
    off = max(1, int(offset))
    lim = max(1, int(limit))
    seg = lines[off - 1: off - 1 + lim]
    out = "\n".join(f"{off + i}|{l}" for i, l in enumerate(seg))
    out = _clip(out, _limit(cfg))
    end = off - 1 + len(seg)
    if end < len(lines):
        out += f"\n（还有 {len(lines) - end} 行，继续 offset={end + 1}）"
    return out


def t_write_file(path, content, cfg=None):
    p = _resolve(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"已写入 {p}（{len(content)} 字符）"


def t_patch_file(path, old_string, new_string, replace_all=False, cfg=None):
    p = _resolve(path)
    if not p.exists():
        return f"文件不存在：{p}"
    txt = p.read_text(encoding="utf-8", errors="replace")
    n = txt.count(old_string)
    if n == 0:
        return "未找到 old_string，文件未改动。先用 read_file 确认原文（注意空格/换行/缩进）。"
    if n > 1 and not replace_all:
        return f"old_string 在文件中出现 {n} 次，不唯一，未改动。加长上下文或传 replace_all=true。"
    txt = txt.replace(old_string, new_string, -1 if replace_all else 1)
    p.write_text(txt, encoding="utf-8")
    return f"已替换 {n if replace_all else 1} 处：{p}"


def t_list_dir(path=".", cfg=None):
    p = _resolve(path or ".")
    if not p.exists():
        return f"不存在：{p}"
    rows = []
    for i, f in enumerate(sorted(p.iterdir())):
        if i >= 200:
            rows.append("…（超过 200 项，已截断）")
            break
        try:
            st = f.stat()
            kind = "DIR " if f.is_dir() else "    "
            rows.append(f"{kind}{f.name}  {st.st_size}B")
        except Exception:
            rows.append(f"    {f.name}")
    return "\n".join(rows) or "（空目录）"


def t_run_cmd(command, timeout=120, cfg=None):
    cfg = cfg or config.load()
    tc = cfg.get("tools") or {}
    if tc.get("block_dangerous", True):
        low = command.lower()
        if any(re.search(pat, low) for pat in DANGEROUS):
            return "已拦截：命令命中危险模式，不自动执行。"
    shell = ["bash", "-lc"] if os.name != "nt" else ["bash", "-lc"]
    try:
        r = subprocess.run(shell + [command], capture_output=True,
                           encoding="utf-8", errors="replace",
                           timeout=int(timeout), cwd=config.workdir(cfg))
    except FileNotFoundError:
        return "找不到 bash。Windows 需要 Git for Windows 的 bash。"
    except subprocess.TimeoutExpired:
        return f"超时（{timeout}s）：{command}"
    out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")
    out = _clip(out, _limit(cfg))
    return f"[exit {r.returncode}]\n{out}" if out.strip() else f"[exit {r.returncode}] 无输出"


def t_session_search(query, limit=5, cfg=None):
    """在 data/sessions/*.jsonl 中检索历史 user/assistant 消息；不依赖索引或外部包。"""
    q = str(query or "").strip()
    if not q:
        return "query 不能为空。"
    terms = []
    for token in re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]+", q.lower()):
        if re.fullmatch(r"[\u4e00-\u9fff]+", token) and len(token) > 1:
            terms.extend(token[i:i + 2] for i in range(len(token) - 1))
        else:
            terms.append(token)
    terms = list(dict.fromkeys(terms))
    if not terms:
        return "query 没有可搜索的文字。"
    n = max(1, min(20, int(limit or 5)))
    hits = []
    for path in config.SESSION_DIR.glob("*.jsonl"):
        try:
            with path.open("r", encoding="utf-8", errors="replace") as f:
                for line_no, line in enumerate(f, 1):
                    try:
                        rec = json.loads(line)
                    except (ValueError, TypeError):
                        continue
                    role = rec.get("role")
                    if role not in ("user", "assistant"):
                        continue
                    content = rec.get("content")
                    if not isinstance(content, str) or not content.strip():
                        continue
                    text = content.lower()
                    matched = sum(1 for term in terms if term in text)
                    if not matched:
                        continue
                    phrase = q.lower() in text
                    score = matched / len(terms) + (1.0 if phrase else 0.0)
                    pos = min((text.find(term) for term in terms if term in text), default=0)
                    start, end = max(0, pos - 100), min(len(content), pos + 500)
                    excerpt = content[start:end].strip()
                    if start:
                        excerpt = "…" + excerpt
                    if end < len(content):
                        excerpt += "…"
                    hits.append({"score": score, "phrase": phrase, "ts": str(rec.get("ts") or ""),
                                 "sid": path.stem, "line": line_no, "role": role, "text": excerpt})
        except OSError:
            continue
    hits.sort(key=lambda h: (h["score"], h["ts"], h["sid"], h["line"]), reverse=True)
    hits = hits[:n]
    if not hits:
        return f"历史会话没有命中「{q}」（扫描目录：{config.SESSION_DIR}）。"
    lines = [f"历史会话检索「{q}」：命中 {len(hits)} 条"]
    for i, h in enumerate(hits, 1):
        lines.append(f"[{i}] {h['ts'] or '时间未知'} · {h['sid']} · {h['role']} · 匹配度 {h['score']:.2f}\n{h['text']}")
    return _clip("\n\n".join(lines), _limit(cfg))


def t_recall(query, top_k=3, cfg=None):
    try:
        hits = memory.search(query, top_k=int(top_k))
    except Exception as e:
        return f"检索失败：{type(e).__name__}: {e}"
    if not hits:
        return "没有命中。可以换个说法，或先 remember 再查。"
    return "\n\n".join(
        f"[{i}] {h['path']}（相关度 {h['rel']:.2f}）\n{_clip(h['text'], 1500)}"
        for i, h in enumerate(hits, 1))


def t_remember(text, topic="", cfg=None):
    p = memory.remember(text, topic=topic, source="agent")
    return f"已记入 {p}"


def t_fact(key, value, cfg=None):
    return memory.fact_add(key, value, source="agent")


def t_delegate(task, model="", cfg=None):
    from . import subagent
    return subagent.t_delegate(task, model=model, cfg=cfg)


def t_self_edit(rel_path, old, new, cfg=None):
    from . import selfmod
    return selfmod.t_self_edit(rel_path, old, new, cfg=cfg)


def t_computer(action="", x=None, y=None, x2=None, y2=None, text="", keys="",
               title="", region=None, mode="", amount=0, cfg=None):
    from . import computer as cu
    a = str(action or "").strip().lower()
    if a in ("shot", "screenshot", "截屏"):
        p = cu.screenshot(region=region)
        w, h = cu.screen_size()
        return f"已截屏 {w}x{h}：{p}"
    if a in ("read", "读屏"):
        if mode == "ocr":
            t = cu.read_screen(region=region)
        elif mode == "uia":
            t = cu.uia_text()
        else:
            t = cu.uia_text() or cu.read_screen(region=region)
        return _clip(t or "（没读到文字）", _limit(cfg))
    if a == "pos":
        return f"鼠标位置：{cu.position()}"
    if a == "move":
        if x is None or y is None:
            return "move 需要 x 和 y。"
        return f"鼠标已移到 {cu.move(x, y)}"
    if a in ("click", "double", "right"):
        button = "right" if a == "right" else "left"
        cu.click(button=button, double=(a == "double"), x=x, y=y)
        return f"{'右键' if button == 'right' else ('双击' if a == 'double' else '左键')}点击完成，光标在 {cu.position()}"
    if a == "drag":
        if None in (x, y, x2, y2):
            return "drag 需要 x,y,x2,y2。"
        cu.drag(x, y, x2, y2)
        return f"已从 ({x},{y}) 拖到 ({x2},{y2})"
    if a == "scroll":
        cu.scroll(amount)
        return f"已滚动 {amount}"
    if a == "type":
        if not text:
            return "type 需要 text。"
        cu.type_text(text)
        return f"已输入 {len(text)} 个字符"
    if a == "key":
        if not keys:
            return "key 需要 keys，例如 ctrl+c / enter / alt+tab。"
        cu.press(keys)
        return f"已按 {keys}"
    if a == "windows":
        ws = cu.windows()
        return "\n".join(f"- {w['title']}  (pid {w['pid']})" for w in ws[:40]) or "（没有可见窗口）"
    if a == "focus":
        w = cu.focus(title)
        return f"已聚焦：{w['title']} (pid {w['pid']})" if w else f"没找到标题含「{title}」的窗口"
    if a == "fg":
        f = cu.foreground()
        return f"前台窗口：{f['title']} (pid {f['pid']})" if f else "拿不到前台窗口"
    return f"不认识的 action：{a}（可用 shot/read/pos/move/click/double/right/drag/scroll/type/key/windows/focus/fg）"


def t_mcp(action="", server="", tool="", arguments=None, cfg=None):
    from . import mcp
    a = str(action or "").strip().lower()
    if a in ("", "servers", "list"):
        sv = mcp.servers(cfg)
        if not sv:
            return "没有配置 MCP 服务：写 data/mcp.json 的 servers（name → {command, args, env, cwd}）。"
        return "\n".join(f"- {k}: {v.get('command')} {' '.join(str(x) for x in (v.get('args') or []))}".strip()
                         for k, v in sv.items())
    if a == "tools":
        if not server:
            return "tools 需要 server。"
        try:
            ts = mcp.list_tools(server)
        except Exception as e:
            return f"MCP 列工具失败：{type(e).__name__}: {e}"
        if not ts:
            return f"{server} 没有工具。"
        lines = [f"{server} 有 {len(ts)} 个工具："]
        for t in ts[:40]:
            desc = (t.get("description") or "").replace("\n", " ")[:100]
            lines.append(f"- {t.get('name')}：{desc}")
        return _clip("\n".join(lines), _limit(cfg))
    if a == "call":
        if not server or not tool:
            return "call 需要 server 和 tool。"
        args = arguments if isinstance(arguments, dict) else {}
        try:
            out = mcp.call_tool(server, tool, args)
        except Exception as e:
            return f"MCP 调用失败：{type(e).__name__}: {e}"
        return _clip(out or "（MCP 工具没返回内容）", _limit(cfg))
    return f"不认识的 action：{a}（可用 servers/tools/call）"


def t_todo(action="", id=None, text="", undo=False, all=False, cfg=None):
    from . import todos
    a = str(action or "").strip().lower()
    if a in ("", "list", "看"):
        return todos.render()
    if a == "add":
        it = todos.add(text)
        return f"已加 #{it['id']}：{it['text']}\n{todos.render()}"
    if a == "done":
        if id is None:
            return "done 需要 id。"
        it = todos.done(id, flag=not undo)
        if not it:
            return f"没有 #{id} 这条待办。"
        return ("已取消勾选" if undo else "已完成") + f" #{it['id']}：{it['text']}\n{todos.render()}"
    if a == "remove":
        if id is None:
            return "remove 需要 id。"
        return (f"已删 #{id}" if todos.remove(id) else f"没有 #{id} 这条待办。")
    if a == "clear":
        n = todos.clear(only_done=not all)
        return f"清掉 {n} 条。" + ("（全部清空）" if all else "（只清已完成的）") + "\n" + todos.render()
    return f"不认识的 action：{a}（可用 list/add/done/remove/clear）"


def t_speak(text, rate=0, cfg=None):
    from . import computer as cu
    n = cu.speak(text, rate=rate)
    return f"已朗读 {n} 字。"


def t_ocr(path, lang="chi_sim+eng", cfg=None):
    from . import computer as cu
    p = _resolve(path)
    if not p.exists():
        return f"图片不存在：{p}"
    try:
        t = cu.ocr(p, lang=lang or "chi_sim+eng")
    except Exception as e:
        return f"OCR 失败：{type(e).__name__}: {e}"
    return _clip(t or "（没认出文字）", _limit(cfg))


def t_skill_view(name, cfg=None):
    name = str(name).replace("\\", "/").strip("/")
    hits = list(config.SKILL_DIR.rglob("SKILL.md"))
    for p in hits:
        if p.parent.name == name or str(p.parent.relative_to(config.SKILL_DIR)).replace("\\", "/") == name:
            return _clip(p.read_text(encoding="utf-8", errors="replace"), 9000)
    names = [p.parent.name for p in hits]
    return f"没有这个技能：{name}。现有：{', '.join(names[:40])}"


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def _http_get(url, timeout=20, max_bytes=2_000_000):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = r.headers.get("Content-Type") or ""
        raw = r.read(max_bytes)
    return ctype, raw


def _decode(raw, ctype):
    charset = ""
    m = re.search(r"charset=([\w\-]+)", ctype or "", re.I)
    if m:
        charset = m.group(1)
    if not charset:
        m = re.search(rb'charset=["\']?([\w\-]+)', raw[:4096], re.I)
        if m:
            charset = m.group(1).decode("ascii", "ignore")
    for enc in [charset, "utf-8", "gb18030"]:
        if not enc:
            continue
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def _strip_tags(s):
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def _bing_url(href):
    """必应结果链接有时是 /ck/a?...&u=a1<base64> 跳转，解出真实地址。"""
    href = html.unescape(href or "")
    if "bing.com/ck/a" in href:
        u = (urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("u") or [""])[0]
        if u.startswith("a1"):
            u = u[2:]
            try:
                return base64.urlsafe_b64decode(u + "=" * (-len(u) % 4)).decode("utf-8", "replace")
            except Exception:
                pass
    return href


def parse_bing(page, limit=5):
    """从必应搜索结果页里抠出 [{title, url, snippet}]（离线可测）。"""
    out = []
    parts = re.split(r'<li class="b_algo[^"]*"', page or "")[1:]
    for blk in parts:
        m = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        if not m:
            continue
        title = _strip_tags(m.group(2))
        url = _bing_url(m.group(1))
        sm = re.search(r"<p[^>]*>(.*?)</p>", blk, re.S)
        snip = _strip_tags(sm.group(1)) if sm else ""
        if not title or not url:
            continue
        out.append({"title": title, "url": url, "snippet": snip})
        if len(out) >= limit:
            break
    return out


def t_web_search(query, limit=5, cfg=None):
    q = str(query or "").strip()
    if not q:
        return "query 不能为空。"
    n = max(1, min(10, int(limit or 5)))
    errs = []
    for host in ("https://cn.bing.com/search?q=", "https://www.bing.com/search?q="):
        try:
            ctype, raw = _http_get(host + urllib.parse.quote(q), timeout=20)
            res = parse_bing(_decode(raw, ctype), n)
            if res:
                lines = [f"必应搜索：{q}（{len(res)} 条）"]
                for i, r in enumerate(res, 1):
                    lines.append(f"[{i}] {r['title']}\n{r['url']}" +
                                 (f"\n{r['snippet']}" if r["snippet"] else ""))
                return _clip("\n\n".join(lines), _limit(cfg))
            errs.append(f"{host} 没解析出结果")
        except Exception as e:
            errs.append(f"{host} {type(e).__name__}: {e}")
    return "搜索失败：" + "；".join(errs)[:400]


class _TextExtractor(html.parser.HTMLParser):
    SKIP = {"script", "style", "noscript", "svg"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
             "section", "article", "pre", "blockquote", "table", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            if self.skip:
                self.skip -= 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.out.append(data.strip())


def html_to_text(page):
    p = _TextExtractor()
    try:
        p.feed(page or "")
        p.close()
    except Exception:
        return _strip_tags(page or "")
    txt = "".join(p.out)
    txt = re.sub(r"[ \t\r\f\v]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", "\n\n", txt)
    return txt.strip()


def t_web_fetch(url, max_chars=4000, cfg=None):
    u = str(url or "").strip()
    if not re.match(r"^https?://", u, re.I):
        return "只支持 http/https 链接。"
    try:
        ctype, raw = _http_get(u, timeout=25, max_bytes=1_500_000)
    except Exception as e:
        return f"抓取失败：{type(e).__name__}: {e}"
    text = _decode(raw, ctype)
    head = text[:3000].lower()
    if "html" in ctype.lower() or "<html" in head or "<body" in head:
        text = html_to_text(text)
    n = max(500, min(20000, int(max_chars or 4000)))
    if len(text) > n:
        text = text[:n] + f"\n…（截断，原文 {len(text)} 字符）"
    return f"[{u}]\n{text or '（没有提取到正文）'}"


def _limit(cfg):
    return int((cfg or config.load()).get("tools", {}).get("max_output", 6000))


DISPATCH = {
    "read_file": t_read_file,
    "write_file": t_write_file,
    "patch_file": t_patch_file,
    "list_dir": t_list_dir,
    "run_cmd": t_run_cmd,
    "recall": t_recall,
    "session_search": t_session_search,
    "remember": t_remember,
    "fact": t_fact,
    "delegate": t_delegate,
    "self_edit": t_self_edit,
    "skill_view": t_skill_view,
    "web_search": t_web_search,
    "web_fetch": t_web_fetch,
    "computer": t_computer,
    "speak": t_speak,
    "ocr": t_ocr,
    "todo": t_todo,
    "mcp": t_mcp,
}


def execute(name, args, cfg=None):
    fn = DISPATCH.get(name)
    if not fn:
        return f"未知工具：{name}"
    try:
        return fn(cfg=cfg, **args)
    except TypeError as e:
        return f"参数不对（{name}）：{e}"
    except Exception as e:
        return f"工具 {name} 出错：{type(e).__name__}: {e}"
