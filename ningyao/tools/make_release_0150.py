import json
import pathlib
import urllib.request

API = "https://api.github.com"
REPO = "849276022/deepseek-harness-portable"
TAG = "nyh-v0.15.0"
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

BODY = """宁姚 Harness v0.15.0 —— 小分身长出手和眼睛了。

## 新增

- `computer` 工具（computer use，纯 ctypes 零依赖）：shot 截屏存 PNG / read 读屏文字（UIA 控件文本 + OCR 兜底）/ pos / move / click / double / right / drag / scroll / type（SendInput unicode，中文可打）/ key（ctrl+c、alt+tab…）/ windows / focus / fg
- `speak` 工具：系统 SAPI 语音朗读（Microsoft Huihui 中文，-EncodedCommand 传中文）
- `ocr` 工具：tesseract 认图片文字（chi_sim+eng）
- 新增 `nyh/computer.py`；工具 13 → 16 个
- 测试 39 → 52（tests/test_computer.py：PNG 头/尺寸、grab 行、窗口枚举、按键校验、工具分发；只读不点不敲）
- 版本 0.14.0 → 0.15.0
"""

release = req("POST", f"{API}/repos/{REPO}/releases", {
    "tag_name": TAG, "target_commitish": head,
    "name": "宁姚 Harness v0.15.0",
    "body": BODY, "draft": False, "prerelease": False,
})
print("release", release["html_url"])

assets = [
    (DIST / "NingYaoHarness-Setup.exe", "application/octet-stream"),
    (DIST / "NingYaoHarness.exe", "application/octet-stream"),
    (DIST / "NingYaoHarness-v0.15.0.zip", "application/zip"),
]
for p, ct in assets:
    a = req("POST",
            f"https://uploads.github.com/repos/{REPO}/releases/{release['id']}/assets?name={p.name}",
            body=p.read_bytes(), ctype=ct, raw=True)
    print("asset", a.get("name"), a.get("size"), a.get("state"))

print("verify:", [(a["name"], a["size"], a["state"])
                  for a in req("GET", f"{API}/repos/{REPO}/releases/{release['id']}/assets")])
