# -*- coding: utf-8 -*-
"""测试用最小 MCP stdio 服务：echo / fail 两个工具。"""
import json
import sys

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    method = msg.get("method")
    rid = msg.get("id")
    if method == "notifications/initialized":
        continue
    if method == "initialize":
        out = {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
            "serverInfo": {"name": "dummy", "version": "0.1"}}}
    elif method == "tools/list":
        out = {"jsonrpc": "2.0", "id": rid, "result": {"tools": [
            {"name": "echo", "description": "回显 text", "inputSchema": {"type": "object"}},
            {"name": "fail", "description": "故意报错", "inputSchema": {"type": "object"}},
        ]}}
    elif method == "tools/call":
        p = msg.get("params") or {}
        name = p.get("name")
        a = p.get("arguments") or {}
        if name == "echo":
            out = {"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": "echo:" + str(a.get("text", ""))}]}}
        elif name == "fail":
            out = {"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": "boom"}], "isError": True}}
        else:
            out = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "unknown tool"}}
    else:
        out = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "unknown method"}}
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    sys.stdout.flush()
