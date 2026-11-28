# -*- coding: utf-8 -*-
"""本地 Web UI：零依赖（http.server），只绑 127.0.0.1。

一个页面：对话、工具调用痕迹、会话列表。不做多用户，不做鉴权——
它就是你自己机器上的一个窗口。
"""
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, agent, config, memory, persona

_lock = threading.Lock()
_agent = None


def get_agent(sid=None):
    global _agent
    with _lock:
        if sid:
            _agent = agent.Agent(session=agent.Session.load(sid))
        elif _agent is None:
            _agent = agent.Agent()
        return _agent


PAGE = r"""<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>宁姚 Harness</title>
<style>
:root{--bg:#0d1117;--panel:#161b22;--line:#30363d;--fg:#e6edf3;--dim:#8b949e;--acc:#58a6ff;--ok:#3fb950}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
#wrap{max-width:820px;margin:0 auto;padding:18px}
h1{font-size:17px;font-weight:600;margin:0 0 4px}
#meta{color:var(--dim);font-size:12px;margin-bottom:14px}
#log{min-height:60vh;display:flex;flex-direction:column;gap:10px;padding-bottom:10px}
.msg{white-space:pre-wrap;word-break:break-word}
.msg.user{align-self:flex-end;background:#1f6feb33;border:1px solid #1f6feb55;padding:8px 12px;border-radius:10px;max-width:85%}
.msg.bot{background:var(--panel);border:1px solid var(--line);padding:10px 12px;border-radius:10px}
.tool{color:var(--dim);font-size:12px;font-family:ui-monospace,Consolas,monospace;padding-left:10px;border-left:2px solid var(--line)}
.tool .name{color:var(--acc)}
#row{display:flex;gap:8px;position:sticky;bottom:0;background:var(--bg);padding-top:10px}
#q{flex:1;background:var(--panel);border:1px solid var(--line);color:var(--fg);border-radius:8px;padding:10px 12px;font:inherit;resize:none}
#send{background:#238636;border:0;color:#fff;border-radius:8px;padding:0 18px;font:inherit;cursor:pointer}
#send:disabled{opacity:.5;cursor:default}
#sess{color:var(--dim);font-size:12px;margin-top:6px}
</style></head><body><div id="wrap">
<h1>宁姚 Harness</h1>
<div id="meta"></div>
<div id="log"></div>
<div id="row"><textarea id="q" rows="2" placeholder="说点什么…（Enter 发送，Shift+Enter 换行）"></textarea><button id="send">发送</button></div>
<div id="sess"></div>
</div>
<script>
const log=document.getElementById('log'),q=document.getElementById('q'),send=document.getElementById('send'),meta=document.getElementById('meta'),sess=document.getElementById('sess');
let sid=null,busy=false;
function add(cls,text){const d=document.createElement('div');d.className='msg '+cls;d.textContent=text;log.appendChild(d);d.scrollIntoView({block:'end'});return d}
function tool(name,args){const d=document.createElement('div');d.className='tool';d.innerHTML='<span class="name">'+name+'</span> '+(args||'');log.appendChild(d);d.scrollIntoView({block:'end'})}
fetch('/api/status').then(r=>r.json()).then(s=>{meta.textContent='v'+s.version+' · '+s.provider+' · 记忆 '+s.segments+' 段 · '+s.soul_chars+' 字人格'});
async function ask(){
  const text=q.value.trim(); if(!text||busy) return;
  busy=true;send.disabled=true;q.value='';add('user',text);
  const thinking=add('bot','…');
  try{
    const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:text,session:sid})});
    const d=await r.json();
    thinking.remove();
    (d.events||[]).forEach(e=>{if(e.kind==='tool_call')tool(e.name,e.args)});
    add('bot',d.reply||'（空回复）');
    if(d.session){sid=d.session;sess.textContent='会话 '+sid}
  }catch(e){thinking.remove();add('bot','出错：'+e)}
  busy=false;send.disabled=false;q.focus();
}
send.onclick=ask;
q.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();ask()}});
q.focus();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body.encode("utf-8"))))
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif path == "/api/status":
            idx = memory.build()
            self._send(200, json.dumps({
                "version": __version__,
                "provider": (config.load().get("provider") or {}).get("model", ""),
                "segments": len(idx["segs"]),
                "soul_chars": len(persona.build()),
                "home": str(config.HOME),
            }, ensure_ascii=False))
        elif path == "/api/sessions":
            files = sorted(config.SESSION_DIR.glob("*.jsonl"))[-20:]
            self._send(200, json.dumps([f.stem for f in reversed(files)]))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/api/chat":
            self._send(404, json.dumps({"error": "not found"}))
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            self._send(400, json.dumps({"error": "bad json"}))
            return
        events = []

        def on_event(kind, data):
            if kind in ("tool_call", "tool_result"):
                events.append({"kind": kind, "name": data.get("name"),
                               "args": ", ".join(f"{k}={str(v)[:40]}"
                                                 for k, v in (data.get("args") or {}).items())})

        try:
            a = get_agent(body.get("session"))
            a.on_event = on_event
            reply = a.run(body.get("message") or "")
            self._send(200, json.dumps({"reply": reply, "events": events,
                                        "session": a.session.sid}, ensure_ascii=False))
        except Exception as e:
            self._send(500, json.dumps({"reply": f"出错：{type(e).__name__}: {e}",
                                        "events": events}, ensure_ascii=False))


def serve(port=None, host=None):
    cfg = config.load()
    ui = cfg.get("ui") or {}
    port = int(port or ui.get("port") or 8899)
    host = host or ui.get("host") or "127.0.0.1"
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"宁姚 Harness Web：http://{host}:{port}  (Ctrl+C 退出)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        srv.server_close()
