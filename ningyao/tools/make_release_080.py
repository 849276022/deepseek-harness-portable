import json
import pathlib
import urllib.request

API = "https://api.github.com"
REPO = "849276022/deepseek-harness-portable"
TAG = "nyh-v0.8.0"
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

BODY = """宁姚 Harness v0.8.0 —— 界面重做（GPT-6.3 设计）。

## 界面

- 墨绿深色主题（canvas/sidebar/surface 三层），低饱和翠绿强调色
- 空状态引导（图标 + 今天想从哪里开始？）
- 消息淡入、圆形发送键、输入框聚焦描边
- 设置弹窗：分段 tab（模型 / QQ 机器人 / 通用）、圆角字段、备用通道行内编辑
- 会话列表分组「最近会话」，底部 ⚙ 设置

## 其它

- 功能与 API 契约不变（/api/status /api/sessions /api/session/<sid> /api/config /api/chat）
- 版本 0.7.0 → 0.8.0
"""

release = req("POST", f"{API}/repos/{REPO}/releases", {
    "tag_name": TAG, "target_commitish": head,
    "name": "宁姚 Harness v0.5.0（应用图标）",
    "body": BODY, "draft": False, "prerelease": False,
})
print("release", release["html_url"])

assets = [
    (DIST / "NingYaoHarness-Setup.exe", "application/octet-stream"),
    (DIST / "NingYaoHarness.exe", "application/octet-stream"),
    (DIST / "NingYaoHarness-v0.8.0.zip", "application/zip"),
]
for p, ct in assets:
    a = req("POST",
            f"https://uploads.github.com/repos/{REPO}/releases/{release['id']}/assets?name={p.name}",
            body=p.read_bytes(), ctype=ct, raw=True)
    print("asset", a.get("name"), a.get("size"), a.get("state"))

print("verify:", [(a["name"], a["size"], a["state"])
                  for a in req("GET", f"{API}/repos/{REPO}/releases/{release['id']}/assets")])
