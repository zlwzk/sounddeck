/* SoundDeck UI · core 模块（由 app.js 拆分，按 index.html 顺序加载，共享全局作用域） */
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  // 前端错误上报：接口失败 / 未捕获异常 写入 app.log，便于远程排查「按钮没反应」
  const reportUi = (level, message, stack) => { try { fetch("/api/log", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ level, message: String(message).slice(0, 500), stack: String(stack || "").slice(0, 2000), url: location.href }) }); } catch {} };
  window.addEventListener("error", (e) => reportUi("error", e.message + (e.filename ? ` @${e.filename}:${e.lineno}` : ""), e.error && e.error.stack));
  window.addEventListener("unhandledrejection", (e) => reportUi("unhandledrejection", (e.reason && e.reason.message) || String(e.reason), e.reason && e.reason.stack));
  const api = async (path, method = "GET", body) => {
    const opt = { method, headers: { "Content-Type": "application/json" } };
    if (body !== undefined) opt.body = JSON.stringify(body);
    let r;
    try { r = await fetch(path, opt); } catch (netErr) { reportUi("error", `网络请求失败 ${method} ${path}: ${netErr.message}`, netErr.stack); throw netErr; }
    const txt = await r.text();
    let data = {};
    try { data = txt ? JSON.parse(txt) : {}; } catch { data = { raw: txt }; }
    if (!r.ok) { if (!(r.status === 404 && /\/waveform(\?|$)/.test(path))) reportUi("error", `接口失败 ${method} ${path} -> ${r.status} ${data.detail || ""}`, new Error().stack); throw new Error(data.detail || `${r.status} ${r.statusText}`); } // 丢失文件的迷你波形 404 属正常情况，不记日志
    return data;
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (ms) => { if (ms == null || isNaN(ms)) return "--:--"; const s = Math.round(ms / 1000); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60; return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}`; };
  const hkLabel = (h) => { if (!h) return ""; const M = (m) => (m === "win" ? "Win" : m[0].toUpperCase() + m.slice(1)); const parts = (h.mods || []).map(M); if (h.kind === "mouse") parts.push("Mouse" + ({ "3": "Mid", "4": "4", "5": "5" }[h.key] || h.key)); else if (h.kind === "numpad") parts.push("Num" + h.code); else parts.push(String(h.key || "").toUpperCase()); return parts.join(" + "); };

  const S = {
    lib: null, state: null, ws: null, selected: new Set(), currentCat: null, search: "", page: 0, hotbarCollapsed: false, editing: null, timer: null,
    sort: "", sortDir: 1, tags: new Set(), lang: "zh", preview: null, waveCache: new Map(), drawer: false, devCache: null,
    collapsedCats: new Set(),
  };

  // 设备列表缓存：设置/向导弹窗先用缓存即时打开，再后台刷新，避免等待设备枚举造成弹窗延迟
  async function refreshDevices(force) {
    if (S.devCache && !force) return S.devCache;
    try {
      const [dev, recs] = await Promise.all([api("/api/devices"), api("/api/record-devices").catch(() => [])]);
      S.devCache = { dev, recs };
    } catch { S.devCache = S.devCache || { dev: { devices: [], mic: null }, recs: [] }; }
    return S.devCache;
  }

  // ---------- 多语言（中 / 英） ----------
  const I18N = {
    "全部声音": "All sounds", "收藏": "Favorites", "最近播放": "Recent", "文件夹库": "Folder libraries", "新建分类": "New category", "热栏": "Hotbar", "收起": "Collapse", "展开": "Expand",
    "添加声音文件": "Add sound files", "无法打开文件对话框": "Could not open the file dialog", "打开日志文件夹": "Open log folder", "添加文件夹库": "Add folder library", "扫描": "Scan", "导入 Soundpad": "Import Soundpad", "音效库": "Sound library", "标签": "Tags", "列": "Columns",
    "搜索（Ctrl+F）· 支持拼音首字母": "Search (Ctrl+F) · pinyin initials supported", "默认顺序": "Default order", "按添加日期": "By date added", "按时长": "By duration", "按播放次数": "By play count", "按名称": "By title", "按最近播放": "By last played",
    "名称": "Title", "时长": "Duration", "热键": "Hotkey", "次数": "Plays", "位置": "Location", "波形": "Wave", "添加": "Added", "设置": "Set",
    "播放（扬声器 + 麦克风）": "Play (speakers + mic)", "仅扬声器播放": "Play speakers only", "仅麦克风播放": "Play mic only", "取消收藏": "Unfavorite", "重命名（同步源文件）": "Rename (sync file)", "设置热键…": "Set hotkey…", "清除热键": "Clear hotkey",
    "添加到热栏": "Add to hotbar", "从热栏移除": "Remove from hotbar", "在资源管理器中显示": "Show in Explorer", "编辑（裁剪 / 淡入淡出 / 归一化）": "Edit (trim / fade / normalize)", "从列表移除": "Remove from list", "移除并把文件放入回收站": "Remove and recycle file",
    "下一首播放": "Play next", "加入队列": "Add to queue", "移出队列": "Remove from queue", "试听前 3 秒": "Preview 3s", "标签与属性…": "Tags & properties…", "切片到编辑器": "Slice in editor",
    "播放队列": "Play queue", "任务流": "Workflows", "清空": "Clear", "暂无队列": "Queue is empty", "统计": "Statistics", "悬浮窗": "Overlay", "设置已保存": "Settings saved", "播放与音频": "Playback & audio", "设备": "Devices", "Auto Keys": "Auto Keys", "录音": "Recorder", "界面": "Interface", "遥控与启动": "Remote & startup", "关于": "About", "语音按键": "Voice keys",
    "主题": "Theme", "密度": "Density", "舒适": "Comfortable", "紧凑": "Compact", "语言": "Language", "显示热栏": "Show hotbar", "热栏行数": "Hotbar rows", "保存并关闭": "Save & close",
  };
  const T = (s) => (S.lang === "en" && I18N[s]) || s;
  // 英文模式补齐：编辑器 / 右键菜单 / 提示等未逐处包裹 T() 的文案，由 MutationObserver 对文本节点与 title/placeholder 做精确匹配翻译
  Object.assign(I18N, {
    "无法打开文件对话框": "Could not open the file dialog", "打开日志文件夹": "Open log folder", "操作失败": "Operation failed", "已添加": "Added", "个声音": "sounds", "添加失败": "Add failed", "文件夹库已添加": "Folder library added", "已移除": "Removed", "移除失败": "Remove failed", "热键已设置": "Hotkey set",
    "▶ 试听": "▶ Preview", "▶ 试听选区": "▶ Preview selection", "裁切保留选区": "Crop to selection", "删除选区": "Delete selection", "淡入 0.5s": "Fade in 0.5s", "淡出 0.5s": "Fade out 0.5s", "响度归一化": "Normalize loudness", "变速": "Change speed", "变调": "Change pitch", "裁首尾静音": "Trim edge silence", "去中间静音": "Remove inner silence", "叠加音频…": "Overlay audio…", "撤销": "Undo", "选区精度": "Selection precision", "🔍 放大选区": "🔍 Zoom to selection", "选区另存为新声音": "Save selection as new sound", "另存为…": "Save as…", "完成": "Done", "所有编辑已写入源文件": "All edits have been written to the source file", "选区": "Selection", "无": "none",
    "播放": "Play", "语音触发": "Voice trigger", "语音触发词…": "Voice trigger…", "替换音频…": "Replace audio…", "已替换音频": "Audio replaced", "替换失败": "Replace failed", "设置热键…": "Set hotkey…", "移除颜色": "Remove color", "从热栏移除": "Remove from hotbar", "拖动声音到热栏": "Drag a sound to the hotbar", "或右键声音选择「添加到热栏」": "or right-click a sound and choose Add to hotbar", "添加到热栏": "Add to hotbar", "重命名": "Rename", "新建子分类": "New subcategory", "设置随机播放热键…": "Set random-play hotkey…", "删除分类（声音移到默认）": "Delete category (move sounds to default)", "分类名称：": "Category name:", "子分类名称：": "Subcategory name:", "新分类": "New category", "请输入文件夹路径：": "Enter folder path:", "分类": "Category", "颜色": "Color",
    "触发短语": "Phrases", "动作类型": "Action", "组合键": "Keys", "鼠标键": "Mouse button", "长按": "Hold", "连发": "Repeat", "滚轮方向": "Wheel", "当前匹配": "Current match", "启用语音按键": "Enable voice keys", "冷却（秒）": "Cooldown (s)", "选择配置": "Profile", "绑定进程（逗号分隔）": "Processes (comma separated)", "语音按键规则": "Voice key rules", "改名": "Rename", "删除": "Delete", "＋ 添加规则": "+ Add rule", "命中预览": "Hit preview", "单击组合键": "Key combo", "鼠标点击": "Mouse click", "上滚": "Wheel up", "下滚": "Wheel down", "左键": "Left", "右键": "Right", "中键": "Middle", "侧键 1": "Side X1", "侧键 2": "Side X2",
  });
  const translateDom = (root) => {
    if (S.lang !== "en") return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const n of nodes) { const k = n.nodeValue.trim(); if (k && I18N[k]) n.nodeValue = n.nodeValue.replace(k, I18N[k]); }
    for (const el of (root.matches?.("[title],[placeholder]") ? [root] : []).concat([...root.querySelectorAll("[title],[placeholder]")])) {
      if (el.title && I18N[el.title]) el.title = I18N[el.title];
      if (el.placeholder && I18N[el.placeholder]) el.placeholder = I18N[el.placeholder];
    }
  };
  let translateQueued = false, _trObserver = null;
  const ensureObserver = () => {
    if (S.lang !== "en") { _trObserver?.disconnect(); _trObserver = null; return; }
    if (_trObserver) return;
    _trObserver = new MutationObserver(() => { if (translateQueued) return; translateQueued = true; queueMicrotask(() => { translateQueued = false; translateDom(document.body); }); });
    _trObserver.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  };
  const applyLang = () => { document.documentElement.lang = S.lang === "en" ? "en" : "zh-CN"; $$("[data-i18n]").forEach((el) => { el.textContent = T(el.dataset.i18n); }); $$("[data-i18n-title]").forEach((el) => { el.title = T(el.dataset.i18nTitle); }); translateDom(document.body); ensureObserver(); };

  // ---------- Toast ----------
  function toast(title, desc = "", kind = "") {
    const el = document.createElement("div");
    el.className = "toast " + kind;
    el.innerHTML = `<div class="tt">${esc(title)}</div>${desc ? `<div class="td">${esc(desc)}</div>` : ""}`;
    $("#toasts").appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .3s"; setTimeout(() => el.remove(), 300); }, 3600);
  }

  // ---------- 语音按键（VoiceKeys）面板状态 ----------
  let VK = { status: null, profiles: [], curId: null };
  function actionDescVk(a) {
    if (!a) return "";
    const t = a.type;
    if (t === "key" || t === "hold" || t === "repeat") return (a.keys || []).join("+");
    if (t === "mouse") return "Mouse " + a.button;
    if (t === "wheel") return "Wheel " + a.wheel;
    return t;
  }
  function vkLive(data) {
    if (!data) return;
    if (data.process != null) { const m = $("#vkMatch"); if (m) m.textContent = data.profile ? `${data.process} → ${data.profile}` : (data.process || ""); }
    const tx = $("#vkLastText"); if (tx) tx.textContent = data.text || "—";
    const hit = $("#vkLastHit");
    if (hit) hit.textContent = data.hit ? `→ ${(data.hit.phrases || []).join("/")} · ${actionDescVk(data.hit.action)}${data.hit.ok ? "" : "（未执行）"}` : "";
  }

  // ---------- WebSocket ----------
  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws`);
    S.ws = ws;
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data);
      handleEvent(m.type, m.data);
    };
    ws.onclose = () => setTimeout(connect, 1000);
  }
  function handleEvent(type, data) {
    switch (type) {
      case "state": S.state = data; renderState(); if (S.drawer) { clearTimeout(S._dwT); S._dwT = setTimeout(renderDrawer, 400); } break;
      case "workflow": if (S.drawer) { clearTimeout(S._dwT); S._dwT = setTimeout(renderDrawer, 100); } break;
      case "sound_started": if (data.sound) { S.playingId = data.sound.id; refreshPlayingRow(); } break;
      case "sound_ended": S.playingId = null; refreshPlayingRow(); break;
      case "sound_added": toast("已添加", data.sound?.title || "", "ok"); loadLibrary(); break;
      case "sound_updated": updateRow(data.sound); break;
      case "library_changed": clearTimeout(S._libT); S._libT = setTimeout(loadLibrary, 300); break;
      case "error": toast("出错了", data.message, "err"); break;
      case "preparing": toast("正在准备", `正在转换「${data.title}」（视频首次播放需要几秒）`); break;
      case "recording": S.recording = data; if (data && $("#recTime")) { $("#recTime").textContent = fmt((data.elapsed || 0) * 1000); const pk = $("#recPeak"); if (pk) pk.style.width = Math.min(100, (data.peak || 0) * 120) + "%"; } break;
      case "voice_measuring": toast("正在测量语音响度", `${data.device} · 请正常说话 ${data.seconds} 秒`); break;
      case "voice": if ($("#v_text")) renderVoiceLive(data); break;
      case "hotkeys": $("#hotkeyBtn").classList.toggle("on", !!data.enabled); break;
      case "voice_keys": vkLive(data); break;
      case "selection": if (data.categoryId) { S.currentCat = data.categoryId; renderSidebar(); renderTable(); } break;
      case "category_selected": if (data.id) { S.currentCat = data.id; renderSidebar(); renderTable(); } break;
    }
  }

