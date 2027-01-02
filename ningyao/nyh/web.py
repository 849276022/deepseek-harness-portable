# -*- coding: utf-8 -*-
"""本地 Web UI：零依赖（http.server），只绑 127.0.0.1。

侧栏：会话列表 / 新对话 / 设置（模型 · QQ 机器人 · 通用）；主区：对话、工具调用痕迹。
不做多用户，不做鉴权——它就是你自己机器上的一个窗口。
"""
import base64
import json
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, agent, config, memory, persona, body as body_events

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
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>宁姚 Harness</title>
<link rel="icon" href="/favicon.ico">
<style>
:root{
  color-scheme:dark;
  --canvas:#101312;
  --sidebar:#141816;
  --surface:#191e1b;
  --surface-raised:#202622;
  --surface-hover:#252c27;
  --line:#2a322c;
  --line-strong:#364039;
  --text:#e5ebe6;
  --muted:#8b978e;
  --subtle:#667168;
  --accent:#80c49a;
  --accent-strong:#68b887;
  --accent-wash:rgba(128,196,154,.12);
  --danger:#ef8888;
  --shadow:0 24px 70px rgba(0,0,0,.46);
  --radius:10px;
}
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{
  display:flex;overflow:hidden;
  background:var(--canvas);color:var(--text);
  font:14px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased;
}
button,input,textarea{font:inherit}
button{color:inherit}
button:focus-visible,input:focus-visible,textarea:focus-visible{
  outline:2px solid rgba(128,196,154,.62);outline-offset:2px
}
#side{
  width:264px;min-width:264px;display:flex;flex-direction:column;
  background:var(--sidebar);border-right:1px solid var(--line);
}
.brand{display:flex;align-items:center;gap:11px;padding:21px 19px 18px}
.brand-mark{
  width:32px;height:32px;display:grid;place-items:center;flex:none;
  border:1px solid rgba(128,196,154,.3);border-radius:10px;
  background:var(--accent-wash);color:var(--accent)
}
.brand-mark svg{width:17px;height:17px}
.brand-name{font-size:14px;font-weight:650;letter-spacing:.01em}
.brand-meta{margin-top:2px;color:var(--muted);font-size:11px;line-height:1.4}
#newbtn{
  display:flex;align-items:center;justify-content:center;gap:8px;
  margin:3px 14px 19px;padding:9px 12px;border:1px solid rgba(128,196,154,.2);
  border-radius:8px;background:#25392c;color:#d5eddb;font-weight:550;
  cursor:pointer;transition:background .16s,border-color .16s,transform .12s;
}
#newbtn:hover{background:#2a4533;border-color:rgba(128,196,154,.36)}
#newbtn:active{transform:translateY(1px)}
#newbtn svg{width:15px;height:15px}
.side-label{padding:0 18px 8px;color:var(--subtle);font-size:10px;font-weight:650;letter-spacing:.12em;text-transform:uppercase}
#sessions{flex:1;overflow:auto;padding:0 8px 12px;scrollbar-width:thin;scrollbar-color:var(--line) transparent}
.sess{
  display:flex;align-items:center;gap:9px;margin:2px 0;padding:8px 10px;
  border:1px solid transparent;border-radius:7px;color:var(--muted);
  font-size:12px;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  transition:background .15s,color .15s,border-color .15s;
}
.sess:before{content:"";width:5px;height:5px;flex:none;border-radius:50%;background:#59645c}
.sess:hover{background:var(--surface-raised);color:var(--text)}
.sess.on{background:#202a23;border-color:#2c3a30;color:var(--text)}
.sess.on:before{background:var(--accent)}
#sidefoot{padding:11px 12px;border-top:1px solid var(--line)}
#setbtn{
  width:100%;display:flex;align-items:center;gap:9px;padding:9px 10px;
  border:1px solid transparent;border-radius:7px;background:transparent;
  color:var(--muted);text-align:left;cursor:pointer;transition:.15s;
}
#setbtn:hover{background:var(--surface-raised);border-color:var(--line);color:var(--text)}
#setbtn svg{width:15px;height:15px}
#main{position:relative;flex:1;min-width:0;display:flex;flex-direction:column;background:var(--canvas)}
#top{
  height:48px;flex:none;display:flex;align-items:center;gap:10px;
  padding:0 26px;border-bottom:1px solid var(--line);color:var(--muted);font-size:11px;
}
.status-dot{width:6px;height:6px;border-radius:50%;background:var(--accent);box-shadow:0 0 8px rgba(128,196,154,.3)}
#meta{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#log{
  flex:1;overflow:auto;padding:34px max(28px,calc((100% - 760px)/2)) 28px;
  display:flex;flex-direction:column;gap:15px;scroll-behavior:smooth;
  scrollbar-width:thin;scrollbar-color:var(--line) transparent;
}
.msg{
  max-width:min(78%,700px);white-space:pre-wrap;overflow-wrap:anywhere;
  animation:arrive .22s ease-out both;
}
.msg.user{
  align-self:flex-end;padding:10px 14px;border:1px solid #34483a;
  border-radius:13px 13px 4px 13px;background:#202b23;color:#e5eee7;
}
.msg.bot{
  align-self:flex-start;padding:11px 14px;border:1px solid var(--line);
  border-radius:4px 13px 13px 13px;background:var(--surface);color:var(--text);
}
.tool{
  align-self:flex-start;display:flex;align-items:center;gap:8px;
  color:var(--subtle);font:11px/1.5 ui-monospace,SFMono-Regular,Consolas,monospace;
  padding:2px 0 2px 11px;border-left:2px solid #3a4c3e;overflow-wrap:anywhere;
  animation:arrive .22s ease-out both;
}
.tool .tool-label{color:var(--accent);font-weight:600}
.empty{
  flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;
  padding:20px;color:var(--muted);text-align:center;animation:arrive .3s ease-out both;
}
.empty-mark{
  width:54px;height:54px;display:grid;place-items:center;margin-bottom:17px;
  border:1px solid var(--line-strong);border-radius:17px;background:var(--surface);
  color:var(--accent);box-shadow:0 8px 28px rgba(0,0,0,.18)
}
.empty-mark svg{width:24px;height:24px}
.empty-title{color:#cbd4cd;font-size:15px;font-weight:550}
.empty-hint{margin-top:5px;color:var(--subtle);font-size:12px}
#composer-wrap{flex:none;padding:13px 26px 19px}
#sessSearch{margin:0 10px 6px;background:var(--surface);border:1px solid var(--line);border-radius:8px;color:var(--text);padding:6px 9px;font-size:12px;outline:none}
#sessSearch:focus{border-color:#56715d}
.sess-group{font-size:10px;color:var(--subtle);padding:8px 10px 2px;letter-spacing:.04em}
#modelSel{flex:none;max-width:168px;height:34px;background:var(--surface-raised);border:1px solid var(--line);border-radius:8px;color:var(--muted);font-size:11px;padding:0 4px;outline:none;cursor:pointer}
#modelSel:focus{border-color:#56715d}
#attach{flex:none;width:34px;height:34px;border-radius:9px;border:1px solid var(--line);background:var(--surface-raised);color:var(--muted);cursor:pointer;display:grid;place-items:center}
#attach svg{width:16px;height:16px}
#attach:hover{border-color:#56715d;color:var(--accent)}
#atts{display:flex;flex-wrap:wrap;gap:6px;max-width:760px;margin:0 auto 8px;padding:0 3px}
#atts:empty{display:none}
.att{display:inline-flex;align-items:center;gap:6px;background:var(--surface-raised);border:1px solid var(--line);border-radius:8px;padding:4px 8px;font-size:12px;color:var(--muted)}
.att button{background:none;border:0;color:var(--subtle);cursor:pointer;font-size:14px;line-height:1;padding:0}
.att button:hover{color:var(--danger)}
#composer{
  max-width:760px;margin:0 auto;padding:9px 10px 9px 14px;
  display:flex;align-items:flex-end;gap:10px;
  border:1px solid var(--line-strong);border-radius:12px;background:var(--surface);
  box-shadow:0 8px 26px rgba(0,0,0,.15);transition:border-color .16s,box-shadow .16s;
}
#composer:focus-within{border-color:#56715d;box-shadow:0 0 0 3px rgba(128,196,154,.07),0 8px 26px rgba(0,0,0,.15)}
#q{
  flex:1;min-width:0;max-height:180px;min-height:38px;padding:7px 0;
  border:0;outline:0;resize:none;background:transparent;color:var(--text);
  font-size:13px;line-height:1.55;
}
#q::placeholder{color:#727e74}
#q:focus-visible{outline:none}
#send{
  width:34px;height:34px;display:grid;place-items:center;flex:none;
  border:1px solid #4d8560;border-radius:8px;background:#31583c;color:#e7f3e9;
  cursor:pointer;transition:background .15s,border-color .15s,transform .12s;
}
#send:hover:not(:disabled){background:#3d6a49;border-color:#659b72}
#send:active:not(:disabled){transform:scale(.96)}
#send:disabled{opacity:.42;cursor:default}
#send svg{width:16px;height:16px}
.composer-foot{max-width:760px;margin:7px auto 0;padding:0 3px;color:var(--subtle);font-size:10px}
dialog{
  width:min(720px,calc(100vw - 32px));max-height:min(88vh,760px);padding:0;
  overflow:auto;border:1px solid var(--line-strong);border-radius:14px;
  background:var(--surface);color:var(--text);box-shadow:var(--shadow);
}
dialog::backdrop{background:rgba(4,7,5,.72);backdrop-filter:blur(3px)}
.dlg{padding:22px 24px 20px}
.dlg-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px}
.dlg h3{margin:0;font-size:16px;font-weight:620;letter-spacing:.01em}
.dlg-subtitle{margin-top:3px;color:var(--muted);font-size:11px}
.icon-close{
  width:30px;height:30px;display:grid;place-items:center;border:1px solid transparent;
  border-radius:7px;background:transparent;color:var(--muted);font-size:18px;
  line-height:1;cursor:pointer
}
.icon-close:hover{background:var(--surface-hover);border-color:var(--line);color:var(--text)}
.tabs{display:flex;gap:3px;margin-bottom:19px;padding:3px;border:1px solid var(--line);border-radius:8px;background:#141915}
.tabs button{
  flex:1;padding:7px 10px;border:0;border-radius:6px;background:transparent;
  color:var(--muted);font-size:12px;cursor:pointer;transition:.15s
}
.tabs button:hover{color:var(--text)}
.tabs button.on{background:#252d27;color:#e5ebe6;box-shadow:0 1px 2px rgba(0,0,0,.22)}
.tabp{min-height:230px}
.f{display:flex;align-items:center;gap:14px;margin:11px 0}
.f label{width:92px;flex:none;color:#a4aea6;font-size:12px}
.f input:not([type=checkbox]){
  flex:1;min-width:0;padding:8px 10px;border:1px solid var(--line);border-radius:7px;
  background:#131714;color:var(--text);font-size:12px;transition:border-color .15s
}
.f input:not([type=checkbox]):focus{border-color:#56715d;outline:none}
.f input[type=checkbox]{width:16px;height:16px;margin:0;accent-color:var(--accent-strong);cursor:pointer}
.checkbox-line{display:flex;align-items:center;gap:9px;color:#cbd4cd;font-size:12px}
.section-label{margin:20px 0 8px;color:var(--muted);font-size:11px;font-weight:550}
.fb{
  display:grid;grid-template-columns:90px minmax(0,1.3fr) minmax(0,1fr) minmax(0,1fr) 32px;
  gap:7px;margin:7px 0;align-items:center
}
.fb input{
  width:100%;min-width:0;padding:7px 8px;border:1px solid var(--line);border-radius:6px;
  background:#131714;color:var(--text);font-size:11px
}
.fb input:focus{border-color:#56715d;outline:none}
.mini{
  min-height:30px;padding:4px 9px;border:1px solid var(--line);border-radius:6px;
  background:var(--surface-raised);color:#bdc7bf;font-size:11px;cursor:pointer;transition:.15s
}
.mini:hover{border-color:var(--line-strong);background:var(--surface-hover);color:var(--text)}
.remove-fb{width:30px;padding:0;font-size:16px;color:var(--muted)}
.hint{margin:11px 0 0;color:var(--muted);font-size:11px;line-height:1.75}
.hint b{color:#c4cec6;font-weight:550}
.hint code{padding:1px 5px;border:1px solid var(--line);border-radius:4px;background:#141815;color:#c1d6c5;font:11px ui-monospace,SFMono-Regular,Consolas,monospace}
#qq-note{margin-top:15px;padding:11px 12px;border:1px solid var(--line);border-radius:7px;background:#171c18}
#mstat{min-height:19px;margin:13px 0 0;color:var(--muted);font-size:11px}
.btns{display:flex;justify-content:flex-end;gap:8px;padding-top:13px;border-top:1px solid var(--line)}
.btns button{
  padding:8px 13px;border:1px solid var(--line);border-radius:7px;
  background:var(--surface-raised);color:#cbd4cd;font-size:12px;cursor:pointer;transition:.15s
}
.btns button:hover{background:var(--surface-hover);border-color:var(--line-strong)}
.btns button.p{border-color:#4c805b;background:#31583c;color:#edf6ee}
.btns button.p:hover{background:#3a6947}
@keyframes arrive{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:translateY(0)}}
@media(max-width:700px){
  #side{width:210px;min-width:210px}
  #top{padding:0 16px}
  #log{padding:24px 16px}
  #composer-wrap{padding:10px 14px 14px}
  .msg{max-width:90%}
  .dlg{padding:18px}
  .fb{grid-template-columns:1fr 1fr}
  .fb input.n,.fb input.u,.fb input.m,.fb input.k{width:100%}
  .fb .remove-fb{grid-column:2;justify-self:end}
}
@media(max-width:520px){
  #side{width:58px;min-width:58px}
  .brand{justify-content:center;padding:14px 5px}
  .brand-copy,.side-label,#sessions,.new-label,#setbtn .set-label{display:none}
  #newbtn{width:38px;height:38px;margin:4px auto 12px;padding:0;font-size:0}
  #newbtn svg{width:17px;height:17px}
  #sidefoot{padding:9px}
  #setbtn{justify-content:center;padding:10px 0}
  #top{height:44px}
}
</style>
</head>
<body>
<aside id="side">
  <div class="brand">
    <div class="brand-mark" aria-hidden="true">
      <svg viewBox="0 0 24 24" fill="none"><path d="M12 3.5 19 7.4v9.2L12 20.5l-7-3.9V7.4l7-3.9Z" stroke="currentColor" stroke-width="1.5"/><path d="m8.5 12 2.2 2.2 4.8-5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
    </div>
    <div class="brand-copy">
      <div class="brand-name">宁姚 Harness</div>
      <div class="brand-meta" id="ver">正在连接…</div>
    </div>
  </div>
  <button id="newbtn" type="button">
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M10 4v12M4 10h12" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>
    <span class="new-label">新对话</span>
  </button>
  <div class="side-label">最近会话</div>
  <input id="sessSearch" type="search" placeholder="搜索会话…" autocomplete="off" aria-label="搜索会话">
  <div id="sessions"></div>
  <div id="sidefoot">
    <button id="setbtn" type="button" aria-label="设置">
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M8.3 2.8h3.4l.5 1.8c.5.2 1 .5 1.4.8l1.8-.5 1.7 2.9-1.3 1.4a6 6 0 0 1 0 1.6l1.3 1.4-1.7 2.9-1.8-.5c-.4.3-.9.6-1.4.8l-.5 1.8H8.3l-.5-1.8c-.5-.2-1-.5-1.4-.8l-1.8.5-1.7-2.9 1.3-1.4a6 6 0 0 1 0-1.6L2.9 7.8l1.7-2.9 1.8.5c.4-.3.9-.6 1.4-.8l.5-1.8Z" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"/><circle cx="10" cy="10" r="2.3" stroke="currentColor" stroke-width="1.25"/></svg>
      <span class="set-label">设置</span>
    </button>
  </div>
</aside>
<main id="main">
  <div id="top"><span class="status-dot" aria-hidden="true"></span><span id="meta">正在连接…</span></div>
  <div id="log"></div>
  <div id="composer-wrap">
    <div id="atts"></div>
    <div id="composer">
      <button id="attach" type="button" aria-label="添加附件" title="上传文件或图片"><svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M10 4.5v11M4.5 10h11" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg></button>
      <input id="file" type="file" multiple hidden>
      <textarea id="q" rows="1" aria-label="消息内容" placeholder="给宁姚发送消息…"></textarea>
      <select id="modelSel" title="切换模型" aria-label="切换模型"></select>
      <button id="send" type="button" aria-label="发送消息">
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M4 10h11M10 4.5l5.5 5.5-5.5 5.5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>
      </button>
    </div>
    <div class="composer-foot">Enter 发送 · Shift + Enter 换行</div>
  </div>
</main>
<dialog id="dlg">
  <div class="dlg">
    <div class="dlg-head">
      <div><h3>设置</h3><div class="dlg-subtitle">配置模型、机器人与工具运行方式</div></div>
      <button class="icon-close" id="xclose" type="button" aria-label="关闭">×</button>
    </div>
    <div class="tabs" role="tablist">
      <button class="on" type="button" data-t="t-model" role="tab" aria-selected="true">模型</button>
      <button type="button" data-t="t-qq" role="tab" aria-selected="false">QQ 机器人</button>
      <button type="button" data-t="t-gen" role="tab" aria-selected="false">通用</button>
    </div>
    <div id="t-model" class="tabp">
      <div class="f"><label for="p_name">名称</label><input id="p_name" placeholder="ark / deepseek / 自定义"></div>
      <div class="f"><label for="p_url">Base URL</label><input id="p_url" placeholder="https://.../v1"></div>
      <div class="f"><label for="p_model">模型</label><input id="p_model" placeholder="模型名"></div>
      <div class="f"><label for="p_key">API Key</label><input id="p_key" type="password" autocomplete="off"></div>
      <div class="section-label">备用通道 <span style="font-weight:400">· 主通道失败时按顺序尝试</span></div>
      <div id="fbs"></div>
      <button id="addfb" class="mini" type="button">＋ 添加备用通道</button>
    </div>
    <div id="t-qq" class="tabp" style="display:none">
      <div class="f"><label for="q_appid">AppID</label><input id="q_appid" placeholder="QQ 开放平台 → 机器人 → 开发设置"></div>
      <div class="f"><label for="q_secret">AppSecret</label><input id="q_secret" type="password" autocomplete="off"></div>
      <div class="f"><label>沙箱环境</label><label class="checkbox-line"><input id="q_sandbox" type="checkbox">使用沙箱环境</label></div>
      <div class="hint" id="qq-note">
        在 <b>QQ 开放平台 → 机器人 → 开发设置</b> 获取 AppID 与 AppSecret。<br>
        启动机器人：<code>start.bat</code> 菜单 <b>[4] QQ Bot</b>，或运行 <code>python main.py --qq</code>。<br>
        同一个 AppID 同一时间只能有一个客户端在线；与其他 qqbot 同时运行可能导致消息冲突。
      </div>
    </div>
    <div id="t-gen" class="tabp" style="display:none">
      <div class="f"><label for="g_workdir">工作目录</label><input id="g_workdir" placeholder="默认：用户主目录"></div>
      <div class="f"><label for="g_rounds">最大轮数</label><input id="g_rounds" type="number" min="1" max="60"></div>
      <div class="f"><label>命令执行</label><label class="checkbox-line"><input id="g_cmd" type="checkbox">允许执行命令</label></div>
      <div class="hint">工作目录是工具（read_file / run_cmd …）的默认起点；留空时使用用户主目录。</div>
    </div>
    <div id="mstat" role="status" aria-live="polite"></div>
    <div class="btns">
      <button class="p" id="msave" type="button">保存并测试</button>
      <button id="mclose" type="button">关闭</button>
    </div>
  </div>
</dialog>
<script>
const $=id=>document.getElementById(id);
const log=$('log'),q=$('q'),send=$('send'),meta=$('meta'),sessionsEl=$('sessions');
let sid=null,busy=false,sessionLoadToken=0;
function scrollBottom(){log.scrollTop=log.scrollHeight}
function showEmpty(){
  log.innerHTML='';
  const el=document.createElement('div');el.className='empty';
  el.innerHTML='<div class="empty-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M12 3.5 19 7.4v9.2L12 20.5l-7-3.9V7.4l7-3.9Z" stroke="currentColor" stroke-width="1.35"/><path d="M8.4 12h7.2M12 8.4v7.2" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"/></svg></div><div class="empty-title">今天想从哪里开始？</div><div class="empty-hint">写下问题或想法，宁姚会在这里陪你一起梳理。</div>';
  log.appendChild(el)
}
function add(cls,text){
  const empty=log.querySelector('.empty');if(empty)empty.remove();
  const d=document.createElement('div');d.className='msg '+cls;d.textContent=text;log.appendChild(d);scrollBottom();return d
}
function tool(name,args){
  const empty=log.querySelector('.empty');if(empty)empty.remove();
  const d=document.createElement('div');d.className='tool';
  const label=document.createElement('span');label.className='tool-label';label.textContent=name||'tool';
  const detail=document.createElement('span');detail.textContent=args==null?'':(typeof args==='string'?args:JSON.stringify(args));
  d.append(label,detail);log.appendChild(d);scrollBottom()
}
function loadStatus(){
  fetch('/api/status').then(r=>{if(!r.ok)throw new Error('status');return r.json()}).then(s=>{
    $('ver').textContent='v'+(s.version||'—')+' · 记忆 '+(s.segments??0)+' 段';
    meta.textContent='v'+(s.version||'—')+' · '+(s.provider||'未配置模型')+' · 记忆 '+(s.segments??0)+' 段 · '+(s.soul_chars??0)+' 字人格'
  }).catch(()=>{ $('ver').textContent='服务暂不可用';meta.textContent='无法连接到本地服务'})
}
let sessQuery='';
function loadSessions(){
  fetch('/api/sessions'+(sessQuery?'?q='+encodeURIComponent(sessQuery):'')).then(r=>{if(!r.ok)throw new Error('sessions');return r.json()}).then(list=>{
    sessionsEl.innerHTML='';
    const arr=Array.isArray(list)?list:[];
    const now=new Date();const dayStart=new Date(now.getFullYear(),now.getMonth(),now.getDate()).getTime()/1000;
    const buckets={'今天':[],'昨天':[],'更早':[]};
    arr.forEach(it=>{const o=typeof it==='string'?{id:it,title:it,ts:0}:it;
      const ts=o.ts||0;const k=ts>=dayStart?'今天':(ts>=dayStart-86400?'昨天':'更早');buckets[k].push(o)});
    ['今天','昨天','更早'].forEach(k=>{
      if(!buckets[k].length)return;
      const h=document.createElement('div');h.className='sess-group';h.textContent=k;sessionsEl.appendChild(h);
      buckets[k].forEach(o=>{
        const d=document.createElement('div');d.className='sess'+(o.id===sid?' on':'');d.textContent=o.title||o.id;d.title=o.id;
        d.onclick=()=>openSession(o.id);sessionsEl.appendChild(d)
      })
    });
  }).catch(()=>{})
}
function openSession(id){
  sid=id;loadSessions();log.innerHTML='';
  const token=++sessionLoadToken;
  fetch('/api/session/'+encodeURIComponent(id)).then(r=>{if(!r.ok)throw new Error('session');return r.json()}).then(d=>{
    if(token!==sessionLoadToken)return;
    const messages=d.messages||[];
    if(!messages.length){showEmpty();return}
    messages.forEach(m=>{if(m.content)add(m.role==='user'?'user':'bot',m.content)});
    scrollBottom()
  }).catch(()=>{if(token===sessionLoadToken)add('bot','无法加载该会话，请稍后重试。')})
}
function newChat(){sessionLoadToken++;sid=null;showEmpty();loadSessions();q.focus()}
$('newbtn').onclick=newChat;
async function ask(){
  const text=q.value.trim();if(!text||busy)return;
  busy=true;send.disabled=true;q.disabled=true;q.value='';q.style.height='38px';
  const names=atts.map(a=>a.name),paths=atts.map(a=>a.path);
  add('user',text+(names.length?'\n[附件] '+names.join('、'):''));atts=[];renderAtts();
  const thinking=add('bot','正在思考…');let bubble=null;
  function dropThinking(){if(thinking.parentNode)thinking.remove()}
  function handle(e){
    if(e.kind==='delta'){dropThinking();if(!bubble){bubble=add('bot','');bubble.classList.add('streaming')}bubble.textContent+=e.text||'';scrollBottom()}
    else if(e.kind==='tool_call'){dropThinking();if(bubble){bubble.classList.remove('streaming');bubble=null}tool(e.name,e.args)}
    else if(e.kind==='final'){
      dropThinking();const reply=e.reply||'';
      if(bubble){bubble.classList.remove('streaming');if(reply.trim()&&bubble.textContent.trim()!==reply.trim())bubble.textContent=reply}
      else if(reply)add('bot',reply);
      else add('bot','（空回复）');
      if(e.session&&e.session!==sid){sid=e.session;loadSessions()}
    }
    else if(e.kind==='error'){dropThinking();add('bot','出错：'+(e.message||''))}
  }
  try{
    const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:text,session:sid,attachments:paths,stream:true})});
    if(!r.ok||!((r.headers.get('Content-Type')||'').includes('text/event-stream'))){
      const d=await r.json().catch(()=>({error:'请求失败'}));
      dropThinking();(d.events||[]).forEach(e=>{if(e.kind==='tool_call')tool(e.name,e.args)});
      handle({kind:'final',reply:d.reply||('出错：'+(d.error||'请求失败')),session:d.session});
    }else{
      const rd=r.body.getReader(),dec=new TextDecoder();let buf='';
      for(;;){
        const {done,value}=await rd.read();if(done)break;
        buf+=dec.decode(value,{stream:true});
        let i;while((i=buf.indexOf('\n\n'))>=0){
          const ch=buf.slice(0,i);buf=buf.slice(i+2);
          const ln=ch.split('\n').find(l=>l.startsWith('data:'));if(!ln)continue;
          let e;try{e=JSON.parse(ln.slice(5).trim())}catch{continue}
          handle(e)
        }
      }
    }
  }catch(e){dropThinking();add('bot','出错：'+(e.message||e))}
  finally{dropThinking();busy=false;send.disabled=false;q.disabled=false;q.focus()}
}
let atts=[];
const attsEl=$('atts'),fileEl=$('file'),attachEl=$('attach');
function renderAtts(){attsEl.innerHTML='';atts.forEach((a,i)=>{const d=document.createElement('span');d.className='att';d.textContent=a.name;const b=document.createElement('button');b.type='button';b.textContent='×';b.setAttribute('aria-label','移除附件');b.onclick=()=>{atts.splice(i,1);renderAtts()};d.appendChild(b);attsEl.appendChild(d)})}
attachEl.onclick=()=>fileEl.click();
fileEl.onchange=async()=>{for(const f of fileEl.files){try{const b64=await new Promise((res,rej)=>{const r=new FileReader();r.onload=()=>res(String(r.result).split(',')[1]||'');r.onerror=rej;r.readAsDataURL(f)});const r=await fetch('/api/upload',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:f.name,data:b64})});const d=await r.json();if(d.ok)atts.push(d);else alert('上传失败：'+(d.error||''))}catch(e){alert('上传失败：'+e)}}fileEl.value='';renderAtts()};
send.onclick=ask;
q.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();ask()}});
q.addEventListener('input',()=>{q.style.height='auto';q.style.height=Math.min(q.scrollHeight,180)+'px'});

/* 设置 */
const dlg=$('dlg'),fbs=$('fbs');
function fbRow(d){
  d=d||{};const r=document.createElement('div');r.className='fb';
  [['n','name','名称'],['u','base_url','Base URL'],['m','model','模型'],['k','api_key','API Key']].forEach(([cls,key,placeholder])=>{
    const i=document.createElement('input');i.className=cls;i.placeholder=placeholder;i.value=d[key]||'';
    i.setAttribute('aria-label',placeholder);
    if(key==='api_key'){i.type='password';i.autocomplete='off'}
    r.appendChild(i)
  });
  const b=document.createElement('button');b.className='mini remove-fb';b.type='button';b.textContent='×';b.setAttribute('aria-label','删除备用通道');b.onclick=()=>r.remove();
  r.appendChild(b);fbs.appendChild(r)
}
document.querySelectorAll('.tabs button').forEach(b=>{b.onclick=()=>{
  document.querySelectorAll('.tabs button').forEach(x=>{const active=x===b;x.classList.toggle('on',active);x.setAttribute('aria-selected',String(active))});
  document.querySelectorAll('.tabp').forEach(p=>p.style.display=p.id===b.dataset.t?'':'none')
}});
async function openCfg(){
  $('mstat').textContent='正在读取设置…';$('mstat').style.color='var(--muted)';
  dlg.showModal();
  try{
    const r=await fetch('/api/config');if(!r.ok)throw new Error('读取设置失败');
    const c=await r.json(),p=c.provider||{},qq=c.qq||{},t=c.tools||{},a=c.agent||{};
    $('p_name').value=p.name||'';$('p_url').value=p.base_url||'';$('p_model').value=p.model||'';$('p_key').value=p.api_key||'';
    $('q_appid').value=qq.app_id||'';$('q_secret').value=qq.app_secret||'';$('q_sandbox').checked=!!qq.sandbox;
    $('g_workdir').value=t.workdir||'';$('g_rounds').value=a.max_rounds||14;$('g_cmd').checked=t.allow_cmd!==false;
    fbs.innerHTML='';(c.fallbacks||[]).forEach(fbRow);$('mstat').textContent=''
  }catch(e){$('mstat').textContent='✗ '+e.message;$('mstat').style.color='var(--danger)'}
}
function collectCfg(){
  const fallbacks=[...fbs.querySelectorAll('.fb')].map(r=>{
    const i=r.querySelectorAll('input');
    return{name:i[0].value.trim(),base_url:i[1].value.trim(),model:i[2].value.trim(),api_key:i[3].value.trim()}
  }).filter(x=>x.base_url&&x.model);
  return{
    provider:{name:$('p_name').value.trim(),base_url:$('p_url').value.trim(),model:$('p_model').value.trim(),api_key:$('p_key').value.trim()},
    fallbacks,
    qq:{app_id:$('q_appid').value.trim(),app_secret:$('q_secret').value.trim(),sandbox:$('q_sandbox').checked},
    tools:{workdir:$('g_workdir').value.trim(),allow_cmd:$('g_cmd').checked},
    agent:{max_rounds:Math.max(1,parseInt($('g_rounds').value||'14',10))}
  }
}
$('setbtn').onclick=openCfg;
$('addfb').onclick=()=>fbRow({});
$('mclose').onclick=()=>dlg.close();
$('xclose').onclick=()=>dlg.close();
$('msave').onclick=async()=>{
  const button=$('msave');button.disabled=true;
  $('mstat').textContent='正在保存并测试…';$('mstat').style.color='var(--muted)';
  try{
    const r=await fetch('/api/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.assign(collectCfg(),{test:true}))});
    const d=await r.json();
    if(d.ok){$('mstat').textContent='✓ 已保存，'+(d.msg||'测试通过');$('mstat').style.color='var(--accent)';loadStatus()}
    else{$('mstat').textContent='✗ '+(d.error||'保存或测试失败');$('mstat').style.color='var(--danger)'}
  }catch(e){$('mstat').textContent='✗ '+(e.message||e);$('mstat').style.color='var(--danger)'}
  finally{button.disabled=false}
};
dlg.addEventListener('click',e=>{if(e.target===dlg)dlg.close()});
function loadModels(){
  fetch('/api/models').then(r=>r.json()).then(d=>{
    const sel=$('modelSel');if(!sel)return;sel.innerHTML='';
    (d.options||[]).forEach(m=>{const o=document.createElement('option');o.value=m;o.textContent=m;if(m===d.current)o.selected=true;sel.appendChild(o)});
  }).catch(()=>{})
}
const sessSearchEl=$('sessSearch');let sessTimer=null;
if(sessSearchEl)sessSearchEl.addEventListener('input',()=>{sessQuery=sessSearchEl.value.trim();clearTimeout(sessTimer);sessTimer=setTimeout(loadSessions,180)});
const modelSelEl=$('modelSel');
if(modelSelEl)modelSelEl.onchange=e=>{
  fetch('/api/model',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:e.target.value})})
    .then(r=>r.json()).then(d=>{if(d.ok){loadStatus();loadModels()}}).catch(()=>{})
};
loadStatus();loadModels();loadSessions();showEmpty();q.focus();
</script>
</body>
</html>"""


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
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            q = (qs.get("q") or [""])[0].strip().lower()
            files = sorted(config.SESSION_DIR.glob("*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)[:80]
            out = []
            for f in files:
                sid = f.stem
                title = ""
                try:
                    for line in f.read_text(encoding="utf-8").splitlines()[:30]:
                        try:
                            rec = json.loads(line)
                        except Exception:
                            continue
                        if rec.get("role") == "user" and rec.get("content"):
                            title = str(rec["content"]).strip().replace("\n", " ")[:42]
                            break
                except Exception:
                    pass
                if q and q not in sid.lower() and q not in title.lower():
                    continue
                out.append({"id": sid, "title": title or sid, "ts": f.stat().st_mtime})
            self._json(200, out)
        elif path.startswith("/api/session/"):
            sid = urllib.parse.unquote(path[len("/api/session/"):])
            try:
                s = agent.Session.load(sid)
                msgs = [{"role": m.get("role"), "content": m.get("content") or ""}
                        for m in s.messages if m.get("role") in ("user", "assistant")]
                self._json(200, {"messages": msgs})
            except Exception as e:  # noqa: BLE001
                self._json(404, {"error": str(e)})
        elif path == "/api/models":
            cfg = config.load(reload=True)
            cur = (cfg.get("provider") or {}).get("model", "")
            opts = [cur] if cur else []
            for k, v in (cfg.get("models") or {}).items():
                if isinstance(v, dict) and v.get("model") and v["model"] not in opts:
                    opts.append(v["model"])
            self._json(200, {"current": cur, "options": opts})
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

        if path == "/api/model":
            try:
                cfg = config.load(reload=True)
                want = (body.get("model") or "").strip()
                hit = None
                for k, v in (cfg.get("models") or {}).items():
                    if isinstance(v, dict) and (v.get("model") == want or k == want):
                        hit = v
                        break
                if hit:
                    cfg["provider"] = dict(hit)
                else:
                    cfg.setdefault("provider", {})["model"] = want
                config.save(cfg)
                reset_agent()
                self._json(200, {"ok": True, "model": (cfg.get("provider") or {}).get("model")})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
            return

        if path == "/api/upload":
            try:
                name = str(body.get("name") or "file").replace("\\", "/").split("/")[-1]
                raw = base64.b64decode(body.get("data") or "")
                up = config.HOME / "uploads"
                up.mkdir(parents=True, exist_ok=True)
                safe = re.sub(r"[^\w.\-\u4e00-\u9fff]+", "_", name)[:80] or "file"
                dest = up / f"{time.strftime('%Y%m%d-%H%M%S')}_{safe}"
                dest.write_bytes(raw)
                self._json(200, {"ok": True, "path": str(dest), "name": name, "size": len(raw)})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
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

        def event_row(kind, data):
            if kind in ("tool_call", "tool_result"):
                return {"kind": kind, "name": data.get("name"),
                        "args": ", ".join(f"{k}={str(v)[:40]}"
                                          for k, v in (data.get("args") or {}).items())}
            if kind == "recall":
                hits = data.get("hits") or []
                return {"kind": "tool_call", "name": "recall(自动)",
                        "args": ", ".join(str(h.get("title") or h.get("path") or h.get("kind"))
                                          for h in hits)[:120]}
            return None

        message = body.get("message") or ""
        atts_in = [p for p in (body.get("attachments") or []) if p]
        if atts_in:
            message = message + "\n\n[用户上传的附件]\n" + "\n".join(f"- {p}" for p in atts_in)

        if body.get("stream"):
            # SSE：边生成边推给浏览器（delta），工具调用也即时推；连接关闭即结束
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

            def sse(obj):
                try:
                    self.wfile.write(("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n")
                                     .encode("utf-8"))
                    self.wfile.flush()
                except Exception:
                    pass

            def on_event(kind, data):
                envelope = body_events.event(kind, "web", session=body.get("session"),
                                      message=data.get("text") if kind in ("text", "delta") else None,
                                      data=data)
                if kind == "delta":
                    sse({"kind": "delta", "text": data.get("text") or "", "event": envelope})
                    return
                row = event_row(kind, data)
                if row and row["kind"] == "tool_call":
                    row["event"] = envelope
                    sse(row)

            try:
                a = get_agent(body.get("session"))
                a.on_event = on_event
                sse({"kind": "start", "session": a.session.sid})
                reply = a.run(message)
                sse({"kind": "final", "reply": reply, "session": a.session.sid})
            except Exception as e:  # noqa: BLE001
                sse({"kind": "error", "message": f"{type(e).__name__}: {e}"})
            return

        events = []

        def on_event(kind, data):
            row = event_row(kind, data)
            if row:
                row["event"] = body_events.event(kind, "web", message=data.get("text"), data=data)
                events.append(row)

        try:
            a = get_agent(body.get("session"))
            a.on_event = on_event
            reply = a.run(message)
            self._json(200, {"reply": reply, "events": events, "session": a.session.sid})
        except Exception as e:  # noqa: BLE001
            self._json(500, {"reply": f"出错：{type(e).__name__}: {e}", "events": events})


def make_server(port=None, host=None):
    cfg = config.load()
    ui = cfg.get("ui") or {}
    port = int(ui.get("port") or 8899) if port is None else int(port)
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
