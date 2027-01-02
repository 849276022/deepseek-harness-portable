# -*- coding: utf-8 -*-
"""路径与配置。

数据与代码分开：代码在安装目录，数据在 NYH_HOME（默认安装目录下的 data/），
这样升级代码不动记忆，搬家只需要拷 data/。
"""
import json
import os
import pathlib

PKG_DIR = pathlib.Path(__file__).resolve().parent          # .../nyh
if getattr(__import__("sys"), "frozen", False):
    # PyInstaller onefile: __file__ lives in a temp dir, the exe's folder is home
    ROOT_DIR = pathlib.Path(__import__("sys").executable).resolve().parent
else:
    ROOT_DIR = PKG_DIR.parent                                   # 安装根

# 数据根：环境变量 > 安装根/data > ~/.nyh
HOME = pathlib.Path(os.environ.get("NYH_HOME") or (ROOT_DIR / "data"))
if not os.environ.get("NYH_HOME") and not (ROOT_DIR / "data").parent.exists():
    HOME = pathlib.Path(os.path.expanduser("~/.nyh"))

CONFIG_PATH = HOME / "config.json"
SOUL_DIR = HOME / "soul"
MEMORY_DIR = HOME / "memory"
SESSION_DIR = HOME / "sessions"
LOG_DIR = HOME / "logs"
SKILL_DIR = HOME / "skills"
INBOX_DIR = MEMORY_DIR / "inbox"
TEMPLATE_DIR = ROOT_DIR / "templates"

DEFAULT_CONFIG = {
    "provider": {
        "name": "ark",
        "base_url": "https://ark.cn-beijing.volces.com/api/plan/v3",
        "api_key": "",
        "model": "DeepSeek-V4.1-Flash",
    },
    "fallbacks": [],
    "agent": {
        "max_rounds": 14,
        "context_chars": 60000,
        "temperature": 0.3,
        "timeout": 180,
        "compress_keep_turns": 6,
        "rerank": True,
        "stream": True,
    },
    "tools": {
        "allow_cmd": True,
        "block_dangerous": True,
        "max_output": 6000,
        "workdir": "",
    },
    "models": {},
    "ui": {"port": 8899, "host": "127.0.0.1"},
    "qq": {"app_id": "", "app_secret": "", "sandbox": False},
    "persona": {"soul": "soul/SOUL.md", "user": "soul/USER.md",
                "memory": "memory/MEMORY.md", "memory_chars": 16000},
}


def ensure_dirs():
    for d in (HOME, SOUL_DIR, MEMORY_DIR, SESSION_DIR, LOG_DIR, SKILL_DIR, INBOX_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


_cache = None


def load(reload=False):
    global _cache
    if _cache is not None and not reload:
        return _cache
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            cfg = _merge(DEFAULT_CONFIG, json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except Exception as e:
            raise RuntimeError(f"config.json 读不了（{CONFIG_PATH}）：{e}")
    _cache = cfg
    return cfg


def save(cfg):
    global _cache
    HOME.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except Exception:
        pass
    _cache = cfg


def resolve(rel):
    """配置里的相对路径按 HOME 解析。"""
    p = pathlib.Path(rel)
    return p if p.is_absolute() else (HOME / p)


def provider_ready(cfg=None):
    cfg = cfg or load()
    p = cfg.get("provider") or {}
    return bool(p.get("base_url") and p.get("api_key") and p.get("model"))


def workdir(cfg=None):
    cfg = cfg or load()
    w = (cfg.get("tools") or {}).get("workdir") or ""
    return os.path.expanduser(w) if w else os.path.expanduser("~")
