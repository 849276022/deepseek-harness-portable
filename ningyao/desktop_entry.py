# -*- coding: utf-8 -*-
"""桌面版入口（给 PyInstaller 打包用）。窗口模式没有控制台，异常要落盘 + 弹窗。"""
import multiprocessing
import pathlib
import sys
import traceback


def _report(exc):
    try:
        base = pathlib.Path(sys.executable).resolve().parent
        d = base / "logs"
        d.mkdir(parents=True, exist_ok=True)
        (d / "desktop-error.log").write_text(traceback.format_exc(), encoding="utf-8")
    except Exception:
        pass
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror("宁姚启动失败",
                            f"{type(exc).__name__}: {exc}\n\n日志：logs\\desktop-error.log")
        r.destroy()
    except Exception:
        pass


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        from nyh.desktop import main
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        _report(e)
        sys.exit(1)
