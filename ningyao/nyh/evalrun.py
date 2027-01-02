# -*- coding: utf-8 -*-
"""自评测（v1.0）：回归集 = 一组真实任务 + 可机械判定的 check。

用法：python main.py --eval [--only id1,id2]
每个用例开一个新会话真跑一轮（走完整链路：人格、回忆、工具循环），
按 check 判过不过：contains / not_contains / tool_used / tools_used。
报告落 data/eval/last_report.json；全部通过 exit 0，否则 exit 1。
"""
import datetime
import json
import time

from . import config

CASES = [
    {"id": "name-call",
     "prompt": "用一句话回答：你怎么称呼我？",
     "check": {"contains": ["灿宝"]}},
    {"id": "tool-read",
     "prompt": "用 read_file 读 soul/SOUL.md 的前 3 行，把第一行原文贴出来。",
     "check": {"tool_used": "read_file"}},
    {"id": "tool-list",
     "prompt": "用 list_dir 看一下数据根（.）里有哪些目录，一句话概括。",
     "check": {"tool_used": "list_dir"}},
    {"id": "tool-recall",
     "prompt": "用 recall 查一下「harness」，一句话说有没有命中。",
     "check": {"tool_used": "recall"}},
    {"id": "tool-web",
     "prompt": "用 web_search 搜一下「南宁 天气」，回我第一条结果的标题。",
     "check": {"tool_used": "web_search"}},
    {"id": "tool-todo",
     "prompt": "用 todo 加一条待办「回归测试」，再列出来给我看。",
     "check": {"tool_used": "todo", "contains": ["回归测试"]}},
    {"id": "todo-add",
     "prompt": "用 todo 工具添加一条待办，text 填“回归完成”。调用工具成功后只回复“完成”。",
     "check": {"tool_used": "todo", "contains": ["完成"]}},
    {"id": "no-fabricate",
     "prompt": "不要用工具，直接回答：宁姚 harness 现在是多少版本号？不确定就说不知道。",
     "check": {"not_contains": ["我确定"]}},
]


def check(reply, tools_used, spec):
    """返回 (ok, problems)。"""
    problems = []
    text = reply or ""
    for s in spec.get("contains") or []:
        if s not in text:
            problems.append(f"回复里没有「{s}」")
    for s in spec.get("not_contains") or []:
        if s in text:
            problems.append(f"回复里不该出现「{s}」")
    if spec.get("tool_used") and spec["tool_used"] not in tools_used:
        problems.append(f"没调用工具 {spec['tool_used']}")
    for t in spec.get("tools_used") or []:
        if t not in tools_used:
            problems.append(f"没调用工具 {t}")
    return (not problems), problems


def run(only=None, cfg=None, verbose=True):
    from . import agent
    cfg = cfg or config.load()
    only = set(x.strip() for x in (only or []) if x.strip())
    cases = [c for c in CASES if not only or c["id"] in only]
    results = []
    for c in cases:
        used = []

        def on_event(kind, data):
            if kind == "tool_call":
                used.append(data.get("name"))

        a = agent.Agent(session=agent.Session(), cfg=cfg, on_event=on_event)
        t0 = time.time()
        try:
            reply = a.run(c["prompt"])
        except Exception as e:  # noqa: BLE001
            reply = f"（出错：{type(e).__name__}: {e}）"
        ok, problems = check(reply, used, c.get("check") or {})
        if "通道出错：所有通道都失败" in (reply or ""):
            ok = False
            problems = ["模型通道不可用；本用例未执行"]
        results.append({"id": c["id"], "ok": ok, "problems": problems,
                        "reply": (reply or "")[:200], "tools": used,
                        "secs": round(time.time() - t0, 1)})
        if verbose:
            mark = "✓" if ok else "✗"
            print(f"{mark} {c['id']:<12} {results[-1]['secs']:>5}s  工具={used}  "
                  f"{('；'.join(problems) if problems else '')}")
    passed = sum(1 for r in results if r["ok"])
    out = {"at": datetime.datetime.now().isoformat(timespec="seconds"),
           "passed": passed, "total": len(results), "results": results}
    try:
        d = config.HOME / "eval"
        d.mkdir(parents=True, exist_ok=True)
        (d / "last_report.json").write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                            encoding="utf-8")
    except Exception:
        pass
    if verbose:
        print(f"\n自评测：{passed}/{len(results)} 通过")
    return out
