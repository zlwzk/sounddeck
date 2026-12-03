"""通过 GitHub REST API 推送当前 HEAD（git 协议不可达时的备用通道）。用法：python api_push.py"""
import base64
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(r"E:\DoubaoProjects\sounddeck")
REPO = "zlwzk/sounddeck"


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def api(path, payload=None, method=None):
    cmd = ["gh", "api", path]
    if method:
        cmd += ["-X", method]
    if payload is not None:
        cmd += ["--input", "-"]
    r = subprocess.run(cmd, input=json.dumps(payload) if payload is not None else None, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise SystemExit(f"API 失败 {path}: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout) if r.stdout.strip() else {}


head, parent = git("rev-parse", "HEAD"), git("rev-parse", "HEAD~1")
files = [f for f in git("diff", "--name-only", "--diff-filter=d", "HEAD~1", "HEAD").splitlines() if f]  # d = 排除已删除文件
deleted = [f for f in git("diff", "--name-only", "--diff-filter=D", "HEAD~1", "HEAD").splitlines() if f]
# 父提交以远端 master 为准（本地历史与远端 hash 可能不同，但内容一致）
remote_parent = api(f"repos/{REPO}/git/ref/heads/master")["object"]["sha"]
print(f"files: {len(files)}  remote parent: {remote_parent[:10]}")
base_tree = api(f"repos/{REPO}/git/commits/{remote_parent}")["tree"]["sha"]
tree = []
for f in files:
    blob = api(f"repos/{REPO}/git/blobs", {"content": base64.b64encode((ROOT / f).read_bytes()).decode(), "encoding": "base64"}, "POST")
    tree.append({"path": f, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    print("  ", f, blob["sha"][:10])
for f in deleted:  # tree 条目 sha=None 表示删除
    tree.append({"path": f, "mode": "100644", "type": "blob", "sha": None})
    print("   del", f)
t = api(f"repos/{REPO}/git/trees", {"base_tree": base_tree, "tree": tree}, "POST")["sha"]
c = api(f"repos/{REPO}/git/commits", {"message": git("log", "-1", "--format=%B"), "tree": t, "parents": [remote_parent]}, "POST")["sha"]
api(f"repos/{REPO}/git/refs/heads/master", {"sha": c, "force": False}, "PATCH")
print("remote commit:", c)
