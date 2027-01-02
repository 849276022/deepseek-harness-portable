# -*- coding: utf-8 -*-
"""联网搜索 / 网页正文 / 流式输出 测试。全程离线：固定 HTML + 本地 mock SSE 服务。"""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ["NYH_HOME"] = tempfile.mkdtemp(prefix="nyh-ws-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nyh import agent, config, tools  # noqa: E402

config.ensure_dirs()
if not (config.SOUL_DIR / "SOUL.md").exists():
    (config.SOUL_DIR / "SOUL.md").write_text("# 测试人格\n", encoding="utf-8")

BING_HTML = """
<html><body><ol id="b_results">
<li class="b_algo" data-id="1"><h2><a href="https://www.bing.com/ck/a?!&amp;&amp;p=abc&amp;u=a1aHR0cHM6Ly9leGFtcGxlLmNvbS9wYWdl&amp;ntb=1">示例 <b>标题</b></a></h2>
<p class="b_lineclamp2">这是 <strong>摘要</strong> 一段。</p></li>
<li class="b_algo b_algoBorder"><h2><a href="https://direct.example.org/x">直链标题</a></h2>
<div class="b_caption"><p>第二条摘要</p></div></li>
<li class="b_ad"><h2><a href="https://ad.example.com">广告</a></h2></li>
</ol></body></html>
"""


class TestParseBing(unittest.TestCase):
    def test_two_results_and_redirect_decoded(self):
        res = tools.parse_bing(BING_HTML, limit=5)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["url"], "https://example.com/page")
        self.assertEqual(res[0]["title"], "示例 标题")
        self.assertIn("摘要", res[0]["snippet"])
        self.assertEqual(res[1]["url"], "https://direct.example.org/x")
        self.assertEqual(res[1]["snippet"], "第二条摘要")

    def test_limit(self):
        self.assertEqual(len(tools.parse_bing(BING_HTML, limit=1)), 1)

    def test_empty(self):
        self.assertEqual(tools.parse_bing("", limit=3), [])

    def test_bing_url_passthrough(self):
        self.assertEqual(tools._bing_url("https://a.com/b?c=1"), "https://a.com/b?c=1")


class TestHtmlToText(unittest.TestCase):
    def test_strips_script_style_tags(self):
        page = ("<html><head><title>标题</title><style>.a{color:red}</style></head>"
                "<body><script>var x=1</script><p>第一段 <b>加粗</b></p>"
                "<div>第二段 &amp; 实体</div></body></html>")
        txt = tools.html_to_text(page)
        self.assertIn("第一段加粗", txt)
        self.assertIn("第二段 & 实体", txt)
        self.assertNotIn("color:red", txt)
        self.assertNotIn("var x", txt)
        self.assertNotIn("<", txt)


class TestFetchArgs(unittest.TestCase):
    def test_rejects_non_http(self):
        self.assertIn("http/https", tools.t_web_fetch("ftp://x/y"))
        self.assertIn("http/https", tools.t_web_fetch("file:///C:/a"))

    def test_search_empty_query(self):
        self.assertIn("不能为空", tools.t_web_search("  "))


class _SSEHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunks = [
            {"choices": [{"delta": {"role": "assistant", "reasoning_content": "先想想"}}]},
            {"choices": [{"delta": {"content": "你"}}]},
            {"choices": [{"delta": {"content": "好"}}]},
            {"choices": [{"delta": {"tool_calls": [
                {"index": 0, "id": "call_1", "type": "function",
                 "function": {"name": "read_file", "arguments": "{\"pa"}}]}}]},
            {"choices": [{"delta": {"tool_calls": [
                {"index": 0, "function": {"arguments": "th\":\"a.txt\"}"}}]}}]},
        ]
        for c in chunks:
            self.wfile.write(("data: " + json.dumps(c, ensure_ascii=False) + "\n\n").encode("utf-8"))
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class TestChatStream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), _SSEHandler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_assemble_content_and_tool_calls(self):
        p = agent.Provider({"name": "mock", "base_url": f"http://127.0.0.1:{self.port}",
                            "api_key": "k", "model": "m"})
        deltas = []
        resp = p.chat_stream([{"role": "user", "content": "hi"}], None, on_delta=deltas.append)
        msg = resp["choices"][0]["message"]
        self.assertEqual(msg["content"], "你好")
        self.assertEqual(deltas, ["你", "好"])
        self.assertEqual(msg["reasoning_content"], "先想想")
        calls = msg["tool_calls"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["id"], "call_1")
        self.assertEqual(calls[0]["function"]["name"], "read_file")
        self.assertEqual(json.loads(calls[0]["function"]["arguments"]), {"path": "a.txt"})
        self.assertEqual(resp["choices"][0]["finish_reason"], "tool_calls")


class _FakeProvider:
    name = "fake"

    def __init__(self):
        self.seen = []

    def chat(self, messages, schemas, temperature=0.3, timeout=180):
        self.seen.append(("chat", messages))
        return {"choices": [{"message": {"content": ""}}]}

    def chat_stream(self, messages, schemas, temperature=0.3, timeout=180, on_delta=None):
        self.seen.append(("stream", messages))
        for piece in ["第一", "句话"]:
            if on_delta:
                on_delta(piece)
        return {"choices": [{"message": {"content": "第一句话"}, "finish_reason": "stop"}]}


class TestAgentStream(unittest.TestCase):
    def setUp(self):
        self.fake = _FakeProvider()
        self._orig = agent.providers
        agent.providers = lambda cfg=None: [self.fake]
        self.cfg = {"provider": {"name": "fake", "base_url": "http://x", "api_key": "k", "model": "m"},
                    "agent": {"rerank": False, "stream": True}}

    def tearDown(self):
        agent.providers = self._orig

    def test_run_emits_deltas(self):
        events = []
        a = agent.Agent(session=agent.Session(), cfg=self.cfg,
                        on_event=lambda k, d: events.append((k, d)))
        reply = a.run("你好呀")
        self.assertEqual(reply, "第一句话")
        deltas = [d["text"] for k, d in events if k == "delta"]
        self.assertEqual(deltas, ["第一", "句话"])
        self.assertTrue(any(k == "stream" for k, _ in self.fake.seen))

    def test_stream_can_be_disabled(self):
        self.cfg["agent"]["stream"] = False
        events = []
        a = agent.Agent(session=agent.Session(), cfg=self.cfg,
                        on_event=lambda k, d: events.append((k, d)))
        a.run("你好呀")
        self.assertFalse([e for e in events if e[0] == "delta"])
        self.assertTrue(self.fake.seen and self.fake.seen[0][0] == "chat")

    def test_delta_then_error_does_not_retry_other_provider(self):
        class Boom(_FakeProvider):
            def chat_stream(self, messages, schemas, temperature=0.3, timeout=180, on_delta=None):
                if on_delta:
                    on_delta("半截")
                raise ConnectionError("断了")
        self.fake = Boom()
        events = []
        a = agent.Agent(session=agent.Session(), cfg=self.cfg,
                        on_event=lambda k, d: events.append((k, d)))
        reply = a.run("你好呀")
        self.assertIn("通道出错", reply)
        self.assertEqual([d["text"] for k, d in events if k == "delta"], ["半截"])


if __name__ == "__main__":
    unittest.main()
