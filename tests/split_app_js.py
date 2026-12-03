"""把 sounddeck/web/app.js 按分节注释拆成多个经典脚本（共享全局词法作用域），并更新 index.html 的引用。
用法：python tests/split_app_js.py   （拆分前 app.js 必须仍是 IIFE 单文件）"""
from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "sounddeck" / "web"
SRC = WEB / "app.js"
# (输出文件, 起始分节标题)
MODULES = [
    ("app-core.js", None),  # 文件开头到「多语言」之前 + 多语言 + Toast + WebSocket → 实际按下方边界切
    ("app-library.js", "// ---------- 状态渲染 ----------"),
    ("app-menus.js", "// ---------- 右键菜单 ----------"),
    ("app-panels.js", "// ---------- 播放队列 / 任务流抽屉 ----------"),
    ("app-dialogs.js", "// ---------- 首次使用向导 ----------"),
    ("app-editor.js", "// ---------- 编辑器 ----------"),
    ("app-settings.js", "// ---------- 设置 ----------"),
    ("app-main.js", "// ---------- 事件绑定 ----------"),
]


def main() -> None:
    text = SRC.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    assert lines[1].strip() == "(() => {", "app.js 第 2 行应为 IIFE 起始"
    assert lines[-1].strip() == "})();", "app.js 最后一行应为 IIFE 结束"
    body = lines[2:-1]
    starts = []
    for name, marker in MODULES:
        idx = 0 if marker is None else next(i for i, l in enumerate(body) if l.strip() == marker)
        starts.append((name, idx))
    outs = []
    for i, (name, idx) in enumerate(starts):
        end = starts[i + 1][1] if i + 1 < len(starts) else len(body)
        chunk = "".join(body[idx:end])
        header = f"/* SoundDeck UI · {name[4:-3]} 模块（由 app.js 拆分，按 index.html 顺序加载，共享全局作用域） */\n"
        (WEB / name).write_text(header + chunk, encoding="utf-8")
        outs.append(name)
        print(f"{name:18s} {end - idx:5d} 行")
    html = WEB / "index.html"
    h = html.read_text(encoding="utf-8")
    tags = "\n".join(f'<script src="/static/{n}"></script>' for n in outs)
    h2 = re.sub(r'<script src="/static/app\.js"></script>', tags, h)
    assert h2 != h, "index.html 中未找到 app.js 引用"
    html.write_text(h2, encoding="utf-8")
    print("index.html 已更新：", ", ".join(outs))


if __name__ == "__main__":
    main()
