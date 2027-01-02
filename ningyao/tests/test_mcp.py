# -*- coding: utf-8 -*-
"""MCP 客户端测试：起 tests/mcp_dummy.py 当假服务端，走真 stdio JSON-RPC。"""
import json
import os
import pathlib
import sys
import tempfile
import unittest

os.environ["NYH_HOME"] = tempfile.mkdtemp(prefix="nyh-mcp-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nyh import config, mcp, tools  # noqa: E402

config.ensure_dirs()
DUMMY = str(pathlib.Path(__file__).with_name("mcp_dummy.py"))
(config.HOME / "mcp.json").write_text(json.dumps({"servers": {
    "dummy": {"command": sys.executable, "args": [DUMMY]},
}}, ensure_ascii=False), encoding="utf-8")


class TestMCP(unittest.TestCase):
    def test_servers_listed(self):
        sv = mcp.servers()
        self.assertIn("dummy", sv)

    def test_list_tools(self):
        ts = mcp.list_tools("dummy")
        self.assertEqual({t["name"] for t in ts}, {"echo", "fail"})

    def test_call_tool(self):
        out = mcp.call_tool("dummy", "echo", {"text": "你好"})
        self.assertEqual(out, "echo:你好")

    def test_call_tool_error_flag(self):
        out = mcp.call_tool("dummy", "fail", {})
        self.assertIn("MCP 工具报错", out)
        self.assertIn("boom", out)

    def test_unknown_server(self):
        with self.assertRaises(KeyError):
            mcp.list_tools("nosuch")

    def test_tool_dispatch(self):
        self.assertIn("dummy", tools.execute("mcp", {"action": "servers"}))
        listing = tools.execute("mcp", {"action": "tools", "server": "dummy"})
        self.assertIn("echo", listing)
        self.assertIn("echo:hi", tools.execute("mcp", {"action": "call", "server": "dummy",
                                                      "tool": "echo", "arguments": {"text": "hi"}}))
        self.assertIn("失败", tools.execute("mcp", {"action": "call", "server": "nosuch",
                                                   "tool": "x"}))
        self.assertIn("需要 server", tools.execute("mcp", {"action": "tools"}))


if __name__ == "__main__":
    unittest.main()
