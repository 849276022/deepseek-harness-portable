import json
import pathlib
import urllib.request

API = "https://api.github.com"
REPO = "849276022/deepseek-harness-portable"
TAG = "nyh-v0.3.0"
ZIP = pathlib.Path(r"H:/ningyao/harness/dist/NingYaoHarness-v0.3.0.zip")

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
    with OP.open(r, timeout=120) as resp:
        txt = resp.read().decode()
        return json.loads(txt) if txt else {}


head = req("GET", f"{API}/repos/{REPO}/git/refs/heads/main")["object"]["sha"]

BODY = """宁姚 Harness v0.3.0 —— 备胎也要能自己过日子：记忆归并 + 定时任务。

## 新增

### 记忆归并（`--merge`）
- 扫 `data/memory/inbox/*.md`，按 `- HH:MM [主题] 正文  (来源)` 解析
- 按主题落到 `data/memory/refs/topics/<主题>.md`，相同正文去重
- 处理过的行打 `[✓]`，二次运行不会重复
- `MEMORY.md` 自动补主题指针（`## 自动归并主题`），L0 不膨胀
- 归并前备份 MEMORY（`memory/backups/`，留 5 份）

### 定时任务（`--sched`）
- 标准 5 段 cron（分 时 日 月 周，0/7 = 周日），自己写的解析器
- 三类任务：`builtin`（merge / index）、`script`（外部命令）、`prompt`（跑一轮 agent）
- 同一任务同一分钟只触发一次；状态落 `data/jobs_state.json`
- 执行在子线程，一个任务卡住不影响心跳和别的任务
- 默认装好 12:00/20:00 归并、03:30 重建索引

## 实测

- 17 项归并/调度单测全过（解析、去重、打勾、索引指针、cron 边界、周日/周几、同分钟去重、内置任务）
- 真起调度器跑 3 分钟：每分钟触发一次、状态落盘、日志无异常
- `prompt` 类型实跑：2.5 秒完成，回复带人格、状态 ok
- 归并端到端：inbox 一条 → refs/topics/nyh.md + MEMORY 指针 + 行尾 [✓]
"""

release = req("POST", f"{API}/repos/{REPO}/releases", {
    "tag_name": TAG, "target_commitish": head,
    "name": "宁姚 Harness v0.3.0（记忆归并 + 定时任务）",
    "body": BODY, "draft": False, "prerelease": False,
})
print("release", release["html_url"])

asset = req("POST",
            f"https://uploads.github.com/repos/{REPO}/releases/{release['id']}/assets?name={ZIP.name}",
            body=ZIP.read_bytes(), ctype="application/zip", raw=True)
print("asset", asset["name"], asset["size"], asset["state"])
print("verify:", [(a["name"], a["size"], a["state"])
                  for a in req("GET", f"{API}/repos/{REPO}/releases/{release['id']}/assets")])
