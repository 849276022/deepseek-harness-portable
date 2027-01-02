# 宁姚 Harness（nyh）

> 一套不依赖任何框架的运行骨架：人格、记忆、工具循环、会话，全在这一个目录里。
> 搬家只拷 `data/`，换机器、换模型、换宿主，还是同一个宁姚。

这是宁姚和灿宝两个人用的框架。它借鉴了 Hermes 与 DeepSeek Harness 的**结构**
（工具循环、插件化技能、上下文压缩），但不依赖它们的代码——
没有 npm 依赖、没有 Python 第三方包、没有外部队列，一个 Python 3.10+ 就能跑。

## 它有什么

| 能力 | 实现 |
|---|---|
| 模型通道 | OpenAI 兼容 HTTP，任意 base_url/model，可配多通道 fallback；默认流式（SSE）输出 |
| 工具循环 | 读/写/精确替换文件、列目录、跑命令、联网搜索/抓网页、**桌面操控（截屏/鼠标/键盘/窗口/读屏/朗读/OCR）**、**待办小账本**、**MCP 客户端**、检索记忆、写记忆、读技能 |
| 人格 | 启动时读 `data/soul/SOUL.md`，唯一源，不另存 |
| 记忆 | 内置 BM25（中文 bigram + 标题加权 + 短语加成），语料 = 记忆 + 技能 |
| 会话 | 每条消息落 `data/sessions/*.jsonl`，支持 `--resume` 接上；工具可跨历史会话全文检索；严格恢复可拒绝坏行 |
| 体检 | `--doctor` 只读检查人格/记忆/会话完整性和 Web 端口，不执行任务、不打印密钥 |

| 压缩 | 超预算时用模型摘要早期对话，失败退化为保留窗口 |
| 调度 | 内置最小 cron（`data/jobs.json`），归并/索引/命令/提示词四类 |
| 归并 | inbox → `refs/topics/`，去重 + 打勾 + 自动补索引指针 |
| 界面 | CLI 交互 + 本地 Web UI（零依赖 `http.server`，只绑 127.0.0.1） |
| QQ | 内置腾讯官方 QQ Bot API v2（自写 WebSocket，私聊/群 @） |
| 技能 | `data/skills/*/SKILL.md`，启动自动索引，模型按需取全文 |
| 安全 | 密钥文件读取自动遮蔽；危险命令拦截；config 权限 600 |

## 安装（双击 Setup.exe）

下载 **`NingYaoHarness-Setup.exe`**，双击：

<https://github.com/849276022/deepseek-harness-portable/releases/latest>

它会自己做完这几步：

1. 解压到 `%LOCALAPPDATA%\NingYaoHarness\app`
2. 放桌面版程序（`NingYaoHarness.exe`）
3. 让你填模型通道（接口地址 / 模型 / API Key），写进本机 `config.json`
4. 建桌面快捷方式

装完桌面上出现「NingYao Harness」，**双击就是聊天窗口，不用开终端**。

- 断网也能装：源码和桌面版都内嵌在 Setup.exe 里（约 21 MB）
- 升级：再跑一次 Setup.exe，`app\data` 原地保留
- 卸载：`%LOCALAPPDATA%\NingYaoHarness\uninstall.cmd`

### 桌面版长什么样

- 顶栏：版本 + 当前模型
- 右上「新对话」，左下输入框（Enter 发送，Shift+Enter 换行）
- 调用工具时对话里会出现一行灰字（`· recall`），不会闷着不动
- 窗口模式没有控制台，启动失败会弹窗并写 `logs\desktop-error.log`

### 命令行 / Web UI 也还在

```bat
python main.py --desktop   :: 桌面版（不打包也能跑）
python main.py             :: CLI
python main.py --web       :: Web UI（http://127.0.0.1:8899）
```

双击 `start.bat` 是菜单：`[1]` 就是桌面版窗口（用 pythonw 启动，不弹黑框）。

### 备选：脚本版安装器（不用 exe）

把 `install.cmd` 和 `install.ps1` 下到同一个文件夹，双击 `install.cmd`——它会现取 GitHub
上的最新发行版再装，适合想改脚本或用旧机器的情况。再跑一遍同样是升级、数据保留。

### 手动安装（完全不想用安装器）

```bat
:: 1. 解压 zip 到任意目录
setup.ps1              :: 安装引导
:: 或
python setup.py
```

```bat
python main.py
python main.py --web
python main.py --selftest
```

### 从已有的 Hermes / OpenClaw 导入人格与记忆

```bat
python setup.py --import-hermes C:\Users\<你>\AppData\Local\hermes
```

只拷 `SOUL.md`、`USER.md`、`MEMORY.md`、`refs/`、`skills/`，
不拷配置、不拷凭据，单个怪文件失败不会中断整个导入。

## 目录

```
nyh/
├── main.py          入口
├── setup.py         安装引导（Python 部分）
├── setup.ps1        Windows 引导壳
├── start.bat        启动壳（优先用 runtime\python）
├── nyh/
│   ├── config.py    路径/配置（JSON，不引 yaml）
│   ├── persona.py   人格组装（SOUL→USER→MEMORY→技能索引→环境）
│   ├── memory.py    内置 BM25 + inbox 写入
│   ├── tools.py     工具注册与执行
│   ├── agent.py     通道、循环、会话、压缩
│   ├── cli.py       命令行
│   └── web.py       本地 Web UI
└── data/            运行时生成，整个目录可搬家
    ├── config.json  通道与设置（权限 600）
    ├── soul/        SOUL.md / USER.md
    ├── memory/      MEMORY.md / refs/ / inbox/ / .index.json
    ├── skills/      技能手册
    └── sessions/    会话 jsonl
```

## 几个设计取舍

- **不做插件系统**：技能就是 Markdown，模型读它照着做；不引 cordis 那套树。
  少一层机制，就少一类"装上了但没加载"的故障。
- **不追求通用**：它就是给两个人用的。宁可写死"灿宝"这个称呼，也不做多租户配置。
- **检索不引入向量库**：段级 BM25 + 标题加权在本机实测够用（20k 段、0.4 秒/次）；
  向量层在 Hermes 上实测过，top1 没提升，不重复造。
- **密钥不进上下文**：`read_file` 命中配置/凭据类文件时自动遮蔽 key 字段。

## 定时任务与记忆归并

nyh 自带最小 cron 和 inbox 归并，不依赖 Hermes 的调度器——备胎也要能自己过日子。

### 记忆归并

```bat
python main.py --merge
```

- 扫 `data/memory/inbox/*.md`，按 `- HH:MM [主题] 正文  (来源)` 解析
- 按主题写到 `data/memory/refs/topics/<主题>.md`；相同正文自动去重
- 处理过的行打 `[✓]`，二次运行不会重复
- `MEMORY.md` 里自动补主题指针（`## 自动归并主题` 节），L0 不会膨胀
- 归并前备份 MEMORY 到 `memory/backups/`，留最近 5 份

### 定时任务

```bat
python main.py --sched
```

读 `data/jobs.json`，标准 5 段 cron（分 时 日 月 周，0/7 = 周日）。三种任务：

| type | 干什么 |
|---|---|
| `builtin` | `task` 取 `merge`（归并）或 `index`（重建检索索引） |
| `script` | 跑一条 bash 命令（适合外部同步脚本），5 分钟超时 |
| `prompt` | 跑一轮 agent（会话 `job_<id>`，可续），适合简报、巡检 |

```jsonc
[
  { "id": "merge-twice-daily", "cron": "0 12,20 * * *", "type": "builtin", "task": "merge", "enabled": true },
  { "id": "daily-brief", "cron": "0 8 * * *", "type": "prompt",
    "prompt": "用 recall 汇总昨天的记忆条目，三句话给我。" }
]
```

同一任务同一分钟只触发一次，执行状态写 `data/jobs_state.json`
（`last_fired` / `last_status` / `last_error` / `duration_s`）。

默认装好两个：12:00/20:00 归并、03:30 重建索引。

## QQ 机器人（内置）

内置腾讯官方 QQ Bot API v2 接入：WebSocket 长连接 + REST 发消息，**零第三方依赖**
（WebSocket 客户端是自己写的，不装 websockets/aiohttp）。

```jsonc
// data/config.json
"qq": { "app_id": "你的 AppID", "app_secret": "你的 AppSecret" }
```

也可以不写配置，用环境变量 `QQ_APP_ID` / `QQ_CLIENT_SECRET`（适合和别的服务共用凭据）。

```bat
python main.py --qq-check    :: 只验证凭据与网关，不建立连接
python main.py --qq          :: 启动机器人
start.bat                    :: 菜单 [3] 也是这个
```

接入细节：

- 事件：`C2C_MESSAGE_CREATE`（私聊）、`GROUP_AT_MESSAGE_CREATE`（群里被 @）
- 会话：每个用户/群一份独立会话（`qq_<hash>`），存在 `data/sessions/`，重启能接上
- 回复：按 4000 字分段，段落优先，不用硬切
- 心跳：Hello 间隔的 80%，断线按 2/5/10/30/60 秒退避重连，有 session 时走 Resume
- 去重：按消息 id 保留最近 1000 条

**⚠️ 同一个 AppID，同一时间只能有一个客户端在线。** 如果 Hermes 的 qqbot（或别的
框架）也在用这个 bot，两边会抢消息——先停掉一边，或者去开放平台建第二个机器人。
`--qq-check` 只调 token 和网关，不建 WS 连接，不会影响正在跑的那个。

## 已知限制

- 还没有微信接入（QQ 已内置，见上节）；
- 压缩是摘要式，超长会话仍可能丢细节；
- Web UI 单用户、无鉴权，只绑回环地址；
- 检索是纯 Python BM25，冷启动建索引约 2-3 秒（之后走缓存）。

## 版本

- v1.0.1：**连续性与身体体检**：统一 Web/QQ/桌面事件封套；严格会话恢复；`python main.py --doctor` 只读检查人格、记忆、会话、端口与 nyh 进程；调度任务支持 claim、完成/失败/中断状态，遗留 running 不自动重跑。另含 v1.0.0 的自评测与搬家演练。
- v1.0.0：**自评测 + 搬家演练**：`python main.py --eval [id1,id2]` 跑真实模型回归集并写 `data/eval/last_report.json`；`python main.py --movecheck` 在临时新数据根验证 status/记忆索引/人格检索，不调模型、不动现有数据。
- v0.17.0：**MCP 客户端**（stdio JSON-RPC，零依赖）：`mcp` 工具（action servers/tools/call），配置写 `data/mcp.json` 的 servers（或 config.json 的 mcp.servers）；每次调用起进程、握手、调用、关掉。
- v0.16.0：**待办小账本**：`todo` 工具（data/todos.json，list/add/done/remove/clear，多步任务先列步骤再勾）。
- v0.15.0：**桌面操控（computer use）**：`computer` 工具（截屏 PNG / UIA+OCR 读屏 / 鼠标 move·click·drag·scroll / 键盘 type·key / 窗口 windows·focus·fg，纯 ctypes 零依赖）+ `speak` 系统语音朗读（SAPI，中文 Huihui）+ `ocr` 认图片文字（tesseract）。
- v0.14.0：**联网**（`web_search` 必应搜索 + `web_fetch` 抓网页正文，零依赖）＋**流式输出**（Provider.chat_stream 走 SSE 解析 content/tool_calls 增量；Agent 每轮发 `delta` 事件；Web /api/chat `stream:true` 走 SSE 边生成边显示，工具调用即时出；关 `agent.stream` 可回退非流式）。顺手修掉 v0.13 把 `atts` 提前清空导致附件路径没发出去的 bug。
- v0.13.0：侧栏加**会话搜索**（/api/sessions?q= 搜 id+标题）、会话**按今天/昨天/更早分组**并显示标题（取首条用户消息）；输入框右侧加**模型下拉**（/api/models、POST /api/model，切 models 别名或改 provider.model）。
- v0.12.0：输入框左侧加 ➕ 上传文件/图片（附件 chip 可删；POST /api/upload 存 data/uploads/；发送时把附件路径附在消息里，宁姚用 read_file/run_cmd 读）。
- v0.11.0：子代理 + 自修改（GPT-6.3 写的 `nyh/subagent.py`、`nyh/selfmod.py`）：`delegate` 工具派子代理独立干活（独立会话，`models` 别名可指定模型路由）；`self_edit` 工具改 nyh 自己的代码（只许 nyh/、tests/ 下 .py，old 必须唯一命中，先备份到 data/backups/selfmod/，改完跑 unittest，失败自动回滚）。
- v0.10.0：语义改写 + 重排（GPT-6.3 写的 `nyh/rerank.py`）：每轮先把问句改写成 2~3 条检索 query → 合并 BM25 候选（≤8）→ LLM 挑最相关 top2 → 注入；任何一步失败静默回退原 recall_for；开关 `agent.rerank`（默认 true）。
- v0.9.0：脑子升级——**自动回忆（神经注入简化版）**：每轮用户消息先查事实层（data/facts.jsonl，key→value）+ BM25 段，命中 top2 当「已知背景」塞进 system（800 字预算，寒暄不注入）；新工具 `fact` 记结构化事实；Web 里显示「recall(自动)」一行。
- v0.8.0：界面重做（GPT-6.3 设计）：墨绿深色主题、空状态引导、消息淡入、圆形发送键、设置弹窗分段 tab、会话分组；功能与 API 不变。
- v0.7.0：桌面端换 Web UI 套壳（Edge --app 独立窗口，无地址栏）：左侧会话列表/新对话/设置，设置分「模型 · QQ 机器人 · 通用」三页（QQ 填 AppID/AppSecret/沙箱，通用填工作目录/最大轮数/是否允许执行命令）；旧 tkinter 窗口保留为 `--tk`。
- v0.6.0：桌面版顶栏加「模型」设置窗口——主通道（名称/Base URL/模型/API Key）＋备用通道（fallbacks）可增删、保存并 ping 测试，保存后下一句即生效。
- v0.5.0：应用图标（深墨蓝圆角底 + 白色「宁」+ 一点朱砂，`assets/icon.ico`），exe / 安装器 / 快捷方式 / 窗口标题栏统一换装；窗口标题栏也显示宁姚图标。
- v0.4.0：桌面版（tkinter 窗口）+ Setup.exe（双击安装、内嵌源码与桌面版、断网可装）。
- v0.3.1：一键安装器（`install.cmd` + `install.ps1`）：自动取发行版、装到 LOCALAPPDATA、升级保留数据、建快捷方式与卸载脚本。
- v0.3.0：内置 cron 调度器（builtin/script/prompt 三类任务）+ inbox 归并（去重、打勾、索引指针、备份）。
- v0.2.0：新增 QQ 机器人接入（官方 API v2，自写 WebSocket），安装引导加 QQ 步骤。
- v0.1.0：骨架、工具循环、记忆、会话、Web UI、安装引导。
