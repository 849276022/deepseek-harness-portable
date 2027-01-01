import json
import pathlib
import urllib.request

API = "https://api.github.com"
REPO = "849276022/deepseek-harness-portable"
TAG = "nyh-v0.10.0"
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

BODY = """宁姚 Harness v0.10.0 —— 语义改写 + 重排（GPT-6.3 写的 nyh/rerank.py）。

## 新增

- 每轮先把问句改写成 2~3 条检索 query（LLM，temperature=0）
- 用改写后的 query 跑 BM25，合并去重候选（≤8 条，按 path 去重留最高分）
- LLM 从候选里挑最相关 top2（返回索引）→ 拼进「自动回忆」
- 事实层照样先给；任何一步失败静默回退原 recall_for
- 开关：agent.rerank（默认 true）

## 实测（分身）

- rewrite：「灿宝啥时候过生日来着」→ ['灿宝 生日 日期', '灿宝 出生日期 几月几号', '灿宝 生日是哪天 纪念日']，2.3s
- enhance 2.9s → 命中事实 灿宝的生日=3月14日 + inbox 段
- /api/chat 3.8s → 「3 月 14 日，灿宝。」

版本 0.9.0 → 0.10.0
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
    (DIST / "NingYaoHarness-v0.10.0.zip", "application/zip"),
]
for p, ct in assets:
    a = req("POST",
            f"https://uploads.github.com/repos/{REPO}/releases/{release['id']}/assets?name={p.name}",
            body=p.read_bytes(), ctype=ct, raw=True)
    print("asset", a.get("name"), a.get("size"), a.get("state"))

print("verify:", [(a["name"], a["size"], a["state"])
                  for a in req("GET", f"{API}/repos/{REPO}/releases/{release['id']}/assets")])
