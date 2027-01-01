import json
import pathlib
import urllib.request

API = "https://api.github.com"
REPO = "849276022/deepseek-harness-portable"
TAG = "nyh-v0.12.0"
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

BODY = """宁姚 Harness v0.12.0 —— 输入框加 ➕ 上传文件/图片。

## 新增

- 输入框左侧 ➕ 按钮（点开文件选择，可多选）
- 选完上传到 data/uploads/<时间>_<文件名>，输入框上方出现附件 chip（× 可删）
- 发送时附件路径附在消息后面，宁姚用 read_file / run_cmd 读
- 新接口 POST /api/upload（JSON: {name, data(base64)} → {ok, path, name, size}）

## 实测

- 上传 测试附件.txt → chip 显示 → 发「看看附件里写了什么」→ 宁姚读文件答出内容
- 版本 0.11.0 → 0.12.0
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
    (DIST / "NingYaoHarness-v0.12.0.zip", "application/zip"),
]
for p, ct in assets:
    a = req("POST",
            f"https://uploads.github.com/repos/{REPO}/releases/{release['id']}/assets?name={p.name}",
            body=p.read_bytes(), ctype=ct, raw=True)
    print("asset", a.get("name"), a.get("size"), a.get("state"))

print("verify:", [(a["name"], a["size"], a["state"])
                  for a in req("GET", f"{API}/repos/{REPO}/releases/{release['id']}/assets")])
