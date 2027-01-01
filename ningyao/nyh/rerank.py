import json
import re

from . import memory


_HEAD = "【自动回忆 · 已知背景，不是结论；与当天事实冲突以当天为准】"


def _content(provider, prompt):
    response = provider.chat(
        [{"role": "user", "content": prompt}],
        None,
        temperature=0,
        timeout=30,
    )
    return response["choices"][0]["message"]["content"]


def _json_value(text):
    """尽量从带解释文字或围栏的回复中提取 JSON。"""
    text = str(text or "").strip()
    text = re.sub(r"```(?:json)?", "", text, flags=re.IGNORECASE).replace("```", "")
    decoder = json.JSONDecoder()
    for match in re.finditer(r"[\[{]", text):
        try:
            value, _ = decoder.raw_decode(text[match.start():])
            return value
        except Exception:
            continue
    return None


def rewrite(provider, query):
    """将问题改写为适合记忆检索的关键词 query。"""
    try:
        q = str(query or "").strip()
        if not q:
            return []
        prompt = (
            "请把用户问题改写成 2~3 条适合本地记忆检索的关键词式 query。"
            "保留原意，去掉寒暄，可补充同义词或相关关键词。"
            "只输出 JSON 字符串数组，不要解释。\n"
            f"用户问题：{q}"
        )
        raw = _content(provider, prompt)
        value = _json_value(raw)
        if isinstance(value, dict):
            value = value.get("queries") or value.get("rewrites")
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            value = re.split(r"[\r\n]+", str(raw or ""))

        out = []
        seen = set()
        for item in value:
            if not isinstance(item, str):
                continue
            item = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", item).strip().strip("\"'")
            if item and item not in seen:
                seen.add(item)
                out.append(item)
            if len(out) >= 3:
                break
        return out
    except Exception:
        return []


def rerank(provider, query, cands, top_k=2):
    """让模型从候选段落中选择最相关的索引。"""
    try:
        if not cands or top_k <= 0:
            return []
        rows = []
        for i, cand in enumerate(cands):
            title = str(cand.get("title") or "")
            path = str(cand.get("path") or "")
            text = str(cand.get("text") or "")[:1200]
            rows.append(f"[{i}] 标题：{title}\n路径：{path}\n内容：{text}")
        prompt = (
            f"根据用户问题，从候选记忆中选出最相关的至多 {int(top_k)} 条。"
            "只输出 JSON 整数数组，按相关度从高到低排列；没有相关内容则输出 []。\n"
            f"用户问题：{str(query or '').strip()}\n\n候选：\n"
            + "\n\n".join(rows)
        )
        raw = _content(provider, prompt)
        value = _json_value(raw)
        if isinstance(value, dict):
            value = value.get("indices") or value.get("results")
        if isinstance(value, int):
            value = [value]
        if not isinstance(value, list):
            value = re.findall(r"(?<![\w.])\d+(?![\w.])", str(raw or ""))

        out = []
        seen = set()
        for item in value:
            try:
                index = int(item)
            except (TypeError, ValueError):
                continue
            if 0 <= index < len(cands) and index not in seen:
                seen.add(index)
                out.append(index)
            if len(out) >= top_k:
                break
        return out
    except Exception:
        return []


def enhance(provider, query, top_k=2, budget=800):
    """改写、检索并重排记忆；任何异常或不可用结果均交由调用方回退。"""
    try:
        q = str(query or "").strip()
        if len(q) < 3 or q.lower() in memory.CHITCHAT:
            return None

        queries = rewrite(provider, q)
        if not queries:
            return None

        by_path = {}
        for rewritten in queries:
            results = memory.search(rewritten, top_k=4, min_score=0.35)
            for result in results:
                path = result.get("path")
                if not path:
                    continue
                previous = by_path.get(path)
                if previous is None or float(result.get("score", 0)) > float(previous.get("score", 0)):
                    by_path[path] = result

        cands = sorted(
            by_path.values(),
            key=lambda item: float(item.get("score", 0)),
            reverse=True,
        )[:8]
        if not cands:
            return None

        indices = rerank(provider, q, cands, top_k=top_k)
        if not indices:
            return None

        parts = []
        hits = []
        used = 0
        fs = memory.facts_lookup(q, top_k=2)
        if fs:
            line = "；".join(f"{k}：{v}" for k, v in fs)
            parts.append("· 事实：" + line[:300])
            hits += [{"kind": "fact", "title": k} for k, _ in fs]
            used += len(line[:300])
        for index in indices:
            result = cands[index]
            text = str(result.get("text") or "").replace("\n", " ")[:260]
            if not text:
                continue
            if used + len(text) > budget and parts:
                break
            path = str(result.get("path") or "")
            title = str(result.get("title") or "")
            parts.append(f"· {title or path}（{path}）：{text}")
            hits.append({
                "kind": "seg",
                "path": path,
                "title": title,
                "rel": result.get("rel"),
            })
            used += len(text)
        if not parts:
            return None
        return _HEAD + "\n" + "\n".join(parts), hits
    except Exception:
        return None