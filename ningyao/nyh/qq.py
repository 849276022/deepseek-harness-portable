# -*- coding: utf-8 -*-
"""QQ 接入（腾讯官方 QQ Bot API v2，WebSocket 长连接）。

零第三方依赖：WebSocket 客户端是自己写的（socket + ssl + 帧编解码）。
协议对齐官方 API：
- 取 token：POST https://bots.qq.com/app/getAppAccessToken {appId, clientSecret}
- 拿网关：GET https://api.sgroup.qq.com/gateway
- Identify：op=2，token 前缀 "QQBot "，intents = C2C|GROUP_AT|DIRECT|INTERACTION
- 心跳：op=1 带最新 seq，周期为 Hello 间隔的 80%
- 消息：C2C_MESSAGE_CREATE / GROUP_AT_MESSAGE_CREATE
- 回复：POST /v2/users/{openid}/messages 或 /v2/groups/{group_openid}/messages

设计取舍：
- 单线程读 WS + 定时心跳；每条消息起线程跑 agent，心跳不被几十秒的模型调用卡住。
- 同一 AppID 不要和 Hermes gateway 同时在线：QQ 的消息分发按连接，会互相抢。
"""
import base64
import hashlib
import json
import os
import socket
import ssl
import struct
import threading
import time
import urllib.error
import urllib.request
import uuid

from . import agent as agent_mod
from . import config, body

TOKEN_URL = "https://bots.qq.com/app/getAppAccessToken"
API_BASE = "https://api.sgroup.qq.com"
INTENTS = (1 << 25) | (1 << 30) | (1 << 12) | (1 << 26)
MAX_LEN = 4000

_OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


# ---------------------------------------------------------------- HTTP

def http_json(url, method="GET", body=None, headers=None, timeout=30):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json", **(headers or {})})
    with _OP.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def http_status(url, method="POST", body=None, headers=None, timeout=30):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json", **(headers or {})})
    try:
        with _OP.open(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")


# ---------------------------------------------------------------- WebSocket（stdlib）

class WS:
    """够用的 WebSocket 客户端：文本帧、ping/pong、close、分片重组。"""

    def __init__(self, url, timeout=10):
        assert url.startswith("wss://") or url.startswith("ws://")
        secure = url.startswith("wss://")
        rest = url.split("://", 1)[1]
        hostport, _, path = rest.partition("/")
        path = "/" + path
        host, _, port = hostport.partition(":")
        port = int(port or (443 if secure else 80))
        raw = socket.create_connection((host, port), timeout=timeout)
        if secure:
            ctx = ssl.create_default_context()
            raw = ctx.wrap_socket(raw, server_hostname=host)
        self.sock = raw
        self._connect(host, port, path)
        self.closed = False
        self._frag = None

    def _connect(self, host, port, path):
        key = base64.b64encode(uuid.uuid4().bytes).decode()
        req = (
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
            "User-Agent: nyh-qqbot\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket 握手失败：连接被关闭")
            buf += chunk
        head, _, tail = buf.partition(b"\r\n\r\n")
        status = head.split(b"\r\n")[0].decode("latin-1")
        if "101" not in status:
            raise RuntimeError(f"WebSocket 握手未升级：{status} {tail[:200]}")
        self._buf = tail

    def send_json(self, obj):
        self._send(json.dumps(obj, ensure_ascii=False).encode("utf-8"), 0x1)

    def _send(self, payload, opcode):
        b1 = 0x80 | opcode
        n = len(payload)
        if n < 126:
            hdr = struct.pack("!BB", b1, 0x80 | n)
        elif n < (1 << 16):
            hdr = struct.pack("!BBH", b1, 0x80 | 126, n)
        else:
            hdr = struct.pack("!BBQ", b1, 0x80 | 127, n)
        mask = uuid.uuid4().bytes[:4]
        masked = bytes(payload[i] ^ mask[i % 4] for i in range(n))
        self.sock.sendall(hdr + mask + masked)

    def _recv_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("WebSocket 连接已断开")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def recv_json(self, timeout=1.0):
        """返回 dict；超时返回 None（调用方借此发心跳）。"""
        self.sock.settimeout(timeout)
        try:
            while True:
                b1, b2 = struct.unpack("!BB", self._recv_exact(2))
                fin, opcode = b1 & 0x80, b1 & 0x0F
                masked = b2 & 0x80
                ln = b2 & 0x7F
                if ln == 126:
                    ln = struct.unpack("!H", self._recv_exact(2))[0]
                elif ln == 127:
                    ln = struct.unpack("!Q", self._recv_exact(8))[0]
                mask = self._recv_exact(4) if masked else None
                data = self._recv_exact(ln)
                if mask:
                    data = bytes(data[i] ^ mask[i % 4] for i in range(len(data)))
                if opcode == 0x8:
                    self.closed = True
                    raise ConnectionError("服务端关闭 WebSocket")
                if opcode == 0x9:
                    self._send(data, 0xA)
                    continue
                if opcode == 0xA:
                    continue
                if opcode in (0x1, 0x2, 0x0):
                    if opcode != 0x0:
                        self._frag = bytearray()
                    self._frag += data
                    if fin:
                        raw = bytes(self._frag)
                        self._frag = None
                        return json.loads(raw.decode("utf-8"))
        except socket.timeout:
            return None

    def close(self):
        try:
            self._send(b"", 0x8)
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass
        self.closed = True


# ---------------------------------------------------------------- QQ Bot

class QQBot:
    def __init__(self, cfg=None, on_message=None, log=None):
        self.cfg = cfg or config.load()
        qc = self.cfg.get("qq") or {}
        self.app_id = str(qc.get("app_id") or os.environ.get("QQ_APP_ID") or "")
        self.secret = str(qc.get("app_secret") or os.environ.get("QQ_CLIENT_SECRET") or "")
        self.sandbox = bool(qc.get("sandbox"))
        self.on_message = on_message
        self.log = log or (lambda s: print(s, flush=True))
        self.token = None
        self.token_at = 0
        self.ws = None
        self.seq = None
        self.session_id = None
        self.heartbeat = 30.0
        self._seen = set()
        self._seen_order = []
        self._agents = {}
        self._agent_lock = threading.Lock()

    # ------------------------ 凭据 / token
    def ready(self):
        return bool(self.app_id and self.secret)

    def _ensure_token(self):
        if self.token and time.time() - self.token_at < 6600:
            return self.token
        st, body = http_status(TOKEN_URL, "POST", {"appId": self.app_id,
                                                   "clientSecret": self.secret})
        if st != 200:
            raise RuntimeError(f"取 token 失败 HTTP {st}：{body[:300]}")
        d = json.loads(body)
        tok = d.get("access_token")
        if not tok:
            raise RuntimeError(f"取 token 失败：{d.get('message') or d}（code {d.get('code')}）；"
                               "检查 app_id / app_secret 是否正确")
        self.token, self.token_at = tok, time.time()
        self.log(f"[qq] token 已刷新，有效期 {d.get('expires_in')}s")
        return tok

    def _api(self, method, path, body=None):
        tok = self._ensure_token()
        return http_json(API_BASE + path, method, body,
                         headers={"Authorization": f"QQBot {tok}"})

    # ------------------------ 连接
    def connect(self):
        if not self.ready():
            raise RuntimeError("QQ 未配置：需要 app_id 与 app_secret（data/config.json 的 qq 段）")
        toku = self._ensure_token()
        gw = http_json(API_BASE + "/gateway", headers={"Authorization": f"QQBot {toku}"})
        url = gw.get("url")
        if not url:
            raise RuntimeError(f"拿网关地址失败：{gw}")
        url = url.replace("ws://", "wss://") if url.startswith("ws://") else url
        self.log(f"[qq] 连接网关 {url}")
        self.ws = WS(url)

    def identify(self):
        toku = self._ensure_token()
        self.ws.send_json({"op": 2, "d": {
            "token": f"QQBot {toku}",
            "intents": INTENTS,
            "shard": [0, 1],
            "properties": {"$os": os.name, "$browser": "nyh", "$device": "nyh"},
        }})
        self.log("[qq] Identify 已发送")

    def resume(self):
        toku = self._ensure_token()
        self.ws.send_json({"op": 6, "d": {
            "token": f"QQBot {toku}", "session_id": self.session_id, "seq": self.seq}})
        self.log("[qq] Resume 已发送")

    # ------------------------ 主循环
    def run_forever(self):
        backoff = [2, 5, 10, 30, 60]
        attempt = 0
        while True:
            try:
                self.connect()
            except Exception as e:
                wait = backoff[min(attempt, len(backoff) - 1)]
                self.log(f"[qq] 连接失败（{e}），{wait}s 后重试")
                time.sleep(wait)
                attempt += 1
                continue
            attempt = 0
            self._loop()
            if self.ws:
                self.ws.close()
            self.log("[qq] 连接断开，准备重连")
            time.sleep(backoff[min(attempt, len(backoff) - 1)])
            attempt += 1

    def _loop(self):
        last_beat = time.time()
        while not self.ws.closed:
            try:
                payload = self.ws.recv_json(timeout=1.0)
            except ConnectionError as e:
                self.log(f"[qq] {e}")
                return
            if payload is None:
                if time.time() - last_beat >= self.heartbeat:
                    try:
                        self.ws.send_json({"op": 1, "d": self.seq})
                        last_beat = time.time()
                    except Exception as e:
                        self.log(f"[qq] 心跳失败：{e}")
                        return
                continue
            op = payload.get("op")
            d = payload.get("d")
            s = payload.get("s")
            if isinstance(s, int) and (self.seq is None or s > self.seq):
                self.seq = s
            if op == 10:  # Hello
                interval = (d or {}).get("heartbeat_interval", 30000) if isinstance(d, dict) else 30000
                self.heartbeat = interval / 1000.0 * 0.8
                self.log(f"[qq] Hello，心跳 {interval}ms")
                if self.session_id and self.seq is not None:
                    self.resume()
                else:
                    self.identify()
            elif op == 0:  # 事件
                self._dispatch(payload.get("t"), d)
            elif op in (7, 9):  # 重连 / 会话失效
                self.log(f"[qq] op={op}，会话重置")
                self.session_id = None
                self.seq = None
                return
            elif op == 11:
                pass  # 心跳 ACK

    # ------------------------ 事件
    def _dispatch(self, t, d):
        if not isinstance(d, dict):
            return
        if t == "READY":
            self.session_id = d.get("session_id")
            u = d.get("user") or {}
            self.log(f"[qq] READY，bot={u.get('username') or u.get('id')}")
            return
        if t == "RESUMED":
            self.log("[qq] RESUMED")
            return
        if t in ("C2C_MESSAGE_CREATE", "GROUP_AT_MESSAGE_CREATE"):
            mid = d.get("id") or ""
            if mid and mid in self._seen:
                return
            if mid:
                self._seen.add(mid)
                self._seen_order.append(mid)
                if len(self._seen_order) > 1000:
                    self._seen.discard(self._seen_order.pop(0))
            if self.on_message:
                threading.Thread(target=self.on_message, args=(t, d), daemon=True).start()

    # ------------------------ 回复
    def _agent_for(self, key):
        with self._agent_lock:
            a = self._agents.get(key)
            if a is None:
                sid = "qq_" + base64.urlsafe_b64encode(
                    hashlib.sha1(key.encode()).digest()[:8]).decode().rstrip("=")
                try:
                    sess = agent_mod.Session.load(sid)
                except Exception:
                    sess = agent_mod.Session(sid=sid)
                a = agent_mod.Agent(session=sess)
                self._agents[key] = a
            return a

    def reply(self, t, d, text):
        if not text:
            return
        chunks = split_text(text)
        if t == "C2C_MESSAGE_CREATE":
            openid = (d.get("author") or {}).get("user_openid") or ""
            kind, path = "c2c", f"/v2/users/{openid}/messages"
        else:
            openid = d.get("group_openid") or (d.get("author") or {}).get("member_openid") or ""
            kind, path = "group", f"/v2/groups/{openid}/messages"
        if not openid:
            self.log("[qq] 回复失败：找不到 openid")
            return
        for i, chunk in enumerate(chunks):
            body = {"content": chunk, "msg_type": 0,
                    "msg_seq": (int(time.time() * 1000) + i) % 1_000_000_000}
            try:
                r = self._api("POST", path, body)
                self.log(f"[qq] {kind} 回复已发 id={r.get('id')}")
            except Exception as e:
                self.log(f"[qq] {kind} 回复失败：{e}")
                break

    def handle(self, t, d):
        """默认消息处理：跑 agent，回消息。"""
        content = (d.get("content") or "").strip()
        if not content:
            return
        if t == "C2C_MESSAGE_CREATE":
            key = (d.get("author") or {}).get("user_openid") or "c2c"
        else:
            key = d.get("group_openid") or "group"
        self.log(f"[qq] 收到 {t}：{content[:40]}")
        inbound = body.event("message.inbound", "qq", session=key,
                             message=content, data={"qq_type": t})
        self.last_body_event = inbound
        try:
            a = self._agent_for(key)
            text = a.run(content)
            self.last_body_event = body.event("message.outbound", "qq", session=a.session.sid,
                                              message=text, data={"qq_type": t,
                                              "trigger_event": inbound["id"]})
        except Exception as e:
            text = f"（harness 出错：{type(e).__name__}: {e}）"
            self.last_body_event = body.event("message.error", "qq", session=key,
                                              message=text, data={"trigger_event": inbound["id"]})
        self.reply(t, d, text)


def split_text(text, limit=MAX_LEN):
    """按段落切，保证每段 ≤ limit；单段超长硬切。"""
    text = (text or "").strip()
    if not text:
        return []
    out, cur = [], ""
    for block in text.split("\n"):
        while len(block) > limit:
            if cur:
                out.append(cur)
                cur = ""
            out.append(block[:limit])
            block = block[limit:]
        cand = (cur + "\n" + block) if cur else block
        if len(cand) > limit:
            out.append(cur)
            cur = block
        else:
            cur = cand
    if cur:
        out.append(cur)
    return out


def check():
    """只验证凭据与网关，不建立 WS 连接（不会和正在跑的 gateway 抢消息）。"""
    bot = QQBot(config.load())
    if not bot.ready():
        print("未配置凭据：config.json 的 qq.app_id/app_secret，或环境变量 QQ_APP_ID/QQ_CLIENT_SECRET")
        return 2
    tok = bot._ensure_token()
    gw = http_json(API_BASE + "/gateway", headers={"Authorization": f"QQBot {tok}"})
    print(f"凭据有效：app_id={bot.app_id[:6]}… token={tok[:6]}…（{len(tok)} 字符）")
    print(f"网关：{gw.get('url')}")
    print("提醒：同一 AppID 不要和 Hermes gateway 同时在线，消息会被两边抢。")
    return 0


def run():
    cfg = config.load()
    bot = QQBot(cfg)
    bot.on_message = bot.handle
    if not bot.ready():
        print("QQ 未配置。先在 data/config.json 的 qq 段填 app_id / app_secret，"
              "或设置环境变量 QQ_APP_ID / QQ_CLIENT_SECRET；也可用 setup 配置。", flush=True)
        return 2
    print(f"[qq] 启动，app_id={bot.app_id[:6]}…  Ctrl+C 退出", flush=True)
    try:
        bot.run_forever()
    except KeyboardInterrupt:
        print("\n[qq] 已停止", flush=True)
    return 0
