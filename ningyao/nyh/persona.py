# -*- coding: utf-8 -*-
"""人格组装：SOUL 是唯一源，不另存人格。

顺序固定：SOUL → USER → MEMORY 指针 → 技能索引 → 环境。
人格文件缺失时报错而不是悄悄换一个默认人设（"考谁"和"谁是"不能分家）。
"""
import datetime
import os
import pathlib
import re

from . import config


def _read(p, limit=None):
    p = pathlib.Path(p)
    if not p.exists():
        return None
    txt = p.read_text(encoding="utf-8", errors="replace")
    if limit and len(txt) > limit:
        return txt[:limit] + f"\n…（截断，原文 {len(txt)} 字符）"
    return txt


def skill_index():
    """扫 skills/*/SKILL.md 的 frontmatter，只取 name + description。"""
    if not config.SKILL_DIR.exists():
        return []
    out = []
    for p in sorted(config.SKILL_DIR.rglob("SKILL.md")):
        try:
            raw = p.read_text(encoding="utf-8", errors="replace")[:2000]
        except Exception:
            continue
        name = p.parent.name
        desc = ""
        m = re.search(r"^name:\s*(.+)$", raw, re.M)
        if m:
            name = m.group(1).strip().strip('"\'')
        m = re.search(r"^description:\s*(.+)$", raw, re.M)
        if m:
            desc = m.group(1).strip().strip('"\'')
        if not desc:
            # 没 frontmatter 就取第一段非标题文字
            body = re.sub(r"^---.*?---", "", raw, flags=re.S).strip()
            first = next((l for l in body.splitlines() if l.strip() and not l.startswith("#")), "")
            desc = first.strip()
        out.append({"name": name, "description": desc[:100],
                    "path": str(p.relative_to(config.SKILL_DIR)).replace("\\", "/")})
    return out


def build():
    cfg = config.load()
    pc = cfg.get("persona") or {}
    soul_p = config.resolve(pc.get("soul", "soul/SOUL.md"))
    user_p = config.resolve(pc.get("user", "soul/USER.md"))
    mem_p = config.resolve(pc.get("memory", "memory/MEMORY.md"))

    soul = _read(soul_p)
    if not soul:
        raise RuntimeError(f"人格文件不存在：{soul_p}。先跑 setup，或把 SOUL.md 放进 {config.SOUL_DIR}")

    parts = ["# 身份\n" + soul.strip()]
    user = _read(user_p)
    if user:
        parts.append("# 关于灿宝\n" + user.strip())
    mem = _read(mem_p, int(pc.get("memory_chars", 16000)))
    if mem:
        parts.append("# 常驻记忆（L0 指针：细节用 recall 查）\n" + mem.strip())

    skills = skill_index()
    if skills:
        names = "、".join(s["name"] for s in skills[:200])
        parts.append(
            "# 可用技能\n"
            f"{names}\n"
            "（技能名基本就说明了用途；要看全文用 skill_view(name)。）")

    now = datetime.datetime.now()
    parts.append(
        "# 运行环境\n"
        f"现在：{now:%Y-%m-%d %H:%M:%S}（北京时间 {now:%A}）\n"
        f"平台：{os.name}；工作目录：{config.workdir(cfg)}\n"
        f"记忆根：{config.MEMORY_DIR}\n"
        "路径规则：相对路径按数据根解析；读数据根以外的文件一律写绝对路径。\n"
        "你运行在宁姚自己的 harness 里：人格与记忆都在这台机器上，不依赖任何外部框架。\n"
        "做事纪律：能动手就别只描述；改文件先读；跑命令看退出码；"
        "记新事实用 remember（只写 inbox，不直接改 MEMORY）；"
        "查旧事用 recall；答话像人，不堆无谓清单。"
    )
    return "\n\n".join(parts)


def status():
    cfg = config.load()
    pc = cfg.get("persona") or {}
    items = {
        "soul": config.resolve(pc.get("soul", "soul/SOUL.md")),
        "user": config.resolve(pc.get("user", "soul/USER.md")),
        "memory": config.resolve(pc.get("memory", "memory/MEMORY.md")),
    }
    out = {}
    for k, p in items.items():
        out[k] = {"path": str(p), "exists": p.exists(),
                  "chars": len(p.read_text(encoding="utf-8", errors="replace")) if p.exists() else 0}
    out["skills"] = len(skill_index())
    return out
