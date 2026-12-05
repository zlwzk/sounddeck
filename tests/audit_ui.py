"""静态审计：1) index.html 中带 id 的可点元素是否在 app.js 中被引用；2) app.js/remote.html 动态生成的 id 是否被引用；
3) 前端调用的 /api 路径是否在 server.py 中有对应路由。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "sounddeck"
html = (ROOT / "web/index.html").read_text("utf-8")
js = "\n".join(p.read_text("utf-8") for p in sorted((ROOT / "web").glob("app-*.js")))
remote = (ROOT / "web/remote.html").read_text("utf-8")
server = (ROOT / "server.py").read_text("utf-8")

# 1) index.html 带 id 的元素
ids = re.findall(r'<(\w+)[^>]*\bid="([^"]+)"', html)
dead = []
for tag, i in ids:
    if tag in ("div", "span", "section", "table", "tbody", "thead", "tr", "td", "label", "input", "select", "option") and tag not in ("input", "select"):
        # 容器类：只有 class 含 btn/tile/pg/tab 时才要求有处理
        m = re.search(r'<%s[^>]*\bid="%s"[^>]*>' % (tag, re.escape(i)), html)
        if m and not re.search(r'class="[^"]*\b(btn|pg|tab|tile|x|mini|link)\b', m.group(0)):
            continue
    if not re.search(r'["#\.]' + re.escape(i) + r'\b', js) and f'"{i}"' not in js:
        dead.append((tag, i))
print("== index.html 中未被 app.js 引用的可点元素 ==")
for d in dead:
    print("  ", d)

# 2) app.js 模板字符串中生成的 id
gen = set(re.findall(r'\bid="([a-zA-Z][\w-]*)"', js))
unref = []
for i in sorted(gen):
    if i in ("modal", "modalMask") or i.startswith("${"):
        continue
    # 引用形式：$("#id" / "#id" / getElementById
    if not re.search(r'#' + re.escape(i) + r'\b', js.replace(f'id="{i}"', "")) and f'"{i}"' not in js.replace(f'id="{i}"', ""):
        unref.append(i)
print("== app.js 动态生成但未被引用的 id（可能是无处理的按钮）==")
for i in unref:
    ctx = re.search(r'.{0,80}id="%s".{0,40}' % re.escape(i), js)
    print("  ", i, "|", ctx.group(0).strip()[:140] if ctx else "")

# 3) API 路径
def norm(p):
    p = re.sub(r'\$\{[^}]+\}', '{x}', p)
    p = p.split("?")[0]
    return p.rstrip("/")
front = set()
for src in (js, remote):
    for m in re.findall(r'api\(\s*[`"]/([^`"?]+)', src):
        if "${" in m and m.startswith("api/workflows/"):
            continue
        front.add("/" + norm(m))
    for m in re.findall(r'fetch\(\s*[`"]/([^`"?]+)', src):
        front.add("/" + norm(m))
routes = set()
for m in re.findall(r'@api\.(get|post|put|delete|patch)\("([^"]+)"', server):
    routes.add(re.sub(r'\{\w+\}', '{x}', m[1]).rstrip("/"))
# 前端 {x} 对应后端 {任意}；前端可能拼在路径末尾 /api/sounds/{x}
def match(p):
    if p in routes:
        return True
    rx = "^" + re.escape(p).replace(r"\{x\}", "[^/]+") + "$"
    return any(re.match(rx, r) for r in routes)
print("== 前端调用但后端无路由 ==")
for p in sorted(front):
    if not match(p):
        print("  ", p)
print("== 后端有但前端未调用的路由 ==")
for r in sorted(routes):
    rx = "^" + re.escape(r).replace(r"\{x\}", "[^/]+") + "$"
    if not any(re.match(rx, p) for p in front):
        print("  ", r)
