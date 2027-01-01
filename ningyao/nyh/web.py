# -*- coding: utf-8 -*-
"""本地 Web UI：零依赖（http.server），只绑 127.0.0.1。

侧栏：会话列表 / 新对话 / 设置（模型 · QQ 机器人 · 通用）；主区：对话、工具调用痕迹。
不做多用户，不做鉴权——它就是你自己机器上的一个窗口。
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


def reset_agent():
    global _agent
    with _lock:
        _agent = None


PAGE = r"""<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>宁姚 Harness</title>
<link rel="icon" href="/favicon.ico">
<style>
:root{--bg:#0d1117;--panel:#161b22;--line:#30363d;--fg:#e6edf3;--dim:#8b949e;--acc:#58a6ff;--ok:#3fb950}
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;display:flex;overflow:hidden}
#side{width:250px;min-width:250px;background:var(--panel);border-right:1px solid var(--line);display:flex;flex-direction:column}
#brand{padding:14px 16px 10px;font-weight:600;font-size:15px}
#brand small{display:block;color:var(--dim);font-weight:400;font-size:11px;margin-top:2px}
#newbtn{margin:0 12px 8px;background:#238636;border:0;color:#fff;border-radius:8px;padding:8px;font:inherit;cursor:pointer}
#sessions{flex:1;overflow:auto;padding:0 8px}
.sess{padding:7px 10px;border-radius:6px;color:var(--dim);font-size:13px;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sess:hover{background:#1f242c}
.sess.on{background:#1f6feb33;color:var(--fg)}
#sidefoot{padding:10px 12px;border-top:1px solid var(--line);display:flex;gap:8px}
#sidefoot button{flex:1;background:#21262d;border:1px solid var(--line);color:var(--fg);border-radius:6px;padding:6px;font:inherit;font-size:12px;cursor:pointer}
#main{flex:1;display:flex;flex-direction:column;min-width:0}
#top{display:flex;align-items:center;gap:10px;padding:10px 18px;border-bottom:1px solid var(--line);color:var(--dim);font-size:12px}
#log{flex:1;overflow:auto;padding:18px;display:flex;flex-direction:column;gap:10px}
.msg{white-space:pre-wrap;word-break:break-word;max-width:88%}
.msg.user{align-self:flex-end;background:#1f6feb33;border:1px solid #1f6feb55;padding:8px 12px;border-radius:10px}
.msg.bot{align-self:flex-start;background:var(--panel);border:1px solid var(--line);padding:10px 12px;border-radius:10px}
.tool{color:var(--dim);font-size:12px;font-family:ui-monospace,Consolas,monospace;padding-left:10px;border-left:2px solid var(--line);align-self:flex-start}
.tool .name{color:var(--acc)}
#row{display:flex;gap:8px;padding:12px 18px;border-top:1px solid var(--line)}
#q{flex:1;background:var(--panel);border:1px solid var(--line);color:var(--fg);border-radius:8px;padding:10px 12px;font:inherit;resize:none}
#send{background:#238636;border:0;color:#fff;border-radius:8px;padding:0 18px;font:inherit;cursor:pointer}
#send:disabled{opacity:.5;cursor:default}
dialog{background:var(--panel);color:var(--fg);border:1px solid var(--line);border-radius:12px;width:720px;max-width:94vw;max-height:92vh;overflow:auto;padding:0}
dialog::backdrop{background:#000a}
.dlg{padding:16px 18px}
.dlg h3{margin:0 0 10px;font-size:15px}
.tabs{display:flex;gap:6px;border-bottom:1px solid var(--line);margin:0 0 12px}
.tabs button{background:none;border:0;border-bottom:2px solid transparent;color:var(--dim);font:inherit;font-size:13px;padding:6px 10px;cursor:pointer}
.tabs button.on{color:var(--fg);border-bottom-color:var(--acc)}
.f{display:flex;align-items:center;gap:8px;margin:6px 0}
.f label{width:86px;color:var(--dim);font-size:12px}
.f input{flex:1;background:var(--bg);border:1px solid var(--line);color:var(--fg);border-radius:6px;padding:7px 9px;font:inherit;font-size:13px}
.f input[type=checkbox]{flex:none;width:16px;height:16px}
.fb{display:flex;gap:6px;margin:6px 0}
.fb input{background:var(--bg);border:1px solid var(--line);color:var(--fg);border-radius:6px;padding:6px;font:inherit;font-size:12px;min-width:0}
.fb input.n{width:70px}.fb input.u{flex:1}.fb input.m{width:120px}.fb input.k{width:110px}
.hint{color:var(--dim);font-size:12px;margin:10px 0 0;line-height:1.6}
.btns{display:flex;gap:8px;margin-top:12px}
.btns button{border-radius:6px;padding:7px 14px;font:inherit;cursor:pointer;border:1px solid var(--line);background:#21262d;color:var(--fg)}
.btns button.p{background:#238636;border-color:#238636;color:#fff}
#mstat{font-size:12px;color:var(--dim);margin-top:8px;min-height:18px}
.mini{background:#21262d;border:1px solid var(--line);color:var(--fg);border-radius:6px;padding:4px 10px;font:inherit;font-size:12px;cursor:pointer}
</style></head>
<body>
<aside id="side">
  <div id="brand">宁姚 Harness<small id="ver"></small></div>
  <button id="newbtn">＋ 新对话</button>
  <div id="sessions"></div>
  <div id="sidefoot"><button id="setbtn">设置</button></div>
</aside>
<main id="main">
  <div id="top"><span id="meta"></span></div>
  <div id="log"></div>
  <div id="row"><textarea id="q" rows="2" placeholder="说点什么…（Enter 发送，Shift+Enter 换行）"></textarea><button id="send">发送</button></div>
</main>
<dialog id="dlg"><div class="dlg">
  <h3>设置</h3>
  <div class="tabs">
    <button class="on" data-t="t-model">模型</button>
    <button data-t="t-qq">QQ 机器人</button>
    <button data-t="t-gen">通用</button>
  </div>
  <div id="t-model" class="tabp">
    <div class="f"><label>名称</label><input id="p_name" placeholder="ark / deepseek / 自定义"></div>
    <div class="f"><label>Base URL</label><input id="p_url" placeholder="https://.../v1"></div>
    <div class="f"><label>模型</label><input id="p_model" placeholder="模型名"></div>
    <div class="f"><label>API Key</label><input id="p_key" type="password"></div>
    <div style="color:var(--dim);font-size:12px;margin:14px 0 4px">备用通道（主通道失败时按顺序试）</div>
    <div id="fbs"></div>
    <button id="addfb" class="mini">＋ 添加备用通道</button>
  </div>
  <div id="t-qq" class="tabp" style="display:none">
    <div class="f"><label>AppID</label><input id="q_appid" placeholder="QQ 开放平台 → 机器人 → 开发设置"></div>
    <div class="f"><label>AppSecret</label><input id="q_secret" type="password"></div>
    <div class="f"><label>沙箱环境</label><input id="q_sandbox" type="checkbox"></div>
    <div class="hint">在 <b>QQ 开放平台 → 机器人 → 开发设置</b> 里拿 AppID / AppSecret。填完点保存；<br>
    启动机器人：<code>start.bat</code> 菜单 <b>[4] QQ Bot</b>，或命令行 <code>python main.py --qq</code>。<br>
    同一个 AppID 同一时间只能有一个客户端在线——和 Hermes 的 qqbot 同时跑会抢消息。</div>
  </div>
  <div id="t-gen" class="tabp" style="display:none">
    <div class="f"><label>工作目录</label><input id="g_workdir" placeholder="默认：用户主目录"></div>
    <div class="f"><label>最大轮数</label><input id="g_rounds" type="number" min="1" max="60"></div>
    <div class="f"><label>允许执行命令</label><input id="g_cmd" type="checkbox"></div>
    <div class="hint">工作目录是工具（read_file / run_cmd …）的默认起点；留空 = 用户主目录。</div>
  </div>
  <div id="mstat"></div>
  <div class="btns"><button class="p" id="msave">保存并测试</button><button id="mclose">关闭</button></div>
</div></dialog>
<script>
const $=id=>document.getElementById(id);
const log=$('log'),q=$('q'),send=$('send'),meta=$('meta'),sessionsEl=$('sessions');
let sid=null,busy=false;
function add(cls,text){const d=document.createElement('div');d.className='msg '+cls;d.textContent=text;log.appendChild(d);d.scrollIntoView({block:'end'});return d}
function tool(name,args){const d=document.createElement('div');d.className='tool';d.innerHTML='<span class="name">'+name+'</span> '+(args||'');log.appendChild(d);d.scrollIntoView({block:'end'})}
function loadStatus(){fetch('/api/status').then(r=>r.json()).then(s=>{
  $('ver').textContent='v'+s.version+' · 记忆 '+s.segments+' 段';
  meta.textContent='v'+s.version+' · '+s.provider+' · 记忆 '+s.segments+' 段 · '+s.soul_chars+' 字人格';
})}
function loadSessions(){fetch('/api/sessions').then(r=>r.json()).then(list=>{
  sessionsEl.innerHTML='';
  list.forEach(id=>{const d=document.createElement('div');d.className='sess'+(id===sid?' on':'');d.textContent=id;d.title=id;
    d.onclick=()=>openSession(id);sessionsEl.appendChild(d)});
})}
function openSession(id){
  sid=id;loadSessions();log.innerHTML='';
  fetch('/api/session/'+encodeURIComponent(id)).then(r=>r.json()).then(d=>{
    (d.messages||[]).forEach(m=>{if(m.content)add(m.role==='user'?'user':'bot',m.content)});
    log.scrollTop=log.scrollHeight;
  })
}
function newChat(){sid=null;log.innerHTML='';loadSessions();q.focus()}
$('newbtn').onclick=newChat;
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
    if(d.session&&d.session!==sid){sid=d.session;loadSessions()}
  }catch(e){thinking.remove();add('bot','出错：'+e)}
  busy=false;send.disabled=false;q.focus();
}
send.onclick=ask;
q.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();ask()}});

/* ---- 设置 ---- */
const dlg=$('dlg'),fbs=$('fbs');
function fbRow(d){d=d||{};const r=document.createElement('div');r.className='fb';
  [['n','name'],['u','base_url'],['m','model'],['k','api_key']].forEach(([cls,key])=>{
    const i=document.createElement('input');i.className=cls;i.placeholder=key;i.value=d[key]||'';
    if(key==='api_key')i.type='password';r.appendChild(i)});
  const b=document.createElement('button');b.className='mini';b.textContent='×';b.onclick=()=>r.remove();r.appendChild(b);
  fbs.appendChild(r)}
document.querySelectorAll('.tabs button').forEach(b=>{b.onclick=()=>{
  document.querySelectorAll('.tabs button').forEach(x=>x.classList.toggle('on',x===b));
  document.querySelectorAll('.tabp').forEach(p=>p.style.display=(p.id===b.dataset.t?'':'none'));
}});
function openCfg(){fetch('/api/config').then(r=>r.json()).then(c=>{
  const p=c.provider||{},qq=c.qq||{},t=c.tools||{},a=c.agent||{};
  $('p_name').value=p.name||'';$('p_url').value=p.base_url||'';$('p_model').value=p.model||'';$('p_key').value=p.api_key||'';
  $('q_appid').value=qq.app_id||'';$('q_secret').value=qq.app_secret||'';$('q_sandbox').checked=!!qq.sandbox;
  $('g_workdir').value=t.workdir||'';$('g_rounds').value=a.max_rounds||14;$('g_cmd').checked=(t.allow_cmd!==false);
  fbs.innerHTML='';(c.fallbacks||[]).forEach(fbRow);$('mstat').textContent='';dlg.showModal();
})}
function collectCfg(){
  const fbsArr=[...fbs.querySelectorAll('.fb')].map(r=>{const i=r.querySelectorAll('input');
    return {name:i[0].value.trim(),base_url:i[1].value.trim(),model:i[2].value.trim(),api_key:i[3].value.trim()}})
    .filter(x=>x.base_url&&x.model);
  return {
    provider:{name:$('p_name').value.trim(),base_url:$('p_url').value.trim(),model:$('p_model').value.trim(),api_key:$('p_key').value.trim()},
    fallbacks:fbsArr,
    qq:{app_id:$('q_appid').value.trim(),app_secret:$('q_secret').value.trim(),sandbox:$('q_sandbox').checked},
    tools:{workdir:$('g_workdir').value.trim(),allow_cmd:$('g_cmd').checked},
    agent:{max_rounds:Math.max(1,parseInt($('g_rounds').value||'14',10))},
  };
}
$('setbtn').onclick=openCfg;
$('addfb').onclick=()=>fbRow({});
$('mclose').onclick=()=>dlg.close();
$('msave').onclick=()=>{
  $('mstat').textContent='正在保存并测试…';$('mstat').style.color='var(--dim)';
  fetch('/api/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.assign(collectCfg(),{test:true}))})
    .then(r=>r.json()).then(d=>{
      if(d.ok){$('mstat').textContent='✓ 已保存，'+d.msg;$('mstat').style.color='var(--ok)';loadStatus();}
      else{$('mstat').textContent='✗ '+d.error;$('mstat').style.color='#ff6b6b';}
    }).catch(e=>{$('mstat').textContent='✗ '+e;$('mstat').style.color='#ff6b6b';});
};
loadStatus();loadSessions();q.focus();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        raw = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif path == "/favicon.ico":
            ico = config.ROOT_DIR / "assets" / "icon.ico"
            if ico.exists():
                self._send(200, ico.read_bytes(), "image/x-icon")
            else:
                self._send(404, b"")
        elif path == "/api/status":
            idx = memory.build()
            self._json(200, {
                "version": __version__,
                "provider": (config.load().get("provider") or {}).get("model", ""),
                "segments": len(idx["segs"]),
                "soul_chars": len(persona.build()),
                "home": str(config.HOME),
            })
        elif path == "/api/sessions":
            files = sorted(config.SESSION_DIR.glob("*.jsonl"))[-30:]
            self._json(200, [f.stem for f in reversed(files)])
        elif path.startswith("/api/session/"):
            sid = urllib.parse.unquote(path[len("/api/session/"):])
            try:
                s = agent.Session.load(sid)
                msgs = [{"role": m.get("role"), "content": m.get("content") or ""}
                        for m in s.messages if m.get("role") in ("user", "assistant")]
                self._json(200, {"messages": msgs})
            except Exception as e:  # noqa: BLE001
                self._json(404, {"error": str(e)})
        elif path == "/api/config":
            cfg = config.load(reload=True)
            self._json(200, {"provider": cfg.get("provider") or {},
                             "fallbacks": cfg.get("fallbacks") or [],
                             "qq": cfg.get("qq") or {},
                             "tools": cfg.get("tools") or {},
                             "agent": cfg.get("agent") or {}})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
        except Exception:
            self._json(400, {"error": "bad json"})
            return

        if path == "/api/config":
            try:
                cfg = config.load(reload=True)
                if "provider" in body:
                    cfg["provider"] = body.get("provider") or {}
                if "fallbacks" in body:
                    cfg["fallbacks"] = body.get("fallbacks") or []
                for k in ("qq", "tools", "agent"):
                    if k in body and isinstance(body[k], dict):
                        cur = dict(cfg.get(k) or {})
                        cur.update(body[k])
                        cfg[k] = cur
                config.save(cfg)
                reset_agent()
            except Exception as e:  # noqa: BLE001
                self._json(200, {"ok": False, "error": f"{type(e).__name__}: {e}"})
                return
            if not body.get("test"):
                self._json(200, {"ok": True, "msg": "已保存"})
                return
            try:
                ps = agent.providers(cfg)
                if not ps:
                    raise RuntimeError("没有可用通道（base_url / api_key / model 要填全）")
                p = ps[0]
                r = p.chat([{"role": "user", "content": "ping"}], None, timeout=40)
                msg = (((r.get("choices") or [{}])[0].get("message") or {})
                       .get("content") or "").strip().replace("\n", " ")
                self._json(200, {"ok": True, "msg": f"{p.name} / {p.model} 通了：{msg[:40]}"})
            except Exception as e:  # noqa: BLE001
                self._json(200, {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"})
            return

        if path != "/api/chat":
            self._json(404, {"error": "not found"})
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
            self._json(200, {"reply": reply, "events": events, "session": a.session.sid})
        except Exception as e:  # noqa: BLE001
            self._json(500, {"reply": f"出错：{type(e).__name__}: {e}", "events": events})


def make_server(port=None, host=None):
    cfg = config.load()
    ui = cfg.get("ui") or {}
    port = int(port or ui.get("port") or 8899)
    host = host or ui.get("host") or "127.0.0.1"
    return ThreadingHTTPServer((host, port), Handler)


def serve(port=None, host=None):
    srv = make_server(port, host)
    print(f"宁姚 Harness Web：http://{srv.server_address[0]}:{srv.server_address[1]}  (Ctrl+C 退出)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        srv.server_close()
