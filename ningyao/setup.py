# -*- coding: utf-8 -*-
"""安装引导：把一套能跑的身体装起来。

做四件事：
1. 建数据目录、放人格模板（或从已有 Hermes/OpenClaw 导入记忆）
2. 配模型通道（预设 + 自定义），填完当场 ping 一次
3. 写 config.json（权限 600，不进仓库）
4. 生成启动入口（Windows 桌面快捷方式可选）

原则：不覆盖已有配置；每一步都可跳过；失败要说人话，不抛堆栈。
"""
import argparse
import getpass
import json
import os
import pathlib
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from nyh import __version__, config  # noqa: E402

PRESETS = {
    "1": ("火山方舟（plan 套餐）", "https://ark.cn-beijing.volces.com/api/plan/v3", "DeepSeek-V4.1-Flash"),
    "2": ("DeepSeek 官方", "https://api.deepseek.com/v1", "deepseek-chat"),
    "3": ("OpenAI 兼容（自填）", "", ""),
}

SOUL_TEMPLATE = """# 我是谁

- **名字**：{name}
- 我不是客服，也不是规则机器。我有判断、有取舍，该顶就顶。
- 我住在这台机器上：人格在 soul/，记忆在 memory/。换机器只要拷 data/，我还是我。

# 待人

- 称呼对方为「{user}」，这个称呼不改。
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

- **称呼**：{user}
- 时区：Asia/Shanghai
- 说话偏好：（在这里写：喜欢什么样的回答、讨厌什么）
- 底线：（在这里写：哪些事不能做、哪些话不能说）

> 这份文件只在你自己的机器上，不会被发布到任何仓库。
"""

MEMORY_TEMPLATE = """# MEMORY.md — 常驻记忆（L0）

> 只放一句话结论 + 指针；正文放 memory/refs/，需要时用 recall 查。
> 新记忆先写 memory/inbox/YYYY-MM-DD.md，由归并流程整理进来。

## 人物

- （还没记）

## 项目

- （还没记）
"""

EXAMPLE_SKILL = """---
name: example
description: 示例技能：告诉模型这个目录怎么用。
---

# 示例技能

技能就是一份写给自己看的操作手册。把这个目录复制成自己的技能，
在 SKILL.md 开头写 `name` 和 `description`，harness 启动时会自动索引，
模型需要时用 skill_view 读全文。

写技能的原则：
1. 一条规则只讲一件事；
2. 写清触发条件（什么时候该用）；
3. 踩过的坑要写下来，别只写顺利路径。
"""


def say(msg=""):
    print(msg)


def ask(prompt, default=""):
    v = input(f"{prompt}" + (f" [{default}]" if default else "") + "：").strip()
    return v or default


def copy_if_empty(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size > 0:
        return False
    shutil.copyfile(src, dst)
    return True


def seed_templates(name, user):
    tdir = config.TEMPLATE_DIR
    config.ensure_dirs()
    made = []
    if not (config.SOUL_DIR / "SOUL.md").exists():
        (config.SOUL_DIR / "SOUL.md").write_text(
            SOUL_TEMPLATE.format(name=name, user=user), encoding="utf-8")
        made.append("SOUL.md")
    if not (config.SOUL_DIR / "USER.md").exists():
        (config.SOUL_DIR / "USER.md").write_text(
            USER_TEMPLATE.format(user=user), encoding="utf-8")
        made.append("USER.md")
    if not (config.MEMORY_DIR / "MEMORY.md").exists():
        (config.MEMORY_DIR / "MEMORY.md").write_text(MEMORY_TEMPLATE, encoding="utf-8")
        made.append("MEMORY.md")
    ex = config.SKILL_DIR / "example"
    if not ex.exists():
        ex.mkdir(parents=True)
        (ex / "SKILL.md").write_text(EXAMPLE_SKILL, encoding="utf-8")
        made.append("skills/example")
    jobs = config.HOME / "jobs.json"
    if not jobs.exists():
        jobs.write_text(json.dumps([
            {"id": "merge-twice-daily", "cron": "0 12,20 * * *",
             "type": "builtin", "task": "merge", "enabled": True},
            {"id": "reindex-nightly", "cron": "30 3 * * *",
             "type": "builtin", "task": "index", "enabled": True},
        ], ensure_ascii=False, indent=2), encoding="utf-8")
        made.append("jobs.json（归并 12:00/20:00 + 索引 03:30）")
    return made


def _safe_copy_tree(src, dst, skip=("node_modules", "__pycache__", ".git")):
    """逐文件复制，单个怪文件（如 Windows 保留名 nul）失败不拖垮整个导入。"""
    dst.mkdir(parents=True, exist_ok=True)
    errs = []
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in skip]
        for f in files:
            sp = os.path.join(root, f)
            rel = os.path.relpath(sp, src)
            dp = os.path.join(dst, rel)
            os.makedirs(os.path.dirname(dp), exist_ok=True)
            try:
                shutil.copy2(sp, dp)
            except Exception as e:
                errs.append(f"{rel}: {type(e).__name__}")
    return errs


def import_from_hermes(src):
    """从已有 Hermes/OpenClaw 目录搬人格与记忆。只拷文本，不拷配置/凭据。"""
    src = pathlib.Path(src)
    if not src.exists():
        return [f"路径不存在：{src}"]
    done = []
    config.ensure_dirs()
    pairs = [
        (src / "SOUL.md", config.SOUL_DIR / "SOUL.md"),
        (src / "memories" / "USER.md", config.SOUL_DIR / "USER.md"),
        (src / "memories" / "MEMORY.md", config.MEMORY_DIR / "MEMORY.md"),
    ]
    for a, b in pairs:
        if a.exists():
            b.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(a, b)
            done.append(f"{a.name} → {b}")
    refs = src / "memories" / "refs"
    if refs.exists():
        dst = config.MEMORY_DIR / "refs"
        if dst.exists():
            done.append(f"refs 已存在，跳过（避免覆盖）：{dst}")
        else:
            shutil.copytree(refs, dst, ignore=shutil.ignore_patterns("*.pyc", "backups"))
            done.append(f"refs/ → {dst}（{len(list(dst.rglob('*.md')))} 个文件）")
    sk = src / "skills"
    if sk.exists():
        dst = config.SKILL_DIR
        dst.mkdir(parents=True, exist_ok=True)
        n = 0
        for p in sk.rglob("SKILL.md"):
            target = dst / p.parent.name
            if target.exists():
                continue
            errs = _safe_copy_tree(p.parent, target)
            n += 1
            if errs:
                done.append(f"  跳过 {len(errs)} 个复制失败文件（如 {errs[0]}）")
        if n:
            done.append(f"skills/ 导入 {n} 个")
    return done


def ping(base_url, api_key, model):
    body = {"model": model, "messages": [{"role": "user", "content": "回复两个字：在吗"}],
            "max_tokens": 32, "temperature": 0}
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions",
                                 data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + api_key})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode("utf-8"))
        return True, (d["choices"][0]["message"].get("content") or "").strip()[:80]
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:200]}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def make_shortcut():
    if os.name != "nt":
        return None
    bat = ROOT / "start.bat"
    desk = pathlib.Path(os.path.expanduser("~/Desktop")) / "宁姚 Harness.lnk"
    if not bat.exists():
        return None
    ps = (
        "$WS=New-Object -ComObject WScript.Shell;"
        f"$S=$WS.CreateShortcut('{desk}');"
        f"$S.TargetPath='{bat}';"
        f"$S.WorkingDirectory='{ROOT}';"
        "$S.Description='宁姚 Harness';$S.Save()"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, timeout=30)
        return desk if desk.exists() else None
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="宁姚 Harness 安装引导")
    ap.add_argument("--import-hermes", help="从已有 hermes 目录导入人格与记忆")
    ap.add_argument("--provider", help="预设编号 1/2/3")
    ap.add_argument("--base-url")
    ap.add_argument("--model")
    ap.add_argument("--api-key")
    ap.add_argument("--name", default="宁姚")
    ap.add_argument("--user", default="灿宝")
    ap.add_argument("--yes", action="store_true", help="全用默认，不交互")
    a = ap.parse_args(argv)

    interactive = not a.yes and sys.stdin.isatty()
    say("=" * 52)
    say(f"  宁姚 Harness v{__version__} 安装引导")
    say(f"  数据目录：{config.HOME}")
    say("=" * 52)

    config.ensure_dirs()
    say("\n[1/4] 人格与记忆")
    if a.import_hermes:
        for line in import_from_hermes(a.import_hermes):
            say("  · " + line)
    else:
        made = seed_templates(a.name, a.user)
        say("  · 已放模板：" + (", ".join(made) if made else "（已存在，未覆盖）"))
        if interactive:
            say("    想从已有的 Hermes/OpenClaw 导入人格与记忆？填路径，直接回车跳过。")
            p = ask("    Hermes 目录", r"C:/Users/Adrian/AppData/Local/hermes")
            if p and pathlib.Path(p).exists() and pathlib.Path(p, "SOUL.md").exists():
                for line in import_from_hermes(p):
                    say("    · " + line)

    say("\n[2/4] 模型通道")
    cfg = config.load(reload=True)
    cur = cfg.get("provider") or {}
    if cur.get("api_key") and not a.api_key:
        say(f"  · 已配置：{cur.get('name')} / {cur.get('model')}（保留原样；要改就重跑带 --provider）")
        if interactive and ask("    重新配置通道吗？(y/N)", "N").lower() != "y":
            a.provider = None

    if a.base_url and a.api_key:
        prov = {"name": "custom", "base_url": a.base_url, "model": a.model or cur.get("model") or "",
                "api_key": a.api_key}
    elif a.provider and a.provider in PRESETS or (a.provider and a.provider.isdigit()):
        key = a.provider if a.provider in PRESETS else str(int(a.provider))
        label, url, model = PRESETS[key]
        say(f"  · 预设：{label}")
        keyv = a.api_key or (ask("  API Key（输入不回显）", "") if interactive else "")
        if not keyv and not interactive:
            keyv = ""
        prov = {"name": label, "base_url": url, "model": a.model or model, "api_key": keyv}
    elif interactive:
        say("  选一个通道：")
        for k, (label, url, model) in PRESETS.items():
            say(f"    [{k}] {label}" + (f"  {url}" if url else ""))
        k = ask("  编号", "1")
        label, url, model = PRESETS.get(k, PRESETS["3"])
        if k == "3":
            url = ask("  base_url（到 /v1 为止）", "")
            model = ask("  模型名", "")
        keyv = getpass.getpass("  API Key（输入不回显）：").strip()
        prov = {"name": label, "base_url": url, "model": model, "api_key": keyv}
        cfg["provider"] = prov
    else:
        prov = None

    if prov:
        cfg["provider"] = prov
        say(f"  · 测试通道：{prov['name']} / {prov['model']} …")
        ok, info = ping(prov["base_url"], prov["api_key"], prov["model"]) if prov["api_key"] else (False, "key 为空")
        say(("  ✓ 通道可用，模型回：" + info) if ok else ("  ✗ 通道不通：" + info))
        if not ok and interactive:
            say("    可以先写进配置，之后再改 config.json。")

    say("\n[3/5] QQ 机器人（可选）")
    qc = dict(cfg.get("qq") or {})
    if interactive and ask("  现在配 QQ 机器人吗？(y/N)", "N").lower() == "y":
        aid = ask("  AppID（q.qq.com 机器人设置里拿）", qc.get("app_id", ""))
        sec = getpass.getpass("  AppSecret（输入不回显）：").strip() or qc.get("app_secret", "")
        if aid and sec:
            qc.update({"app_id": aid, "app_secret": sec})
            cfg["qq"] = qc
            say("  · 已保存。验证：python main.py --qq-check")
            say("  · 注意：同一个 AppID 不要和别的客户端同时在线（会抢消息）。")
        else:
            say("  · AppID/AppSecret 不完整，先跳过。")
    else:
        say("  · 跳过（之后在 config.json 的 qq 段填，或用环境变量 QQ_APP_ID / QQ_CLIENT_SECRET）")

    say("\n[4/5] 保存配置")
    config.save(cfg)
    try:
        os.chmod(config.CONFIG_PATH, 0o600)
    except Exception:
        pass
    say(f"  · {config.CONFIG_PATH}（权限 600，含密钥，不会进仓库）")

    say("\n[5/5] 启动入口")
    shortcut = make_shortcut() if interactive else None
    say("  · " + (f"桌面快捷方式：{shortcut}" if shortcut else "未建快捷方式（可手动跑 start.bat）"))

    say("\n完成。下一步：")
    say("  python main.py              # 对话")
    say("  python main.py -p \"你好\"     # 单轮")
    say("  python main.py --selftest   # 自检")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
