# -*- coding: utf-8 -*-
"""定时任务：一个够用的 cron（5 段表达式），不依赖 Hermes 的调度器。

- 任务定义在 data/jobs.json
- 每 20 秒 tick 一次，同一任务同一分钟只触发一次（落 jobs_state.json）
- 两种任务：type=script（跑命令） / type=prompt（跑一轮 agent）
- 执行在子线程，一个任务卡住不影响别的任务和下一次 tick
"""
import datetime
import json
import pathlib
import subprocess
import threading
import time
import traceback

from . import agent as agent_mod
from . import config

LOCK = threading.Lock()


# ---------------------------------------------------------------- cron 解析

def _field_match(field, value, lo, hi):
    if field == "*":
        return True
    for part in field.split(","):
        part = part.strip()
        if part.startswith("*/"):
            step = int(part[2:])
            if step <= 0:
                continue
            if (value - lo) % step == 0:
                return True
        elif "-" in part:
            a, _, b = part.partition("-")
            if int(a) <= value <= int(b):
                return True
        else:
            if int(part) == value:
                return True
    return False


def match(expr, dt):
    """标准 5 段：分 时 日 月 周（0/7=周日）。"""
    try:
        parts = expr.split()
        if len(parts) != 5:
            return False
        minute, hour, dom, mon, dow = parts
        # cron 周日=0，Python weekday 周一=0
        py_dow = (dt.weekday() + 1) % 7
        return (_field_match(minute, dt.minute, 0, 59)
                and _field_match(hour, dt.hour, 0, 23)
                and _field_match(dom, dt.day, 1, 31)
                and _field_match(mon, dt.month, 1, 12)
                and (_field_match(dow, py_dow, 0, 6) or
                     (dow.strip() == "7" and py_dow == 0)))
    except Exception:
        return False


def describe(expr):
    return expr


# ---------------------------------------------------------------- 任务

class Scheduler:
    def __init__(self, log=print):
        self.log = log
        self.state_path = config.HOME / "jobs_state.json"
        self.jobs_path = config.HOME / "jobs.json"
        self.state = {}
        self._load_state()
        self._mark_orphaned_runs()

    def _load_state(self):
        if self.state_path.exists():
            try:
                self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
            except Exception:
                self.state = {}

    def _save_state(self):
        with LOCK:
            self.state_path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2),
                                       encoding="utf-8")

    def _record(self, jid, **fields):
        with LOCK:
            row = dict(self.state.get(jid) or {})
            row.update(fields)
            self.state[jid] = row
            self.state_path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2),
                                       encoding="utf-8")

    def _claim(self, jid, now):
        key = now.strftime("%Y-%m-%d %H:%M")
        with LOCK:
            row = self.state.get(jid) or {}
            if row.get("last_fired") == key or row.get("last_status") == "running":
                return False
            row.update(last_fired=key, last_status="running", last_error="",
                       started_at=now.isoformat(timespec="seconds"))
            self.state[jid] = row
            self.state_path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")
            return True

    def _mark_orphaned_runs(self):
        """启动时将上次进程遗留的 running 标成 interrupted；绝不自动重跑。"""
        changed = False
        with LOCK:
            for jid, row in self.state.items():
                if isinstance(row, dict) and row.get("last_status") == "running":
                    row["last_status"] = "interrupted"
                    row["last_error"] = "进程退出时任务仍在运行；为避免重复副作用，未自动重跑"
                    changed = True
            if changed:
                self.state_path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2),
                                           encoding="utf-8")
        return changed

    def jobs(self):
        if not self.jobs_path.exists():
            return []
        try:
            d = json.loads(self.jobs_path.read_text(encoding="utf-8"))
        except Exception as e:
            self.log(f"[sched] jobs.json 读不了：{e}")
            return []
        return [j for j in d if j.get("enabled", True)]

    def due(self, now):
        """返回本分钟该触发的任务（不执行，便于测试）。"""
        out = []
        for j in self.jobs():
            jid = j.get("id") or j.get("cron", "job")
            if not match(j.get("cron", ""), now):
                continue
            key = now.strftime("%Y-%m-%d %H:%M")
            if self.state.get(jid, {}).get("last_fired") == key:
                continue
            if self.state.get(jid, {}).get("last_status") == "running":
                continue
            out.append(j)
        return out

    def run_job(self, j):
        jid = j.get("id") or j.get("cron", "job")
        kind = j.get("type", "script")
        started = datetime.datetime.now()
        self.log(f"[sched] 触发 {jid}（{kind}）")
        self._record(jid, last_fired=started.strftime("%Y-%m-%d %H:%M"),
                     last_status="running", last_error="", started_at=started.isoformat(timespec="seconds"))
        ok, err = True, ""
        try:
            if kind == "script":
                res = subprocess.run(["bash", "-lc", j.get("command", "")],
                                     capture_output=True, text=True,
                                     timeout=int(j.get("timeout", 300)),
                                     cwd=config.workdir())
                out = (res.stdout or "").strip()
                if out:
                    self.log(f"[sched] {jid} 输出：{out[:200]}")
                if res.returncode != 0:
                    ok = False
                    err = f"exit {res.returncode}: {(res.stderr or '')[:300]}"
            elif kind == "prompt":
                sid = f"job_{jid}"
                try:
                    sess = agent_mod.Session.load(sid)
                except Exception:
                    sess = agent_mod.Session(sid=sid)
                a = agent_mod.Agent(session=sess)
                out = a.run(j.get("prompt", ""))
                self.log(f"[sched] {jid} 回复：{(out or '')[:200]}")
            elif kind == "builtin":
                task = j.get("task")
                if task == "merge":
                    from . import merge
                    st = merge.merge()
                    self.log(f"[sched] merge：新增 {st['added']}、重复 {st['dup']}")
                elif task == "index":
                    from . import memory
                    idx = memory.build(force=True)
                    self.log(f"[sched] 索引重建：{len(idx['segs'])} 段")
                else:
                    ok, err = False, f"未知内置任务 {task}"
            else:
                ok = False
                err = f"未知任务类型 {kind}"
        except subprocess.TimeoutExpired:
            ok, err = False, "超时"
        except Exception as e:  # noqa: BLE001
            ok, err = False, f"{type(e).__name__}: {e}"
            self.log("[sched] " + traceback.format_exc(limit=2))
        self._record(jid,
                     last_status="ok" if ok else "error",
                     last_error=err,
                     duration_s=round((datetime.datetime.now() - started).total_seconds(), 1),
                     finished_at=datetime.datetime.now().isoformat(timespec="seconds"))
        self.log(f"[sched] {jid} 结束：{'ok' if ok else 'error'}" + (f"（{err}）" if err else ""))

    def tick(self, now=None):
        now = now or datetime.datetime.now()
        fired = []
        for j in self.due(now):
            jid = j.get("id") or j.get("cron", "job")
            if not self._claim(jid, now):
                continue
            fired.append(j)
            threading.Thread(target=self.run_job, args=(j,), daemon=True).start()
        if not fired:
            return fired
        return fired

    def run_forever(self, interval=20):
        config.ensure_dirs()
        n = len(self.jobs())
        self.log(f"[sched] 启动：{n} 个任务，每 {interval}s 检查一次  Ctrl+C 退出")
        for j in self.jobs():
            self.log(f"  - {j.get('id')}  {j.get('cron')}  {j.get('type')}")
        try:
            while True:
                self.tick()
                time.sleep(interval)
        except KeyboardInterrupt:
            self.log("\n[sched] 已停止")


def run():
    config.ensure_dirs()
    Scheduler().run_forever()
    return 0
