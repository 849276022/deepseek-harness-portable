# -*- coding: utf-8 -*-
"""桌面版窗口（tkinter）。

一个窗口 = 一次对话，背后还是同一个 Agent、同一份记忆。
打包成 exe 后双击就能用，不需要终端。

调试钩子：环境变量 NYH_DESKTOP_AUTOCLOSE=秒 会让窗口自己关（只用于自动化验证）。
"""
import os
import pathlib
import sys
import threading
import tkinter as tk
from tkinter import scrolledtext

from . import __version__, agent as agent_mod, config, body

BG = "#0f1115"
BAR = "#161a22"
INPUT_BG = "#0c0e12"
FG = "#e7e9ec"
DIM = "#7c8695"
BLUE = "#74a9ff"
GRAY = "#5d6878"
RED = "#ff6b6b"
FONT = ("Microsoft YaHei UI", 10)
FONT_B = ("Microsoft YaHei UI", 10, "bold")


class Desktop:
    def __init__(self, session_id=None):
        config.ensure_dirs()
        self.busy = False
        self.session = (agent_mod.Session.load(session_id) if session_id
                        else agent_mod.Session())
        self.agent = None
        self.root = tk.Tk()
        self.root.title("宁姚")
        try:
            for cand in (pathlib.Path(sys.executable).resolve().parent / "assets" / "icon.ico",
                         pathlib.Path(__file__).resolve().parent.parent / "assets" / "icon.ico"):
                if cand.exists():
                    self.root.iconbitmap(str(cand))
                    break
        except Exception:
            pass
        self.root.geometry("980x700")
        self.root.minsize(760, 540)
        self.root.configure(bg=BG)
        self._ui()
        self._history()
        auto = os.environ.get("NYH_DESKTOP_AUTOCLOSE")
        if auto:
            self.root.after(int(float(auto) * 1000), self.root.destroy)
        auto_send = os.environ.get("NYH_DESKTOP_AUTOSEND")
        if auto_send:
            self.root.after(600, lambda: (self.input.insert("1.0", auto_send), self.send()))

    # ---------------------------------------------------------------- UI
    def _ui(self):
        bar = tk.Frame(self.root, bg=BAR, height=46)
        bar.pack(fill="x")
        tk.Label(bar, text="宁姚", bg=BAR, fg=FG,
                 font=("Microsoft YaHei UI", 13, "bold")).pack(side="left", padx=(16, 10), pady=9)
        self.sub_lbl = tk.Label(bar, text=self._sub_text(), bg=BAR, fg=DIM,
                                font=("Microsoft YaHei UI", 9))
        self.sub_lbl.pack(side="left")
        tk.Button(bar, text="新对话", command=self.new_chat, bg=BAR, fg=FG, bd=0,
                  relief="flat", activebackground="#202632", activeforeground=FG,
                  font=("Microsoft YaHei UI", 9)).pack(side="right", padx=12)
        tk.Button(bar, text="模型", command=self.open_settings, bg=BAR, fg=BLUE, bd=0,
                  relief="flat", activebackground="#202632", activeforeground=BLUE,
                  font=("Microsoft YaHei UI", 9)).pack(side="right")

        self.chat = scrolledtext.ScrolledText(
            self.root, bg=BG, fg=FG, bd=0, relief="flat", wrap="word",
            font=FONT, padx=20, pady=14, insertbackground=FG, spacing1=4, spacing3=8)
        self.chat.pack(fill="both", expand=True)
        self.chat.configure(state="disabled")
        self.chat.tag_config("u", foreground=BLUE, font=("Microsoft YaHei UI", 9, "bold"))
        self.chat.tag_config("n", foreground=FG, font=("Microsoft YaHei UI", 9, "bold"))
        self.chat.tag_config("tool", foreground=GRAY, font=("Microsoft YaHei UI", 8))
        self.chat.tag_config("err", foreground=RED, font=FONT)
        self.chat.tag_config("body", foreground=FG, font=FONT, lmargin1=8, lmargin2=8)
        self.chat.tag_config("body_u", foreground="#cfd8e6", font=FONT, lmargin1=8, lmargin2=8)

        bottom = tk.Frame(self.root, bg=BAR)
        bottom.pack(fill="x")
        self.input = tk.Text(bottom, height=3, bg=INPUT_BG, fg=FG, bd=0, relief="flat",
                             padx=12, pady=10, font=FONT, insertbackground=FG, wrap="word")
        self.input.pack(side="left", fill="both", expand=True, padx=(12, 8), pady=10)
        self.input.bind("<Return>", self._enter)
        self.send_btn = tk.Button(bottom, text="发送", command=self.send, bg="#2563eb",
                                  fg="white", bd=0, relief="flat", font=FONT_B,
                                  activebackground="#1d4ed8", activeforeground="white",
                                  padx=18, pady=8)
        self.send_btn.pack(side="right", padx=(0, 12), pady=10)
        self.status = tk.Label(self.root, text="就绪", bg=BG, fg=DIM, anchor="w",
                               font=("Microsoft YaHei UI", 8))
        self.status.pack(fill="x", padx=18, pady=(0, 6))
        self.input.focus_set()

    def _sub_text(self):
        model = (config.load().get("provider") or {}).get("model", "?")
        return f"v{__version__} · {model}"

    def _refresh_sub(self):
        try:
            self.sub_lbl.config(text=self._sub_text())
        except Exception:
            pass

    # ---------------------------------------------------------------- 模型设置
    def open_settings(self):
        cfg = config.load(reload=True)
        prov = dict(cfg.get("provider") or {})
        win = tk.Toplevel(self.root)
        win.title("模型设置")
        win.configure(bg=BG)
        win.geometry("700x600")
        win.transient(self.root)

        tk.Label(win, text="主通道", bg=BG, fg=FG, font=FONT_B).pack(anchor="w", padx=16, pady=(14, 2))

        def field(parent, label, value, secret=False, width=0):
            row = tk.Frame(parent, bg=BG)
            row.pack(fill="x", padx=16, pady=2)
            tk.Label(row, text=label, width=9, anchor="w", bg=BG, fg=DIM, font=FONT).pack(side="left")
            e = tk.Entry(row, bg=INPUT_BG, fg=FG, insertbackground=FG, bd=0, relief="flat",
                         font=FONT, show=("*" if secret else ""), width=width or 40)
            e.insert(0, str(value or ""))
            e.pack(side="left", fill="x", expand=True, ipady=4)
            return e

        main = {
            "name": field(win, "名称", prov.get("name", "")),
            "base_url": field(win, "Base URL", prov.get("base_url", "")),
            "model": field(win, "模型", prov.get("model", "")),
            "api_key": field(win, "API Key", prov.get("api_key", ""), secret=True),
        }

        tk.Label(win, text="备用通道（主通道失败时按顺序试）", bg=BG, fg=FG,
                 font=FONT_B).pack(anchor="w", padx=16, pady=(14, 2))
        fb_box = tk.Frame(win, bg=BG)
        fb_box.pack(fill="x", padx=16)
        rows = []

        def add_row(d=None):
            d = d or {}
            row = tk.Frame(fb_box, bg=BG)
            row.pack(fill="x", pady=2)
            cells = {}
            for key, w in (("name", 10), ("base_url", 28), ("model", 16), ("api_key", 20)):
                e = tk.Entry(row, bg=INPUT_BG, fg=FG, insertbackground=FG, bd=0, relief="flat",
                             font=("Microsoft YaHei UI", 9), width=w,
                             show=("*" if key == "api_key" else ""))
                e.insert(0, str(d.get(key, "") or ""))
                e.pack(side="left", padx=(0, 4), ipady=3)
                cells[key] = e

            def drop(cells=cells, row=row):
                rows.remove(cells)
                row.destroy()

            tk.Button(row, text="×", command=drop, bg=BG, fg=RED, bd=0, relief="flat",
                      font=("Microsoft YaHei UI", 9)).pack(side="left")
            rows.append(cells)

        for f in (cfg.get("fallbacks") or []):
            if isinstance(f, dict):
                add_row(f)

        tk.Button(win, text="＋ 添加备用通道", command=add_row, bg=BAR, fg=FG, bd=0,
                  relief="flat", font=("Microsoft YaHei UI", 9)).pack(anchor="w", padx=16, pady=6)

        status = tk.Label(win, text="", bg=BG, fg=DIM, font=FONT, anchor="w", wraplength=640,
                          justify="left")
        status.pack(anchor="w", padx=16, pady=(6, 0))

        def collect():
            cfg2 = config.load(reload=True)
            cfg2["provider"] = {k: e.get().strip() for k, e in main.items()}
            fbs = []
            for cells in rows:
                d = {k: e.get().strip() for k, e in cells.items()}
                if d.get("base_url") and d.get("model"):
                    fbs.append(d)
            cfg2["fallbacks"] = fbs
            return cfg2

        def apply_save():
            config.save(collect())
            self.agent = None
            self._refresh_sub()

        def save():
            apply_save()
            status.config(text="已保存，下一句就用新通道。", fg=BLUE)

        def test():
            apply_save()
            status.config(text="正在 ping…", fg=DIM)

            def work():
                try:
                    ps = agent_mod.providers(collect())
                    if not ps:
                        raise RuntimeError("没有可用通道（base_url / api_key / model 要填全）")
                    p = ps[0]
                    r = p.chat([{"role": "user", "content": "ping"}], None, timeout=40)
                    msg = (((r.get("choices") or [{}])[0].get("message") or {})
                           .get("content") or "").strip().replace("\n", " ")
                    win.after(0, lambda: status.config(
                        text=f"✓ {p.name} / {p.model} 通了：{msg[:50]}", fg=BLUE))
                except Exception as e:  # noqa: BLE001
                    err = f"{type(e).__name__}: {str(e)[:150]}"
                    win.after(0, lambda: status.config(text=f"✗ 失败：{err}", fg=RED))

            threading.Thread(target=work, daemon=True).start()

        bar = tk.Frame(win, bg=BG)
        bar.pack(fill="x", padx=16, pady=12)
        tk.Button(bar, text="保存并测试", command=test, bg="#2563eb", fg="white", bd=0,
                  relief="flat", font=FONT_B, activebackground="#1d4ed8",
                  activeforeground="white", padx=14, pady=6).pack(side="left")
        tk.Button(bar, text="保存", command=save, bg=BAR, fg=FG, bd=0, relief="flat",
                  font=FONT, padx=14, pady=6).pack(side="left", padx=8)
        tk.Button(bar, text="关闭", command=win.destroy, bg=BAR, fg=DIM, bd=0, relief="flat",
                  font=FONT, padx=14, pady=6).pack(side="right")

    # ---------------------------------------------------------------- 内容
    def _append(self, who, text, who_tag, body_tag):
        self.chat.configure(state="normal")
        self.chat.insert("end", f"{who}\n", (who_tag,))
        self.chat.insert("end", (text or "（空）") + "\n\n", (body_tag,))
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _tool_line(self, name, detail=""):
        self.chat.configure(state="normal")
        self.chat.insert("end", f"  · {name}{detail}\n", ("tool",))
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _history(self):
        for m in self.session.messages:
            role, content = m.get("role"), (m.get("content") or "").strip()
            if not content:
                continue
            if role == "user":
                self._append("你", content, "u", "body_u")
            elif role == "assistant":
                self._append("宁姚", content, "n", "body")

    def new_chat(self):
        if self.busy:
            return
        self.session = agent_mod.Session()
        self.agent = None
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        self.status.config(text="新对话")

    # ---------------------------------------------------------------- 发送
    def _enter(self, event):
        if event.state & 0x0001:  # Shift+Enter 换行
            return None
        self.send()
        return "break"

    def send(self):
        if self.busy:
            return
        text = self.input.get("1.0", "end").strip()
        if not text:
            return
        self.input.delete("1.0", "end")
        self._append("你", text, "u", "body_u")
        self.busy = True
        self.status.config(text="宁姚在想…")
        self.send_btn.config(state="disabled")
        threading.Thread(target=self._run, args=(text,), daemon=True).start()

    def _on_event(self, kind, data):
        envelope = body.event(kind, "desktop", session=self.session.sid,
                              message=data.get("text") if kind in ("text", "delta") else None,
                              data=data)
        self.last_body_event = envelope
        if kind == "tool_call":
            self.root.after(0, self._tool_line, data.get("name", "?"))
        elif kind == "text":
            self.root.after(0, lambda: self.status.config(text="宁姚在想…"))
        elif kind == "error":
            self.root.after(0, lambda: self.status.config(text="通道出错"))

    def _run(self, text):
        try:
            if self.agent is None:
                self.agent = agent_mod.Agent(session=self.session, on_event=self._on_event)
            reply = self.agent.run(text)
        except Exception as e:  # noqa: BLE001
            reply = f"（出错了：{type(e).__name__}: {e}）"
            self.root.after(0, lambda: self._append("宁姚", reply, "n", "err"))
        else:
            self.root.after(0, self._append, "宁姚", reply, "n", "body")
        finally:
            self.root.after(0, self._idle)

    def _idle(self):
        self.busy = False
        self.send_btn.config(state="normal")
        self.status.config(text="就绪")
        self.input.focus_set()


def main():
    import sys
    sid = None
    for a in sys.argv[1:]:
        if a.startswith("--resume="):
            sid = a.split("=", 1)[1]
        elif a.startswith("--resume") and sid is None:
            pass
    Desktop(sid).root.mainloop()
