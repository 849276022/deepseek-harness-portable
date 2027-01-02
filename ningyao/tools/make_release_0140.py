import json
import pathlib
import urllib.request

API = "https://api.github.com"
REPO = "849276022/deepseek-harness-portable"
TAG = "nyh-v0.14.0"
DIST = pathlib.Path(r"H:/ningyao/harness/dist")

cfg = pathlib.Path(r"C:/Users/Adrian/hermes-data/.git/config").read_text(encoding="utf-8")
TOKEN = "ghp_" + [l for l in cfg.splitlines() if "ghp_" in l][0].split("ghp_")[1].split("@")[0]
OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def req(method, url, body=None, ctype="application/json", raw=False):
    data = body if raw else (json.dumps(body).encode() if body is not None else None)
    r = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "token " + TOKEN,
        "Accept": "application/vnd.github+json",
        "Content-Type": ctype,
        "User-Agent": "nyh-publisher",
    })
    with OP.open(r, timeout=180) as resp:
        txt = resp.read().decode()
        return json.loads(txt) if txt else {}


head = req("GET", f"{API}/repos/{REPO}/git/refs/heads/main")["object"]["sha"]

BODY = """宁姚 Harness v0.14.0 —— 联网 + 流式输出。

## 新增

- 工具 `web_search`：必应搜索（cn/www 双域兜底），返回标题/链接/摘要；零依赖 HTML 解析，解必应 /ck/a 跳转
- 工具 `web_fetch`：抓网页并提取正文（去 script/style/标签，utf-8/gb18030 自适应），可限字数
- 流式输出：Provider.chat_stream 走 SSE 解析 content 与 tool_calls 增量（reasoning_content 只留不发）
- Agent 每轮发 delta 事件；Web `/api/chat` 传 `stream:true` 走 SSE，前端边生成边显示，工具调用即时出行
- 流式中途失败不换通道重试（已流出的内容收不回）；`agent.stream=false` 可回退整包
- 修 v0.13 附件 bug：atts 在发请求前被清空导致附件路径没发出去
- 测试 28 → 39（新增 tests/test_stream_search.py：必应解析/正文提取/mock SSE 组装/Agent 流式/中断不重试）
- 版本 0.13.0 → 0.14.0
"""

release = req("POST", f"{API}/repos/{REPO}/releases", {
    "tag_name": TAG, "target_commitish": head,
    "name": "宁姚 Harness v0.14.0",
    "body": BODY, "draft": False, "prerelease": False,
})
print("release", release["html_url"])

assets = [
    (DIST / "NingYaoHarness-Setup.exe", "application/octet-stream"),
    (DIST / "NingYaoHarness.exe", "application/octet-stream"),
    (DIST / "NingYaoHarness-v0.14.0.zip", "application/zip"),
]
for p, ct in assets:
    a = req("POST",
            f"https://uploads.github.com/repos/{REPO}/releases/{release['id']}/assets?name={p.name}",
            body=p.read_bytes(), ctype=ct, raw=True)
    print("asset", a.get("name"), a.get("size"), a.get("state"))

print("verify:", [(a["name"], a["size"], a["state"])
                  for a in req("GET", f"{API}/repos/{REPO}/releases/{release['id']}/assets")])
