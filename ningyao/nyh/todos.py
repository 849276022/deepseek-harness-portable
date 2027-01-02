# -*- coding: utf-8 -*-
"""待办小账本（todo/plan）：data/todos.json。

给多步任务用的：开工前列步骤，做完一项勾一项，收尾清账。
结构：{"items": [{"id": 1, "text": "...", "done": false, "ts": "..."}], "updated": "..."}
"""
import datetime
import json
import os
import threading

from . import config

_lock = threading.Lock()


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _path():
    return config.HOME / "todos.json"


def load():
    p = _path()
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    items = data.get("items") if isinstance(data, dict) else data
    return [it for it in (items or []) if isinstance(it, dict) and it.get("text")]


def save(items):
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"items": items, "updated": _now()}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, p)


def add(text):
    text = str(text or "").strip()
    if not text:
        raise ValueError("待办内容不能为空")
    with _lock:
        items = load()
        nid = max([int(i.get("id") or 0) for i in items] or [0]) + 1
        it = {"id": nid, "text": text, "done": False, "ts": _now()}
        items.append(it)
        save(items)
        return it


def done(nid, flag=True):
    with _lock:
        items = load()
        for it in items:
            if int(it.get("id") or 0) == int(nid):
                it["done"] = bool(flag)
                it["done_ts"] = _now() if flag else ""
                save(items)
                return it
        return None


def remove(nid):
    with _lock:
        items = load()
        left = [it for it in items if int(it.get("id") or 0) != int(nid)]
        if len(left) == len(items):
            return None
        save(left)
        return True


def clear(only_done=True):
    """默认只清已完成的；only_done=False 清空全部。返回清掉几条。"""
    with _lock:
        items = load()
        left = [it for it in items if (only_done and not it.get("done"))]
        save(left)
        return len(items) - len(left)


def render(items=None):
    items = load() if items is None else items
    if not items:
        return "（待办是空的）"
    lines = []
    for it in items:
        mark = "[x]" if it.get("done") else "[ ]"
        lines.append(f"{mark} #{it.get('id')} {it.get('text')}")
    left = sum(1 for it in items if not it.get("done"))
    lines.append(f"— 共 {len(items)} 条，未完成 {left} 条")
    return "\n".join(lines)
