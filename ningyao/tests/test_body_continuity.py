# -*- coding: utf-8 -*-
"""身体连续性、会话恢复完整性和只读 doctor 的隔离测试。"""
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

os.environ["NYH_HOME"] = tempfile.mkdtemp(prefix="nyh-body-")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from nyh import agent, body, config, doctor  # noqa: E402

config.ensure_dirs()


class BodyContinuityTests(unittest.TestCase):
    def setUp(self):
        for p in config.SESSION_DIR.glob("*.jsonl"):
            p.unlink()

    def test_body_event_contract_and_validation(self):
        e = body.event("message", "qq", session="s1", message="你好", data={"text": "你好"}, event_id="e1", ts="now")
        self.assertEqual(e["id"], "e1")
        self.assertEqual(e["source"], "qq")
        self.assertEqual(body.validate(e), (True, "ok"))
        self.assertFalse(body.validate({"kind": "message"})[0])
        with self.assertRaises(ValueError):
            body.event("", "web")

    def test_session_roundtrip_across_recreated_process_objects(self):
        s = agent.Session(sid="continuity")
        s.append({"role": "user", "content": "恢复验收标记"})
        s.append({"role": "assistant", "content": "已持久化"})
        restored = agent.Session.load("continuity", strict=True)
        self.assertEqual([m["content"] for m in restored.messages], ["恢复验收标记", "已持久化"])
        self.assertTrue(agent.Session.validate("continuity")["ok"])

    def test_strict_resume_rejects_corrupt_log_without_mutating_file(self):
        p = config.SESSION_DIR / "damaged.jsonl"
        p.write_text(json.dumps({"role": "user", "content": "first"}) + "\n{broken\n" +
                      json.dumps({"role": "assistant", "content": "last"}) + "\n", encoding="utf-8")
        before = p.read_bytes()
        self.assertEqual(len(agent.Session.load("damaged").messages), 2)  # 兼容旧入口
        with self.assertRaisesRegex(RuntimeError, "拒绝不完整恢复"):
            agent.Session.load("damaged", strict=True)
        self.assertEqual(p.read_bytes(), before)
        report = agent.Session.validate("damaged")
        self.assertFalse(report["ok"])
        self.assertEqual(report["bad_lines"][0]["line"], 2)

    def test_doctor_is_read_only_and_reports_bad_sessions(self):
        p = config.SESSION_DIR / "bad.jsonl"
        p.write_text("{broken\n", encoding="utf-8")
        before = p.read_bytes()
        report = doctor.inspect()
        self.assertEqual(report["sessions"]["bad_records"], 1)
        self.assertEqual(report["endpoints"]["qq"]["live"], "not_probed (no connection opened)")
        self.assertEqual(p.read_bytes(), before)
        self.assertIn("data_root_writable", report)

    def test_process_status_is_read_only_and_explicit(self):
        with mock.patch.object(doctor, "_processes", return_value=([
            {"CommandLine": "python main.py --sched"},
            {"CommandLine": "python main.py --qq"},
        ], None)):
            st = doctor._service_status()
        self.assertEqual(st["scheduler"], "running")
        self.assertEqual(st["qq"], "running")
        self.assertEqual(st["web"], "not_found")
        with mock.patch.object(doctor, "_processes", return_value=(None, "denied")):
            st = doctor._service_status()
        self.assertEqual(st["scheduler"], "unknown")
        self.assertEqual(st["error"], "denied")

    def test_desktop_callback_wraps_agent_event(self):
        from nyh.desktop import Desktop
        class Root:
            def after(self, *args):
                pass
        class Session:
            sid = "desk-test"
        d = Desktop.__new__(Desktop)
        d.root, d.session = Root(), Session()
        d._on_event("text", {"text": "hello"})
        self.assertEqual(d.last_body_event["source"], "desktop")
        self.assertEqual(d.last_body_event["session"], "desk-test")
        self.assertEqual(d.last_body_event["message"], "hello")

    def test_web_nonstream_callback_adds_envelope(self):
        import http.client
        import threading
        from nyh import web
        class FakeSession:
            sid = "web-test"
        class FakeAgent:
            def __init__(self, *args, **kwargs):
                self.session = FakeSession()
                self.on_event = kwargs.get("on_event")
            def run(self, text):
                self.on_event("tool_call", {"name": "recall", "args": {"query": text}})
                return "ok"
        old_singleton = web._agent
        old_get_agent = web.get_agent
        def fake_get_agent(sid=None):
            return FakeAgent()
        web.get_agent = fake_get_agent
        web._agent = None
        server = web.make_server(port=0, host="127.0.0.1")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=3)
            raw = json.dumps({"message": "hi", "stream": False}).encode()
            conn.request("POST", "/api/chat", raw, {"Content-Type": "application/json"})
            response = conn.getresponse()
            payload = json.loads(response.read().decode())
            self.assertEqual(payload["reply"], "ok")
            envelope = payload["events"][0]["event"]
            self.assertEqual(envelope["source"], "web")
            self.assertEqual(envelope["kind"], "tool_call")
        finally:
            server.shutdown()
            server.server_close()
            web.get_agent = old_get_agent
            web._agent = old_singleton

    def test_doctor_output_does_not_include_secret_fields(self):
        report = json.dumps(doctor.inspect(), ensure_ascii=False).lower()
        self.assertNotIn("app_secret", report)
        self.assertNotIn("api_key", report)


if __name__ == "__main__":
    unittest.main()
