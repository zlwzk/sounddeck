/* SoundDeck 桌面 UI */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const api = async (path, method = "GET", body) => {
    const opt = { method, headers: { "Content-Type": "application/json" } };
    if (body !== undefined) opt.body = JSON.stringify(body);
    const r = await fetch(path, opt);
    const txt = await r.text();
    let data = {};
    try { data = txt ? JSON.parse(txt) : {}; } catch { data = { raw: txt }; }
    if (!r.ok) throw new Error(data.detail || `${r.status} ${r.statusText}`);
    return data;
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (ms) => { if (ms == null || isNaN(ms)) return "--:--"; const s = Math.round(ms / 1000); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60; return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}`; };
  const hkLabel = (h) => { if (!h) return ""; const M = (m) => (m === "win" ? "Win" : m[0].toUpperCase() + m.slice(1)); const parts = (h.mods || []).map(M); if (h.kind === "mouse") parts.push("Mouse" + ({ "3": "Mid", "4": "4", "5": "5" }[h.key] || h.key)); else if (h.kind === "numpad") parts.push("Num" + h.code); else parts.push(String(h.key || "").toUpperCase()); return parts.join(" + "); };

  const S = {
    lib: null, state: null, ws: null, selected: new Set(), currentCat: null, search: "", page: 0, hotbarCollapsed: false, editing: null, timer: null,
    sort: "", sortDir: 1, tags: new Set(), lang: "zh", preview: null, waveCache: new Map(), drawer: false,
  };

  // ---------- 多语言（中 / 英） ----------
  const I18N = {
    "全部声音": "All sounds", "收藏": "Favorites", "最近播放": "Recent", "文件夹库": "Folder libraries", "新建分类": "New category", "热栏": "Hotbar", "收起": "Collapse", "展开": "Expand",
    "添加声音文件": "Add sound files", "添加文件夹库": "Add folder library", "扫描": "Scan", "导入 Soundpad": "Import Soundpad", "音效库": "Sound library", "标签": "Tags", "列": "Columns",
    "搜索（Ctrl+F）· 支持拼音首字母": "Search (Ctrl+F) · pinyin initials supported", "默认顺序": "Default order", "按添加日期": "By date added", "按时长": "By duration", "按播放次数": "By play count", "按名称": "By title", "按最近播放": "By last played",
    "名称": "Title", "时长": "Duration", "热键": "Hotkey", "次数": "Plays", "位置": "Location", "波形": "Wave", "添加": "Added", "设置": "Set",
    "播放（扬声器 + 麦克风）": "Play (speakers + mic)", "仅扬声器播放": "Play speakers only", "仅麦克风播放": "Play mic only", "取消收藏": "Unfavorite", "重命名（同步源文件）": "Rename (sync file)", "设置热键…": "Set hotkey…", "清除热键": "Clear hotkey",
    "添加到热栏": "Add to hotbar", "从热栏移除": "Remove from hotbar", "在资源管理器中显示": "Show in Explorer", "编辑（裁剪 / 淡入淡出 / 归一化）": "Edit (trim / fade / normalize)", "从列表移除": "Remove from list", "移除并把文件放入回收站": "Remove and recycle file",
    "下一首播放": "Play next", "加入队列": "Add to queue", "移出队列": "Remove from queue", "试听前 3 秒": "Preview 3s", "标签与属性…": "Tags & properties…", "切片到编辑器": "Slice in editor",
    "播放队列": "Play queue", "任务流": "Workflows", "清空": "Clear", "暂无队列": "Queue is empty", "统计": "Statistics", "悬浮窗": "Overlay", "设置已保存": "Settings saved", "播放与音频": "Playback & audio", "设备": "Devices", "Auto Keys": "Auto Keys", "录音": "Recorder", "界面": "Interface", "遥控与启动": "Remote & startup", "关于": "About",
    "主题": "Theme", "密度": "Density", "舒适": "Comfortable", "紧凑": "Compact", "语言": "Language", "显示热栏": "Show hotbar", "热栏行数": "Hotbar rows", "保存并关闭": "Save & close",
  };
  const T = (s) => (S.lang === "en" && I18N[s]) || s;
  const applyLang = () => { document.documentElement.lang = S.lang === "en" ? "en" : "zh-CN"; $$("[data-i18n]").forEach((el) => { el.textContent = T(el.dataset.i18n); }); $$("[data-i18n-title]").forEach((el) => { el.title = T(el.dataset.i18nTitle); }); };

  // ---------- Toast ----------
  function toast(title, desc = "", kind = "") {
    const el = document.createElement("div");
    el.className = "toast " + kind;
    el.innerHTML = `<div class="tt">${esc(title)}</div>${desc ? `<div class="td">${esc(desc)}</div>` : ""}`;
    $("#toasts").appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .3s"; setTimeout(() => el.remove(), 300); }, 3600);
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
      case "library_changed": loadLibrary(); break;
      case "error": toast("出错了", data.message, "err"); break;
      case "preparing": toast("正在准备", `正在转换「${data.title}」（视频首次播放需要几秒）`); break;
      case "recording": S.recording = data; if (data && $("#recTime")) { $("#recTime").textContent = fmt((data.elapsed || 0) * 1000); const pk = $("#recPeak"); if (pk) pk.style.width = Math.min(100, (data.peak || 0) * 120) + "%"; } break;
      case "voice_measuring": toast("正在测量语音响度", `${data.device} · 请正常说话 ${data.seconds} 秒`); break;
      case "hotkeys": $("#hotkeyBtn").classList.toggle("on", !!data.enabled); break;
      case "selection": if (data.categoryId) { S.currentCat = data.categoryId; renderSidebar(); renderTable(); } break;
    }
  }

  // ---------- 状态渲染 ----------
  function renderState() {
    const st = S.state; if (!st) return;
    $("#timePos").textContent = fmt(st.positionMs);
    $("#timeDur").textContent = fmt(st.durationMs);
    const pct = st.durationMs ? Math.min(100, (st.positionMs / st.durationMs) * 100) : 0;
    const fill = $("#seekFill");
    fill.style.width = pct + "%";
    fill.classList.toggle("mic", st.mode !== "speakers" && st.status !== "stopped");
    $("#seekLevel").style.width = Math.min(100, st.level * 100) + "%";
    $("#btnPlayPause").textContent = st.status === "playing" ? "⏸" : "▶";
    $("#btnPlayPause").classList.toggle("on", st.status === "playing");
    $("#btnRepeat").classList.toggle("on", !!st.repeat);
    $("#btnContinue").classList.toggle("on", !!st.continue);
    if (st.sound) $("#nowPlaying").textContent = `${st.sound.title}${st.mode === "mic" ? "  · 仅麦克风" : st.mode === "speakers" ? "  · 仅扬声器" : ""}`;
    else if (st.status === "stopped") $("#nowPlaying").textContent = "未播放";
    $("#spkVol").value = Math.round((st.speakerVolume ?? 1) * 100);
    $("#micVol").value = Math.round((st.micVolume ?? 1) * 100);
    $("#micLevel").style.height = Math.min(100, st.level * 130) + "%";
    const modeName = { both: "双路", speakers: "扬声器", mic: "麦克风" }[st.playMode] || "双路";
    const mb = $("#modeBtn"); mb.textContent = modeName; mb.title = `播放模式：${modeName}（点击切换）`;
    mb.classList.toggle("on", st.playMode !== "both");
    $("#hotkeyBtn").classList.toggle("on", !!st.hotkeysEnabled);
    $("#autokeyBtn").classList.toggle("on", !!st.autokeysEnabled);
    $("#btnRecord").classList.toggle("recording", !!st.recording);
    $("#statusDevices").textContent = Object.entries(st.outputs || {}).map(([k, v]) => `${k === "mic" ? "麦克风" : "扬声器"}→${v.device}`).join("  |  ") || "未检测到输出设备";
  }

  // ---------- 库 ----------
  async function loadLibrary() {
    S.lib = await api("/api/library");
    S.state = await api("/api/state").catch(() => null);
    renderSidebar(); renderTable(); renderHotbar(); renderState();
    if (["dark", "light", "sakura", "cyber", "ocean"].includes(S.lib.settings.theme)) applyTheme(S.lib.settings.theme);
    if (S.lib.settings.density) document.body.dataset.density = S.lib.settings.density;
  }

  function currentList() {
    const L = S.lib; if (!L) return [];
    let list;
    if (S.currentCat === "__fav") list = L.sounds.filter((s) => s.favorite);
    else if (S.currentCat === "__recent") list = [...L.sounds].filter((s) => s.lastPlayedAt).sort((a, b) => b.lastPlayedAt - a.lastPlayedAt).slice(0, 30);
    else if (!S.currentCat || S.currentCat === "__all") list = [...L.sounds];
    else { const ids = catIds(S.currentCat); list = L.sounds.filter((s) => ids.has(s.categoryId)); }
    // 搜索：标题 / 艺术家 / 文件名 / 拼音首字母 / 标签；多关键词空格分隔（AND）
    if (S.search) {
      const words = S.search.toLowerCase().split(/\s+/).filter(Boolean);
      list = list.filter((s) => { const hay = [s.title, s.artist || "", s.path.split(/[\\/]/).pop() || "", s.py || "", ...(s.tags || [])].join(" ").toLowerCase(); return words.every((w) => hay.includes(w)); });
    }
    if (S.tags.size) list = list.filter((s) => [...S.tags].every((t) => (s.tags || []).includes(t)));
    if (S.sort) {
      const key = { date: (s) => s.addedAt || 0, duration: (s) => s.durationMs || 0, count: (s) => s.playCount || 0, title: (s) => (s.title || "").toLowerCase(), last: (s) => s.lastPlayedAt || 0 }[S.sort];
      if (key) list = [...list].sort((a, b) => { const x = key(a), y = key(b); return (x < y ? -1 : x > y ? 1 : 0) * S.sortDir; });
    }
    return list;
  }
  function renderTagBar() {
    const bar = $("#tagBar"); if (!bar || !S.lib) return;
    const all = new Set(); S.lib.sounds.forEach((s) => (s.tags || []).forEach((t) => all.add(t)));
    if (S.tagBarHidden) { bar.style.display = "none"; return; }
    bar.style.display = "";
    bar.innerHTML = `<span class="hint">${T("标签")}:</span>` + (all.size ? [...all].sort().map((t) => `<span class="tag ${S.tags.has(t) ? "on" : ""}" data-tag="${esc(t)}">${esc(t)}</span>`).join("") : `<span class="hint">${S.lang === "en" ? "No tags yet — add one with ＋" : "还没有标签，点 ＋ 新建"}</span>`) + `<span class="tag tag-add" id="tagAdd">＋</span>`;
    bar.onclick = (e) => { const t = e.target.closest("[data-tag]"); if (t) { const v = t.dataset.tag; S.tags.has(v) ? S.tags.delete(v) : S.tags.add(v); renderTagBar(); renderTable(); } else if (e.target.id === "tagAdd") tagDialog(null); };
  }
  function applyColumns() {
    const tbl = $("#soundTable"); const cols = S.lib?.settings?.ui?.columns || ["idx", "title", "wave", "duration", "hotkey", "playcount", "path"];
    tbl.classList.remove("hide-idx", "hide-duration", "hide-hotkey", "hide-playcount", "hide-path", "hide-wave", "hide-tags", "hide-added");
    ["idx", "duration", "hotkey", "playcount", "path", "wave", "added"].forEach((c) => { if (!cols.includes(c)) tbl.classList.add("hide-" + c); });
  }
  function columnDialog() {
    const cols = S.lib.settings.ui.columns || [];
    const items = [["idx", "#"], ["wave", T("波形")], ["duration", T("时长")], ["hotkey", T("热键")], ["playcount", T("次数")], ["added", T("添加")], ["path", T("位置")]];
    const m = modal(`<div class="modal-h">${T("列")}<span class="x tb">✕</span></div><div class="modal-b">${items.map(([k, n]) => `<div class="field"><label>${n}</label><div class="v"><div class="switch ${cols.includes(k) ? "on" : ""}" data-colsw="${k}"></div></div></div>`).join("")}<div class="note">${S.lang === "en" ? "Drag to reorder:" : "拖动调整顺序："}</div><div id="colOrder">${(cols.length ? cols : ["idx", "title", "wave", "duration", "hotkey", "playcount", "path"]).map((c) => `<span class="tag" data-col="${c}" draggable="true" style="cursor:grab">${c}</span>`).join("")}</div></div><div class="modal-f"><button class="btn primary" id="colSave">${T("保存并关闭")}</button></div>`, "sm");
    $$("[data-colsw]", m).forEach((el) => el.onclick = () => el.classList.toggle("on"));
    let dragKey = null;
    const order = $("#colOrder", m);
    order.ondragstart = (e) => { dragKey = e.target.dataset.col; e.dataTransfer.effectAllowed = "move"; };
    order.ondragover = (e) => e.preventDefault();
    order.ondrop = (e) => { e.preventDefault(); const tgt = e.target.closest("[data-col]"); if (!tgt || tgt.dataset.col === dragKey) return; const kids = [...order.children]; const from = kids.findIndex((k) => k.dataset.col === dragKey), to = kids.findIndex((k) => k.dataset.col === tgt.dataset.col); kids.splice(to, 0, kids.splice(from, 1)[0]); order.innerHTML = ""; kids.forEach((k) => order.appendChild(k)); };
    $("#colSave", m).onclick = async () => { const on = $$("[data-colsw].on", m).map((el) => el.dataset.colsw); const ordered = [...order.children].map((k) => k.dataset.col).filter((c) => c === "title" || on.includes(c)); on.forEach((c) => { if (!ordered.includes(c)) ordered.push(c); }); if (!ordered.includes("title")) ordered.unshift("title"); await api("/api/settings", "POST", { ui: { columns: ordered } }); applyColumns(); closeModal(); };
  }
  function tagDialog(s) {
    const all = new Set(); S.lib.sounds.forEach((x) => (x.tags || []).forEach((t) => all.add(t)));
    const cur = s ? (s.tags || []).join(", ") : "";
    const m = modal(`<div class="modal-h">${T("标签")}${s ? "：" + esc(s.title) : ""}<span class="x tb">✕</span></div><div class="modal-b"><div class="field"><label>${T("标签")}</label><div class="v"><input type="text" id="tgInp" value="${esc(cur)}" placeholder="${S.lang === "en" ? "comma separated" : "逗号分隔，例如：鼓掌, 搞笑, 梗"}"></div></div><div id="tgSuggest">${[...all].sort().map((t) => `<span class="tag" data-tg="${esc(t)}">${esc(t)}</span>`).join(" ")}</div></div><div class="modal-f"><button class="btn primary" id="tgSave">${S.lang === "en" ? "Save" : "保存"}</button></div>`, "sm");
    $("#tgSuggest", m).onclick = (e) => { const t = e.target.closest("[data-tg]"); if (!t) return; const inp = $("#tgInp", m); const parts = inp.value.split(",").map((x) => x.trim()).filter(Boolean); if (!parts.includes(t.dataset.tg)) parts.push(t.dataset.tg); inp.value = parts.join(", "); };
    $("#tgSave", m).onclick = async () => { const tags = $("#tgInp", m).value.split(",").map((x) => x.trim()).filter(Boolean); if (s) { await api(`/api/sounds/${s.id}`, "PATCH", { tags }); Object.assign(s, { tags }); renderTable(); } renderTagBar(); closeModal(); };
  }
  function soundPropsDialog(s) {
    const m = modal(`<div class="modal-h">${T("标签与属性…")}<span class="x tb">✕</span></div><div class="modal-b">
      <div class="field"><label>${T("标签")}</label><div class="v"><input type="text" id="ppTags" value="${esc((s.tags || []).join(", "))}" placeholder="逗号分隔"></div></div>
      <div class="field"><label>${S.lang === "en" ? "Volume override" : "单独音量"}</label><div class="v"><select id="ppVolUse"><option value="0" ${s.volume == null ? "selected" : ""}>${S.lang === "en" ? "Follow global" : "跟随全局"}</option><option value="1" ${s.volume != null ? "selected" : ""}>${S.lang === "en" ? "Custom" : "单独设置"}</option></select><input type="range" id="ppVol" min="0" max="150" value="${Math.round((s.volume ?? 1) * 100)}" ${s.volume == null ? "disabled" : ""}><span id="ppVolV">${Math.round((s.volume ?? 1) * 100)}%</span></div></div>
      <div class="field"><label>${S.lang === "en" ? "Output mode" : "输出模式"}</label><div class="v"><select id="ppMode"><option value="" ${!s.playMode ? "selected" : ""}>${S.lang === "en" ? "Follow global" : "跟随全局"}</option><option value="speakers" ${s.playMode === "speakers" ? "selected" : ""}>${S.lang === "en" ? "Speakers only" : "仅扬声器"}</option><option value="mic" ${s.playMode === "mic" ? "selected" : ""}>${S.lang === "en" ? "Mic only" : "仅麦克风"}</option><option value="both" ${s.playMode === "both" ? "selected" : ""}>${S.lang === "en" ? "Both" : "双路"}</option></select></div></div>
      <div class="field"><label>${S.lang === "en" ? "Voice trigger word (coming soon)" : "语音触发词（即将推出）"}</label><div class="v"><input type="text" id="ppVoice" value="${esc(s.voiceTrigger || "")}" placeholder="${S.lang === "en" ? "e.g. applause" : "例如：鼓掌"}"><span class="hint">${S.lang === "en" ? "Stored for future voice-trigger feature" : "已保存，语音触发功能将在后续版本启用"}</span></div></div>
      </div><div class="modal-f"><button class="btn primary" id="ppSave">${S.lang === "en" ? "Save" : "保存"}</button></div>`, "sm");
    $("#ppVolUse", m).onchange = (e) => { const on = e.target.value === "1"; $("#ppVol", m).disabled = !on; };
    $("#ppVol", m).oninput = (e) => { $("#ppVolV", m).textContent = e.target.value + "%"; };
    $("#ppSave", m).onclick = async () => { const patch = { tags: $("#ppTags", m).value.split(",").map((x) => x.trim()).filter(Boolean), playMode: $("#ppMode", m).value || null, voiceTrigger: $("#ppVoice", m).value.trim(), volume: $("#ppVolUse", m).value === "1" ? +$("#ppVol", m).value / 100 : null }; const r = await api(`/api/sounds/${s.id}`, "PATCH", patch); Object.assign(s, r); renderTable(); renderTagBar(); closeModal(); };
  }
  function catIds(cid) {
    const out = new Set([cid]);
    const walk = (list) => list.forEach((c) => { if (out.has(c.parentId)) { out.add(c.id); walk(list.filter((x) => x.parentId === c.id)); } });
    walk(S.lib.categories);
    return out;
  }

  function renderSidebar() {
    const L = S.lib; if (!L) return;
    const tree = L.categories;
    $("#cntAll").textContent = L.sounds.length;
    $("#cntFav").textContent = L.sounds.filter((s) => s.favorite).length;
    const box = $("#categoryTree");
    box.innerHTML = tree.map((c) => renderCat(c, 0)).join("") +
      `<div class="side-item" id="btnAddCat"><span class="ico">＋</span>新建分类</div>`;
    $$(".side-item[data-cat]", document).forEach((el) => el.classList.toggle("active", el.dataset.cat === (S.currentCat || "__all")));
    const fl = $("#folderList");
    fl.innerHTML = `<div class="side-title">文件夹库 <button class="mini" id="btnAddFolder" title="添加文件夹库">＋</button></div>` +
      (L.folders.length ? L.folders.map((f) => `<div class="side-item" data-folder="${f.id}" title="${esc(f.path)}"><span class="ico">📁</span><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(f.path.split(/[\\/]/).pop() || f.path)}</span><span class="cnt">${f.count ?? 0}</span></div>`).join("") : `<div class="note" style="padding:4px 10px">选择一个路径，自动识别其中的音视频并保持同步。</div>`);
  }
  function renderCat(c, depth) {
    const hk = c.hotkey ? `<span class="hk">${esc(hkLabel(c.hotkey))}</span>` : "";
    let h = `<div class="side-item ${depth ? "child" : ""}" data-cat="${c.id}"><span class="dot" style="--c:${esc(c.color || "#4f8cff")}"></span><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c.name)}</span>${hk}<span class="cnt">${c.count}</span></div>`;
    if (c.children?.length) h += c.children.map((s) => renderCat(s, depth + 1)).join("");
    return h;
  }

  function renderTable() {
    const list = currentList();
    applyColumns();
    const tb = $("#soundRows");
    tb.innerHTML = list.map((s, i) => rowHtml(s, i)).join("");
    $("#emptyState").style.display = list.length ? "none" : "flex";
    const total = list.reduce((a, s) => a + (s.durationMs || 0), 0);
    const videos = list.filter((s) => s.isVideo).length;
    $("#summary").textContent = `${list.length} ${S.lang === "en" ? "sounds" : "个"} · ${S.lang === "en" ? "total" : "总时长"} ${fmt(total)}${videos ? ` · ${S.lang === "en" ? "videos" : "视频"} ${videos}` : ""}`;
    refreshPlayingRow();
    renderMiniWaves();
    // 清掉已不存在的选中项并刷新批量操作栏
    const alive = new Set(S.lib.sounds.map((s) => s.id));
    S.selected.forEach((id) => { if (!alive.has(id)) S.selected.delete(id); });
    renderBatchBar();
  }
  function miniWaveSvg(s, peaks) {
    const n = peaks.length, w = 96, h = 22;
    if (!n) return "";
    let r = ""; const bw = w / n;
    for (let i = 0; i < n; i++) { const p = Math.max(0.06, peaks[i]); const bh = Math.max(1, p * h); r += `<rect x="${(i * bw).toFixed(2)}" y="${((h - bh) / 2).toFixed(2)}" width="${Math.max(0.8, bw - 0.6).toFixed(2)}" height="${bh.toFixed(2)}" rx="0.5"/>`; }
    return `<svg class="miniwave" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${r}</svg>`;
  }
  async function renderMiniWaves() {
    if (!(S.lib?.settings?.ui?.show_waveform)) return;
    for (const tr of $$("#soundRows tr")) {
      const s = S.lib.sounds.find((x) => x.id === tr.dataset.id); const cell = tr.querySelector("[data-wave]"); if (!s || !cell || cell.dataset.done || s.missing) continue;
      cell.dataset.done = "1";
      const key = s.path + "@" + (s.durationMs || 0);
      if (S.waveCache.has(key)) { cell.innerHTML = miniWaveSvg(s, S.waveCache.get(key)); continue; }
      api(`/api/sounds/${s.id}/waveform?points=48`).then((p) => { S.waveCache.set(key, p); if (document.contains(cell)) cell.innerHTML = miniWaveSvg(s, p); }).catch(() => {});
      if (S.waveCache.size > 3000) S.waveCache.clear();
    }
  }
  function rowHtml(s, i) {
    const hk = s.hotkey ? `<span class="hk" data-hk="${s.id}">${esc(hkLabel(s.hotkey))}</span>` : `<span class="hk" data-hk="${s.id}" style="opacity:.45">${T("设置")}</span>`;
    const folder = s.path.split(/[\\/]/).slice(-2, -1)[0] || "";
    const dur = s.durationMs ? `<span class="dur ${s.isVideo ? "video" : ""}" title="${s.isVideo ? (S.lang === "en" ? "Video (audio auto-extracted)" : "视频文件（自动提取音轨）") : "音频"}">${fmt(s.durationMs)}</span>` : `<span class="dur" style="opacity:.5">--:--</span>`;
    const tags = (s.tags || []).map((t) => `<span class="tag" data-tagjump="${esc(t)}" style="padding:0 6px;font-size:10px;line-height:15px">${esc(t)}</span>`).join("");
    const badges = `${s.volume != null ? `<span class="badge vol" title="${S.lang === "en" ? "Custom volume" : "单独音量"} ${Math.round(s.volume * 100)}%">${Math.round(s.volume * 100)}%</span>` : ""}${s.playMode ? `<span class="badge mode-${s.playMode}">${{ mic: "🎙", speakers: "🔊", both: "🎙🔊" }[s.playMode]}</span>` : ""}`;
    const added = s.addedAt ? new Date(s.addedAt).toLocaleDateString() : "";
    return `<tr data-id="${s.id}" class="${S.selected.has(s.id) ? "selected" : ""} ${s.missing ? "missing" : ""}">
      <td class="c-idx" data-col="idx">${i + 1}</td>
      <td class="c-name" data-col="title"><div class="name">${s.favorite ? '<span class="fav">★</span>' : ""}${s.isVideo ? '<span class="video">视频</span>' : ""}<span class="title" title="${esc(s.path)}">${esc(s.title)}</span>${badges}${s.missing ? '<span class="missing">文件丢失</span>' : ""}${tags}</div></td>
      <td class="c-wave" data-col="wave" data-wave style="width:100px"></td>
      <td class="c-dur" data-col="duration">${dur}</td>
      <td class="c-hotkey" data-col="hotkey">${hk}</td>
      <td class="c-count" data-col="playcount">${s.playCount || 0}</td>
      <td class="c-added" data-col="added" style="color:var(--fg-3);font-size:11px">${added}</td>
      <td class="c-path" data-col="path" title="${esc(s.path)}">${esc(folder)}</td></tr>`;
  }
  function updateRow(sound) {
    if (!sound) return loadLibrary();
    const tr = $(`tr[data-id="${sound.id}"]`);
    const list = currentList(); const i = list.findIndex((x) => x.id === sound.id);
    if (tr && i >= 0) tr.outerHTML = rowHtml(sound, i);
    else loadLibrary();
  }
  function refreshPlayingRow() {
    $$("tr.playing").forEach((r) => r.classList.remove("playing"));
    if (S.playingId) $(`tr[data-id="${S.playingId}"]`)?.classList.add("playing");
  }

  function renderHotbar() {
    const L = S.lib; if (!L) return;
    const pages = L.hotbar.pages || [[]];
    S.page = Math.min(S.page, pages.length - 1);
    $("#hotbarPages").innerHTML = pages.map((_, i) => `<button class="pg ${i === S.page ? "on" : ""}" data-pg="${i}">${i + 1}</button>`).join("");
    const byId = Object.fromEntries(L.sounds.map((s) => [s.id, s]));
    const grid = $("#hotbarGrid");
    const tiles = (pages[S.page] || []).filter((id) => byId[id]).map((id) => {
      const s = byId[id]; const color = L.hotbar.colors?.[id] || "#334155"; const hk = (L.hotbar.hotkeys || []).find((h) => h.soundId === id);
      return `<div class="tile" style="--tile:${esc(color)}" data-tile="${id}"><div class="t-name">${esc(s.title)}</div>${hk ? `<div class="t-hk">${esc(hkLabel(hk.hotkey))}</div>` : ""}</div>`;
    });
    grid.innerHTML = tiles.join("") + `<div class="tile add" id="tileAdd">＋ 拖入声音</div>`;
  }

  // ---------- 选择与播放 ----------
  function selectedSounds() { return [...S.selected].map((id) => S.lib.sounds.find((s) => s.id === id)).filter(Boolean); }
  async function play(s, mode) {
    if (!s) return;
    await api(`/api/sounds/${s.id}/play`, "POST", mode ? { mode } : {});
  }
  function selectRow(tr, ev) {
    const id = tr.dataset.id;
    if (!ev.ctrlKey && !ev.shiftKey) S.selected.clear();
    S.selected.add(id);
    $$("tr.selected").forEach((r) => r.classList.remove("selected"));
    S.selected.forEach((i) => $(`tr[data-id="${i}"]`)?.classList.add("selected"));
    renderBatchBar();
    api("/api/select", "POST", { soundId: id }).catch(() => {});
  }

  // ---------- 行内改名 ----------
  function startRename(tr) {
    const id = tr.dataset.id; const s = S.lib.sounds.find((x) => x.id === id); if (!s) return;
    const span = tr.querySelector(".title"); if (!span) return;
    const inp = document.createElement("input"); inp.value = s.title; inp.maxLength = 120;
    span.replaceWith(inp); inp.focus(); inp.select();
    const done = async (save) => {
      const v = inp.value.trim();
      if (save && v && v !== s.title) {
        try { await api(`/api/sounds/${id}`, "PATCH", { title: v, syncFile: true }); toast("已重命名并同步到源文件", v, "ok"); }
        catch (e) { toast("重命名失败", e.message, "err"); }
      }
      loadLibrary();
    };
    inp.onkeydown = (e) => { if (e.key === "Enter") done(true); else if (e.key === "Escape") done(false); e.stopPropagation(); };
    inp.onblur = () => done(true);
    inp.onclick = (e) => e.stopPropagation();
  }

  // ---------- 右键菜单 ----------
  function showCtx(x, y, items) {
    const c = $("#ctx");
    c.innerHTML = items.filter(Boolean).map((it, i) => it.sep ? `<div class="sep"></div>` : `<div class="ci ${it.danger ? "danger" : ""}" data-i="${i}">${esc(it.label)}${it.key ? `<span class="k">${esc(it.key)}</span>` : ""}</div>`).join("");
    c.classList.add("show");
    const r = c.getBoundingClientRect();
    c.style.left = Math.min(x, innerWidth - r.width - 8) + "px";
    c.style.top = Math.min(y, innerHeight - r.height - 8) + "px";
    $$(".ci", c).forEach((el) => el.onclick = () => { hideCtx(); const it = items[+el.dataset.i]; it.action?.(); });
  }
  function hideCtx() { $("#ctx").classList.remove("show"); }
  document.addEventListener("click", hideCtx);
  document.addEventListener("contextmenu", (e) => e.preventDefault());

  function soundCtx(e, s) {
    const inHotbar = (S.lib.hotbar.pages || []).some((p) => p.includes(s.id));
    // 多选状态下右键：对「选中的这一批」操作（右键的行若不在选中集合里，则只操作它自己）
    const multi = S.selected.has(s.id) && batchIds().length > 1 ? batchIds() : null;
    const batch = multi ? [
      { label: `── 对选中的 ${multi.length} 项 ──`, action: () => {} },
      { label: "批量：加入队列", action: () => Promise.all(multi.map((id) => api(`/api/sounds/${id}/queue`, "POST", {}))).then(() => { S.drawer = true; $("#queueDrawer").classList.add("show"); renderDrawer(); }) },
      { label: "批量：收藏", action: () => Promise.all(multi.map((id) => api(`/api/sounds/${id}`, "PATCH", { favorite: true }))).then(loadLibrary) },
      { label: "批量：移到分类…", action: () => moveDialog(multi) },
      { label: `批量：从列表移除（${multi.length} 个）`, danger: true, action: () => removeSounds(multi, false) },
      { label: `批量：移除并回收站文件（${multi.length} 个）`, danger: true, action: () => removeSounds(multi, true) },
      { sep: true },
    ] : [];
    showCtx(e.clientX, e.clientY, [...batch,
      { label: "播放（扬声器 + 麦克风）", key: "Enter", action: () => play(s, "both") },
      { label: "仅扬声器播放", action: () => play(s, "speakers") },
      { label: "仅麦克风播放", action: () => play(s, "mic") },
      { sep: true },
      { label: s.favorite ? "取消收藏" : "收藏", key: "Ctrl+D", action: () => api(`/api/sounds/${s.id}`, "PATCH", { favorite: !s.favorite }) },
      { label: "重命名（同步源文件）", key: "F2", action: () => startRename($(`tr[data-id="${s.id}"]`)) },
      { label: "设置热键…", key: "Ctrl+H", action: () => hotkeyDialog(s) },
      { label: "清除热键", action: s.hotkey ? () => api(`/api/sounds/${s.id}`, "PATCH", { hotkey: null }) : null },
      { sep: true },
      { label: inHotbar ? T("从热栏移除") : T("添加到热栏"), action: () => hotbarToggle(s.id, !inHotbar) },
      { label: T("下一首播放"), action: () => api(`/api/sounds/${s.id}/queue`, "POST", { next: true }).then(renderDrawer) },
      { label: T("加入队列"), action: () => api(`/api/sounds/${s.id}/queue`, "POST", {}).then(renderDrawer) },
      { label: T("试听前 3 秒"), key: "Ctrl+悬停", action: () => previewSound(s) },
      { sep: true },
      { label: T("标签与属性…"), key: "Ctrl+I", action: () => soundPropsDialog(s) },
      { label: T("切片到编辑器"), action: () => editorDialog(s) },
      { label: "在资源管理器中显示", key: "Ctrl+E", action: () => api(`/api/sounds/${s.id}/reveal`, "POST", {}) },
      { label: "编辑（裁剪 / 淡入淡出 / 归一化）", key: "Ctrl+O", action: () => editorDialog(s) },
      { sep: true },
      { label: "从列表移除", key: "Del", danger: true, action: () => removeSounds([s.id], false) },
      { label: "移除并把文件放入回收站", key: "Shift+Del", danger: true, action: () => removeSounds([s.id], true) },
    ].map((it) => it && it.label ? { ...it, label: T(it.label) } : it));
  }

  // ---------- 悬停试听（按住 Ctrl） ----------
  let previewCtrl = false;
  function previewSound(s) {
    if (!s || s.missing) return;
    if (S.preview === s.id) return;
    S.preview = s.id;
    $$("tr.previewing").forEach((r) => r.classList.remove("previewing"));
    $(`tr[data-id="${s.id}"]`)?.classList.add("previewing");
    api(`/api/sounds/${s.id}/preview`, "POST", { seconds: 3 }).catch(() => {});
  }
  function stopPreview() {
    if (!S.preview) return;
    S.preview = null;
    $$("tr.previewing").forEach((r) => r.classList.remove("previewing"));
    api("/api/preview/stop", "POST", {}).catch(() => {});
  }

  // ---------- 播放队列 / 任务流抽屉 ----------
  async function renderDrawer() {
    if (!S.drawer) return;
    const body = $("#qdBody");
    const q = S.state?.queue || [];
    const wf = S.state?.workflow;
    let wfs = [];
    try { wfs = await api("/api/workflows"); } catch { }
    const runningId = wf?.id;
    body.innerHTML = `
      <div class="section">${T("播放队列")} <span class="hint">(${q.length})</span></div>
      ${q.length ? q.map((s, i) => `<div class="q-item"><span class="hint">${i + 1}</span><span class="t" title="${esc(s.path || "")}">${esc(s.title)}</span><button class="mini" data-qup="${s.id}">↑</button><button class="mini" data-qdown="${s.id}">↓</button><button class="mini" data-qrm="${s.id}">✕</button></div>`).join("") : `<div class="note">${T("暂无队列")} · ${S.lang === "en" ? "Right-click a sound → Play next" : "右键声音 → 下一首播放 / 加入队列"}</div>`}
      ${q.length ? `<button class="btn" id="qSaveAsWf">${S.lang === "en" ? "Save queue as workflow" : "把队列存为任务流"}</button>` : ""}
      <div class="section">${T("任务流")} <button class="mini" id="wfNew">＋</button></div>
      <div class="note">${S.lang === "en" ? "Steps play in order; after each step waits its delay before the next." : "按顺序播放每一步；每步播完后等待「间隔」再进行下一步，可整体重复。"}</div>
      ${wfs.length ? wfs.map((w) => `<div class="wf-card ${runningId === w.id ? "wf-running" : ""}"><div class="name">${esc(w.name)}</div><div class="steps">${(w.steps || []).map((st, i) => { const s = S.lib.sounds.find((x) => x.id === st.soundId); const c = S.lib.categories.find((x) => x.id === st.categoryId); const en = S.lang === "en"; const lbl = { sound: s ? s.title : "?", random: c ? (en ? "Random in " : "随机：") + c.name : en ? "Random (library)" : "全库随机", delay: en ? "Wait" : "等待", stop_all: en ? "Stop & clear" : "停止并清空", mode: (en ? "Mode → " : "模式 → ") + ({ both: en ? "Both" : "双路", speakers: en ? "Speakers" : "扬声器", mic: en ? "Mic" : "麦克风" }[st.mode] || st.mode), volume: `${st.target === "mic" ? (en ? "Mic" : "麦克风") : (en ? "Speakers" : "扬声器")} ${Math.round((st.volume ?? 1) * 100)}%` }[st.type || "sound"] || st.type; return `${i + 1}. ${esc(lbl)} → ${en ? "wait " : "等 "}${((st.delayMs || 0) / 1000).toFixed(1)}s`; }).join("<br>")}${w.repeat ? `<br>${S.lang === "en" ? "Repeat" : "重复"} ×${w.repeat}` : ""}</div>
        ${runningId === w.id ? `<div class="progress"><i style="width:${wf.total ? ((wf.step + 1) / wf.total * 100) : 0}%"></i></div><button class="btn danger" id="wfStop">${S.lang === "en" ? "Stop" : "停止"}</button>` : `<button class="btn primary" data-wfrun="${w.id}">▶ ${S.lang === "en" ? "Run" : "运行"}</button> <button class="btn" data-wfed="${w.id}">${S.lang === "en" ? "Edit" : "编辑"}</button> <button class="btn ghost" data-wfdel="${w.id}">🗑</button>`}</div>`).join("") : `<div class="note">${S.lang === "en" ? "No workflows yet." : "还没有任务流。"}</div>`}
      ${wf?.delayUntil ? `<div class="hint">${S.lang === "en" ? "Waiting" : "等待中"}…</div>` : ""}`;
    body.onclick = async (e) => {
      const up = e.target.closest("[data-qup]"), down = e.target.closest("[data-qdown]"), rm = e.target.closest("[data-qrm]");
      if (up && S.state.queue.length) { const q = S.state.queue.map((x) => x.id); const i = q.indexOf(up.dataset.qup); if (i > 0) { [q[i - 1], q[i]] = [q[i], q[i - 1]]; await api("/api/queue/clear", "POST", {}); for (const id of q) await api(`/api/sounds/${id}/queue`, "POST", {}); } }
      else if (down && S.state.queue.length) { const q = S.state.queue.map((x) => x.id); const i = q.indexOf(down.dataset.qdown); if (i >= 0 && i < q.length - 1) { [q[i + 1], q[i]] = [q[i], q[i + 1]]; await api("/api/queue/clear", "POST", {}); for (const id of q) await api(`/api/sounds/${id}/queue`, "POST", {}); } }
      else if (rm) await api(`/api/queue/${rm.dataset.qrm}`, "DELETE");
      else if (e.target.id === "wfNew") return workflowDialog(null);
      else if (e.target.id === "qSaveAsWf") return workflowDialog({ name: S.lang === "en" ? "Queue " + new Date().toLocaleTimeString() : "队列 " + new Date().toLocaleTimeString(), steps: (S.state.queue || []).map((x) => ({ soundId: x.id, delayMs: 0 })) });
      else if (e.target.id === "wfStop") await api("/api/workflows/stop", "POST", {});
      else if (e.target.closest("[data-wfrun]")) await api(`/api/workflows/${e.target.closest("[data-wfrun]").dataset.wfrun}/run`, "POST", {}).catch((err) => toast(S.lang === "en" ? "Cannot run" : "无法运行", err.message, "err"));
      else if (e.target.closest("[data-wfed]")) return workflowDialog(wfs.find((w) => w.id === e.target.closest("[data-wfed]").dataset.wfed));
      else if (e.target.closest("[data-wfdel]")) { if (confirm(S.lang === "en" ? "Delete workflow?" : "删除任务流？")) await api(`/api/workflows/${e.target.closest("[data-wfdel]").dataset.wfdel}`, "DELETE"); }
      else return;
      renderDrawer();
    };
  }
  async function workflowDialog(wf) {
    const steps = (wf?.steps || []).map((st) => ({ ...st }));
    const options = (sel) => S.lib.sounds.map((s) => `<option value="${s.id}" ${sel === s.id ? "selected" : ""}>${esc(s.title)}</option>`).join("");
    const en = S.lang === "en";
    const STEP_TYPES = [["sound", en ? "Play sound" : "播放声音"], ["random", en ? "Random" : "随机播放"], ["delay", en ? "Wait" : "等待"], ["stop_all", en ? "Stop & clear queue" : "停止并清空队列"], ["mode", en ? "Set play mode" : "切换播放模式"], ["volume", en ? "Set volume" : "调节音量"]];
    const MODES = [["both", en ? "Both" : "双路"], ["speakers", en ? "Speakers" : "扬声器"], ["mic", en ? "Mic" : "麦克风"]];
    const stepBody = (st) => {
      const t = st.type || "sound";
      if (t === "sound") return `<select class="st-sound" style="flex:1">${options(st.soundId)}</select>`;
      if (t === "random") return `<select class="st-cat" style="flex:1"><option value="">${en ? "Whole library" : "全库随机"}</option>${S.lib.categories.map((c) => `<option value="${c.id}" ${st.categoryId === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select>`;
      if (t === "mode") return `<select class="st-mode">${MODES.map(([k, n]) => `<option value="${k}" ${st.mode === k ? "selected" : ""}>${n}</option>`).join("")}</select>`;
      if (t === "volume") return `<select class="st-target"><option value="speakers" ${st.target !== "mic" ? "selected" : ""}>${en ? "Speakers" : "扬声器"}</option><option value="mic" ${st.target === "mic" ? "selected" : ""}>${en ? "Mic" : "麦克风"}</option></select><input type="number" class="st-vol" min="0" max="100" step="5" value="${Math.round((st.volume ?? 1) * 100)}" style="width:64px;height:28px"> %`;
      return `<span class="hint">${t === "delay" ? (en ? "Just wait" : "纯等待") : (en ? "Stop current playback and clear the queue" : "停止当前播放并清空队列")}</span>`;
    };
    const stepHtml = (st, i) => `<div class="q-item" data-step="${i}"><span class="hint">${i + 1}</span><select class="st-type" style="width:118px">${STEP_TYPES.map(([k, n]) => `<option value="${k}" ${(st.type || "sound") === k ? "selected" : ""}>${n}</option>`).join("")}</select>${stepBody(st)}<span class="hint">${en ? "then wait" : "然后等"}</span><input type="number" class="st-delay" min="0" step="100" value="${st.delayMs || 0}" style="width:80px;height:28px"> ms<button class="mini st-up">↑</button><button class="mini st-down">↓</button><button class="mini st-rm">✕</button></div>`;
    const m = modal(`<div class="modal-h">${T("任务流")}${wf ? "：" + esc(wf.name) : ""}<span class="x tb">✕</span></div><div class="modal-b">
      <div class="field"><label>${S.lang === "en" ? "Name" : "名称"}</label><div class="v"><input type="text" id="wfName" value="${esc(wf?.name || (S.lang === "en" ? "New workflow" : "新任务流"))}"></div></div>
      <div id="wfSteps">${steps.map(stepHtml).join("")}</div>
      <button class="btn" id="wfAdd">＋ ${S.lang === "en" ? "Add step" : "添加步骤"}</button>
      <div class="field"><label>${S.lang === "en" ? "Repeat extra" : "额外重复次数"}</label><div class="v"><input type="number" id="wfRepeat" min="0" max="50" value="${wf?.repeat || 0}" style="width:90px"><span class="hint">${S.lang === "en" ? "0 = run once" : "0 = 只跑一遍"}</span></div></div>
      <div class="note">${S.lang === "en" ? "Example: applause (wait 2s) → cheer. Great for timing jokes or BGM sequences." : "示例：鼓掌（等 2 秒）→ 欢呼。适合连播梗、串场 BGM、定时提醒。"}</div></div>
      <div class="modal-f">${wf ? `<button class="btn danger" id="wfDel">${S.lang === "en" ? "Delete" : "删除"}</button>` : ""}<button class="btn primary" id="wfSave">${S.lang === "en" ? "Save" : "保存"}</button>${!wf ? `<button class="btn primary" id="wfSaveRun">${S.lang === "en" ? "Save & run" : "保存并运行"}</button>` : ""}</div>`, "lg");
    const collect = () => ({ id: wf?.id, name: $("#wfName", m).value.trim() || "任务流", repeat: +$("#wfRepeat", m).value || 0, steps: $$("[data-step]", m).map((el) => { const t = $(".st-type", el).value; const base = { type: t, delayMs: +$(".st-delay", el).value || 0 }; if (t === "sound") return { ...base, soundId: $(".st-sound", el).value }; if (t === "random") return { ...base, categoryId: $(".st-cat", el).value || undefined }; if (t === "mode") return { ...base, mode: $(".st-mode", el).value }; if (t === "volume") return { ...base, target: $(".st-target", el).value, volume: (+$(".st-vol", el).value || 0) / 100 }; return base; }) });
    $("#wfAdd", m).onclick = () => { $("#wfSteps", m).insertAdjacentHTML("beforeend", stepHtml({ type: "sound", soundId: S.lib.sounds[0]?.id, delayMs: 0 }, $$("[data-step]", m).length)); };
    $("#wfSteps", m).onclick = (e) => { const row = e.target.closest("[data-step]"); if (!row) return; const rows = $$("[data-step]", m); const i = rows.indexOf(row); if (e.target.classList.contains("st-rm")) row.remove(); else if (e.target.classList.contains("st-up") && i > 0) $("#wfSteps", m).insertBefore(row, rows[i - 1]); else if (e.target.classList.contains("st-down") && i < rows.length - 1) $("#wfSteps", m).insertBefore(rows[i + 1], row); };
    $("#wfSteps", m).onchange = (e) => { if (!e.target.classList.contains("st-type")) return; const row = e.target.closest("[data-step]"); const i = $$("[data-step]", m).indexOf(row); const st = collect().steps[i]; row.outerHTML = stepHtml(st, i); };
    $("#wfSave", m).onclick = async () => { try { await api("/api/workflows", "POST", collect()); toast(S.lang === "en" ? "Saved" : "已保存", "", "ok"); closeModal(); renderDrawer(); } catch (err) { toast(S.lang === "en" ? "Save failed" : "保存失败", err.message, "err"); } };
    const run = $("#wfSaveRun", m); if (run) run.onclick = async () => { try { const w = await api("/api/workflows", "POST", collect()); await api(`/api/workflows/${w.id}/run`, "POST", {}); closeModal(); renderDrawer(); } catch (err) { toast(S.lang === "en" ? "Failed" : "失败", err.message, "err"); } };
    const del = $("#wfDel", m); if (del) del.onclick = async () => { await api(`/api/workflows/${wf.id}`, "DELETE"); closeModal(); renderDrawer(); };
  }

  // ---------- 统计面板 ----------
  async function statsDialog() {
    const st = await api("/api/stats");
    const maxCat = Math.max(1, ...st.byCategory.map((x) => x.count));
    const maxDay = Math.max(1, ...st.recentDays.map((x) => x.count));
    const m = modal(`<div class="modal-h">${T("统计")}<span class="x tb">✕</span></div><div class="modal-b">
      <div class="stat-grid"><div class="stat-kpi"><b>${st.total}</b><span>${S.lang === "en" ? "sounds" : "个声音"}</span></div><div class="stat-kpi"><b>${st.totalPlays}</b><span>${S.lang === "en" ? "total plays" : "总播放"}</span></div><div class="stat-kpi"><b>${st.unused.length}</b><span>${S.lang === "en" ? "never played" : "从未播放"}</span></div></div>
      <div class="section">${S.lang === "en" ? "Last 14 days" : "最近 14 天"}</div>
      <div class="bars">${st.recentDays.map((d) => `<div class="b" title="${d.day}: ${d.count}"><i style="height:${Math.round(d.count / maxDay * 100)}%"></i><span>${d.day}</span></div>`).join("")}</div>
      <div class="section">${S.lang === "en" ? "By category" : "按分类"}</div>
      ${st.byCategory.map((c) => `<div class="hbar"><span class="n" title="${esc(c.name)}">${esc(c.name)}</span><div class="bar"><i style="width:${Math.round(c.count / maxCat * 100)}%"></i></div><span class="c">${c.count}</span></div>`).join("") || `<div class="note">${S.lang === "en" ? "No data" : "暂无"}</div>`}
      <div class="section">${S.lang === "en" ? "By trigger (recent 500 plays)" : "按触发方式（最近 500 次播放）"}</div>
      ${(st.byTrigger || []).length ? st.byTrigger.map((t) => `<div class="hbar"><span class="n">${esc(S.lang === "en" ? ({ ui: "UI", hotkey: "Hotkey", remote: "Remote", workflow: "Workflow", preview: "Preview" }[t.key] || t.key) : t.name)}</span><div class="bar"><i style="width:${Math.round(t.count / Math.max(1, st.byTrigger[0].count) * 100)}%"></i></div><span class="c">${t.count}</span></div>`).join("") : `<div class="note">${S.lang === "en" ? "No data yet" : "暂无（更新后开始记录）"}</div>`}
      <div class="section">${S.lang === "en" ? "Most played" : "最常播放"}</div>
      ${st.top.filter((x) => x.count).map((x, i) => `<div class="hbar"><span class="n">${i + 1}. ${esc(x.title)}</span><div class="bar"><i style="width:${Math.round(x.count / Math.max(1, st.top[0]?.count || 1) * 100)}%"></i></div><span class="c">${x.count}</span></div>`).join("")}
      <div class="section">${S.lang === "en" ? "Never played (cleanup candidates)" : "从未播放（清理候选）"}</div>
      ${st.unused.map((x) => `<div class="hbar"><span class="n">${esc(x.title)}</span><button class="btn ghost" data-unrm="${x.id}" style="height:24px;padding:0 8px">${S.lang === "en" ? "Remove" : "移除"}</button></div>`).join("") || `<div class="note">${S.lang === "en" ? "None" : "没有"}</div>`}
      </div>`, "lg");
    m.onclick = async (e) => { const b = e.target.closest("[data-unrm]"); if (b) { await api(`/api/sounds/${b.dataset.unrm}`, "DELETE"); toast(S.lang === "en" ? "Removed" : "已移除"); statsDialog(); } };
  }

  // ---------- 音效库市场（Freesound） ----------
  async function marketDialog() {
    const key = S.lib.settings.market?.freesound_key || "";
    const m = modal(`<div class="modal-h">Freesound ${S.lang === "en" ? "library" : "音效库"}<span class="x tb">✕</span></div><div class="modal-b">
      <div class="field"><label>API Key</label><div class="v"><input type="text" id="mkKey" value="${esc(key)}" placeholder="${S.lang === "en" ? "Free key from freesound.org/apiv2/apply" : "在 freesound.org/apiv2/apply 免费申请"}"><button class="btn" id="mkSaveKey">${S.lang === "en" ? "Save" : "保存"}</button></div></div>
      <div class="field"><label>${S.lang === "en" ? "Search" : "搜索"}</label><div class="v"><input type="text" id="mkQ" placeholder="${S.lang === "en" ? "e.g. applause, laugh, ding" : "例如：applause, laugh, ding"}" value="applause"><button class="btn primary" id="mkGo">${S.lang === "en" ? "Search" : "搜索"}</button></div></div>
      <div id="mkResults"><div class="note">${S.lang === "en" ? "Downloads go to your recordings folder and are added to the library. Preview MP3 (128k) from Freesound." : "下载的音效保存到录音目录并自动加入库（Freesound 预览 MP3 128k，CC 授权，请遵守各音效许可）。"}</div></div></div>`, "lg");
    $("#mkSaveKey", m).onclick = () => api("/api/settings", "POST", { market: { freesound_key: $("#mkKey", m).value.trim() } }).then(() => { S.lib.settings.market = { freesound_key: $("#mkKey", m).value.trim() }; toast(S.lang === "en" ? "Saved" : "已保存"); });
    $("#mkGo", m).onclick = async () => {
      const box = $("#mkResults", m); box.innerHTML = `<div class="note">${S.lang === "en" ? "Searching…" : "搜索中…"}</div>`;
      try {
        const r = await api(`/api/market/search?q=${encodeURIComponent($("#mkQ", m).value)}`);
        box.innerHTML = r.results.map((x) => `<div class="q-item"><span class="t">${esc(x.name)} <span class="hint">${esc(x.user)} · ${x.duration}s · ${esc(x.license)}</span></span><button class="btn" data-mkprev="${esc(x.preview)}">▶</button><button class="btn primary" data-mkdl="${x.id}" data-name="${esc(x.name)}">⇩</button></div>`).join("") || `<div class="note">${S.lang === "en" ? "No results" : "没有结果"}</div>`;
      } catch (e) { box.innerHTML = `<div class="note" style="color:var(--danger)">${esc(e.message)}</div>`; }
    };
    let cur = null;
    m.onclick = async (e) => {
      const p = e.target.closest("[data-mkprev]"); if (p) { cur?.pause(); cur = new Audio(p.dataset.mkprev); cur.volume = 0.5; cur.play(); return; }
      const d = e.target.closest("[data-mkdl]"); if (d) { d.disabled = true; d.textContent = "…"; try { const r = await api("/api/market/download", "POST", { id: d.dataset.mkdl, name: d.dataset.name }); toast(S.lang === "en" ? "Added" : "已加入库", r.title, "ok"); d.textContent = "✓"; } catch (err) { toast(S.lang === "en" ? "Download failed" : "下载失败", err.message, "err"); d.disabled = false; d.textContent = "⇩"; } }
    };
    if (key) $("#mkGo", m).click();
  }

  // ---------- 首次使用向导 ----------
  async function wizard() {
    const st = S.lib.settings;
    const dev = await api("/api/devices").catch(() => ({ devices: [], mic: null }));
    const recs = await api("/api/record-devices").catch(() => []);
    const themes = [["dark", "linear-gradient(135deg,#0f1117,#1b2030)"], ["light", "linear-gradient(135deg,#f4f6fb,#dbe7ff)"], ["sakura", "linear-gradient(135deg,#fff0f4,#f08fb0)"], ["cyber", "linear-gradient(135deg,#070b14,#00d4ff)"], ["ocean", "linear-gradient(135deg,#eef6f9,#17b0a3)"]];
    const en = S.lang === "en";
    const m = modal(`<div class="modal-h">${en ? "Welcome to SoundDeck" : "欢迎使用 SoundDeck"}<span class="x tb">✕</span></div><div class="modal-b">
      <div class="wizard-dots">${[1, 2, 3, 4, 5].map((i) => `<i data-dot="${i}" class="${i === 1 ? "on" : ""}"></i>`).join("")}</div>
      <div class="wizard-step on" data-ws="1"><div class="section">${en ? "1 · Theme & language" : "1 · 主题与语言"}</div><div class="theme-swatches">${themes.map(([k, g]) => `<div class="swatch ${st.theme === k ? "on" : ""}" data-theme-pick="${k}" style="background:${g}" title="${k}"></div>`).join("")}</div><div class="field" style="margin-top:12px"><label>${en ? "Language" : "语言"}</label><div class="v"><select id="wzLang"><option value="zh" ${S.lang === "zh" ? "selected" : ""}>中文</option><option value="en" ${S.lang === "en" ? "selected" : ""}>English</option></select></div></div></div>
      <div class="wizard-step" data-ws="2"><div class="section">${en ? "2 · Virtual microphone (so others hear your sounds)" : "2 · 虚拟麦克风（让对方听到音效）"}</div>
        <div class="note">${dev.mic ? (en ? `Detected: <b>${esc(dev.mic)}</b> ✓` : `已检测到：<b>${esc(dev.mic)}</b> ✓`) : (en ? "Not detected. Install the free VB-Audio Virtual Cable, then select CABLE Input here." : "未检测到虚拟声卡。请安装免费的 VB-Audio Virtual Cable（安装后无需重启），然后在这里选择 CABLE Input。")}</div>
        <div class="field"><label>${en ? "Mic output" : "虚拟麦输出"}</label><div class="v"><select id="wzMic"><option value="">${en ? "Auto detect" : "自动识别"}</option>${dev.devices.map((d) => `<option value="${esc(d.id)}" ${st.mic_device === d.id ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select>${!dev.mic ? `<button class="btn" id="wzVb">${en ? "Open VB-Cable page" : "打开 VB-Cable 页面"}</button>` : ""}</div></div>
        <div class="field"><label>${en ? "Test" : "测试"}</label><div class="v"><button class="btn" id="wzTestMic">🎙 ${en ? "Play test sound to mic" : "向麦克风播放测试音"}</button><span class="hint">${en ? "In your voice app choose 'CABLE Output' as microphone, then play" : "在语音软件里把麦克风设为「CABLE Output」后再点测试"}</span></div></div></div>
      <div class="wizard-step" data-ws="3"><div class="section">${en ? "3 · Add your first folder" : "3 · 添加第一个文件夹"}</div><div class="note">${en ? "Pick a folder of mp3/wav/mp4… SoundDeck indexes it and keeps it in sync automatically." : "选择一个装满 mp3 / wav / mp4 的文件夹，自动识别全部音视频并保持同步（增删改名实时反映）。"}</div><button class="btn primary" id="wzFolder">📂 ${en ? "Choose folder" : "选择文件夹"}</button> <button class="btn" id="wzFiles">＋ ${en ? "Add files" : "添加文件"}</button></div>
      <div class="wizard-step" data-ws="4"><div class="section">${en ? "4 · Set your first hotkey" : "4 · 设置第一个热键"}</div><div class="note">${en ? "Works in any game or app, even fullscreen." : "在任何游戏 / 程序中全局生效，全屏也可用。"}</div><div class="field"><label>${en ? "Sound" : "声音"}</label><div class="v"><select id="wzSound">${S.lib.sounds.slice(0, 200).map((s) => `<option value="${s.id}">${esc(s.title)}</option>`).join("")}</select></div></div><div class="field"><label>${en ? "Hotkey" : "热键"}</label><div class="v"><span class="hk" id="wzHk" style="padding:4px 10px;border:1px solid var(--line-2);border-radius:6px">${en ? "Not set" : "未设置"}</span><button class="btn" id="wzCap">${en ? "Record" : "录制"}</button></div></div></div>
      <div class="wizard-step" data-ws="5"><div class="section">${en ? "5 · All set" : "5 · 一切就绪"}</div><div class="note">${en ? "Tips: hold Ctrl and hover a row to preview · right-click a sound for queue/tags/slice · the ☰ button opens the queue & workflow panel · 📊 shows play statistics." : "小贴士：按住 Ctrl 悬停可试听 · 右键声音可「下一首播放 / 标签 / 切片」· ☰ 打开队列与任务流 · 📊 查看播放统计 · ▮▮ 开关悬浮窗。"}</div></div>
      </div><div class="modal-f"><button class="btn" id="wzSkip">${en ? "Skip" : "跳过"}</button><button class="btn primary" id="wzNext">${en ? "Next" : "下一步"}</button></div>`, "lg");
    let step = 1, hk = null;
    const show = (n) => { step = n; $$("[data-ws]", m).forEach((el) => el.classList.toggle("on", +el.dataset.ws === n)); $$("[data-dot]", m).forEach((el) => el.classList.toggle("on", +el.dataset.dot <= n)); $("#wzNext", m).textContent = n === 5 ? (en ? "Finish" : "完成") : (en ? "Next" : "下一步"); };
    const save = async (patch) => { await api("/api/settings", "POST", patch); Object.assign(S.lib.settings, patch); };
    m.addEventListener("click", (e) => { const t = e.target.closest("[data-theme-pick]"); if (t) { $$("[data-theme-pick]", m).forEach((x) => x.classList.remove("on")); t.classList.add("on"); applyTheme(t.dataset.themePick); save({ theme: t.dataset.themePick }); } });
    $("#wzLang", m).onchange = (e) => { save({ language: e.target.value }); location.reload(); };
    $("#wzVb", m) && ($("#wzVb", m).onclick = () => window.pywebview?.api?.open_url ? window.pywebview.api.open_url("https://vb-audio.com/Cable/") : window.open("https://vb-audio.com/Cable/", "_blank"));
    $("#wzMic", m).onchange = (e) => save({ mic_device: e.target.value || null });
    $("#wzTestMic", m).onclick = () => { const s = S.lib.sounds[0]; if (s) api(`/api/sounds/${s.id}/play`, "POST", { mode: "mic" }); };
    $("#wzFolder", m).onclick = () => folderDialog();
    $("#wzFiles", m).onclick = async () => { const files = await pickFiles(); if (files?.length) await api("/api/sounds", "POST", { paths: files }); loadLibrary(); };
    $("#wzCap", m).onclick = async () => { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { hk = r.hotkey; $("#wzHk", m).textContent = r.label; } };
    $("#wzSkip", m).onclick = async () => { await save({ ui: { wizard_done: true } }); closeModal(); };
    $("#wzNext", m).onclick = async () => {
      if (step === 4 && hk) { const sid = $("#wzSound", m).value; await api(`/api/sounds/${sid}`, "PATCH", { hotkey: hk }); }
      if (step === 5) { await save({ ui: { wizard_done: true } }); closeModal(); loadLibrary(); return; }
      show(step + 1);
    };
  }
  async function removeSounds(ids, deleteFile) {
    ids = [...new Set(ids)];
    if (!ids.length) return;
    if (!confirm(deleteFile ? `移除 ${ids.length} 个声音并把源文件放入回收站？` : `从列表移除 ${ids.length} 个声音？（源文件保留）`)) return;
    try {
      const r = await api("/api/sounds", "DELETE", { ids, delete_file: !!deleteFile });
      S.selected.clear(); renderBatchBar();
      toast("已移除", `${(r.removed || ids).length} 个`, "ok");
    } catch (e) { toast("移除失败", e.message, "err"); }
  }
  // ---------- 批量操作（Ctrl/Shift 多选后出现操作栏；右键菜单同样支持） ----------
  function batchIds() { return [...S.selected].filter((id) => S.lib?.sounds.some((s) => s.id === id)); }
  async function batchPatch(patch, label) {
    const ids = batchIds(); if (!ids.length) return;
    for (const id of ids) await api(`/api/sounds/${id}`, "PATCH", patch);
    toast(label || "已更新", `${ids.length} 个`, "ok");
  }
  async function batchMove(cid) {
    const ids = batchIds(); if (!ids.length) return;
    for (const id of ids) await api(`/api/sounds/${id}`, "PATCH", { categoryId: cid });
    S.selected.clear(); loadLibrary(); renderBatchBar();
    toast("已移动", `${ids.length} 个 → ${(S.lib.categories.find((c) => c.id === cid) || {}).name || ""}`, "ok");
  }
  function moveDialog(ids) {
    const cats = S.lib.categories || [];
    const m = modal(`<div class="modal-h">移动 ${ids.length} 个声音到分类<span class="x tb">✕</span></div><div class="modal-b">
      <div class="field"><label>目标分类</label><div class="v"><select class="select" id="mvCat" style="width:100%">${cats.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("")}</select></div></div>
      </div><div class="modal-f"><button class="btn" id="mvCancel">取消</button><button class="btn primary" id="mvOk">移动</button></div>`);
    $("#mvCancel", m).onclick = closeModal;
    $("#mvOk", m).onclick = () => { const v = $("#mvCat", m).value; closeModal(); batchMove(v); };
  }
  function renderBatchBar() {
    const bar = $("#batchBar"); if (!bar) return;
    const ids = batchIds();
    if (ids.length < 2) { bar.classList.remove("show"); return; }
    const cats = (S.lib?.categories || []).filter((c) => c.id !== "default" || true);
    bar.innerHTML = `<span>已选 <b>${ids.length}</b> 项</span>
      <select class="select" id="bbCat" title="移到分类">${cats.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select>
      <button class="btn ghost" id="bbMove">移动到分类</button>
      <button class="btn ghost" id="bbFav">收藏</button>
      <button class="btn ghost" id="bbQueue">加入队列</button>
      <button class="btn ghost" id="bbHotbar">加到热栏</button>
      <button class="btn danger" id="bbDel">从列表移除</button>
      <button class="btn danger" id="bbTrash">移除并回收站文件</button>
      <button class="btn ghost" id="bbClear" title="取消选择 (Esc)">✕</button>`;
    bar.classList.add("show");
    $("#bbMove", bar).onclick = () => batchMove($("#bbCat", bar).value);
    $("#bbFav", bar).onclick = () => batchPatch({ favorite: true }, "已收藏");
    $("#bbQueue", bar).onclick = async () => { for (const id of batchIds()) await api(`/api/sounds/${id}/queue`, "POST", {}); S.drawer = true; $("#queueDrawer").classList.add("show"); renderDrawer(); toast("已加入队列", `${batchIds().length} 个`, "ok"); };
    $("#bbHotbar", bar).onclick = async () => { for (const id of batchIds()) await api("/api/hotbar/add", "POST", { soundId: id, page: S.page }); loadLibrary(); toast("已加到热栏", "", "ok"); };
    $("#bbDel", bar).onclick = () => removeSounds(batchIds(), false);
    $("#bbTrash", bar).onclick = () => removeSounds(batchIds(), true);
    $("#bbClear", bar).onclick = clearSelection;
  }
  function clearSelection() { S.selected.clear(); $$("tr.selected").forEach((r) => r.classList.remove("selected")); renderBatchBar(); }
  async function hotbarToggle(id, add) {
    if (add) { await api("/api/hotbar/add", "POST", { soundId: id, page: S.page }); } else { await api("/api/hotbar/remove", "POST", { soundId: id }); }
    loadLibrary();
  }

  // ---------- 对话框框架 ----------
  function modal(html, cls = "") {
    $("#modal").className = "modal " + cls;
    $("#modal").innerHTML = html;
    $("#modalMask").classList.add("show");
    $$(".x", $("#modal")).forEach((b) => b.onclick = closeModal);
    return $("#modal");
  }
  function closeModal() { $("#modalMask").classList.remove("show"); S.recTimer && clearInterval(S.recTimer); }
  $("#modalMask").addEventListener("mousedown", (e) => { if (e.target === e.currentTarget) closeModal(); });

  // ---------- 热键捕获 ----------
  async function hotkeyDialog(s) {
    const m = modal(`<div class="modal-h">设置热键<span class="x tb">✕</span></div><div class="modal-b"><div class="hotkey-capture" id="hkCap">点击此处，然后按下组合键…</div><div class="note">支持单键（F1、Home）、Ctrl/Alt/Shift/Win 组合、鼠标侧键（Ctrl+Mouse4）、小键盘 Alt+数字码（在设置中启用）。Esc 取消，Del/Backspace 清除。</div></div><div class="modal-f"><button class="btn danger" id="hkClear">清除热键</button><button class="btn" id="hkCancel">取消</button></div>`, "sm");
    const cap = $("#hkCap", m);
    cap.onclick = async () => {
      cap.className = "hotkey-capture wait"; cap.textContent = "请按下组合键…";
      try { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { await api(`/api/sounds/${s.id}`, "PATCH", { hotkey: r.hotkey }); toast("热键已设置", r.label, "ok"); closeModal(); } else { cap.className = "hotkey-capture"; cap.textContent = "已取消，点击重试"; } }
      catch (e) { cap.textContent = e.message; cap.className = "hotkey-capture"; }
    };
    $("#hkClear", m).onclick = async () => { await api(`/api/sounds/${s.id}`, "PATCH", { hotkey: null }); closeModal(); };
    $("#hkCancel", m).onclick = closeModal;
  }

  // ---------- 添加文件夹库 ----------
  async function pickFolder() {
    if (window.pywebview?.api?.pick_folder) return await window.pywebview.api.pick_folder();
    return prompt("请输入文件夹路径：", "");
  }
  async function pickFiles() {
    if (window.pywebview?.api?.pick_files) return await window.pywebview.api.pick_files();
    return null;
  }
  async function folderDialog(presetPath) {
    const m = modal(`<div class="modal-h">添加文件夹库<span class="x tb">✕</span></div><div class="modal-b">
      <div class="note">选择一个文件夹，SoundDeck 会递归识别其中的音频和视频文件，并以文件夹名建立一个分类。文件夹内的增删改名会自动同步；重命名会同步修改源文件名。</div>
      <div class="field"><label>路径</label><div class="v"><input type="text" id="fdPath" placeholder="例如 D:\\Sounds 或 游戏目录" value="${esc(presetPath || "")}"><button class="btn" id="fdBrowse">浏览…</button><button class="btn primary" id="fdPreview">预览</button></div></div>
      <div class="field"><label>包含子文件夹</label><div class="v"><div class="switch on" id="fdRecursive"></div><span class="hint">关闭则只识别该层文件</span></div></div>
      <div class="field"><label>分类名称</label><div class="v"><input type="text" id="fdName" placeholder="留空则使用文件夹名"></div></div>
      <div id="fdResult"></div></div><div class="modal-f"><button class="btn" id="fdCancel">取消</button><button class="btn primary" id="fdOk">添加并扫描</button></div>`, "sm");
    let recursive = true;
    $("#fdRecursive", m).onclick = (e) => { recursive = !recursive; e.target.classList.toggle("on", recursive); };
    $("#fdBrowse", m).onclick = async () => { const p = await pickFolder(); if (p) $("#fdPath", m).value = p; };
    $("#fdPreview", m).onclick = async () => {
      const p = $("#fdPath", m).value.trim(); if (!p) return;
      $("#fdResult", m).innerHTML = `<div class="note">正在分析…</div>`;
      try {
        const r = await api(`/api/folders/preview?path=${encodeURIComponent(p)}`);
        $("#fdResult", m).innerHTML = `<div class="scan-list"><b>${r.files}</b> 个音视频文件 · 总时长 <b>${r.totalLabel}</b>${r.subdirs.length ? `<br/>子文件夹：${r.subdirs.slice(0, 12).map(esc).join("、")}${r.subdirs.length > 12 ? " …" : ""}` : ""}</div>`;
      } catch (e) { $("#fdResult", m).innerHTML = `<div class="note" style="color:var(--danger)">${esc(e.message)}</div>`; }
    };
    $("#fdCancel", m).onclick = closeModal;
    $("#fdOk", m).onclick = async () => {
      const p = $("#fdPath", m).value.trim(); if (!p) return;
      try {
        const r = await api("/api/folders", "POST", { path: p, recursive, name: $("#fdName", m).value.trim() || undefined });
        toast("文件夹库已添加", `新增 ${r.stats.added} 个声音`, "ok"); closeModal(); loadLibrary();
      } catch (e) { toast("添加失败", e.message, "err"); }
    };
    if (presetPath) $("#fdPreview", m).click();
  }

  // ---------- 录音 ----------
  async function recordDialog() {
    const st = await api("/api/state");
    const m = modal(`<div class="modal-h">录音器<span class="x tb">✕</span></div><div class="modal-b">
      <div class="panel-row"><select id="recSource" ${st.recording ? "disabled" : ""}><option value="speakers">录制扬声器正在播放的声音（回环）</option><option value="mic">录制麦克风</option></select><button class="btn primary" id="recStart">${st.recording ? "停止并保存" : "⏺ 开始录音"}</button><button class="btn" id="recDiscard" style="display:${st.recording ? "" : "none"}">放弃</button></div>
      <div class="panel-row" style="margin-top:12px"><div class="rec-timer" id="recTime">00:00</div><div class="rec-meter"><div id="recPeak"></div></div></div>
      <div class="note">保存格式、自动归一化、裁剪首尾静音等在「设置 → 录音」中配置。</div></div>`, "sm");
    const tick = async () => {
      try { const r = await api("/api/recording"); if (r) { $("#recTime", m).textContent = fmt((r.elapsed || 0) * 1000); $("#recPeak", m).style.width = Math.min(100, (r.peak || 0) * 120) + "%"; } } catch {}
    };
    S.recTimer = setInterval(tick, 200); tick();
    $("#recStart", m).onclick = async () => {
      if (st.recording) { const r = await api("/api/recording/stop", "POST", {}); clearInterval(S.recTimer); if (r?.title) toast("录音已保存", r.title, "ok"); closeModal(); }
      else { await api("/api/recording/start", "POST", { source: $("#recSource", m).value }); closeModal(); toast("开始录音", "再次点击 ⏺ 停止并保存"); }
    };
    $("#recDiscard", m).onclick = async () => { await api("/api/recording/stop", "POST", { discard: true }); clearInterval(S.recTimer); closeModal(); };
  }

  // ---------- TTS ----------
  function ttsDialog() {
    const m = modal(`<div class="modal-h">文字转语音<span class="x tb">✕</span></div><div class="modal-b">
      <textarea id="ttsText" placeholder="输入要朗读的文字…"></textarea>
      <div class="field" style="margin-top:10px"><label>语音</label><div class="v"><select id="ttsVoice"></select></div></div>
      <div class="field"><label>语速 / 音调</label><div class="v"><input type="range" id="ttsRate" min="-10" max="10" value="0"><span id="ttsRateV">0</span><input type="range" id="ttsPitch" min="-10" max="10" value="0"><span id="ttsPitchV">0</span></div></div>
      <audio class="preview" id="ttsAudio" controls style="width:100%;display:none"></audio></div>
      <div class="modal-f"><button class="btn" id="ttsPlay">▶ 试听（扬声器）</button><button class="btn primary" id="ttsAdd">生成并加入列表</button></div>`, "sm");
    api("/api/tts/voices").then((v) => { $("#ttsVoice", m).innerHTML = v.map((x) => `<option value="${esc(x.name)}">${esc(x.name)}（${esc(x.lang)}）</option>`).join(""); });
    $("#ttsRate", m).oninput = (e) => ($("#ttsRateV", m).textContent = e.target.value);
    $("#ttsPitch", m).oninput = (e) => ($("#ttsPitchV", m).textContent = e.target.value);
    const gen = async () => { const cfg = { voice: $("#ttsVoice", m).value, rate: +$("#ttsRate", m).value, pitch: +$("#ttsPitch", m).value }; await api("/api/settings", "POST", { tts: cfg }); return api("/api/tts", "POST", { text: $("#ttsText", m).value, add: true }); };
    $("#ttsPlay", m).onclick = async () => { try { const r = await gen(); const a = $("#ttsAudio", m); a.src = "/api/editor/file?path=" + encodeURIComponent(r.path); a.style.display = ""; a.play(); } catch (e) { toast("生成失败", e.message, "err"); } };
    $("#ttsAdd", m).onclick = async () => { try { await gen(); toast("已生成", "已加入声音列表", "ok"); closeModal(); } catch (e) { toast("生成失败", e.message, "err"); } };
  }

  // ---------- 编辑器 ----------
  async function editorDialog(s) {
    if (mediaNeedsVideo(s)) { toast("视频文件请先播放一次", "会自动提取音轨后再编辑"); return; }
    const m = modal(`<div class="modal-h">编辑：${esc(s.title)}<span class="x tb">✕</span></div><div class="modal-b"><div class="editor">
      <div class="wave" id="wave"><canvas id="waveCv"></canvas><div class="sel" id="waveSel" style="display:none"></div></div>
      <div class="editor-tools"><button class="btn" id="edPlay">▶ 试听</button><button class="btn" id="edPlaySel">▶ 试听选区</button><button class="btn" id="edCrop">裁切保留选区</button><button class="btn" id="edCut">删除选区</button><button class="btn" id="edFadeIn">淡入 0.5s</button><button class="btn" id="edFadeOut">淡出 0.5s</button><button class="btn" id="edNorm">响度归一化</button><button class="btn" id="edSpeed">变速</button><button class="btn" id="edPitch">变调</button><button class="btn" id="edTrimSil">裁首尾静音</button><button class="btn" id="edRmSil">去中间静音</button><button class="btn" id="edOverlay">叠加音频…</button><button class="btn" id="edUndo">撤销</button></div>
      <div class="ed-sel"><span class="hint">选区精度</span><input type="text" id="edStart" placeholder="开始 mm:ss.mmm"><button class="btn" data-nudge="-10">-10ms</button><button class="btn" data-nudge="10">+10ms</button><span>→</span><input type="text" id="edEnd" placeholder="结束 mm:ss.mmm"><button class="btn" data-nudgeend="-10">-10ms</button><button class="btn" data-nudgeend="10">+10ms</button><button class="btn" id="edZoom">🔍 放大选区</button></div>
      <div class="editor-info"><span id="edInfo"></span></div></div></div>
      <div class="modal-f"><select id="edFmt"><option value="wav">WAV</option><option value="mp3">MP3</option><option value="m4a">M4A</option><option value="flac">FLAC</option></select><button class="btn" id="edSlice" title="把选区另存为新声音并加入库">✂ 选区另存为新声音</button><button class="btn" id="edSaveAs">另存为…</button><button class="btn primary" id="edSave">保存（覆盖源文件）</button></div>`, "lg");
    let path = s.path, sel = null, history = [];
    const wave = $("#wave", m), cv = $("#waveCv", m), ctx = cv.getContext("2d");
    let peaks = [], dur = 0;
    async function load() {
      peaks = await api(`/api/editor/waveform?path=${encodeURIComponent(path)}`);
      const info = await api("/api/state").catch(() => null);
      dur = (S.lib.sounds.find((x) => x.id === s.id)?.durationMs || 0) / 1000;
      $("#edInfo", m).textContent = `时长 ${fmt(dur * 1000)} · 选区 ${sel ? fmt(sel[0] * 1000) + " – " + fmt(sel[1] * 1000) : "无"} · 撤销 ${history.length} 步`;
      draw();
    }
    let dragX = null;
    let zoom = null; // [start,end] 可视范围（放大选区）
    const toS = (v) => { const t = String(v).trim(); if (!t) return null; if (t.includes(":")) { const [m, s] = t.split(":"); return (+m) * 60 + parseFloat(s); } return parseFloat(t); };
    const fmtP = (sec) => { const m = Math.floor(sec / 60), s = sec - m * 60; return `${m}:${s.toFixed(3).padStart(6, "0")}`; };
    const syncInputs = () => { if (sel) { $("#edStart", m).value = fmtP(sel[0]); $("#edEnd", m).value = fmtP(sel[1]); } else { $("#edStart", m).value = ""; $("#edEnd", m).value = ""; } };
    const setSel = (a, b) => { a = Math.max(0, a); b = Math.min(dur, b); if (b - a < 0.01) return; sel = [a, b]; const el = $("#waveSel", m); el.style.display = ""; const w = wave.clientWidth; const z0 = zoom ? zoom[0] : 0, z1 = zoom ? zoom[1] : dur; el.style.left = (Math.max(z0, a) - z0) / (z1 - z0) * w + "px"; el.style.width = (Math.min(z1, b) - Math.max(z0, a)) / (z1 - z0) * w + "px"; syncInputs(); draw(); $("#edInfo", m).textContent = `${S.lang === "en" ? "Selection" : "选区"} ${fmt(a * 1000)} – ${fmt(b * 1000)} · ${((b - a)).toFixed(3)}s`; };
    const pxToSec = (x) => { const z0 = zoom ? zoom[0] : 0, z1 = zoom ? zoom[1] : dur; return z0 + x / wave.clientWidth * (z1 - z0); };
    $$("[data-nudge]", m).forEach((b) => b.onclick = () => { const a = sel ? sel[0] : 0, e = sel ? sel[1] : Math.min(dur, a + 1); setSel(a + (+b.dataset.nudge) / 1000, e); });
    $$("[data-nudgeend]", m).forEach((b) => b.onclick = () => { const a = sel ? sel[0] : 0, e = sel ? sel[1] : Math.min(dur, a + 1); setSel(a, e + (+b.dataset.nudgeend) / 1000); });
    $("#edStart", m).onchange = () => { const a = toS($("#edStart", m).value), b = sel ? sel[1] : toS($("#edEnd", m).value); if (a != null && b != null) setSel(a, b); };
    $("#edEnd", m).onchange = () => { const a = sel ? sel[0] : toS($("#edStart", m).value), b = toS($("#edEnd", m).value); if (a != null && b != null) setSel(a, b); };
    $("#edZoom", m).onclick = () => { if (!sel) return; zoom = zoom ? null : [Math.max(0, sel[0] - 0.5), Math.min(dur, sel[1] + 0.5)]; $("#edZoom", m).classList.toggle("primary", !!zoom); draw(); if (sel) setSel(sel[0], sel[1]); };
    const draw = () => {
      const w = cv.width = wave.clientWidth, h = cv.height = wave.clientHeight;
      ctx.clearRect(0, 0, w, h);
      const mid = h / 2;
      const n = peaks.length; if (!n) return;
      const z0 = zoom ? zoom[0] / dur : 0, z1 = zoom ? zoom[1] / dur : 1;
      const bw = Math.max(1, w / n / (z1 - z0));
      peaks.forEach((p, i) => { const fr = i / n; if (fr < z0 || fr > z1) return; const x = (fr - z0) / (z1 - z0) * w; const inSel = sel && fr >= sel[0] / dur && fr <= sel[1] / dur; ctx.fillStyle = inSel ? "#a78bfa" : "#4f8cff"; ctx.fillRect(x, mid - p * mid * 0.95, bw, Math.max(2, p * mid * 1.9)); });
      if (zoom) { ctx.fillStyle = "rgba(255,255,255,.06)"; }
    };
    wave.onmousedown = (e) => { dragX = e.offsetX; };
    wave.onmousemove = (e) => { if (dragX == null) return; const a = Math.min(pxToSec(dragX), pxToSec(e.offsetX)), b = Math.max(pxToSec(dragX), pxToSec(e.offsetX)); sel = [a, b]; const el = $("#waveSel", m); el.style.display = ""; el.style.left = Math.min(dragX, e.offsetX) + "px"; el.style.width = Math.abs(e.offsetX - dragX) + "px"; $("#edInfo", m).textContent = `${S.lang === "en" ? "Selection" : "选区"} ${fmt(a * 1000)} – ${fmt(b * 1000)}`; syncInputs(); };
    wave.onmouseup = () => { dragX = null; if (sel && sel[1] - sel[0] < 0.02) { sel = null; $("#waveSel", m).style.display = "none"; syncInputs(); } draw(); };
    const apply = async (op, args) => {
      // 先备份源文件，撤销时真正恢复（之前只是记录路径，撤销没有实际效果）
      let snap = null;
      try { snap = await api("/api/editor/snapshot", "POST", { path }); } catch {}
      history.push({ path, backup: snap?.backup || null });
      try { const r = await api("/api/editor", "POST", { path, op, args }); path = r.path; sel = null; $("#waveSel", m).style.display = "none"; await load(); api("/api/scan/all", "POST", {}).catch(() => {}); }
      catch (e) { toast("编辑失败", e.message, "err"); }
    };
    $("#edCrop", m).onclick = () => sel && apply("trim", { start: sel[0], end: sel[1] });
    $("#edCut", m).onclick = () => sel && apply("cut", { start: sel[0], end: sel[1] });
    $("#edFadeIn", m).onclick = () => apply("fade_in", { ms: 500 });
    $("#edFadeOut", m).onclick = () => apply("fade_out", { ms: 500 });
    $("#edNorm", m).onclick = () => apply("normalize", { lufs: -23 });
    const askNum = (msg, def) => { const v = prompt(msg, def); if (v === null) return null; const n = parseFloat(v); return isNaN(n) ? null : n; };
    $("#edSpeed", m).onclick = () => { const r = askNum(S.lang === "en" ? "Speed 0.5–2.0 (pitch preserved)" : "速度倍率 0.5–2.0（保持音高）", "1.25"); if (r) apply("speed", { rate: r }); };
    $("#edPitch", m).onclick = () => { const n = askNum(S.lang === "en" ? "Semitones -12…+12 (duration preserved)" : "升降半音 -12…+12（时长不变）", "2"); if (n) apply("pitch", { semitones: n }); };
    $("#edTrimSil", m).onclick = () => apply("trim_silence", { threshold_db: -45, pad_ms: 30 });
    $("#edRmSil", m).onclick = () => { const v = askNum(S.lang === "en" ? "Remove silences longer than (ms)" : "去除长于此的静音（毫秒）", "400"); if (v) apply("remove_silence", { threshold_db: -40, min_ms: v, pad_ms: 60 }); };
    $("#edOverlay", m).onclick = async () => { try { const files = await pickFiles(); if (!files?.length) return; const off = askNum(S.lang === "en" ? "Start overlay at (seconds)" : "叠加起始位置（秒）", "0") ?? 0; await apply("overlay", { path: files[0], offset: off, gain_db: 0 }); } catch (e) { toast(S.lang === "en" ? "Overlay failed" : "叠加失败", e.message, "err"); } };
    $("#edSlice", m).onclick = async () => { if (!sel) { toast(S.lang === "en" ? "Select a region first" : "请先在波形上拖出选区"); return; } try { const name = prompt(S.lang === "en" ? "Name for the new sound" : "新声音名称", `${s.title}-切片`); if (name === null) return; const r = await api("/api/editor/slice", "POST", { path: s.path, start: sel[0], end: sel[1], title: name, format: $("#edFmt", m).value, categoryId: s.categoryId }); toast(S.lang === "en" ? "Saved as new sound" : "已另存为新声音", `${name} · ${fmt(r.durationMs)}`, "ok"); } catch (e) { toast(S.lang === "en" ? "Slice failed" : "切片失败", e.message, "err"); } };
    $("#edUndo", m).onclick = async () => { if (!history.length) return; const h = history.pop(); try { if (h.backup) { await api("/api/editor/restore", "POST", { path: h.path, backup: h.backup }); } path = h.path; await load(); api("/api/scan/all", "POST", {}).catch(() => {}); } catch (e) { toast(S.lang === "en" ? "Undo failed" : "撤销失败", e.message, "err"); } };
    $("#edPlay", m).onclick = () => { const a = new Audio("/api/editor/file?path=" + encodeURIComponent(path)); a.play(); };
    $("#edPlaySel", m).onclick = () => { if (!sel) return; const a = new Audio("/api/editor/file?path=" + encodeURIComponent(path)); a.currentTime = sel[0]; a.play(); setTimeout(() => a.pause(), (sel[1] - sel[0]) * 1000); };
    $("#edSaveAs", m).onclick = async () => {
      const target = window.pywebview?.api?.pick_save ? await window.pywebview.api.pick_save(s.title) : prompt("另存为路径：", s.path);
      if (!target) return;
      try { const fmt = $("#edFmt", m).value; const out = fmt ? target.replace(/\.[^.]+$/, "." + fmt) : target; await api("/api/editor", "POST", { path, op: "gain", args: { db: 0 }, out_path: out }); toast("已另存", out, "ok"); } catch (e) { toast("保存失败", e.message, "err"); }
    };
    $("#edSave", m).onclick = async () => { try { await api("/api/editor", "POST", { path, op: "gain", args: { db: 0 } }); toast("已保存"); } catch (e) { toast("保存失败", e.message, "err"); } };
    await load();
  }
  function mediaNeedsVideo(s) { return /\.(mp4|mkv|webm|mov|avi|wmv|m4v|ts)$/i.test(s.path); }

  // ---------- 连接中心 ----------
  async function connectDialog() {
    const r = await api("/api/lan");
    const qr = `/api/qr?text=${encodeURIComponent(r.qr)}`;
    const m = modal(`<div class="modal-h">手机遥控 · 连接中心<span class="x tb">✕</span></div><div class="modal-b">
      <div class="qr"><img src="${qr}" alt="二维码" /><div class="urls">
        <div class="note" style="margin:0 0 8px">手机与电脑连同一 Wi‑Fi（或连电脑热点），扫码即可打开遥控页；点浏览器「添加到主屏幕」就像 App 一样用，无需再打开网页。</div>
        ${r.addresses.map(([n, ip]) => `<div class="url"><code>http://${ip}:${r.port}/remote?token=${esc(r.token)}</code><button class="mini" data-copy="http://${ip}:${r.port}/remote?token=${esc(r.token)}">复制</button></div>`).join("") || `<div class="note">未检测到局域网地址</div>`}
        <div class="note" style="margin-top:8px">访问口令：<code>${esc(r.token)}</code>　端口：${r.port}</div>
        <div class="note">电脑端所有功能都在本窗口完成，不会自动弹出浏览器。手机端页面是触控优化的大按钮遥控。</div>
      </div></div></div><div class="modal-f"><button class="btn" id="connClose">关闭</button></div>`, "sm");
    $$("[data-copy]", m).forEach((b) => b.onclick = () => { navigator.clipboard.writeText(b.dataset.copy); toast("已复制", b.dataset.copy, "ok"); });
    $("#connClose", m).onclick = closeModal;
  }

  // ---------- 设置 ----------
  async function settingsDialog(tab = "audio") {
    const L = S.lib, st = L.settings;
    const [dev, recs] = await Promise.all([api("/api/devices"), api("/api/record-devices").catch(() => [])]);
    const opt = (list, cur, key = "id", name = "name") => list.map((d) => `<option value="${esc(d[key])}" ${d[key] === cur ? "selected" : ""}>${esc(d[name])}</option>`).join("");
    const tabs = [["audio", T("播放与音频")], ["devices", T("设备")], ["hotkeys", T("热键")], ["autokeys", T("Auto Keys")], ["recorder", T("录音")], ["interface", T("界面")], ["remote", T("遥控与启动")], ["about", T("关于")]];
    const m = modal(`<div class="modal-h">设置<span class="x tb">✕</span></div><div class="tabs">${tabs.map(([k, n]) => `<div class="tab ${k === tab ? "on" : ""}" data-tab="${k}">${n}</div>`).join("")}</div><div class="modal-b" id="setBody"></div><div class="modal-f"><button class="btn primary" id="setSave">保存并关闭</button></div>`, "lg");
    const body = $("#setBody", m);
    const specialNames = { stop: "停止", play_pause: "暂停/继续", prev: "上一首", next: "下一首", random: "分类内随机", random_all: "全库随机", prev_category: "上一个分类", next_category: "下一个分类", start_recording: "开始录音", stop_recording: "停止录音", jump_back: "后退 N 秒", jump_forward: "前进 N 秒", volume_down: "音量 -", volume_up: "音量 +", mute: "静音", mode_default: "模式：双路", mode_speakers: "模式：扬声器", mode_mic: "模式：麦克风", mode_next: "切换模式", toggle_autokeys: "开关 Auto Keys", toggle_hotkeys: "开关热键", repeat: "单曲循环", continue: "连播", stop_all: "全部停止（含队列/任务流）", overlay: "显示/隐藏悬浮窗", queue_selected: "选中声音加入队列", mic_mute: "静音麦克风输出" };
    const sh = st.special_hotkeys || {};
    const render = () => {
      const t = body.dataset.tab || tab;
      const T = {
        audio: `
          <div class="section">播放模式</div>
          <div class="field"><label>默认播放模式</label><div class="v"><select id="s_play_mode"><option value="both" ${st.play_mode === "both" ? "selected" : ""}>耳机 + 麦克风（默认）</option><option value="speakers" ${st.play_mode === "speakers" ? "selected" : ""}>仅耳机</option><option value="mic" ${st.play_mode === "mic" ? "selected" : ""}>仅麦克风</option></select></div></div>
          <div class="field"><label>热键播放后自动停止</label><div class="v"><div class="switch ${st.auto_stop_on_hotkey ? "on" : ""}" data-k="auto_stop_on_hotkey"></div><span class="hint">推荐：热键触发的播放不连播/不循环</span></div></div>
          <div class="field"><label>单曲循环</label><div class="v"><div class="switch ${st.repeat ? "on" : ""}" data-k="repeat"></div></div></div>
          <div class="field"><label>连播（播完自动下一首）</label><div class="v"><div class="switch ${st.continue_playback ? "on" : ""}" data-k="continue_playback"></div></div></div>
          <div class="section">响度归一化（EBU R128 / LUFS）</div>
          <div class="field"><label>启用归一化</label><div class="v"><div class="switch ${st.normalization.enabled ? "on" : ""}" data-k="normalization.enabled"></div><span class="hint">把每个声音拉到与你的语音相同的响度</span></div></div>
          <div class="field"><label>动态调整（先估后精）</label><div class="v"><div class="switch ${st.normalization.dynamic ? "on" : ""}" data-k="normalization.dynamic"></div><span class="hint">播放时先分析前 6 秒，后台再整文件分析</span></div></div>
          <div class="field"><label>目标响度</label><div class="v"><input type="number" id="s_target" step="0.5" value="${st.normalization.target_lufs}"> LUFS <span class="hint">-23 = EBU 128 广播标准</span></div></div>
          <div class="field"><label>我的语音响度</label><div class="v"><span id="s_voice">${st.normalization.voice_lufs ?? "未测量"}</span><button class="btn" id="s_measure">🎤 测量 5 秒</button><span class="hint">测量后以语音响度为目标</span></div></div>
          <div class="section">麦克风链路</div>
          <div class="field"><label>语音激活提示音</label><div class="v"><div class="switch ${st.voice_activation_sound.enabled ? "on" : ""}" data-k="voice_activation_sound.enabled"></div><input type="text" id="s_vas" value="${esc(st.voice_activation_sound.path)}" placeholder="提示音文件路径"><button class="btn" id="s_vas_pick">选择</button></div></div>
          <div class="note">「对方能听到」依赖虚拟声卡：SoundDeck 把声音推到虚拟麦克风（如 VB‑Cable 的 CABLE Input），语音软件里把麦克风选为对应的输出（如 CABLE Output）。在「设备」页可查看/切换。Soundpad 的 Block voice 在此链路下天然成立（语音软件只接收虚拟麦克风）。</div>`,
        devices: `
          <div class="field"><label>扬声器（耳机）</label><div class="v"><select id="s_speaker"><option value="">系统默认</option>${opt(dev.devices, st.speaker_device)}</select><button class="btn" id="s_refresh">刷新</button></div></div>
          <div class="field"><label>虚拟麦克风输出</label><div class="v"><select id="s_mic"><option value="">自动识别（CABLE Input / VB‑Audio / Voicemod …）</option>${opt(dev.devices, st.mic_device)}</select><span class="hint">当前：${esc(dev.mic || "未检测到虚拟声卡")}</span></div></div>
          <div class="field"><label>多虚拟麦同时输出</label><div class="v"><div style="display:flex;flex-wrap:wrap;gap:6px">${dev.devices.filter((d) => d.id !== st.mic_device).map((d) => `<label class="tag ${(st.mic_devices || []).includes(d.id) ? "on" : ""}" style="display:inline-flex;align-items:center;gap:4px"><input type="checkbox" data-micx="${esc(d.id)}" ${(st.mic_devices || []).includes(d.id) ? "checked" : ""} style="width:auto;margin:0">${esc(d.name)}</label>`).join("")}</div><span class="hint">同时推给多个虚拟麦（如 VB-Cable + Voicemod），多开语音时不用切换</span></div></div>
          <div class="field"><label>扬声器音量</label><div class="v"><input type="range" id="s_spkvol" min="0" max="100" value="${Math.round(st.speaker_volume * 100)}"></div></div>
          <div class="field"><label>麦克风输出音量</label><div class="v"><input type="range" id="s_micvol" min="0" max="100" value="${Math.round(st.mic_volume * 100)}"></div></div>
          <div class="field"><label>麦克风增益</label><div class="v"><input type="range" id="s_micboost" min="-12" max="12" step="1" value="${st.mic_boost_db}"><span id="s_boostv">${st.mic_boost_db} dB</span></div></div>
          <div class="field"><label>测量用麦克风</label><div class="v"><select id="s_recmic"><option value="">系统默认</option>${opt(recs, st.recorder.mic_device || "")}</select></div></div>
          <div class="field"><label></label><div class="v"><button class="btn" id="s_testspk">🔊 测试扬声器</button><button class="btn" id="s_testmic">🎙 测试麦克风链路</button></div></div>
          <div class="note">若「虚拟麦克风输出」显示未检测到：请安装免费的 <a href="#" id="s_vbcable">VB‑Audio Virtual Cable</a>，安装后在语音软件中选择「CABLE Output」作为麦克风即可。</div>`,
        hotkeys: `
          <div class="field"><label>启用全局热键</label><div class="v"><div class="switch ${st.hotkeys_enabled ? "on" : ""}" data-k="hotkeys_enabled"></div></div></div>
          <div class="field"><label>热键透传给前台程序</label><div class="v"><div class="switch ${st.pass_hotkeys ? "on" : ""}" data-k="pass_hotkeys"></div><span class="hint">默认拦截（如 W 触发声音时游戏不会收到 W）</span></div></div>
          <div class="field"><label>小键盘数字码</label><div class="v"><div class="switch ${st.numpad.enabled ? "on" : ""}" data-k="numpad.enabled"></div><select id="s_nummod">${["alt", "ctrl", "ctrl+alt"].map((x) => `<option ${st.numpad.modifier === x ? "selected" : ""}>${x}</option>`).join("")}</select><span class="hint">按住修饰键输入数字，松开即播放对应编号的热键</span></div></div>
          <div class="field"><label>索引热键</label><div class="v"><div class="switch ${st.index_hotkeys.enabled ? "on" : ""}" data-k="index_hotkeys.enabled"></div><select id="s_idxmod">${["ctrl+alt", "alt", "ctrl"].map((x) => `<option ${st.index_hotkeys.modifier === x ? "selected" : ""}>${x}</option>`).join("")}</select><span class="hint">按住修饰键输入 N → 播放列表第 N 个声音</span></div></div>
          <div class="field"><label>所有分类共用行热键</label><div class="v"><div class="switch ${st.same_hotkeys_all_categories ? "on" : ""}" data-k="same_hotkeys_all_categories"></div><span class="hint">${S.lang === "en" ? "A row hotkey plays the same row in the current category" : "开启后：行热键播放「当前分类」同一行的声音"}</span></div></div>
          <div class="section">特殊热键</div>
          <div class="note">点击右侧按钮录制。特殊热键优先于声音热键。</div>
          ${Object.entries(specialNames).map(([k, n]) => `<div class="field"><label>${n}</label><div class="v"><span class="hk" id="sh_${k}" style="display:inline-block;padding:3px 8px;border:1px solid var(--line-2);border-radius:6px;min-width:80px">${esc(hkLabel(sh[k])) || "未设置"}</span><button class="btn" data-sh="${k}">录制</button><button class="btn ghost" data-shclear="${k}">清除</button></div></div>`).join("")}`,
        autokeys: `
          <div class="field"><label>启用 Auto Keys</label><div class="v"><div class="switch ${st.autokeys.enabled ? "on" : ""}" data-k="autokeys.enabled"></div><span class="hint">播放时自动按下语音软件的按键说话键（PTT），仅对含麦克风的播放模式生效</span></div></div>
          <div id="akRules">${(st.autokeys.rules || []).map((r, i) => akRuleHtml(r, i)).join("")}</div>
          <button class="btn" id="akAdd">＋ 添加规则</button>
          <div class="note" style="margin-top:8px">示例：按住「K」在 csgo.exe 前台时；或「前后按」Mouse5 用于 Teamspeak/Discord 的静音切换。</div>`,
        recorder: `
          <div class="field"><label>保存格式</label><div class="v"><select id="s_fmt">${["m4a", "mp3", "wav"].map((f) => `<option ${st.recorder.format === f ? "selected" : ""}>${f}</option>`).join("")}</select></div></div>
          <div class="field"><label>保存目录</label><div class="v"><input type="text" id="s_dir" value="${esc(st.recorder.dir)}" placeholder="留空 = AppData\\SoundDeck\\recordings"><button class="btn" id="s_dirpick">选择</button></div></div>
          <div class="field"><label>加入列表位置</label><div class="v"><select id="s_insert">${["end", "begin"].map((f) => `<option value="${f}" ${st.recorder.insert === f ? "selected" : ""}>${f === "end" ? "末尾" : "开头"}</option>`).join("")}</select></div></div>
          <div class="field"><label>自动响度归一化</label><div class="v"><div class="switch ${st.recorder.normalize ? "on" : ""}" data-k="recorder.normalize"></div></div></div>
          <div class="field"><label>裁剪首尾静音</label><div class="v"><div class="switch ${st.recorder.trim_silence ? "on" : ""}" data-k="recorder.trim_silence"></div></div></div>
          <div class="field"><label>最长录音（秒，0=不限）</label><div class="v"><input type="number" id="s_max" value="${st.recorder.max_seconds}"></div></div>
          <div class="field"><label>只录系统声音时屏蔽麦输出</label><div class="v"><div class="switch ${st.recorder.mute_mic_while_recording !== false ? "on" : ""}" data-k="recorder.mute_mic_while_recording"></div><span class="hint">录「听到的声音」时临时静音虚拟麦，避免把自己的声音录进去</span></div></div>
          <div class="section">淡入淡出</div>
          <div class="field"><label>播放淡入</label><div class="v"><input type="range" id="s_fadein" min="0" max="500" step="10" value="${st.fade_in_ms || 0}"><span id="s_fadeinv">${st.fade_in_ms || 0} ms</span></div></div>
          <div class="field"><label>停止淡出</label><div class="v"><input type="range" id="s_fadeout" min="0" max="500" step="10" value="${st.fade_out_ms ?? 150}"><span id="s_fadeoutv">${st.fade_out_ms ?? 150} ms</span></div></div>
          <div class="field"><label>悬停试听音量</label><div class="v"><input type="range" id="s_previewvol" min="5" max="100" step="5" value="${Math.round((st.preview_volume ?? 0.35) * 100)}"><span id="s_previewvolv">${Math.round((st.preview_volume ?? 0.35) * 100)}%</span><span class="hint">按住 Ctrl 悬停列表行 → 低音量预览前 3 秒（不走麦克风）</span></div></div>
          <div class="field"><label>文件夹库实时同步</label><div class="v"><div class="switch ${st.watch_folders !== false ? "on" : ""}" data-k="watch_folders"></div><span class="hint">后台监视文件夹库，增删改名即时反映</span></div></div>`,
        interface: `
          <div class="field"><label>主题</label><div class="v"><div class="theme-swatches">${[["dark", "linear-gradient(135deg,#0f1117,#1b2030)"], ["light", "linear-gradient(135deg,#f4f6fb,#dbe7ff)"], ["sakura", "linear-gradient(135deg,#fff0f4,#f08fb0)"], ["cyber", "linear-gradient(135deg,#070b14,#00d4ff)"], ["ocean", "linear-gradient(135deg,#eef6f9,#17b0a3)"]].map(([k, g]) => `<div class="swatch ${st.theme === k ? "on" : ""}" data-thm="${k}" style="background:${g}" title="${k}"></div>`).join("")}</div></div></div>
          <div class="field"><label>密度</label><div class="v"><select id="s_density"><option value="comfortable" ${st.density !== "compact" ? "selected" : ""}>舒适</option><option value="compact" ${st.density === "compact" ? "selected" : ""}>紧凑</option></select></div></div>
          <div class="field"><label>语言</label><div class="v"><select id="s_language"><option value="zh" ${st.language !== "en" ? "selected" : ""}>中文</option><option value="en" ${st.language === "en" ? "selected" : ""}>English</option></select></div></div>
          <div class="field"><label>悬浮窗</label><div class="v"><select id="s_overlay"><option value="off" ${st.ui.overlay_mode === "off" ? "selected" : ""}>关闭</option><option value="playing" ${!st.ui.overlay_mode || st.ui.overlay_mode === "playing" ? "selected" : ""}>播放时显示（不抢焦点）</option><option value="always" ${st.ui.overlay_mode === "always" ? "selected" : ""}>常驻（可拖文件进来加入库）</option></select></div></div>
          <div class="field"><label>行内迷你波形</label><div class="v"><div class="switch ${st.ui.show_waveform !== false ? "on" : ""}" data-k="ui.show_waveform"></div></div></div>
          <div class="field"><label>显示的列</label><div class="v"><button class="btn" id="s_columns">配置列…</button></div></div>
          <div class="field"><label>显示热栏</label><div class="v"><div class="switch ${st.ui.show_hotbar ? "on" : ""}" data-k="ui.show_hotbar"></div></div></div>
          <div class="field"><label>热栏行数</label><div class="v"><input type="range" id="s_hbrows" min="1" max="4" value="${st.ui.hotbar_rows}"></div></div>
          <div class="field"><label></label><div class="v"><button class="btn" id="s_wizard">重新运行首次向导</button></div></div>`,
        remote: `
          <div class="field"><label>启用局域网遥控</label><div class="v"><div class="switch ${st.remote.enabled ? "on" : ""}" data-k="remote.enabled"></div></div></div>
          <div class="field"><label>端口</label><div class="v"><input type="number" id="s_port" value="${st.remote.port || 17890}"><span class="hint">0 = 自动；修改后重启生效</span></div></div>
          <div class="field"><label>开机自启</label><div class="v"><div class="switch ${st.autostart ? "on" : ""}" data-k="autostart"></div></div></div>
          <div class="field"><label>静默启动（关窗口驻留托盘）</label><div class="v"><div class="switch ${st.silent_start ? "on" : ""}" data-k="silent_start"></div></div></div>
          <div class="field"><label>检查更新</label><div class="v"><div class="switch ${st.updates.check ? "on" : ""}" data-k="updates.check"></div><button class="btn" id="s_updnow">${S.lang === "en" ? "Check now" : "立即检查"}</button><span class="upd-note" id="s_updnote"></span></div></div>
          <div class="field"><label></label><div class="v"><button class="btn" id="s_connect">打开连接中心（二维码）</button></div></div>
          <div class="section">配置迁移</div>
          <div class="field"><label>导出配置</label><div class="v"><button class="btn" id="s_export">导出 SoundDeck.json</button><span class="hint">含声音库、热键、热栏、任务流、设置</span></div></div>
          <div class="field"><label>导入配置</label><div class="v"><button class="btn" id="s_import">选择 SoundDeck.json 并合并</button><span class="hint">合并到当前库（按文件路径去重）</span></div></div>`,
        about: `<div class="section">SoundDeck ${"1.2.3"}</div><div class="note">Soundpad 全功能复刻 + 升级：文件夹库自动识别与实时同步、原名保留与同步重命名、EBU R128 归一化、虚拟麦克风多路输出、Auto Keys、热栏、TTS、录音器、编辑器（切片/撤销/精确选区）、局域网遥控、Soundpad Remote Control 兼容接口、播放队列与任务流、拼音首字母搜索、统计面板、悬浮窗、淡入淡出、多主题、中英双语、Freesound 音效库。<br/>音频引擎：BASS / BASSWASAPI / BASSMIX（un4seen，32-bit 浮点混音）。视频解码：ffmpeg（imageio-ffmpeg）。</div>`,
      };
      body.innerHTML = T[t] || "";
      $$(".switch[data-k]", body).forEach((el) => el.onclick = () => el.classList.toggle("on"));
      bindBody(); // 每个标签页的按钮只存在于该页，切换后必须重新绑定
    };
    body.dataset.tab = tab; render();
    $$(".tab", m).forEach((el) => el.onclick = () => { $$(".tab", m).forEach((x) => x.classList.remove("on")); el.classList.add("on"); body.dataset.tab = el.dataset.tab; render(); });
    // 标签页内的按钮：存在才绑定（之前对不存在的元素直接赋 onclick 会抛 TypeError，导致后面的「保存」等按钮全部失效）
    function on(id, fn) { const el = $("#" + id, m); if (el) el.onclick = fn; }
    function bindBody() {
      on("s_refresh", () => settingsDialog("devices"));
      on("s_updnow", async () => { const b = $("#s_updnow", m); b.disabled = true; try { const r = await api("/api/update/check?force=1"); $("#s_updnote", m).textContent = updateNote(r); if (r.update) offerUpdate(r); } catch (e) { $("#s_updnote", m).textContent = T("检查失败"); } b.disabled = false; });
      on("s_measure", async () => { try { const r = await api("/api/voice/measure", "POST", { seconds: 5 }); $("#s_voice", m).textContent = r.lufs; toast("语音响度", `${r.lufs} LUFS（${r.device}）`, "ok"); } catch (e) { toast("测量失败", e.message, "err"); } });
      on("s_vas_pick", async () => { const f = await pickFiles(); if (f && f[0]) $("#s_vas", m).value = f[0]; });
      on("s_testspk", () => api("/api/sounds/" + (S.lib.sounds[0]?.id || "") + "/play", "POST", { mode: "speakers" }).catch(() => {}));
      on("s_testmic", () => api("/api/sounds/" + (S.lib.sounds[0]?.id || "") + "/play", "POST", { mode: "mic" }).catch(() => {}));
      on("s_vbcable", (e) => { e?.preventDefault?.(); if (window.pywebview?.api?.open_url) window.pywebview.api.open_url("https://vb-audio.com/Cable/"); else window.open("https://vb-audio.com/Cable/", "_blank"); });
      on("s_dirpick", async () => { const p = await pickFolder(); if (p) $("#s_dir", m).value = p; });
      on("s_connect", () => { closeModal(); connectDialog(); });
      on("akAdd", () => { const stt = S.lib.settings; stt.autokeys.rules = stt.autokeys.rules || []; stt.autokeys.rules.push({ id: Date.now(), enabled: true, key: "V", only_hotkey: true, how: "hold", when: "always", apps: [], lead_ms: 120, tail_ms: 500 }); settingsDialog("autokeys"); });
      $$("[data-sh]", body).forEach((b) => b.onclick = async () => { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { sh[b.dataset.sh] = r.hotkey; $("#sh_" + b.dataset.sh, m).textContent = r.label; } });
      $$("[data-shclear]", body).forEach((b) => b.onclick = () => { delete sh[b.dataset.shclear]; $("#sh_" + b.dataset.shclear, m).textContent = "未设置"; });
      $$("[data-akdel]", body).forEach((b) => b.onclick = () => { S.lib.settings.autokeys.rules.splice(+b.dataset.akdel, 1); settingsDialog("autokeys"); });
      const cols = $("#s_columns", m); if (cols) cols.onclick = columnDialog;
      const wz = $("#s_wizard", m); if (wz) wz.onclick = () => { closeModal(); wizard(); };
      $("#s_fadein", m)?.addEventListener("input", (e) => { $("#s_fadeinv", m).textContent = e.target.value + " ms"; });
      $("#s_fadeout", m)?.addEventListener("input", (e) => { $("#s_fadeoutv", m).textContent = e.target.value + " ms"; });
      $("#s_previewvol", m)?.addEventListener("input", (e) => { $("#s_previewvolv", m).textContent = e.target.value + "%"; });
      $("#s_micboost", m)?.addEventListener("input", (e) => { const v = $("#s_boostv", m); if (v) v.textContent = e.target.value + " dB"; });
      on("s_export", async () => { try { const cfg = await api("/api/config/export"); const target = window.pywebview?.api?.pick_save ? await window.pywebview.api.pick_save("SoundDeck.json") : null; if (!target) { const blob = new Blob([JSON.stringify(cfg)], { type: "application/json" }); const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "SoundDeck.json"; a.click(); return; } await api("/api/config/write", "POST", { path: target.replace(/\.json$/i, "") + ".json", data: cfg }); toast("已导出", target, "ok"); } catch (e) { toast("导出失败", e.message, "err"); } });
      on("s_import", async () => { try { const files = await pickFiles(); if (!files?.length) return; const r = await api("/api/config/read", "POST", { path: files[0] }); toast("导入完成", `${r.sounds} 个声音（合并）`, "ok"); loadLibrary(); } catch (e) { toast("导入失败", e.message, "err"); } });
    }
    bindBody();
    $("#setSave", m).onclick = async () => {
      const patch = {};
      const g = (id) => $("#" + id, m)?.value;
      const sw = (k) => $(`.switch[data-k="${k}"]`, m)?.classList.contains("on");
      const set = (path, v) => { const ks = path.split("."); let o = patch; for (const k of ks.slice(0, -1)) o = o[k] = o[k] || {}; o[ks.at(-1)] = v; };
      if (sw("play_mode") !== undefined) set("play_mode", g("s_play_mode") ?? st.play_mode);
      if (g("s_play_mode")) set("play_mode", g("s_play_mode"));
      if (sw("auto_stop_on_hotkey") !== undefined) set("auto_stop_on_hotkey", sw("auto_stop_on_hotkey"));
      if (sw("repeat") !== undefined) set("repeat", sw("repeat"));
      if (sw("continue_playback") !== undefined) set("continue_playback", sw("continue_playback"));
      if (sw("normalization.enabled") !== undefined) { set("normalization.enabled", sw("normalization.enabled")); set("normalization.dynamic", sw("normalization.dynamic")); if (g("s_target")) set("normalization.target_lufs", +g("s_target")); }
      if (g("s_vas") !== undefined && g("s_vas") !== null) { set("voice_activation_sound.enabled", sw("voice_activation_sound.enabled")); set("voice_activation_sound.path", g("s_vas")); }
      if (g("s_speaker") !== undefined && g("s_speaker") !== null) { set("speaker_device", g("s_speaker") || null); set("mic_device", g("s_mic") || null); set("mic_devices", $$("[data-micx]:checked", m).map((el) => el.dataset.micx)); set("speaker_volume", (+g("s_spkvol")) / 100); set("mic_volume", (+g("s_micvol")) / 100); set("mic_boost_db", +g("s_micboost")); set("recorder.mic_device", g("s_recmic") || ""); }
      if (sw("hotkeys_enabled") !== undefined) { set("hotkeys_enabled", sw("hotkeys_enabled")); set("pass_hotkeys", sw("pass_hotkeys")); set("numpad.enabled", sw("numpad.enabled")); set("numpad.modifier", g("s_nummod")); set("index_hotkeys.enabled", sw("index_hotkeys.enabled")); set("index_hotkeys.modifier", g("s_idxmod")); set("same_hotkeys_all_categories", sw("same_hotkeys_all_categories")); set("special_hotkeys", sh); }
      if (sw("autokeys.enabled") !== undefined) { set("autokeys.enabled", sw("autokeys.enabled")); const rules = $$(".rule[data-ak]", m).map((el) => ({ id: +el.dataset.ak, enabled: true, key: $(".ak-key", el).value, only_hotkey: $(".ak-only", el).checked, how: $(".ak-how", el).value, when: $(".ak-when", el).value, apps: $(".ak-apps", el).value.split(",").map((s) => s.trim()).filter(Boolean), lead_ms: +$(".ak-lead", el).value, tail_ms: 500 })); set("autokeys.rules", rules); }
      if (g("s_fmt")) { set("recorder.format", g("s_fmt")); set("recorder.dir", g("s_dir")); set("recorder.insert", g("s_insert")); set("recorder.normalize", sw("recorder.normalize")); set("recorder.trim_silence", sw("recorder.trim_silence")); set("recorder.max_seconds", +g("s_max") || 0); set("recorder.mute_mic_while_recording", sw("recorder.mute_mic_while_recording")); if (g("s_fadein") !== undefined && g("s_fadein") !== null) { set("fade_in_ms", +g("s_fadein")); set("fade_out_ms", +g("s_fadeout")); set("preview_volume", +g("s_previewvol") / 100); set("watch_folders", sw("watch_folders")); } }
      if (g("s_density")) { const thm = $(".swatch.on", m)?.dataset.thm || st.theme; set("theme", thm); set("density", g("s_density")); set("language", g("s_language")); set("ui.show_hotbar", sw("ui.show_hotbar")); set("ui.hotbar_rows", +g("s_hbrows")); set("ui.overlay_mode", g("s_overlay")); set("ui.show_waveform", sw("ui.show_waveform")); }
      if (g("s_port") !== undefined && g("s_port") !== null && body.dataset.tab === "remote") { set("remote.enabled", sw("remote.enabled")); set("remote.port", +g("s_port")); set("autostart", sw("autostart")); set("silent_start", sw("silent_start")); set("updates.check", sw("updates.check")); }
      try { await api("/api/settings", "POST", patch); if (patch.autostart !== undefined) await api("/api/autostart", "POST", { enabled: patch.autostart }); toast(T("设置已保存"), "", "ok"); applyTheme(patch.theme || st.theme); if (patch.density) document.body.dataset.density = patch.density; if (patch.language && patch.language !== S.lang) { location.reload(); return; } closeModal(); loadLibrary(); }
      catch (e) { toast("保存失败", e.message, "err"); }
    };
    $$("[data-thm]", m).forEach((el) => el.onclick = () => { $$("[data-thm]", m).forEach((x) => x.classList.remove("on")); el.classList.add("on"); });
  }
  function akRuleHtml(r, i) {
    return `<div class="rule" data-ak="${r.id || i}"><div class="rh"><b>规则 ${i + 1}</b><span class="del" data-akdel="${i}">删除</span></div>
      <div class="kv"><div class="field"><label>按键</label><div class="v"><input type="text" class="ak-key" value="${esc(r.key)}"></div></div>
      <div class="field"><label>按法</label><div class="v"><select class="ak-how"><option value="hold" ${r.how === "hold" ? "selected" : ""}>按住直到播完</option><option value="before_after" ${r.how === "before_after" ? "selected" : ""}>播放前后各按一下</option></select></div></div>
      <div class="field"><label>条件</label><div class="v"><select class="ak-when">${[["always", "总是"], ["fullscreen", "前台全屏时"], ["apps_running", "某些程序在运行时"], ["apps_foreground", "某些程序在前台时"]].map(([v, n]) => `<option value="${v}" ${r.when === v ? "selected" : ""}>${n}</option>`).join("")}</select></div></div>
      <div class="field"><label>程序（逗号分隔）</label><div class="v"><input type="text" class="ak-apps" value="${esc((r.apps || []).join(", "))}}" placeholder="csgo.exe, discord.exe"></div></div>
      <div class="field"><label>提前量 ms</label><div class="v"><input type="number" class="ak-lead" value="${r.lead_ms ?? 120}"></div></div>
      <div class="field"><label>仅热键触发时</label><div class="v"><input type="checkbox" class="ak-only" ${r.only_hotkey !== false ? "checked" : ""}></div></div></div></div>`;
  }
  function applyTheme(t) {
    document.documentElement.dataset.theme = ["light", "sakura", "cyber", "ocean"].includes(t) ? t : "dark";
    document.body.classList.toggle("light", t === "light");
  }
  window.applyTheme = applyTheme;

  // ---------- 事件绑定 ----------
  function bind() {
    $("#btnPlayPause").onclick = () => api("/api/player/play_pause", "POST", {});
    $("#btnStop").onclick = () => api("/api/player/stop", "POST", {});
    $("#btnNext").onclick = () => api("/api/player/next", "POST", {});
    $("#btnPrev").onclick = () => api("/api/player/prev", "POST", {});
    $("#btnRepeat").onclick = () => api("/api/player/repeat", "POST", { value: !S.state?.repeat });
    $("#btnContinue").onclick = () => api("/api/player/continue", "POST", { value: !S.state?.continue });
    $("#btnRecord").onclick = () => S.state?.recording ? api("/api/recording/stop", "POST", {}).then((r) => r?.title && toast("录音已保存", r.title, "ok")) : recordDialog();
    $("#btnTts").onclick = ttsDialog;
    $("#btnConnect").onclick = connectDialog;
    $("#btnSettings").onclick = () => settingsDialog();
    $("#btnTheme").onclick = async () => { const order = ["dark", "light", "sakura", "cyber", "ocean"]; const i = order.indexOf(document.documentElement.dataset.theme); const t = order[(i + 1) % order.length]; applyTheme(t); await api("/api/settings", "POST", { theme: t }); if (S.lib) S.lib.settings.theme = t; };
    $("#modeBtn").onclick = async () => { const order = ["both", "speakers", "mic"]; const i = order.indexOf(S.state?.playMode || "both"); const m = order[(i + 1) % 3]; await api("/api/player/mode", "POST", { mode: m }); };
    $("#hotkeyBtn").onclick = () => api("/api/hotkeys/toggle", "POST", {});
    $("#autokeyBtn").onclick = () => api("/api/settings", "POST", { autokeys: { enabled: !S.state?.autokeysEnabled } });
    $("#spkVol").oninput = (e) => api("/api/player/volume", "POST", { value: +e.target.value / 100 });
    $("#micVol").oninput = (e) => api("/api/player/mic_volume", "POST", { value: +e.target.value / 100 });
    const sb = $("#seekbar");
    const seekTo = (e) => { const r = sb.getBoundingClientRect(); const p = (e.clientX - r.left) / r.width; api("/api/player/seek", "POST", { ms: p * (S.state?.durationMs || 0) }); };
    sb.addEventListener("mousedown", (e) => { seekTo(e); const mv = (ev) => seekTo(ev); const up = () => { removeEventListener("mousemove", mv); removeEventListener("mouseup", up); }; addEventListener("mousemove", mv); addEventListener("mouseup", up); });
    $("#search").oninput = (e) => { S.search = e.target.value.trim(); renderTable(); };
    // v1.1 工具
    $("#sortSel").onchange = (e) => { S.sort = e.target.value; S.sortDir = 1; renderTable(); };
    $("#sortSel").ondblclick = () => { S.sortDir *= -1; renderTable(); };
    $("#btnTagFilter").onclick = () => { S.tagBarHidden = !S.tagBarHidden; renderTagBar(); };
    $("#btnColumns").onclick = columnDialog;
    $("#btnMarket").onclick = marketDialog;
    $("#btnStats").onclick = statsDialog;
    $("#btnQueue").onclick = () => { S.drawer = !S.drawer; $("#queueDrawer").classList.toggle("show", S.drawer); renderDrawer(); };
    $("#qdClose").onclick = () => { S.drawer = false; $("#queueDrawer").classList.remove("show"); };
    $("#qdClear").onclick = async () => { await api("/api/queue/clear", "POST", {}); renderDrawer(); };
    $("#btnOverlay").onclick = async () => { const modes = [["off", "悬浮窗：关"], ["playing", "悬浮窗：播放时显示"], ["always", "悬浮窗：常驻"]]; const cur = S.lib.settings.ui.overlay_mode || "playing"; const next = modes[(modes.findIndex((x) => x[0] === cur) + 1) % 3]; await api("/api/settings", "POST", { ui: { overlay_mode: next[0] } }); S.lib.settings.ui.overlay_mode = next[0]; toast(T("悬浮窗"), next[1]); };
    $("#btnLang").onclick = async () => { const l = S.lang === "zh" ? "en" : "zh"; await api("/api/settings", "POST", { language: l }); location.reload(); };
    // 悬停试听：按住 Ctrl 移到某一行
    const rows = $("#soundRows");
    document.addEventListener("keydown", (e) => { if (e.key === "Control" && !previewCtrl) { previewCtrl = true; const tr = rows.querySelector("tr:hover"); if (tr) previewSound(S.lib.sounds.find((s) => s.id === tr.dataset.id)); } });
    document.addEventListener("keyup", (e) => { if (e.key === "Control") { previewCtrl = false; stopPreview(); } });
    rows.addEventListener("mouseover", (e) => { if (!previewCtrl) return; const tr = e.target.closest("tr"); if (!tr) return; previewSound(S.lib.sounds.find((s) => s.id === tr.dataset.id)); });
    rows.addEventListener("mouseleave", () => { if (previewCtrl) stopPreview(); });
    rows.addEventListener("click", (e) => { const t = e.target.closest("[data-tagjump]"); if (t) { S.tags = new Set([t.dataset.tagjump]); $("#tagBar").style.display = ""; renderTagBar(); renderTable(); } });
    $("#btnAddFiles").onclick = async () => { const files = await pickFiles(); if (files?.length) { const r = await api("/api/sounds", "POST", { paths: files }); toast("已添加", `${r.added.length} 个声音`, "ok"); } };
    $("#btnAddFolder2").onclick = () => folderDialog();
    $("#btnScanAll").onclick = async () => { const r = await api("/api/scan/all", "POST", {}); toast("扫描完成", `新增 ${r.added} · 移除 ${r.removed} · 更新 ${r.updated}`, "ok"); };
    $("#btnImportSoundpad").onclick = async () => { try { const r = await api("/api/import/soundpad", "POST", {}); toast("导入完成", `${r.imported} 个声音`, "ok"); } catch (e) { toast("导入失败", e.message, "err"); } };
    $("#btnHotbarToggle").onclick = (e) => { $("#hotbarWrap").classList.toggle("collapsed"); e.target.textContent = $("#hotbarWrap").classList.contains("collapsed") ? "展开" : "收起"; };
    $("#btnHotbarAddPage").onclick = () => { S.lib.hotbar.pages.push([]); api("/api/hotbar/pages", "POST", { pages: S.lib.hotbar.pages }); loadLibrary(); };
    $("#hotbarPages").onclick = (e) => { if (e.target.dataset.pg !== undefined) { S.page = +e.target.dataset.pg; renderHotbar(); } };
    $("#hotbarGrid").addEventListener("contextmenu", (e) => { const t = e.target.closest("[data-tile]"); if (!t) return; e.preventDefault(); const id = t.dataset.tile; const s = S.lib.sounds.find((x) => x.id === id); const colors = ["#334155", "#4f8cff", "#2fb67c", "#f5a524", "#ef4444", "#8b5cf6", "#0ea5e9"]; showCtx(e.clientX, e.clientY, [{ label: "播放", action: () => play(s) }, { label: "设置热键…", action: async () => { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { await api("/api/hotbar/hotkey", "POST", { soundId: id, hotkey: r.hotkey }); loadLibrary(); } } }, { sep: true }, ...colors.map((c) => ({ label: `颜色 ${c}`, action: () => api("/api/hotbar/color", "POST", { soundId: id, color: c }).then(loadLibrary) })), { label: "移除颜色", action: () => api("/api/hotbar/color", "POST", { soundId: id, color: null }).then(loadLibrary) }, { sep: true }, { label: "从热栏移除", danger: true, action: () => hotbarToggle(id, false) }]); });
    $("#hotbarGrid").onclick = (e) => { if (e.target.id === "tileAdd") { toast("拖动声音到热栏", "或右键声音选择「添加到热栏」"); return; } const t = e.target.closest("[data-tile]"); if (t) play(S.lib.sounds.find((x) => x.id === t.dataset.tile)); };
    $("#soundRows").addEventListener("click", (e) => {
      const tr = e.target.closest("tr"); if (!tr) return;
      const hk = e.target.closest("[data-hk]"); if (hk) { const s = S.lib.sounds.find((x) => x.id === hk.dataset.hk); hotkeyDialog(s); return; }
      selectRow(tr, e);
    });
    $("#soundRows").addEventListener("dblclick", (e) => { const tr = e.target.closest("tr"); if (!tr || e.target.tagName === "INPUT") return; play(S.lib.sounds.find((s) => s.id === tr.dataset.id)); });
    $("#soundRows").addEventListener("contextmenu", (e) => { const tr = e.target.closest("tr"); if (!tr) return; e.preventDefault(); if (!S.selected.has(tr.dataset.id)) selectRow(tr, e); const s = S.lib.sounds.find((x) => x.id === tr.dataset.id); soundCtx(e, s); });
    document.addEventListener("click", (e) => { const cat = e.target.closest("[data-cat]"); if (cat) { S.currentCat = cat.dataset.cat; renderSidebar(); renderTable(); api("/api/select", "POST", { categoryId: S.currentCat.startsWith("__") ? null : S.currentCat }).catch(() => {}); } const fo = e.target.closest("[data-folder]"); if (fo) { const f = S.lib.folders.find((x) => x.id === fo.dataset.folder); S.currentCat = f.categoryId; renderSidebar(); renderTable(); } if (e.target.id === "btnAddCat") { const n = prompt("分类名称：", "新分类"); if (n) api("/api/categories", "POST", { name: n }).then(loadLibrary); } if (e.target.closest("#btnAddFolder")) folderDialog(); });
    $("#categoryTree").addEventListener("contextmenu", (e) => { const el = e.target.closest("[data-cat]"); if (!el) return; e.preventDefault(); const c = S.lib.categories.find((x) => x.id === el.dataset.cat); showCtx(e.clientX, e.clientY, [{ label: "重命名", action: async () => { const n = prompt("分类名称：", c.name); if (n) { await api(`/api/categories/${c.id}`, "PATCH", { name: n }); loadLibrary(); } } }, { label: "新建子分类", action: async () => { const n = prompt("子分类名称：", "新分类"); if (n) { await api("/api/categories", "POST", { name: n, parentId: c.id }); loadLibrary(); } } }, { label: "设置随机播放热键…", action: async () => { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { await api(`/api/categories/${c.id}`, "PATCH", { hotkey: r.hotkey }); loadLibrary(); } } }, { label: "删除分类（声音移到默认）", danger: true, action: async () => { if (confirm(`删除分类「${c.name}」？`)) { await api(`/api/categories/${c.id}?delete_sounds=false`, "DELETE"); loadLibrary(); } } }]); });
    // 拖放（pywebview 原生拖放回调 window.__onDrop，或浏览器 dataTransfer）
    const hint = $("#dropHint");
    document.addEventListener("dragover", (e) => { e.preventDefault(); hint.classList.add("show"); });
    document.addEventListener("dragleave", (e) => { if (e.target === document.documentElement || e.target === document.body) hint.classList.remove("show"); });
    const importPaths = async (files) => {
      hint.classList.remove("show");
      const isMedia = (f) => /\.(mp3|wav|flac|ogg|opus|m4a|aac|wma|mp4|m4v|mkv|webm|mov|avi|wmv)$/i.test(f);
      const fs = files.filter(isMedia);
      if (fs.length) { const r = await api("/api/sounds", "POST", { paths: fs }); toast("已添加", `${r.added.length} 个声音`, "ok"); }
      for (const d of files.filter((f) => !isMedia(f) && !/\.[a-z0-9]{1,6}$/i.test(f))) { await api("/api/folders", "POST", { path: d }); toast("文件夹库已添加", d, "ok"); }
      loadLibrary();
    };
    window.__onDrop = (files) => importPaths(files || []);
    document.addEventListener("drop", (e) => {
      e.preventDefault();
      hint.classList.remove("show");
      // pywebview 内由原生 drop 监听提供完整路径；纯浏览器预览模式下无法读取本地路径
      if (!window.pywebview?.api) toast("请使用「添加声音文件」或「添加文件夹库」", "浏览器预览模式不支持拖放本地文件");
    });
    // 快捷键
    document.addEventListener("keydown", (e) => {
      if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") return;
      const ids = [...S.selected]; const first = S.lib.sounds.find((s) => s.id === ids[0]);
      if (e.key === "F2" && first) { e.preventDefault(); startRename($(`tr[data-id="${first.id}"]`)); }
      else if (e.key === "Enter" && first) { play(first); }
      else if (e.key === "Delete") { if (ids.length) removeSounds(ids, e.shiftKey); }
      else if (e.key === "a" && e.ctrlKey) { e.preventDefault(); S.selected.clear(); currentList().forEach((s) => S.selected.add(s.id)); $$("tr[data-id]").forEach((r) => r.classList.add("selected")); renderBatchBar(); }
      else if (e.key === "Escape" && S.selected.size) { clearSelection(); }
      else if (e.key === "f" && e.ctrlKey) { e.preventDefault(); $("#search").focus(); }
      else if (e.key === "h" && e.ctrlKey && first) { e.preventDefault(); hotkeyDialog(first); }
      else if (e.key === "d" && e.ctrlKey && first) { e.preventDefault(); if (ids.length > 1) { const on = !first.favorite; Promise.all(ids.map((id) => api(`/api/sounds/${id}`, "PATCH", { favorite: on }))).then(loadLibrary); } else api(`/api/sounds/${first.id}`, "PATCH", { favorite: !first.favorite }); }
      else if (e.key === "e" && e.ctrlKey && first) { e.preventDefault(); api(`/api/sounds/${first.id}/reveal`, "POST", {}); }
      else if (e.key === "o" && e.ctrlKey && first) { e.preventDefault(); editorDialog(first); }
      else if (e.key === "r" && e.ctrlKey) { e.preventDefault(); recordDialog(); }
      else if (e.key === "i" && e.ctrlKey && first) { e.preventDefault(); soundPropsDialog(first); }
      else if (e.key === "q" && e.ctrlKey && first) { e.preventDefault(); api(`/api/sounds/${first.id}/queue`, "POST", { next: e.shiftKey }).then(() => { S.drawer = true; $("#queueDrawer").classList.add("show"); renderDrawer(); }); }
      else if (e.key === "t" && e.ctrlKey) { e.preventDefault(); ttsDialog(); }
      else if (e.key === " ") { e.preventDefault(); api("/api/player/play_pause", "POST", {}); }
    });
  }

  // ---------- 启动 ----------
  async function init() {
    const saved = await api("/api/settings").catch(() => null);
    if (saved) { S.lang = saved.language || "zh"; document.body.dataset.density = saved.density || "comfortable"; }
    applyLang();
    bind();
    await loadLibrary();
    connect();
    applyColumns(); renderTagBar();
    setTimeout(checkUpdateOnce, 2500); // 更新检查放后台，不拖慢首屏
    // 首次使用向导
    if (S.lib.settings.ui && !S.lib.settings.ui.wizard_done && !location.hash) setTimeout(wizard, 400);
    // 调试/深链：#settings=hotkeys、#connect、#record、#tts
    const h = ((location.hash || "").replace("#", "") || new URLSearchParams(location.search).get("open") || "");
    if (h.startsWith("settings")) setTimeout(() => settingsDialog(h.split("=")[1] || "audio"), 200);
    else if (h === "connect") setTimeout(connectDialog, 200);
    else if (h === "record") setTimeout(recordDialog, 200);
    else if (h === "tts") setTimeout(ttsDialog, 200);
    else if (h === "stats") setTimeout(statsDialog, 200);
    else if (h === "market") setTimeout(marketDialog, 200);
    else if (h === "wizard") setTimeout(wizard, 200);
    else if (h === "queue") setTimeout(() => { S.drawer = true; $("#queueDrawer").classList.add("show"); renderDrawer(); }, 200);
    else if (h === "editor") setTimeout(() => editorDialog(S.lib.sounds.find((x) => !x.missing) || S.lib.sounds[0]), 200);
    else if (h === "props") setTimeout(() => soundPropsDialog(S.lib.sounds[0]), 200);
    else if (h === "wf") setTimeout(() => workflowDialog(), 200);
    else if (h === "columns") setTimeout(columnDialog, 200);
    else if (h === "tags") setTimeout(() => tagDialog(S.lib.sounds[0]), 200);
  }
  // ---------- 更新检查 ----------
  function updateNote(r) {
    if (r.status !== "ok") return S.lang === "en" ? "Unable to reach GitHub" : "暂时无法访问 GitHub";
    return r.update ? (S.lang === "en" ? `New version ${r.latest} available` : `发现新版本 v${r.latest}`) : (S.lang === "en" ? `Up to date (v${r.current})` : `已是最新（v${r.current}）`);
  }
  function offerUpdate(r) {
    const el = document.createElement("div");
    el.className = "toast upd";
    el.innerHTML = `<div class="tt">${esc(S.lang === "en" ? `SoundDeck ${r.latest} is available` : `发现新版本 v${r.latest}`)}</div><div class="td">${esc(S.lang === "en" ? "Click to open the download page" : "点击前往下载页面")}</div>`;
    el.style.cursor = "pointer";
    el.onclick = () => { if (window.pywebview?.api?.open_url) window.pywebview.api.open_url(r.url); else window.open(r.url, "_blank"); el.remove(); };
    $("#toasts").appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .3s"; setTimeout(() => el.remove(), 300); }, 15000);
  }
  async function checkUpdateOnce() {
    if (!S.lib.settings.updates?.check) return;
    try { const r = await api("/api/update/check"); if (r.update) offerUpdate(r); } catch (e) { /* 静默 */ }
  }

  init();
})();
