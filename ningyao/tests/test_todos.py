# -*- coding: utf-8 -*-
"""待办小账本（todo/plan）测试。全程用临时数据根。"""
import json
import os
import sys
import tempfile
import unittest

os.environ["NYH_HOME"] = tempfile.mkdtemp(prefix="nyh-todo-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nyh import config, todos, tools  # noqa: E402

config.ensure_dirs()


class TestTodos(unittest.TestCase):
    def setUp(self):
        todos.clear(only_done=False)

    def test_add_and_ids(self):
        a = todos.add("第一步 查资料")
        b = todos.add("第二步 写报告")
        self.assertEqual((a["id"], b["id"]), (1, 2))
        self.assertEqual(len(todos.load()), 2)

    def test_add_empty_rejected(self):
        with self.assertRaises(ValueError):
            todos.add("   ")

    def test_done_and_undo(self):
        it = todos.add("做一件事")
        self.assertTrue(todos.done(it["id"])["done"])
        self.assertFalse(todos.done(it["id"], flag=False)["done"])
        self.assertIsNone(todos.done(999))

    def test_remove(self):
        it = todos.add("要删的")
        self.assertTrue(todos.remove(it["id"]))
        self.assertIsNone(todos.remove(it["id"]))
        self.assertEqual(todos.load(), [])

    def test_clear_only_done(self):
        a = todos.add("已完成")
        todos.add("没做完")
        todos.done(a["id"])
        self.assertEqual(todos.clear(), 1)
        left = todos.load()
        self.assertEqual([x["text"] for x in left], ["没做完"])

    def test_clear_all(self):
        todos.add("x")
        todos.add("y")
        self.assertEqual(todos.clear(only_done=False), 2)
        self.assertEqual(todos.load(), [])

    def test_persist_format(self):
        todos.add("落盘检查")
        data = json.loads((config.HOME / "todos.json").read_text(encoding="utf-8"))
        self.assertIn("items", data)
        self.assertEqual(data["items"][0]["text"], "落盘检查")
        self.assertIn("updated", data)

    def test_render(self):
        todos.add("甲")
        it = todos.add("乙")
        todos.done(it["id"])
        out = todos.render()
        self.assertIn("[ ] #1 甲", out)
        self.assertIn("[x] #2 乙", out)
        self.assertIn("未完成 1 条", out)

    def test_broken_file_returns_empty(self):
        (config.HOME / "todos.json").write_text("{坏掉的 json", encoding="utf-8")
        self.assertEqual(todos.load(), [])

    def test_tool_actions(self):
        self.assertIn("已加", tools.execute("todo", {"action": "add", "text": "步骤一"}))
        self.assertIn("[ ] #1", tools.execute("todo", {"action": "list"}))
        self.assertIn("已完成", tools.execute("todo", {"action": "done", "id": 1}))
        self.assertIn("[x] #1", tools.execute("todo", {"action": "list"}))
        self.assertIn("没有 #9", tools.execute("todo", {"action": "done", "id": 9}))
        self.assertIn("已删", tools.execute("todo", {"action": "remove", "id": 1}))
        self.assertIn("不认识", tools.execute("todo", {"action": "fly"}))
        self.assertIn("需要 id", tools.execute("todo", {"action": "done"}))


if __name__ == "__main__":
    unittest.main()
