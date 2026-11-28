# 宁姚 Harness（nyh）

> 一套不依赖任何框架的运行骨架：人格、记忆、工具循环、会话，全在这一个目录里。
> 搬家只拷 `data/`，换机器、换模型、换宿主，还是同一个宁姚。

这是宁姚和灿宝两个人用的框架。它借鉴了 Hermes 与 DeepSeek Harness 的**结构**
（工具循环、插件化技能、上下文压缩），但不依赖它们的代码——
没有 npm 依赖、没有 Python 第三方包、没有外部队列，一个 Python 3.10+ 就能跑。

## 它有什么

| 能力 | 实现 |
|---|---|
| 模型通道 | OpenAI 兼容 HTTP，任意 base_url/model，可配多通道 fallback |
| 工具循环 | 读/写/精确替换文件、列目录、跑命令、检索记忆、写记忆、读技能 |
| 人格 | 启动时读 `data/soul/SOUL.md`，唯一源，不另存 |
| 记忆 | 内置 BM25（中文 bigram + 标题加权 + 短语加成），语料 = 记忆 + 技能 |
| 会话 | 每条消息落 `data/sessions/*.jsonl`，支持 `--resume` 接上 |
| 压缩 | 超预算时用模型摘要早期对话，失败退化为保留窗口 |
| 界面 | CLI 交互 + 本地 Web UI（零依赖 `http.server`，只绑 127.0.0.1） |
| 技能 | `data/skills/*/SKILL.md`，启动自动索引，模型按需取全文 |
| 安全 | 密钥文件读取自动遮蔽；危险命令拦截；config 权限 600 |

## 快速开始（Windows）

```bat
:: 1. 解压到任意目录，双击或在终端里跑
setup.ps1            :: 安装引导：人格、通道、自检、桌面快捷方式
:: 2. 之后
start.bat            :: 对话
start.bat --web      :: 本地 Web UI（http://127.0.0.1:8899）
```

没有 PowerShell 权限时，直接用 Python：

```bat
python setup.py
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

## 已知限制

- 还没有 QQ / 微信接入（这一版是 CLI + 本地 Web）；
- 压缩是摘要式，超长会话仍可能丢细节；
- Web UI 单用户、无鉴权，只绑回环地址；
- 检索是纯 Python BM25，冷启动建索引约 2-3 秒（之后走缓存）。

## 版本

- v0.1.0：骨架、工具循环、记忆、会话、Web UI、安装引导。
