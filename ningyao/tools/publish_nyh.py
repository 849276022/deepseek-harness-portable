import json
import os
import pathlib
import subprocess
import sys
import urllib.request

API = "https://api.github.com"
REPO = "849276022/deepseek-harness-portable"
SRC = pathlib.Path(r"H:/ningyao/harness")
PREFIX = "ningyao/"

SKIP_DIRS = {"data", "runtime", "__pycache__", ".git", "sessions", "dist", ".idea"}
SKIP_FILES = {".index.json"}
EXTS = {".py", ".md", ".ps1", ".bat", ".gitignore", ".txt", ".json", ".ico", ".png"}


def token():
    cfg = pathlib.Path(r"C:/Users/Adrian/hermes-data/.git/config")
    for line in cfg.read_text(encoding="utf-8").splitlines():
        if "ghp_" in line:
            return line.split("ghp_")[1].split("@")[0].join(["ghp_", ""])
    raise SystemExit("token not found")


TOKEN = token()
OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def req(method, path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": "token " + TOKEN,
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
        "User-Agent": "nyh-publisher",
    })
    with OP.open(r, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def collect():
    out = []
    for root, dirs, files in os.walk(SRC):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            p = pathlib.Path(root) / f
            if f in SKIP_FILES or p.suffix.lower() not in EXTS:
                continue
            rel = p.relative_to(SRC).as_posix()
            out.append((rel, p))
    return sorted(out)


def main():
    files = collect()
    print(f"{len(files)} files")
    for rel, _ in files:
        print("  ", PREFIX + rel)

    ref = req("GET", f"/repos/{REPO}/git/refs/heads/main")
    head = ref["object"]["sha"]
    commit = req("GET", f"/repos/{REPO}/git/commits/{head}")
    base_tree = commit["tree"]["sha"]

    tree = []
    for rel, p in files:
        if p.suffix.lower() in {".ico", ".png"}:
            import base64
            content = base64.b64encode(p.read_bytes()).decode()
            b = req("POST", f"/repos/{REPO}/git/blobs", {"content": content, "encoding": "base64"})
        else:
            content = p.read_text(encoding="utf-8")
            b = req("POST", f"/repos/{REPO}/git/blobs", {"content": content, "encoding": "utf-8"})
        tree.append({"path": PREFIX + rel, "mode": "100644", "type": "blob", "sha": b["sha"]})

    new_tree = req("POST", f"/repos/{REPO}/git/trees", {"base_tree": base_tree, "tree": tree})
    msg = "feat(ningyao): 宁姚 harness v0.14.0（联网 web_search/web_fetch + 流式输出 + 附件路径修复）"
    nc = req("POST", f"/repos/{REPO}/git/commits", {
        "message": msg, "tree": new_tree["sha"], "parents": [head]})
    req("PATCH", f"/repos/{REPO}/git/refs/heads/main", {"sha": nc["sha"], "force": False})
    print("commit", nc["sha"])

    # 校验：远端 blob 内容 sha 与本地 git hash-object 一致
    ok = 0
    for rel, p in files:
        path = PREFIX + rel
        try:
            r = req("GET", f"/repos/{REPO}/contents/{path}?ref=main")
            local = subprocess.run(["git", "hash-object", str(p)], capture_output=True,
                                   text=True).stdout.strip()
            if r.get("sha") == local:
                ok += 1
            else:
                print("MISMATCH", path, r.get("sha"), local)
        except Exception as e:
            print("VERIFY ERR", path, e)
    print(f"verified {ok}/{len(files)}")


if __name__ == "__main__":
    main()
