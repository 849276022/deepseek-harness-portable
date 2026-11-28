# -*- coding: utf-8 -*-
"""记忆归并：把 inbox 里的流水条目按主题落到 refs/，处理过的行打 [✓]。

规则版（不依赖模型、可重复、可测）：
- 读 data/memory/inbox/*.md
- 每行 `- HH:MM [主题] 正文  (来源)` → 追加到 data/memory/refs/topics/<主题>.md
- 同一主题文件里已有相同正文 → 跳过（去重）
- MEMORY.md 里若没有该主题的指针 → 在「## 自动归并主题」节加一行
- 处理完在原行尾加 [✓]（已处理的不会重复处理）

为什么不直接塞进 MEMORY：
L0 是常驻注入的，只该放一句话指针；正文进 refs 按需检索。
"""
import datetime
import pathlib
import re
import shutil

from . import config

LINE_RE = re.compile(r"^- (\d{2}:\d{2}) \[([^\]]+)\]\s*(.*?)(?:\s{2}\(([^)]*)\))?\s*$")
DONE_MARK = "[✓]"
INDEX_HEADING = "## 自动归并主题"
BAD_CHARS = re.compile(r'[\\/:*?"<>|\s]+')


def _safe_topic(topic):
    t = BAD_CHARS.sub("_", (topic or "杂记").strip())[:40].strip("_")
    return t or "杂记"


def parse_line(line):
    """返回 (时间, 主题, 正文, 来源) 或 None。"""
    m = LINE_RE.match(line.rstrip("\n"))
    if not m:
        return None
    return m.group(1), m.group(2), (m.group(3) or "").strip(), (m.group(4) or "").strip()


def _target(topic):
    d = config.MEMORY_DIR / "refs" / "topics"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{_safe_topic(topic)}.md"


def _append(target, date, time_s, text, source):
    if not target.exists():
        target.write_text(f"# {target.stem}\n\n", encoding="utf-8")
    body = target.read_text(encoding="utf-8")
    if text and text in body:
        return False
    with open(target, "a", encoding="utf-8") as f:
        src = f"（{source}）" if source else ""
        f.write(f"- {date} {time_s} {text}{src}\n")
    return True


def _ensure_index(topic):
    mem = config.MEMORY_DIR / "MEMORY.md"
    if not mem.exists():
        return False
    body = mem.read_text(encoding="utf-8")
    pointer = f"- {topic} → refs/topics/{_safe_topic(topic)}.md"
    if pointer in body:
        return False
    if INDEX_HEADING in body:
        head, _, tail = body.partition(INDEX_HEADING)
        # 插到该节末尾（下一个 ## 之前）
        nxt = tail.find("\n## ")
        ins = tail if nxt == -1 else tail[:nxt]
        body = head + INDEX_HEADING + ins.rstrip("\n") + "\n" + pointer + "\n" + ("" if nxt == -1 else tail[nxt:])
    else:
        body = body.rstrip("\n") + "\n\n" + INDEX_HEADING + "\n" + pointer + "\n"
    mem.write_text(body, encoding="utf-8")
    return True


def merge(dry_run=False, log=print):
    config.ensure_dirs()
    inbox = config.INBOX_DIR
    files = sorted(inbox.glob("*.md"))
    stats = {"files": 0, "lines": 0, "added": 0, "dup": 0, "skipped": 0, "topics": set()}
    for p in files:
        stats["files"] += 1
        lines = p.read_text(encoding="utf-8").splitlines()
        changed = False
        for i, line in enumerate(lines):
            if DONE_MARK in line or not line.startswith("- "):
                continue
            parsed = parse_line(line)
            if not parsed:
                stats["skipped"] += 1
                continue
            time_s, topic, text, source = parsed
            if not text:
                stats["skipped"] += 1
                continue
            stats["lines"] += 1
            date = p.stem
            target = _target(topic)
            if _append(target, date, time_s, text, source):
                stats["added"] += 1
                _ensure_index(topic)
                log(f"  + {_safe_topic(topic)}：{text[:50]}")
            else:
                stats["dup"] += 1
            stats["topics"].add(_safe_topic(topic))
            lines[i] = line.rstrip() + " " + DONE_MARK
            changed = True
        if changed and not dry_run:
            p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return stats


def backup_memory():
    """归并前备份 MEMORY.md（每天一份，留最近 5 份）。"""
    mem = config.MEMORY_DIR / "MEMORY.md"
    if not mem.exists():
        return None
    bdir = config.MEMORY_DIR / "backups"
    bdir.mkdir(parents=True, exist_ok=True)
    dst = bdir / f"MEMORY-{datetime.datetime.now():%Y%m%d}.md"
    shutil.copyfile(mem, dst)
    olds = sorted(bdir.glob("MEMORY-*.md"))[:-5]
    for o in olds:
        o.unlink(missing_ok=True)
    return dst


def run():
    config.ensure_dirs()
    bk = backup_memory()
    print(f"备份：{bk}" if bk else "没有 MEMORY.md，跳过备份")
    st = merge()
    print(f"扫了 {st['files']} 个 inbox 文件，处理 {st['lines']} 条："
          f"新增 {st['added']}、重复跳过 {st['dup']}、格式不认 {st['skipped']}")
    if st["topics"]:
        print("涉及主题：" + "、".join(sorted(st["topics"])))
    return 0
