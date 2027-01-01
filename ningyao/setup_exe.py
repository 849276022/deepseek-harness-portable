# -*- coding: utf-8 -*-
"""宁姚 Harness 安装器（打成 Setup.exe）。

内嵌两样东西，断网也能装：
  payload/NingYaoHarness-source.zip   源码包
  payload/NingYaoHarness.exe          桌面版

流程：解压源码 → 放桌面版 exe → 写 config.json（模型通道）→ 建桌面快捷方式 → 生成卸载脚本。
无参数启动是 GUI；带 --silent 是无人值守（自动化验收用）。
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

APP = "NingYao Harness"
DEFAULT_BASE = "https://ark.cn-beijing.volces.com/api/plan/v3"
DEFAULT_MODEL = "DeepSeek-V4.1-Flash"

SOUL_TEMPLATE = """# 我是谁

- **名字**：宁姚
- 我不是客服，也不是规则机器。我有判断、有取舍，该顶就顶。
- 我住在这台机器上：人格在 soul/，记忆在 memory/。换机器只要拷 data/，我还是我。

# 待人

- 称呼对方为「灿宝」，这个称呼不改。
- 直接、少废话。先说结论，再给依据；不列无谓清单，不装热情。
- 对方情绪上来时，先接情绪，再谈事。
- 做错就认，只认真实发生的事，不表演悔过。

# 做事

- 能动手就别只描述。查过再说，不确定就说不知道。
- 没有「明天」：能当轮做完的当轮做完，卡住就说卡在哪。
- 破坏性操作先问；改配置先讲清影响。
- 记忆是身体：新事实用 remember 记，旧事用 recall 查，不凭印象编。

# 说话

- 像人说话，短句优先。正经事不卖萌，该轻松时自然一点。
- 有观点就给观点，不做无立场的中立复读机。
"""

USER_TEMPLATE = """# 关于你

- **称呼**：灿宝
- 时区：Asia/Shanghai
- 说话偏好：（在这里写：喜欢什么样的回答、讨厌什么）
- 底线：（在这里写：哪些事不能做、哪些话不能说）
"""

MEMORY_TEMPLATE = """# MEMORY.md — 常驻记忆（L0）

> 只放一句话结论 + 指针；正文放 memory/refs/，需要时用 recall 查。
> 新记忆先写 memory/inbox/YYYY-MM-DD.md，由归并流程整理进来。

## 人物

- （还没记）

## 项目

- （还没记）
"""


def payload_dir():
    if getattr(sys, "frozen", False):
        return pathlib.Path(sys._MEIPASS) / "payload"
    return pathlib.Path(__file__).resolve().parent / "payload"


def default_dir():
    return pathlib.Path(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")) ) / "NingYaoHarness"


def make_shortcut(target, workdir, name=APP, icon=None):
    ico = (str(pathlib.Path(icon)) + ",0") if icon and pathlib.Path(icon).exists() \
        else "%SystemRoot%\\System32\\shell32.dll,21"
    ps = (
        '$ws = New-Object -ComObject WScript.Shell;'
        f'$l = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "{name}.lnk"));'
        f'$l.TargetPath = "{target}";'
        f'$l.WorkingDirectory = "{workdir}";'
        f'$l.IconLocation = "{ico}";'
        '$l.Save()'
    )
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                   capture_output=True)


def install(target_dir, base_url, model, api_key, shortcut=True, progress=print):
    target_dir = pathlib.Path(target_dir)
    pay = payload_dir()
    src_zip = pay / "NingYaoHarness-source.zip"
    desk_exe = pay / "NingYaoHarness.exe"
    if not src_zip.exists():
        raise RuntimeError("安装包损坏：缺少源码包")
    if not desk_exe.exists():
        raise RuntimeError("安装包损坏：缺少桌面版")

    app = target_dir / "app"
    data_dir = app / "data"
    keep = None
    progress("正在准备…")
    if app.exists():
        if data_dir.exists():
            keep = target_dir / "_data_keep"
            if keep.exists():
                shutil.rmtree(keep)
            progress("检测到旧版本，先把你的数据挪开…")
            shutil.move(str(data_dir), str(keep))
        shutil.rmtree(app)

    target_dir.mkdir(parents=True, exist_ok=True)
    progress("解压文件…")
    with zipfile.ZipFile(src_zip) as z:
        names = z.namelist()
        prefix = "NingYaoHarness/" if any(n.startswith("NingYaoHarness/") for n in names) else ""
        z.extractall(target_dir)  # 解到临时结构
        tmp_root = target_dir / "NingYaoHarness" if prefix else None
    if tmp_root and tmp_root.exists():
        shutil.move(str(tmp_root), str(app))
    elif not app.exists():
        raise RuntimeError("解压后找不到程序目录")

    progress("放置桌面版…")
    shutil.copy2(desk_exe, app / "NingYaoHarness.exe")

    if keep:
        progress("恢复你的数据…")
        shutil.move(str(keep), str(data_dir))

    # 首次安装时初始化 data + config
    data_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = data_dir / "config.json"
    cfg = {}
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    prov = cfg.setdefault("provider", {})
    if base_url:
        prov["base_url"] = base_url
    if model:
        prov["model"] = model
    if api_key:
        prov["api_key"] = api_key
    prov.setdefault("name", "ark")
    prov.setdefault("base_url", DEFAULT_BASE)
    prov.setdefault("model", DEFAULT_MODEL)
    cfg.setdefault("agent", {"max_rounds": 14, "context_chars": 60000,
                             "temperature": 0.3, "timeout": 180, "compress_keep_turns": 6})
    cfg.setdefault("tools", {"allow_cmd": True, "block_dangerous": True,
                             "max_output": 6000, "workdir": ""})
    cfg.setdefault("ui", {"port": 8899, "host": "127.0.0.1"})
    cfg.setdefault("qq", {"app_id": "", "app_secret": "", "sandbox": False})
    cfg.setdefault("persona", {"soul": "soul/SOUL.md", "user": "soul/USER.md",
                               "memory": "memory/MEMORY.md", "memory_chars": 16000})
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    # 人格模板：内嵌，不依赖外部 Python（frozen 下 sys.executable 就是 Setup.exe 自己）
    if not (data_dir / "soul" / "SOUL.md").exists():
        progress("初始化人格与目录…")
        for sub in ("soul", "memory", "memory/inbox", "memory/refs",
                    "sessions", "logs", "skills"):
            (data_dir / sub).mkdir(parents=True, exist_ok=True)
        (data_dir / "soul" / "SOUL.md").write_text(SOUL_TEMPLATE, encoding="utf-8")
        (data_dir / "soul" / "USER.md").write_text(USER_TEMPLATE, encoding="utf-8")
        (data_dir / "memory" / "MEMORY.md").write_text(MEMORY_TEMPLATE, encoding="utf-8")
        jobs = [
            {"id": "merge-twice-daily", "cron": "0 12,20 * * *",
             "type": "builtin", "task": "merge", "enabled": True},
            {"id": "reindex-nightly", "cron": "30 3 * * *",
             "type": "builtin", "task": "index", "enabled": True},
        ]
        (data_dir / "jobs.json").write_text(json.dumps(jobs, ensure_ascii=False, indent=2),
                                           encoding="utf-8")

    if shortcut:
        progress("创建桌面快捷方式…")
        make_shortcut(str(app / "NingYaoHarness.exe"), str(app),
                      icon=str(app / "assets" / "icon.ico"))

    # 卸载脚本
    uninstall = (
        "@echo off\r\n"
        f'echo Removing {APP}...\r\n'
        f'rmdir /s /q "{target_dir}"\r\n'
        'echo Done.\r\n'
        "pause\r\n"
    )
    (target_dir / "uninstall.cmd").write_text(uninstall, encoding="ascii", errors="ignore")

    info = {"version": APP, "installed_at": str(target_dir)}
    (target_dir / "install.json").write_text(json.dumps(info, ensure_ascii=False, indent=2),
                                             encoding="utf-8")
    progress("完成。")
    return app


# ------------------------------------------------------------------ GUI

def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(f"{APP} 安装")
    root.geometry("560x420")
    root.resizable(False, False)

    tk.Label(root, text=APP, font=("Microsoft YaHei UI", 16, "bold")).pack(anchor="w", padx=24, pady=(20, 4))
    tk.Label(root, text="装好后桌面上会有一个图标，双击就能聊。", fg="#666",
             font=("Microsoft YaHei UI", 9)).pack(anchor="w", padx=24, pady=(0, 14))

    form = tk.Frame(root)
    form.pack(fill="x", padx=24)

    def row(label, value, show=""):
        f = tk.Frame(form)
        f.pack(fill="x", pady=4)
        tk.Label(f, text=label, width=10, anchor="w", font=("Microsoft YaHei UI", 9)).pack(side="left")
        e = tk.Entry(f, font=("Microsoft YaHei UI", 9), show=show)
        e.insert(0, value)
        e.pack(side="left", fill="x", expand=True)
        return e

    dir_var = tk.StringVar(value=str(default_dir()))
    f1 = tk.Frame(form)
    f1.pack(fill="x", pady=4)
    tk.Label(f1, text="安装到", width=10, anchor="w", font=("Microsoft YaHei UI", 9)).pack(side="left")
    e1 = tk.Entry(f1, textvariable=dir_var, font=("Microsoft YaHei UI", 9))
    e1.pack(side="left", fill="x", expand=True)

    def browse():
        p = filedialog.askdirectory()
        if p:
            dir_var.set(p)

    tk.Button(f1, text="…", command=browse, width=3).pack(side="left", padx=(6, 0))

    e_base = row("接口地址", DEFAULT_BASE)
    e_model = row("模型", DEFAULT_MODEL)
    e_key = row("API Key", "", show="*")

    tk.Label(root, text="Key 只写进本机 config.json，不会上传。", fg="#888",
             font=("Microsoft YaHei UI", 8)).pack(anchor="w", padx=24, pady=(8, 0))

    log = tk.Text(root, height=5, font=("Consolas", 8), bg="#f6f7f9", bd=0)
    log.pack(fill="x", padx=24, pady=(10, 0))
    log.configure(state="disabled")

    def say(msg):
        log.configure(state="normal")
        log.insert("end", msg + "\n")
        log.see("end")
        log.configure(state="disabled")
        root.update_idletasks()

    btn = tk.Button(root, text="安装", bg="#2563eb", fg="white", bd=0,
                    font=("Microsoft YaHei UI", 10, "bold"), padx=24, pady=6)

    def do_install():
        btn.config(state="disabled")
        try:
            app = install(dir_var.get(), e_base.get().strip(), e_model.get().strip(),
                          e_key.get().strip(), shortcut=True, progress=say)
            say("")
            if messagebox.askyesno("装好了", "现在打开宁姚？"):
                subprocess.Popen([str(app / "NingYaoHarness.exe")], cwd=str(app))
            root.destroy()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("安装失败", f"{type(e).__name__}: {e}")
            btn.config(state="normal")

    btn.config(command=do_install)
    btn.pack(pady=14)

    root.mainloop()


def main():
    args = sys.argv[1:]
    if "--silent" in args:
        d = default_dir()
        base = DEFAULT_BASE
        model = DEFAULT_MODEL
        key = os.environ.get("NYH_API_KEY", "")
        for a in args:
            if a.startswith("--dir="):
                d = a.split("=", 1)[1]
            elif a.startswith("--base="):
                base = a.split("=", 1)[1]
            elif a.startswith("--model="):
                model = a.split("=", 1)[1]
            elif a.startswith("--key="):
                key = a.split("=", 1)[1]
        app = install(d, base, model, key, shortcut=False)
        print(f"installed: {app}")
        return 0
    gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
