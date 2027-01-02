# -*- coding: utf-8 -*-
"""命令行入口：交互、单轮、自检、状态。"""
import argparse
import json
import os
import sys

from . import __version__, agent, config, memory, persona, tools


def _printer(kind, data):
    if kind == "text":
        print(f"\n{data.get('text', '')}\n")
    elif kind == "tool_call":
        args = ", ".join(f"{k}={str(v)[:50]}" for k, v in (data.get("args") or {}).items())
        print(f"  · {data['name']}({args})", file=sys.stderr)
    elif kind == "tool_result":
        first = (data.get("result") or "").splitlines()
        head = first[0][:100] if first else ""
        print(f"    → {head}", file=sys.stderr)
    elif kind == "compress":
        print(f"  … 压缩早期对话 {data['dropped']} 条 → {data['summary_chars']} 字", file=sys.stderr)
    elif kind == "error":
        print(f"  ! {data['message']}", file=sys.stderr)


def cmd_status():
    st = persona.status()
    print(f"宁姚 Harness v{__version__}  数据根：{config.HOME}")
    for k, v in st.items():
        if isinstance(v, dict):
            mark = "✓" if v["exists"] else "✗"
            print(f"  {mark} {k:8s} {v['chars']:>6d} 字符  {v['path']}")
        else:
            print(f"    skills：{v} 个")
    prov = (config.load().get("provider") or {})
    print(f"  通道：{prov.get('name')} / {prov.get('model')} / key {'已填' if prov.get('api_key') else '未填'}")
    idx = memory.build()
    print(f"  记忆索引：{len(idx['segs'])} 段")


def cmd_selftest():
    """真跑一轮：列目录 → 读文件 → 回答。任何一步失败都算自检失败。"""
    print("[自检] 组装人格…", file=sys.stderr)
    a = agent.Agent(on_event=_printer)
    print(f"[自检] 人格 {len(a.system)} 字符，通道 {len(a._provider_chain())} 个", file=sys.stderr)
    q = ("自检：第一步 list_dir('.') 看数据根；第二步 read_file 读 soul/SOUL.md 前 20 行；"
         "第三步用一句话说你看到了什么。只用这两个工具，不要再探索别处。")
    t0 = __import__("time").time()
    out = a.run(q)
    print(f"\n[自检] {__import__('time').time() - t0:.1f}s，会话 {a.session.path}")
    ok = a.session.messages and any(m.get("role") == "tool" for m in a.session.messages)
    print(f"[自检] 工具调用：{'✓ 有' if ok else '✗ 没有（模型没走工具）'}")
    return 0 if ok else 2


def cmd_once(prompt, resume=None):
    sess = agent.Session.load(resume) if resume else agent.Session()
    a = agent.Agent(session=sess, on_event=_printer)
    out = a.run(prompt)
    print(f"\n[session {a.session.sid}] {a.session.path}", file=sys.stderr)
    return out


def cmd_repl(resume=None):
    sess = agent.Session.load(resume) if resume else agent.Session()
    a = agent.Agent(session=sess, on_event=_printer)
    print(f"宁姚 Harness v{__version__}｜会话 {a.session.sid}")
    print("输入 /new 新会话，/status 看状态，/quit 退出。")
    while True:
        try:
            q = input("\n你> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not q:
            continue
        if q in ("/quit", "/exit"):
            break
        if q == "/new":
            a = agent.Agent(on_event=_printer)
            print(f"新会话 {a.session.sid}")
            continue
        if q == "/status":
            cmd_status()
            continue
        try:
            a.run(q)
        except Exception as e:
            print(f"出错：{type(e).__name__}: {e}", file=sys.stderr)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="nyh", description="宁姚 Harness")
    ap.add_argument("--version", action="version", version=f"nyh {__version__}")
    ap.add_argument("-p", "--prompt", help="单轮执行")
    ap.add_argument("--resume", help="恢复会话 ID")
    ap.add_argument("--selftest", action="store_true", help="自检：真跑一轮工具循环")
    ap.add_argument("--status", action="store_true", help="看人格/记忆/通道状态")
    ap.add_argument("--tools", action="store_true", help="列出工具")
    ap.add_argument("--rebuild-index", action="store_true", help="重建记忆索引")
    ap.add_argument("--web", action="store_true", help="启动本地 Web UI")
    ap.add_argument("--desktop", action="store_true", help="桌面窗口（Web UI + Edge 套壳）")
    ap.add_argument("--tk", action="store_true", help="旧版 tkinter 窗口")
    ap.add_argument("--qq", action="store_true", help="启动 QQ 机器人")
    ap.add_argument("--qq-check", action="store_true", help="验证 QQ 凭据（不建连接）")
    ap.add_argument("--merge", action="store_true", help="把 inbox 归并进 refs")
    ap.add_argument("--sched", action="store_true", help="启动定时任务调度器")
    ap.add_argument("--port", type=int, help="Web 端口，默认 8899")
    ap.add_argument("--eval", nargs="?", const="", metavar="IDS", help="跑自评测回归集；可选逗号分隔用例 ID")
    ap.add_argument("--movecheck", action="store_true", help="搬家演练（临时复制数据，不调模型）")
    ap.add_argument("--doctor", action="store_true", help="只读体检：人格/记忆/会话/服务入口，不启动服务")
    a = ap.parse_args(argv)

    config.ensure_dirs()

    if a.qq or a.qq_check:
        from . import qq
        return qq.check() if a.qq_check else qq.run()

    if a.merge:
        from . import merge
        return merge.run()

    if a.sched:
        from . import sched
        return sched.run()

    if a.eval is not None:
        from . import evalrun
        ids = [x.strip() for x in a.eval.split(",") if x.strip()]
        known = {c["id"] for c in evalrun.CASES}
        unknown = sorted(set(ids) - known)
        if unknown:
            print("未知评测用例：" + ", ".join(unknown), file=sys.stderr)
            return 2
        out = evalrun.run(only=ids)
        return 0 if out["total"] and out["passed"] == out["total"] else 1

    if a.doctor:
        from . import doctor
        return doctor.run()

    if a.movecheck:
        from . import movecheck
        checks = movecheck.check()
        return 0 if checks and all(ok for _, ok, _ in checks) else 1

    if a.desktop:
        from . import appwin
        appwin.main()
        return 0

    if a.tk:
        from . import desktop
        desktop.main()
        return 0

    if a.web:
        from . import web
        web.serve(port=a.port)
        return 0

    if a.tools:
        for s in tools.SCHEMAS:
            print(s["function"]["name"], "-", s["function"]["description"])
        return 0
    if a.status:
        cmd_status()
        return 0
    if a.rebuild_index:
        idx = memory.build(force=True)
        print(f"索引重建：{len(idx['segs'])} 段")
        return 0
    if a.selftest:
        return cmd_selftest()
    if a.prompt:
        cmd_once(a.prompt, a.resume)
        return 0
    if not config.provider_ready():
        print("还没配置通道。先跑：python setup.py", file=sys.stderr)
        return 3
    cmd_repl(a.resume)
    return 0
