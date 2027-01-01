# -*- coding: utf-8 -*-
"""记忆：内置 BM25 段级检索 + 单一写入口（inbox）。

刻意不依赖 Hermes 的 semantic_layer：这套代码要能独立跑在任何机器上。
检索口径：
- 段落级，按 # 标题切；标题词加权（标题往往就是主题）
- 中文 bigram + 英文词；查询整串作为短语命中时额外加分
- 语料 = memory/（人格记忆）+ skills/（操作手册）；L0 索引降权（它是目录不是正文）
"""
import datetime
import hashlib
import json
import math
import pathlib
import re

from . import config

_INDEX = None
_INDEX_FP = None
_TOKENS = None
SEG_MAX = 900
STOP = set("的了是在和就都而及与着或一个上中也你他我她它们这那有没不很还要会能对为之其")

KIND_WEIGHT = {"memory": 1.0, "skill": 0.95, "index": 0.72}


# ---------------------------------------------------------------- 语料

def _iter_md(root, skip=("archive", "backups", ".git", "node_modules", "__pycache__")):
    root = pathlib.Path(root)
    if not root.exists():
        return
    for p in sorted(root.rglob("*.md")):
        if any(x in p.parts for x in skip):
            continue
        yield p


def _split(text, path, kind):
    """按 ## 标题切段；长段再按空行切。记录标题供加权。"""
    segs = []
    for b in re.split(r"\n(?=#{1,3} )", text):
        b = b.strip()
        if not b:
            continue
        m = re.match(r"^(#{1,3})\s+(.+)$", b)
        title = m.group(2).strip() if m else ""
        if len(b) <= SEG_MAX * 2:
            segs.append({"path": path, "kind": kind, "title": title, "text": b})
            continue
        for piece in re.split(r"\n\s*\n", b):
            piece = piece.strip()
            if not piece:
                continue
            for i in range(0, len(piece), SEG_MAX):
                segs.append({"path": path, "kind": kind, "title": title,
                             "text": piece[i:i + SEG_MAX]})
    return segs


def _fingerprint():
    h = hashlib.sha1()
    for root in (config.MEMORY_DIR, config.SKILL_DIR):
        for p in _iter_md(root):
            st = p.stat()
            h.update(f"{p}|{st.st_mtime_ns}|{st.st_size}\n".encode())
    return h.hexdigest()


def _kind_of(p, root):
    rel = str(p.relative_to(root)).replace("\\", "/")
    if p.name == "MEMORY.md" or rel.startswith("MEMORY"):
        return "index"
    return "skill" if pathlib.Path(root) == config.SKILL_DIR else "memory"


def tokenize(text):
    """中文 bigram + 英文/数字词。不引第三方分词器，够用且可预测。"""
    text = text.lower()
    toks = []
    for w in re.findall(r"[a-z0-9_]+", text):
        if len(w) >= 2:
            toks.append(w)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) == 1:
            toks.append(run)
            continue
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg[0] not in STOP or bg[1] not in STOP:
                toks.append(bg)
    return toks


def _norm(text):
    return re.sub(r"[\s，。、；：！？,.!?;:（）()「」『』\"'`#*·—-]+", "", text.lower())


def build(force=False):
    global _INDEX, _INDEX_FP, _TOKENS
    fp = _fingerprint()
    cache = config.MEMORY_DIR / ".index.json"
    if not force and _INDEX is not None and _INDEX_FP == fp:
        return _INDEX
    if not force and cache.exists():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data.get("fp") == fp:
                _INDEX, _INDEX_FP = data, fp
                _TOKENS = None
                return _INDEX
        except Exception:
            pass

    segs = []
    for root in (config.MEMORY_DIR, config.SKILL_DIR):
        extra = ("dreams", "learning") if root == config.SKILL_DIR else ()
        for p in _iter_md(root, skip=("archive", "backups", ".git", "node_modules",
                                      "__pycache__") + extra):
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            rel = str(p.relative_to(root)).replace("\\", "/")
            kind = _kind_of(p, root)
            if kind == "skill":
                rel = "skills/" + rel
            segs += _split(txt, rel, kind)

    df = {}
    total = 0
    for s in segs:
        for t in set(tokenize(s["text"] + " " + s["title"])):
            df[t] = df.get(t, 0) + 1
        s["len"] = len(tokenize(s["text"]))
        total += s["len"]
    _INDEX = {"segs": segs, "df": df, "avg": total / max(1, len(segs)), "fp": fp}
    _INDEX_FP = fp
    _TOKENS = None
    try:
        cache.write_text(json.dumps(_INDEX, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return _INDEX


def _tokens():
    """内存里预计算 tf；首次查询建一次，之后复用。"""
    global _TOKENS
    if _TOKENS is not None:
        return _TOKENS
    idx = _INDEX or build()
    out = []
    for s in idx["segs"]:
        body = tokenize(s["text"])
        title = tokenize(s.get("title") or "")
        tf = {}
        for t in body:
            tf[t] = tf.get(t, 0) + 1
        for t in title:
            tf[t] = tf.get(t, 0) + 2      # 标题词加权
        out.append((tf, len(body), _norm(s["text"])))
    _TOKENS = out
    return out


# ---------------------------------------------------------------- 检索

def search(query, top_k=3, min_score=0.25):
    idx = build()
    segs = idx["segs"]
    if not segs:
        return []
    q = tokenize(query)
    if not q:
        return []
    toks = _tokens()
    n = len(segs)
    df = idx["df"]
    avg = idx["avg"] or 1.0
    k1, b = 1.2, 0.75
    qcompact = _norm(query)
    qset = set(q)
    max_idf = max(math.log(1 + (n - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5)) for t in qset)
    scored = []
    for i, s in enumerate(segs):
        tf, ln, norm_text = toks[i]
        score = 0.0
        for t in qset:
            f = tf.get(t, 0)
            if not f:
                continue
            idf = math.log(1 + (n - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5))
            score += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * ln / avg))
        if len(qcompact) >= 4 and qcompact in norm_text:
            score += 1.4 * max_idf          # 整串短语命中，强信号
        if score <= 0:
            continue
        score *= KIND_WEIGHT.get(s.get("kind"), 1.0)
        scored.append((score, i))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        return []
    top = scored[0][0]
    out = []
    for score, i in scored[: max(top_k * 4, 8)]:
        rel = score / top
        if rel < min_score:
            continue
        s = segs[i]
        out.append({"path": s["path"], "score": round(score, 3), "rel": round(rel, 3),
                    "title": s.get("title", ""), "text": s["text"]})
        if len(out) >= top_k:
            break
    return out


# ---------------------------------------------------------------- 写入

def remember(text, topic="", source="cli"):
    """单一写入口：只追加到 inbox，由归并流程再进 MEMORY/refs。"""
    config.ensure_dirs()
    now = datetime.datetime.now()
    p = config.INBOX_DIR / f"{now:%Y-%m-%d}.md"
    new_file = not p.exists() or p.stat().st_size == 0
    line = f"- {now:%H:%M} [{topic or '记录'}] {text.strip()}"
    if source:
        line += f"  ({source})"
    with open(p, "a", encoding="utf-8") as f:
        if new_file:
            f.write(f"# {now:%Y-%m-%d} 收件箱\n\n")
        f.write(line + "\n")
    return str(p)


# ---------------------------------------------------------------- 事实层
# 结构化 key→value 事实（data/facts.jsonl）。比段落检索更准：命中了就直接给，不靠猜。
FACTS_NAME = "facts.jsonl"
CHITCHAT = {"你好", "您好", "嗨", "哈喽", "在吗", "在不在", "hi", "hello", "hey", "早",
            "早上好", "中午好", "下午好", "晚上好", "晚安", "谢谢", "好的", "好", "嗯",
            "ok", "收到", "在么", "在嘛"}


def facts_path():
    return config.HOME / FACTS_NAME


def facts_load():
    p = facts_path()
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def fact_add(key, value, source="cli"):
    """同 key 覆盖旧值（新值进、旧值删），写回文件。"""
    key = (key or "").strip()
    value = (value or "").strip()
    if not key or not value:
        return "空 key 或空 value，没记"
    rows = [f for f in facts_load() if f.get("k") != key]
    rows.append({"k": key, "v": value,
                 "ts": datetime.datetime.now().isoformat(timespec="seconds"), "src": source})
    p = facts_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return f"记住事实：{key} = {value}"


def facts_lookup(query, top_k=2):
    qs = set(tokenize(query or ""))
    if not qs:
        return []
    scored = []
    for f in facts_load():
        ks = set(tokenize(str(f.get("k") or "") + " " + str(f.get("v") or "")))
        inter = qs & ks
        if inter:
            scored.append((len(inter), f))
    scored.sort(key=lambda x: -x[0])
    return [(f.get("k"), f.get("v")) for _, f in scored[:top_k]]


# ---------------------------------------------------------------- 自动回忆（神经注入）
def recall_for(query, top_k=2, budget=800, min_rel=0.45):
    """每轮自动回忆：事实层 + BM25 段。返回 (注入文本, 命中列表)。

    寒暄/太短的不注入，宁可不给也别乱联想。
    """
    q = (query or "").strip()
    if len(q) < 3 or q.lower() in CHITCHAT:
        return "", []
    parts, hits = [], []
    fs = facts_lookup(q, top_k=2)
    if fs:
        line = "；".join(f"{k}：{v}" for k, v in fs)
        parts.append("· 事实：" + line[:300])
        hits += [{"kind": "fact", "title": k} for k, _ in fs]
    used = sum(len(p) for p in parts)
    for r in search(q, top_k=top_k, min_score=min_rel):
        if used > budget:
            break
        txt = r["text"].replace("\n", " ")[:260]
        parts.append(f"· {r.get('title') or r['path']}（{r['path']}）：{txt}")
        hits.append({"kind": "seg", "path": r["path"], "title": r.get("title", ""),
                     "rel": r.get("rel")})
        used += len(txt)
    if not parts:
        return "", []
    head = "【自动回忆 · 已知背景，不是结论；与当天事实冲突以当天为准】\n"
    return head + "\n".join(parts), hits
