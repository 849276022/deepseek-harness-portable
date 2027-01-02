# -*- coding: utf-8 -*-
"""桌面操控（computer use）测试：只做读操作/纯函数，不点鼠标不敲键盘。"""
import os
import struct
import sys
import tempfile
import unittest

os.environ.setdefault("NYH_HOME", tempfile.mkdtemp(prefix="nyh-cu-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nyh import tools  # noqa: E402

try:
    from nyh import computer as cu  # noqa: E402
except Exception:  # 非 Windows 环境跳过
    cu = None


@unittest.skipIf(cu is None, "非 Windows，跳过桌面操控测试")
class TestScreen(unittest.TestCase):
    def test_png_header_and_size(self):
        p = cu.screenshot(region=(0, 0, 120, 80))
        self.assertTrue(os.path.exists(p))
        raw = open(p, "rb").read()
        self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
        w, h = struct.unpack(">II", raw[16:24])
        self.assertEqual((w, h), (120, 80))

    def test_grab_rows(self):
        w, h, rows = cu.grab(region=(0, 0, 64, 32))
        self.assertEqual((w, h), (64, 32))
        self.assertEqual(len(rows), 32)
        self.assertEqual(len(rows[0]), 64 * 3)

    def test_screen_size(self):
        w, h = cu.screen_size()
        self.assertGreater(w, 0)
        self.assertGreater(h, 0)


@unittest.skipIf(cu is None, "非 Windows，跳过桌面操控测试")
class TestWindows(unittest.TestCase):
    def test_list_windows_has_dicts(self):
        ws = cu.windows()
        self.assertIsInstance(ws, list)
        for w in ws[:5]:
            self.assertIn("title", w)
            self.assertIn("hwnd", w)

    def test_find_nonexistent(self):
        self.assertIsNone(cu.find("绝对不存在的窗口标题-xyzzy-987"))


@unittest.skipIf(cu is None, "非 Windows，跳过桌面操控测试")
class TestKeys(unittest.TestCase):
    def test_unknown_key_rejected(self):
        with self.assertRaises(ValueError):
            cu.press("ctrl+nosuchkey")

    def test_empty_combo_rejected(self):
        with self.assertRaises(ValueError):
            cu.press("  ")

    def test_vk_table(self):
        for k in ("ctrl", "alt", "shift", "enter", "esc", "tab", "f5", "a", "z", "0"):
            self.assertIn(k, cu.VK)

    def test_position(self):
        x, y = cu.position()
        self.assertIsInstance(x, int)
        self.assertIsInstance(y, int)


@unittest.skipIf(cu is None, "非 Windows，跳过桌面操控测试")
class TestToolDispatch(unittest.TestCase):
    def test_pos(self):
        self.assertIn("鼠标位置", tools.execute("computer", {"action": "pos"}))

    def test_unknown_action(self):
        self.assertIn("不认识", tools.execute("computer", {"action": "fly"}))

    def test_missing_args(self):
        self.assertIn("需要", tools.execute("computer", {"action": "move"}))

    def test_windows(self):
        self.assertIsInstance(tools.execute("computer", {"action": "windows"}), str)


if __name__ == "__main__":
    unittest.main()
