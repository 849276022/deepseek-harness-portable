# -*- coding: utf-8 -*-
"""QQ 接入的离线测试：不连真网关，自己起一个本地 WebSocket 服务端。"""
import base64
import hashlib
import json
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest

# 测试完全隔离：用临时数据根，不碰用户自己的 data/
_TMP = tempfile.mkdtemp(prefix="nyh-test-")
os.environ["NYH_HOME"] = _TMP
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nyh import config, qq  # noqa: E402

config.ensure_dirs()
if not (config.SOUL_DIR / "SOUL.md").exists():
    (config.SOUL_DIR / "SOUL.md").write_text("# 测试人格\n", encoding="utf-8")



class MockWSServer:
    """只做最小握手 + 收一帧 + 回一帧，足够验证客户端实现。"""

    def __init__(self):
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.received = []
        self.error = None
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        try:
            conn, _ = self.srv.accept()
            buf = b""
            while b"\r\n\r\n" not in buf:
                buf += conn.recv(4096)
            head = buf.split(b"\r\n\r\n")[0].decode()
            key = [l.split(":", 1)[1].strip() for l in head.split("\r\n")
                   if l.lower().startswith("sec-websocket-key")][0]
            accept = base64.b64encode(hashlib.sha1(
                (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            conn.sendall(("HTTP/1.1 101 Switching Protocols\r\n"
                          "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
            # 服务端发一帧 Hello
            payload = json.dumps({"op": 10, "d": {"heartbeat_interval": 30000}}).encode()
            conn.sendall(struct.pack("!BB", 0x81, len(payload)) + payload)
            # 读客户端一帧（带 mask）
            b1, b2 = struct.unpack("!BB", self._exact(conn, 2))
            ln = b2 & 0x7F
            mask = self._exact(conn, 4)
            data = self._exact(conn, ln)
            dec = bytes(data[i] ^ mask[i % 4] for i in range(len(data)))
            self.received.append(json.loads(dec.decode()))
            time.sleep(1)
        except Exception as e:  # noqa: BLE001
            self.error = e

    @staticmethod
    def _exact(conn, n):
        b = b""
        while len(b) < n:
            c = conn.recv(n - len(b))
            if not c:
                raise ConnectionError("closed")
            b += c
        return b


class TestSplit(unittest.TestCase):
    def test_short(self):
        self.assertEqual(qq.split_text("你好"), ["你好"])

    def test_long_line_hard_cut(self):
        parts = qq.split_text("x" * 9000)
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(len(p) <= 4000 for p in parts))
        self.assertEqual("".join(parts), "x" * 9000)

    def test_paragraphs(self):
        text = "\n".join(["a" * 1500] * 4)
        parts = qq.split_text(text)
        self.assertTrue(all(len(p) <= 4001 for p in parts))
        self.assertGreaterEqual(len(parts), 2)

    def test_empty(self):
        self.assertEqual(qq.split_text(""), [])
        self.assertEqual(qq.split_text("   "), [])


class TestWS(unittest.TestCase):
    def test_handshake_and_frame(self):
        srv = MockWSServer()
        ws = qq.WS(f"ws://127.0.0.1:{srv.port}")
        got = ws.recv_json(timeout=3)
        self.assertEqual(got["op"], 10)
        ws.send_json({"op": 2, "d": {"token": "QQBot test"}})
        time.sleep(0.8)
        self.assertEqual(len(srv.received), 1)
        self.assertEqual(srv.received[0]["op"], 2)
        ws.close()

    def test_timeout_returns_none(self):
        srv = MockWSServer()
        ws = qq.WS(f"ws://127.0.0.1:{srv.port}")
        ws.recv_json(timeout=2)          # Hello
        self.assertIsNone(ws.recv_json(timeout=0.5))
        ws.close()


class TestDispatch(unittest.TestCase):
    def _bot(self):
        b = qq.QQBot({"qq": {"app_id": "x", "app_secret": "y"}}, log=lambda s: None)
        self.hits = []
        b.on_message = lambda t, d: self.hits.append((t, d.get("id")))
        return b

    def test_dedup(self):
        b = self._bot()
        d = {"id": "m1", "content": "hi", "author": {"user_openid": "u1"}}
        b._dispatch("C2C_MESSAGE_CREATE", d)
        b._dispatch("C2C_MESSAGE_CREATE", d)
        time.sleep(0.3)
        self.assertEqual(len(self.hits), 1)

    def test_two_events(self):
        b = self._bot()
        b._dispatch("C2C_MESSAGE_CREATE", {"id": "a", "content": "1"})
        b._dispatch("GROUP_AT_MESSAGE_CREATE", {"id": "b", "content": "2"})
        time.sleep(0.3)
        self.assertEqual(sorted(x[0] for x in self.hits),
                         ["C2C_MESSAGE_CREATE", "GROUP_AT_MESSAGE_CREATE"])

    def test_ready_sets_session(self):
        b = qq.QQBot({"qq": {"app_id": "x", "app_secret": "y"}}, log=lambda s: None)
        b._dispatch("READY", {"session_id": "s1", "user": {"username": "bot"}})
        self.assertEqual(b.session_id, "s1")

    def test_agent_key_stable(self):
        b = qq.QQBot({"qq": {"app_id": "x", "app_secret": "y"}}, log=lambda s: None)
        a1 = b._agent_for("openid-1")
        a2 = b._agent_for("openid-1")
        self.assertIs(a1, a2)
        self.assertTrue(a1.session.sid.startswith("qq_"))

    def test_handle_emits_standard_inbound_and_outbound_events(self):
        b = qq.QQBot({"qq": {"app_id": "x", "app_secret": "y"}}, log=lambda s: None)
        class FakeSession:
            sid = "qq_test"
        class FakeAgent:
            session = FakeSession()
            def run(self, text):
                return "答复：" + text
        b._agent_for = lambda key: FakeAgent()
        sent = []
        b.reply = lambda typ, data, text: sent.append(text)
        b.handle("C2C_MESSAGE_CREATE", {"content": "你好", "author": {"user_openid": "u"}})
        self.assertEqual(b.last_body_event["kind"], "message.outbound")
        self.assertEqual(b.last_body_event["source"], "qq")
        self.assertEqual(b.last_body_event["session"], "qq_test")
        self.assertEqual(sent, ["答复：你好"])


class TestTokenError(unittest.TestCase):
    def test_bad_credentials_message(self):
        b = qq.QQBot({"qq": {"app_id": "fake", "app_secret": "fake"}}, log=lambda s: None)
        with self.assertRaises(RuntimeError) as cm:
            b._ensure_token()
        self.assertIn("取 token 失败", str(cm.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
