import datetime
import shutil
import subprocess
import sys
from pathlib import Path

from . import agent, config, tools


def _tail(text, limit=2000):
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    return str(text or "")[-limit:]


def run_tests(timeout=300) -> tuple[bool, str]:
    """运行项目单元测试，返回测试结果及输出尾部。"""
    try:
        root = Path(config.ROOT_DIR).resolve()
        result = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=timeout,
            errors="replace",
        )
        output = (result.stdout or "") + (result.stderr or "")
        return result.returncode == 0, _tail(output)
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or "") + (exc.stderr or "")
        return False, "测试超时。\n" + _tail(output)
    except Exception as exc:
        return False, "运行测试出错：" + str(exc)


def snapshot() -> str:
    """备份 nyh 目录下的 Python 文件。"""
    try:
        root = Path(config.ROOT_DIR).resolve()
        home = Path(config.HOME).expanduser()
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        backup = home / "backups" / "selfmod" / stamp
        target = backup / "nyh"
        target.mkdir(parents=True, exist_ok=False)
        source = root / "nyh"
        for path in source.glob("*.py"):
            if path.is_file():
                shutil.copy2(path, target / path.name)
        return str(backup)
    except Exception as exc:
        return "备份失败：" + str(exc)


def edit(rel_path, old, new, cfg=None) -> str:
    """安全替换项目内的 Python 代码，并在测试失败时回滚。"""
    try:
        if not isinstance(rel_path, str) or not rel_path:
            return "错误：路径无效。"

        relative = Path(rel_path)
        if relative.is_absolute() or relative.suffix != ".py":
            return "错误：只允许 nyh/ 或 tests/ 下的 .py 文件。"
        if not relative.parts or relative.parts[0] not in ("nyh", "tests"):
            return "错误：只允许 nyh/ 或 tests/ 下的 .py 文件。"

        root = Path(config.ROOT_DIR).resolve()
        target = (root / relative).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            return "错误：路径不能逃出项目根目录。"
        if not target.is_file():
            return "错误：目标文件不存在。"
        if not isinstance(old, str) or not isinstance(new, str):
            return "错误：old 和 new 必须是字符串。"

        original = target.read_text(encoding="utf-8")
        count = original.count(old)
        if count != 1:
            return f"错误：old 必须恰好命中一次，实际命中 {count} 次。"

        backup = snapshot()
        if backup.startswith("备份失败："):
            return backup

        target.write_text(original.replace(old, new, 1), encoding="utf-8")
        ok, output = run_tests()
        if ok:
            return f"已改 {rel_path}，测试通过（备份 {backup}）"

        try:
            target.write_text(original, encoding="utf-8")
        except Exception as exc:
            return "测试失败，回滚出错：" + str(exc) + "\n" + _tail(output)
        return "测试失败，已回滚：" + _tail(output)
    except Exception as exc:
        return "修改失败：" + str(exc)


def t_self_edit(rel_path, old, new, cfg=None) -> str:
    """工具入口：修改代码并自动测试。"""
    try:
        return edit(rel_path, old, new, cfg=cfg)
    except Exception as exc:
        return "修改失败：" + str(exc)


def self_edit_tool_schema() -> dict:
    """返回 self_edit 工具的 OpenAI schema。"""
    try:
        return {
            "type": "function",
            "function": {
                "name": "self_edit",
                "description": "改 nyh 自己的代码（nyh/ 或 tests/ 下的 .py）：old 必须唯一命中，改完自动跑测试，失败自动回滚。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "rel_path": {"type": "string"},
                        "old": {"type": "string"},
                        "new": {"type": "string"},
                    },
                    "required": ["rel_path", "old", "new"],
                },
            },
        }
    except Exception:
        return {}