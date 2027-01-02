# -*- coding: utf-8 -*-
"""Agent 骨架：通道调用、工具循环、会话持久化、上下文压缩。

设计原则：
1. 一个失败不能炸整轮：工具错误进消息、通道错误走 fallback。
2. 上下文有预算：超了就压缩老对话（摘要优先，失败退化为丢弃）。
3. 会话落盘：每条消息都写 jsonl，重启能接上。
"""
import datetime
import json
import os
import pathlib
import threading
import time
import urllib.error
import urllib.request

from . import config, memory, persona, rerank, tools


class Provider:
    def __init__(self, pcfg):
        self.name = pcfg.get("name") or "custom"
        self.base_url = (pcfg.get("base_url") or "").rstrip("/")
        self.api_key = pcfg.get("api_key") or ""
        self.model = pcfg.get("model") or ""

    def ready(self):
        return bool(self.base_url and self.api_key and self.model)

    def chat(self, messages, tool_schemas, temperature=0.3, timeout=180):
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        if tool_schemas:
            body["tools"] = tool_schemas
            body["tool_choice"] = "auto"
        url = self.base_url + "/chat/completions"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + self.api_key,
        })
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def chat_stream(self, messages, tool_schemas, temperature=0.3, timeout=180, on_delta=None):
        """流式版 chat()：边收边把文本片段交给 on_delta，最后拼成和 chat() 一样的结果。

        兼容 OpenAI SSE：content 增量 + tool_calls 分片（index/id/name/arguments 分多个 chunk 到）。
        reasoning_content（思考过程）不往外交，只留在返回的 message 里。
        """
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        if tool_schemas:
            body["tools"] = tool_schemas
            body["tool_choice"] = "auto"
        url = self.base_url + "/chat/completions"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + self.api_key,
        })
        content, thinking = [], []
        calls = {}
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ctype = (r.headers.get("Content-Type") or "").lower()
            if "event-stream" not in ctype and "json" in ctype:
                # 有些中转站忽略 stream=true，直接回整包 JSON
                d = json.loads(r.read().decode("utf-8"))
                msg = ((d.get("choices") or [{}])[0].get("message") or {})
                if msg.get("content") and on_delta:
                    on_delta(msg["content"])
                return d
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    d = json.loads(payload)
                except Exception:
                    continue
                if d.get("error"):
                    raise RuntimeError(str(d.get("error"))[:300])
                ch = (d.get("choices") or [{}])[0].get("delta") or {}
                if ch.get("reasoning_content"):
                    thinking.append(ch["reasoning_content"])
                piece = ch.get("content") or ""
                if piece:
                    content.append(piece)
                    if on_delta:
                        on_delta(piece)
                for tc in ch.get("tool_calls") or []:
                    slot = calls.setdefault(tc.get("index", 0), {
                        "id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                    if tc.get("id"):
                        slot["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        slot["function"]["name"] += fn["name"]
                    if fn.get("arguments"):
                        slot["function"]["arguments"] += fn["arguments"]
        msg = {"role": "assistant", "content": "".join(content)}
        if thinking:
            msg["reasoning_content"] = "".join(thinking)
        if calls:
            msg["tool_calls"] = [calls[i] for i in sorted(calls)]
        return {"choices": [{"message": msg,
                             "finish_reason": "tool_calls" if calls else "stop"}]}


def providers(cfg=None):
    cfg = cfg or config.load()
    out = []
    p = cfg.get("provider") or {}
    if p:
        out.append(Provider(p))
    for f in cfg.get("fallbacks") or []:
        if isinstance(f, dict):
            out.append(Provider(f))
    return [p for p in out if p.ready()]


class Session:
    """一个对话 = 一个 jsonl 文件。system 不落盘（每次按最新人格重建）。"""

    def __init__(self, sid=None, messages=None, path=None):
        config.ensure_dirs()
        self.sid = sid or datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path = pathlib.Path(path) if path else (config.SESSION_DIR / f"{self.sid}.jsonl")
        self.messages = messages or []
        self._lock = threading.Lock()

    def append(self, msg):
        with self._lock:
            self.messages.append(msg)
            with open(self.path, "a", encoding="utf-8") as f:
                rec = dict(msg)
                rec["ts"] = datetime.datetime.now().isoformat(timespec="seconds")
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    @classmethod
    def load(cls, sid, strict=False):
        """恢复会话；strict=True 时任何损坏/非对象记录都拒绝加载，避免静默丢上下文。"""
        p = config.SESSION_DIR / f"{sid}.jsonl"
        if not p.exists():
            raise RuntimeError(f"会话不存在：{p}")
        msgs = []
        errors = []
        for line_no, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if not isinstance(rec, dict):
                    raise ValueError("记录不是 JSON 对象")
            except Exception as e:
                errors.append(f"第 {line_no} 行：{type(e).__name__}")
                continue
            rec.pop("ts", None)
            msgs.append(rec)
        if strict and errors:
            raise RuntimeError(f"会话 {sid} 有 {len(errors)} 条损坏记录，拒绝不完整恢复：" + "; ".join(errors[:5]))
        return cls(sid=sid, messages=msgs, path=p)

    @classmethod
    def validate(cls, sid):
        """检查 JSONL 每个非空记录；不修改会话文件。"""
        p = config.SESSION_DIR / f"{sid}.jsonl"
        if not p.exists():
            return {"ok": False, "session": sid, "error": "会话不存在", "records": 0, "bad_lines": []}
        records, bad = 0, []
        try:
            with p.open("r", encoding="utf-8", errors="replace") as f:
                for line_no, line in enumerate(f, 1):
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line)
                        if not isinstance(obj, dict):
                            raise ValueError("not object")
                        records += 1
                    except Exception as e:
                        bad.append({"line": line_no, "error": type(e).__name__})
        except OSError as e:
            return {"ok": False, "session": sid, "error": str(e), "records": records, "bad_lines": bad}
        return {"ok": not bad, "session": sid, "records": records, "bad_lines": bad}

    @classmethod
    def latest(cls):
        files = sorted(config.SESSION_DIR.glob("*.jsonl"))
        if not files:
            return None
        return cls.load(files[-1].stem)


class Agent:
    def __init__(self, session=None, cfg=None, on_event=None):
        self.cfg = cfg or config.load()
        self.session = session or Session()
        self.on_event = on_event or (lambda kind, data: None)
        self.system = persona.build()
        self._prov = None

    # -------------------------------------------------- 通道
    def _provider_chain(self):
        if self._prov is None:
            self._prov = providers(self.cfg)
        return self._prov

    def _chat(self, messages, use_tools=True, stream=False):
        chain = self._provider_chain()
        if not chain:
            raise RuntimeError("没有可用通道：先跑 setup 填 base_url/api_key/model")
        last = None
        emitted = False

        def _delta(piece):
            nonlocal emitted
            emitted = True
            self.on_event("delta", {"text": piece})

        for p in chain:
            for attempt in range(2):
                try:
                    temp = float((self.cfg.get("agent") or {}).get("temperature", 0.3))
                    to = int((self.cfg.get("agent") or {}).get("timeout", 180))
                    schemas = tools.SCHEMAS if use_tools else None
                    if stream:
                        return p.chat_stream(messages, schemas, temperature=temp,
                                             timeout=to, on_delta=_delta)
                    return p.chat(messages, schemas, temperature=temp, timeout=to)
                except urllib.error.HTTPError as e:
                    last = f"{p.name} HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:200]}"
                    break  # 4xx/5xx 换下一个通道，不重试
                except Exception as e:
                    last = f"{p.name}: {type(e).__name__}: {e}"
                    if emitted:
                        # 已经流给用户的内容收不回来，不能再换通道重发一遍
                        raise RuntimeError(f"流式输出中断：{last}")
                    time.sleep(1.2 * (attempt + 1))
        raise RuntimeError(f"所有通道都失败：{last}")

    # -------------------------------------------------- 上下文
    def _total_chars(self):
        return sum(len(str(m.get("content") or "")) for m in self.session.messages)

    def _compress(self):
        limit = int((self.cfg.get("agent") or {}).get("context_chars", 60000))
        msgs = self.session.messages
        # 单条超长先截断（保留头尾），否则一条消息就能把预算占满
        for m in msgs:
            c = m.get("content")
            if isinstance(c, str) and len(c) > 12000:
                m["content"] = c[:6000] + "\n…（单条已截断）…\n" + c[-3000:]
        if self._total_chars() <= limit:
            return
        keep = max(2, int((self.cfg.get("agent") or {}).get("compress_keep_turns", 6)))
        if len(msgs) <= keep:
            return
        cut = len(msgs) - keep
        old = msgs[:cut]
        if not old:
            return
        summary = ""
        try:
            req = [{"role": "system", "content": "把下面这段旧对话压缩成要点，保留：做过什么、结论、待办、用户偏好。不超过 300 字。"},
                   {"role": "user", "content": "\n".join(
                       f"{m.get('role')}：{str(m.get('content'))[:400]}" for m in old)[:12000]}]
            r = self._chat(req, use_tools=False)
            summary = (r["choices"][0]["message"].get("content") or "").strip()
        except Exception as e:
            summary = f"（早期对话压缩失败：{e}）"
        note = {"role": "assistant", "content": f"[早期对话摘要]\n{summary}"}
        self.session.messages = [note] + msgs[cut:]
        self.on_event("compress", {"dropped": len(old), "summary_chars": len(summary)})

    # -------------------------------------------------- 主循环
    def run(self, user_text):
        self._compress()
        self.session.append({"role": "user", "content": user_text})
        # 自动回忆（神经注入的简化版）：每轮先查事实层 + BM25 段，命中的当「已知背景」塞进 system
        sys_text = self.system
        ctx, hits = "", []
        try:
            ctx, hits = memory.recall_for(user_text)
        except Exception:
            pass
        # 语义改写 + 重排（v0.10）：LLM 改写问句再检索、挑最相关的；失败就保留上面的 BM25+事实结果
        if (self.cfg.get("agent") or {}).get("rerank", True):
            try:
                chain = self._provider_chain()
                if chain:
                    r = rerank.enhance(chain[0], user_text)
                    if r:
                        ctx, hits = r
            except Exception:
                pass
        if ctx:
            sys_text = sys_text + "\n\n" + ctx
            self.on_event("recall", {"hits": hits})
        rounds = 0
        max_rounds = int((self.cfg.get("agent") or {}).get("max_rounds", 14))
        use_stream = bool((self.cfg.get("agent") or {}).get("stream", True))
        while rounds < max_rounds:
            rounds += 1
            messages = [{"role": "system", "content": sys_text}] + self.session.messages
            try:
                resp = self._chat(messages, stream=use_stream)
            except Exception as e:
                self.on_event("error", {"message": str(e)})
                return f"（通道出错：{e}）"
            msg = resp["choices"][0]["message"]
            calls = msg.get("tool_calls") or []
            text = (msg.get("content") or "").strip()
            if text:
                self.on_event("text", {"text": text})
            if not calls:
                if not text:
                    # 有些模型在工具后返回空串；强制一次不调工具的收尾，别让用户等到空白
                    try:
                        r2 = self._chat(messages + [{"role": "user",
                            "content": "用一两句话把刚才的结果说给用户，不要再调工具。"}],
                            use_tools=False)
                        text = (r2["choices"][0]["message"].get("content") or "").strip()
                        if text:
                            self.on_event("text", {"text": text})
                    except Exception:
                        pass
                self.session.append({"role": "assistant", "content": text})
                return text
            self.session.append({"role": "assistant", "content": msg.get("content") or "",
                                 "tool_calls": calls})
            for c in calls:
                name = c["function"]["name"]
                raw = c["function"].get("arguments") or "{}"
                try:
                    args = json.loads(raw) if isinstance(raw, str) else (raw or {})
                except Exception:
                    args = {}
                self.on_event("tool_call", {"name": name, "args": args})
                result = tools.execute(name, args, cfg=self.cfg)
                self.on_event("tool_result", {"name": name, "result": result})
                self.session.append({"role": "tool", "tool_call_id": c.get("id"), "content": result})
        tail = "（工具轮数到上限，先停。）"
        self.session.append({"role": "assistant", "content": tail})
        return tail
