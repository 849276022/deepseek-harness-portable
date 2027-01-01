# -*- coding: utf-8 -*-
"""工具层：能自己动手的那部分。

每个工具返回字符串（给模型看），异常也要变成可读结果，绝不让一次失败
把整个循环炸掉。危险命令默认拦截；需要确认的动作交给 confirm 回调（CLI/Web 各实现）。
"""
import json
import os
import pathlib
import re
import subprocess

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


def t_skill_view(name, cfg=None):
    name = str(name).replace("\\", "/").strip("/")
    hits = list(config.SKILL_DIR.rglob("SKILL.md"))
    for p in hits:
        if p.parent.name == name or str(p.parent.relative_to(config.SKILL_DIR)).replace("\\", "/") == name:
            return _clip(p.read_text(encoding="utf-8", errors="replace"), 9000)
    names = [p.parent.name for p in hits]
    return f"没有这个技能：{name}。现有：{', '.join(names[:40])}"


def _limit(cfg):
    return int((cfg or config.load()).get("tools", {}).get("max_output", 6000))


DISPATCH = {
    "read_file": t_read_file,
    "write_file": t_write_file,
    "patch_file": t_patch_file,
    "list_dir": t_list_dir,
    "run_cmd": t_run_cmd,
    "recall": t_recall,
    "remember": t_remember,
    "fact": t_fact,
    "delegate": t_delegate,
    "self_edit": t_self_edit,
    "skill_view": t_skill_view,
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
