# -*- coding: utf-8 -*-
"""搬家演练：把数据拷到一个全新目录，用 NYH_HOME 指过去，看还活不活。

不调模型（不烧钱）：只验 --status 起得来、记忆索引建得起来、人格+检索可用。
用法：python main.py --movecheck
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

from . import config


def _copy_data(dst):
    for name in ("config.json", "facts.jsonl", "todos.json", "mcp.json"):
        p = config.HOME / name
        if p.exists():
            shutil.copy2(p, dst / name)
    for d in ("soul", "memory"):
        src = config.HOME / d
        if src.exists():
            shutil.copytree(src, dst / d)


def check(timeout=180, verbose=True):
    """返回 [(name, ok, detail)]。"""
    checks = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="nyh-move-"))
    try:
        _copy_data(tmp)
        env = dict(os.environ)
        env["NYH_HOME"] = str(tmp)
        main_py = str(config.ROOT_DIR / "main.py")
        r = subprocess.run([sys.executable, main_py, "--status"], capture_output=True,
                           timeout=timeout, env=env, encoding="utf-8", errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        checks.append(("搬到新目录能 --status", r.returncode == 0, out.strip()[-160:]))
        m = re.search(r"记忆索引：(\d+)\s*段", out)
        seg = int(m.group(1)) if m else 0
        checks.append(("记忆索引建得起来（段数>0）", seg > 0, f"{seg} 段"))
        code = ("import sys; from nyh import persona, memory; "
                "t = persona.build(); "
                "hits = memory.search('宁姚', top_k=1); "
                "print('OK' if (len(t) > 200 and hits) else 'NO')")
        r2 = subprocess.run([sys.executable, "-c", code], cwd=str(config.ROOT_DIR),
                            capture_output=True, timeout=timeout, env=env,
                            encoding="utf-8", errors="replace")
        detail = ((r2.stdout or "") + (r2.stderr or "")).strip()[-160:]
        checks.append(("人格+检索在搬家后可用", "OK" in (r2.stdout or ""), detail))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if verbose:
        for name, ok, detail in checks:
            print(("✓ " if ok else "✗ ") + name + ("" if ok else f"  → {detail}"))
        print(f"\n搬家演练：{sum(1 for _, ok, _ in checks if ok)}/{len(checks)} 通过")
    return checks
