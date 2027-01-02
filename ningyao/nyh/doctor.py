# -*- coding: utf-8 -*-
"""只读运行体检；绝不启动/停止服务或执行计划任务。"""
import json
import os
import pathlib
import socket
import subprocess
import time

from . import __version__, config, memory, persona


def _port(host, port, timeout=0.25):
    if not port:
        return {"configured": False, "listening": None}
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return {"configured": True, "listening": True}
    except OSError:
        return {"configured": True, "listening": False}


def _processes():
    """只读枚举进程命令行，失败则明确返回未知；不结束或创建进程。"""
    if os.name == "nt":
        script = "$p=Get-CimInstance Win32_Process; $p | Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]
    else:
        command = ["ps", "-eo", "pid=,args="]
    try:
        r = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=4)
        if r.returncode:
            return None, (r.stderr or "process listing failed")[:160]
        if os.name == "nt":
            rows = json.loads(r.stdout or "[]")
            if isinstance(rows, dict):
                rows = [rows]
            return rows, None
        rows = []
        for line in r.stdout.splitlines():
            parts = line.strip().split(None, 1)
            if len(parts) == 2:
                rows.append({"ProcessId": parts[0], "CommandLine": parts[1]})
        return rows, None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def _service_status():
    rows, error = _processes()
    if rows is None:
        return {"available": False, "error": error, "web": "unknown", "qq": "unknown", "scheduler": "unknown"}
    counts = {"web": 0, "qq": 0, "scheduler": 0}
    for row in rows:
        cmd = str(row.get("CommandLine") or "").lower()
        if not any(marker in cmd for marker in ("main.py", "ningyaoharness", "nyh")):
            continue
        if "--qq" in cmd:
            counts["qq"] += 1
        if "--sched" in cmd:
            counts["scheduler"] += 1
        if "--web" in cmd or "--desktop" in cmd or "appwin" in cmd:
            counts["web"] += 1
    return {"available": True,
            "web": "running" if counts["web"] else "not_found",
            "qq": "running" if counts["qq"] else "not_found",
            "scheduler": "running" if counts["scheduler"] else "not_found",
            "counts": counts}


def inspect():
    """返回可 JSON 序列化诊断数据，不输出凭据。"""
    cfg = config.load(reload=True)
    config.ensure_dirs()
    idx = memory.build()
    pstat = persona.status()
    jobs_path = config.HOME / "jobs.json"
    state_path = config.HOME / "jobs_state.json"
    sess_files = list(config.SESSION_DIR.glob("*.jsonl"))
    bad_sessions = []
    for path in sess_files:
        try:
            with path.open("r", encoding="utf-8", errors="replace") as f:
                for line_no, line in enumerate(f, 1):
                    if not line.strip():
                        continue
                    try:
                        rec = json.loads(line)
                        if not isinstance(rec, dict):
                            raise ValueError("not object")
                    except Exception:
                        bad_sessions.append({"session": path.stem, "line": line_no})
        except OSError as e:
            bad_sessions.append({"session": path.stem, "error": type(e).__name__})
    sched_state = {}
    if state_path.exists():
        try:
            sched_state = json.loads(state_path.read_text(encoding="utf-8"))
            if not isinstance(sched_state, dict):
                sched_state = {"_error": "jobs_state.json 不是对象"}
        except Exception as e:
            sched_state = {"_error": f"{type(e).__name__}: {e}"}
    ui = cfg.get("ui") or {}
    host = ui.get("host") or "127.0.0.1"
    port = ui.get("port") or 8899
    components = {
        "persona": {k: {"exists": v.get("exists"), "chars": v.get("chars")} for k, v in pstat.items() if isinstance(v, dict)},
        "memory_index_segments": len(idx.get("segs", [])),
        "sessions": {"count": len(sess_files), "bad_records": len(bad_sessions), "examples": bad_sessions[:10]},
        "scheduler": {"jobs_file_exists": jobs_path.exists(), "state_file_exists": state_path.exists(),
                      "state_entries": len(sched_state) if isinstance(sched_state, dict) else 0,
                      "state_error": sched_state.get("_error") if isinstance(sched_state, dict) else "invalid"},
        "endpoints": {"web": _port(host, port), "web_host": host, "web_port": port,
                      "processes": _service_status(),
                      "qq": {"configured": bool((cfg.get("qq") or {}).get("app_id") and (cfg.get("qq") or {}).get("app_secret")),
                             "live": "not_probed (no connection opened)"},
                      "scheduler": {"live": "process status is in processes.scheduler"}},
        "data_root": str(config.HOME),
        "data_root_writable": os.access(config.HOME, os.W_OK),
        "version": __version__,
        "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    return components


def run():
    result = inspect()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    bad = result["sessions"]["bad_records"] or result["scheduler"]["state_error"]
    return 1 if bad else 0
