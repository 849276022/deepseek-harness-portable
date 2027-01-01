# -*- coding: utf-8 -*-
"""桌面窗口套壳：起本地 Web 服务，用 Edge 的 --app 模式开一个独立窗口（无地址栏）。

窗口关掉 = 进程退出。没有 Edge 就退回默认浏览器。
"""
import os
import pathlib
import subprocess
import threading
import time
import webbrowser

from . import config, web


def find_edge():
    cands = []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cands.append(pathlib.Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    for c in cands:
        if c.exists():
            return str(c)
    return ""


def _hold():
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def main():
    srv = web.make_server()
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    edge = find_edge()
    try:
        if edge:
            profile = config.HOME / "edge-profile"
            profile.mkdir(parents=True, exist_ok=True)
            w, h = 1000, 640
            try:
                import ctypes
                sw = ctypes.windll.user32.GetSystemMetrics(0)
                sh = ctypes.windll.user32.GetSystemMetrics(1)
                if sw and sh:
                    w = min(w, int(sw * 0.86))
                    h = min(h, int(sh * 0.86))
            except Exception:
                pass
            args = [edge, f"--app={url}", f"--user-data-dir={profile}",
                    f"--window-size={w},{h}", "--no-first-run",
                    "--disable-features=msEdgeFirstRunExperience"]
            try:
                subprocess.Popen(args).wait()
            except Exception:
                webbrowser.open(url)
                _hold()
        else:
            webbrowser.open(url)
            _hold()
    finally:
        srv.shutdown()
        srv.server_close()
