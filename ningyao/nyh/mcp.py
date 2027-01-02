# -*- coding: utf-8 -*-
"""MCP 客户端（stdio）：零依赖 JSON-RPC 2.0，每行一个 JSON。

配置两处任选（合并，后者覆盖同名）：
  1) data/mcp.json:  {"servers": {"名字": {"command": "npx", "args": ["-y", "..."], "env": {...}, "cwd": "..."}}}
  2) config.json:    "mcp": {"servers": {...}}

每次调用起一个进程：initialize → notifications/initialized → tools/list 或 tools/call → 关掉。
（不常驻，慢 ~0.5s，但不会留下僵尸进程，也不会因为服务端挂掉把整个会话带死。）
"""
import json
import os
import queue
import subprocess
import threading
import time

from . import __version__, config

DEFAULT_TIMEOUT = 60


def _file_servers():
    p = config.HOME / "mcp.json"
    if not p.exists():
        return {}
    try:
        return (json.loads(p.read_text(encoding="utf-8")) or {}).get("servers") or {}
    except Exception:
        return {}


def servers(cfg=None):
    """合并 data/mcp.json 与 config.json 里的 mcp.servers。"""
    cfg = cfg or config.load()
    m = cfg.get("mcp") or {}
    if isinstance(m, dict) and isinstance(m.get("servers"), dict):
        m = m["servers"]
    out = dict(_file_servers())
    if isinstance(m, dict):
        out.update(m)
    return {k: v for k, v in out.items() if isinstance(v, dict) and v.get("command")}


class Session:
    def __init__(self, spec, timeout=DEFAULT_TIMEOUT):
        self.spec = spec
        self.timeout = timeout
        self._id = 0
        self._q = queue.Queue()
        self.err = []
        cmd = [str(spec["command"])] + [str(a) for a in (spec.get("args") or [])]
        env = dict(os.environ)
        env.update({str(k): str(v) for k, v in (spec.get("env") or {}).items()})
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=spec.get("cwd") or None, env=env)
        threading.Thread(target=self._reader, daemon=True).start()
        threading.Thread(target=self._drain_err, daemon=True).start()

    def _reader(self):
        try:
            for line in self.proc.stdout:
                line = line.strip()
                if line:
                    self._q.put(line)
        except Exception:
            pass

    def _drain_err(self):
        try:
            for line in self.proc.stderr:
                self.err.append(line.decode("utf-8", "replace").strip()[:200])
                if len(self.err) > 20:
                    self.err.pop(0)
        except Exception:
            pass

    def _send(self, obj):
        self.proc.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def notify(self, method, params=None):
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def request(self, method, params=None, timeout=None):
        self._id += 1
        rid = self._id
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        deadline = time.time() + float(timeout or self.timeout)
        while time.time() < deadline:
            try:
                line = self._q.get(timeout=max(0.05, deadline - time.time()))
            except queue.Empty:
                break
            try:
                msg = json.loads(line.decode("utf-8", "replace") if isinstance(line, bytes) else line)
            except Exception:
                continue
            if msg.get("id") == rid:
                if "error" in msg:
                    e = msg.get("error") or {}
                    raise RuntimeError(f"MCP 错误：{e.get('message') or e}")
                return msg.get("result") or {}
        tail = "；".join(self.err[-3:])
        raise TimeoutError(f"MCP {method} 超时（{timeout or self.timeout}s）" + (f"：{tail}" if tail else ""))

    def init(self):
        r = self.request("initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "nyh", "version": __version__},
        })
        self.notify("notifications/initialized")
        return r

    def close(self):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=3)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


def _run(server, fn, timeout=DEFAULT_TIMEOUT):
    spec = servers().get(server)
    if not spec:
        raise KeyError(f"没有配置 MCP 服务「{server}」（data/mcp.json 的 servers）")
    s = Session(spec, timeout=timeout)
    try:
        s.init()
        return fn(s)
    finally:
        s.close()


def list_tools(server, timeout=30):
    return _run(server, lambda s: (s.request("tools/list", timeout=timeout).get("tools") or []),
                timeout=timeout)


def flatten(result):
    """把 tools/call 的 result 变成一段文字。"""
    if not isinstance(result, dict):
        return str(result)
    parts = []
    for c in result.get("content") or []:
        if isinstance(c, dict):
            if c.get("type") == "text":
                parts.append(str(c.get("text") or ""))
            elif c.get("type") == "resource":
                res = c.get("resource") or {}
                parts.append(str(res.get("text") or res.get("uri") or ""))
            else:
                parts.append(json.dumps(c, ensure_ascii=False)[:500])
    if parts:
        out = "\n".join(p for p in parts if p)
    else:
        out = json.dumps(result, ensure_ascii=False)
    if result.get("isError"):
        out = "[MCP 工具报错] " + out
    return out


def call_tool(server, tool, arguments=None, timeout=DEFAULT_TIMEOUT):
    r = _run(server, lambda s: s.request("tools/call", {"name": tool, "arguments": arguments or {}},
                                         timeout=timeout), timeout=timeout)
    return flatten(r)
