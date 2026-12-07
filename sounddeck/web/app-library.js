/* SoundDeck UI · library 模块（由 app.js 拆分，按 index.html 顺序加载，共享全局作用域） */
  // ---------- 状态渲染（差量化：仅在值变化时写 DOM，避免播放时 10Hz 无效重绘）----------
  function renderState() {
    const st = S.state; if (!st) return;
    const C = (S._rState = S._rState || {});
    const setText = (id, v) => { if (C[id] !== v) { C[id] = v; const el = $(id); if (el) el.textContent = v; } };
    const setWidth = (id, v) => { if (C[id] !== v) { C[id] = v; const el = $(id); if (el) el.style.width = v; } };
    const setVal = (id, v) => { if (C[id] !== v) { C[id] = v; const el = $(id); if (el) el.value = v; } };
    const setCls = (id, cls, on) => { if (C[id + cls] !== on) { C[id + cls] = on; const el = $(id); if (el) el.classList.toggle(cls, on); } };
    setText("#timePos", fmt(st.positionMs));
    setText("#timeDur", fmt(st.durationMs));
    const pct = st.durationMs ? Math.min(100, (st.positionMs / st.durationMs) * 100) : 0;
    setWidth("#seekFill", pct + "%");
    setCls("#seekFill", "mic", st.mode !== "speakers" && st.status !== "stopped");
    setWidth("#seekLevel", Math.min(100, st.level * 100) + "%");
    setText("#btnPlayPause", st.status === "playing" ? "⏸" : "▶");
    setCls("#btnPlayPause", "on", st.status === "playing");
    setCls("#btnRepeat", "on", !!st.repeat);
    setCls("#btnContinue", "on", !!st.continue);
    const by = st.by || "ui";
    const srcMap = { ui: "界面", hotkey: "热键", remote: "遥控", workflow: "工作流", preview: "试听", voice: "🎙 语音触发" };
    const badge = $("#nowSrc");
    if (st.sound) {
      setText("#nowTitle", `${st.sound.title}${st.mode === "mic" ? "  · 仅麦克风" : st.mode === "speakers" ? "  · 仅扬声器" : ""}`);
      setText("#nowSrc", srcMap[by] || by);
      setCls("#nowSrc", "voice", by === "voice");
      if (C["#nowSrcHidden"] !== (by === "ui")) { C["#nowSrcHidden"] = by === "ui"; badge.hidden = by === "ui"; }
    } else if (st.status === "stopped") {
      setText("#nowTitle", "未播放");
      if (C["#nowSrcHidden"] !== true) { C["#nowSrcHidden"] = true; badge.hidden = true; }
    }
    setVal("#spkVol", Math.round((st.speakerVolume ?? 1) * 100));
    setVal("#micVol", Math.round((st.micVolume ?? 1) * 100));
    const micLvl = Math.min(100, st.level * 130) + "%";
    if (C["#micLevel"] !== micLvl) { C["#micLevel"] = micLvl; const el = $("#micLevel"); if (el) el.style.height = micLvl; }
    const modeName = { both: "双路", speakers: "扬声器", mic: "麦克风" }[st.playMode] || "双路";
    setText("#modeBtn", modeName);
    setCls("#modeBtn", "on", st.playMode !== "both");
    if (C["#modeBtnTitle"] !== modeName) { C["#modeBtnTitle"] = modeName; const mb = $("#modeBtn"); if (mb) mb.title = `播放模式：${modeName}（点击切换）`; }
    setCls("#hotkeyBtn", "on", !!st.hotkeysEnabled);
    setCls("#autokeyBtn", "on", !!st.autokeysEnabled);
    setCls("#btnRecord", "recording", !!st.recording);
    const dev = Object.entries(st.outputs || {}).map(([k, v]) => `${k === "mic" ? "麦克风" : "扬声器"}→${v.device}`).join("  |  ") || "未检测到输出设备";
    setText("#statusDevices", dev);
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
    else if (S.currentCat && S.currentCat.startsWith("__group:")) { const gid = S.currentCat.slice(8); const g = (L.groups || []).find((x) => x.id === gid); const set = new Set(g?.soundIds || []); list = L.sounds.filter((s) => set.has(s.id)); }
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
      <div class="field"><label>${S.lang === "en" ? "Voice trigger phrase" : "语音触发词"}</label><div class="v"><input type="text" id="ppVoice" value="${esc(s.voiceTrigger || "")}" placeholder="${S.lang === "en" ? "e.g. applause" : "例如：鼓掌"}"><span class="hint">${S.lang === "en" ? "Speak this phrase to play; enable in Settings → Voice trigger" : "说出该词即播放；需在 设置 → 语音触发 中开启"}</span></div></div>
      <div class="field"><label>${S.lang === "en" ? "Playback segment" : "播放片段"}</label><div class="v"><input type="number" id="ppStart" min="0" step="0.1" value="${s.startSec ?? ""}" placeholder="${S.lang === "en" ? "From (sec)" : "起点秒"}"><span class="hint">~</span><input type="number" id="ppEnd" min="0" step="0.1" value="${s.endSec ?? ""}" placeholder="${S.lang === "en" ? "To (sec)" : "终点秒"}"><span class="hint">${S.lang === "en" ? "Empty = whole track; saved per sound" : "留空=整段；保存后下次播放沿用该片段"}</span></div></div>
      </div><div class="modal-f"><button class="btn primary" id="ppSave">${S.lang === "en" ? "Save" : "保存"}</button></div>`, "sm");
    $("#ppVolUse", m).onchange = (e) => { const on = e.target.value === "1"; $("#ppVol", m).disabled = !on; };
    $("#ppVol", m).oninput = (e) => { $("#ppVolV", m).textContent = e.target.value + "%"; };
    const segVal = (id) => { const v = $(id, m).value.trim(); if (v === "") return null; const n = parseFloat(v); return Number.isFinite(n) && n >= 0 ? n : null; };
    $("#ppSave", m).onclick = async () => { const patch = { tags: $("#ppTags", m).value.split(",").map((x) => x.trim()).filter(Boolean), playMode: $("#ppMode", m).value || null, voiceTrigger: $("#ppVoice", m).value.trim(), volume: $("#ppVolUse", m).value === "1" ? +$("#ppVol", m).value / 100 : null, startSec: segVal("ppStart"), endSec: segVal("ppEnd") }; const r = await api(`/api/sounds/${s.id}`, "PATCH", patch); Object.assign(s, r); renderTable(); renderTagBar(); closeModal(); };
  }
  function catFlatMap() {
    const map = {};
    const walk = (list) => (list || []).forEach((c) => { map[c.id] = c; if (c.children?.length) walk(c.children); });
    walk(S.lib?.categories || []);
    return map;
  }
  function catById(cid) { return catFlatMap()[cid]; }
  function catPathName(cid) {
    const map = catFlatMap(); const chain = []; let cur = map[cid];
    let guard = 0;
    while (cur && guard++ < 32) { chain.unshift(cur.name); cur = cur.parentId ? map[cur.parentId] : null; }
    return chain.join(" / ");
  }
  function catIds(cid) {
    const out = new Set([cid]);
    const walk = (list) => (list || []).forEach((c) => {
      if (out.has(c.id)) { out.add(c.id); walk(c.children); } else walk(c.children);
    });
    walk(S.lib.categories);
    return out;
  }

  function renderSidebar() {
    const L = S.lib; if (!L) return;
    const tree = L.categories;
    $("#cntAll").textContent = L.sounds.length;
    $("#cntFav").textContent = L.sounds.filter((s) => s.favorite).length;
    const groups = L.groups || [];
    const groupHtml = groups.map((g) => `<div class="side-item" data-group="${g.id}" title="${esc(g.name)}" style="padding-left:10px"><span class="dot" style="--c:${esc(g.color || "#f5a524")}"></span><span class="tree-label" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(g.name)}</span><span class="cnt">${(g.soundIds || []).length}</span></div>`).join("");
    const box = $("#categoryTree");
    box.innerHTML = (groupHtml ? `<div class="side-title">收藏分组</div>${groupHtml}` : "") + tree.map((c) => renderCat(c, 0)).join("") +
      `<div class="side-item" id="btnAddCat"><span class="ico">＋</span>新建分类</div>`;
    $$(".side-item[data-cat]", document).forEach((el) => el.classList.toggle("active", el.dataset.cat === (S.currentCat || "__all")));
    $$(".side-item[data-group]", document).forEach((el) => el.classList.toggle("active", ("__group:" + el.dataset.group) === S.currentCat));
    const fl = $("#folderList");
    fl.innerHTML = `<div class="side-title">文件夹库 <button class="mini" id="btnAddFolder" title="添加文件夹库">＋</button></div>` +
      (L.folders.length ? L.folders.map((f) => `<div class="side-item" data-folder="${f.id}" title="${esc(f.path)}"><span class="ico">📁</span><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(f.path.split(/[\\/]/).pop() || f.path)}</span><span class="cnt">${f.count ?? 0}</span></div>`).join("") : `<div class="note" style="padding:4px 10px">选择一个路径，自动识别其中的音视频并保持同步。</div>`);
  }
  function renderCat(c, depth) {
    const hk = c.hotkey ? `<span class="hk">${esc(hkLabel(c.hotkey))}</span>` : "";
    const path = catPathName(c.id);
    const draggable = depth === 0 ? `draggable="true" data-catdrag="1"` : "";
    const hasKids = !!(c.children && c.children.length);
    const collapsed = S.collapsedCats.has(c.id);
    const tw = hasKids
      ? `<span class="tw" data-toggle-cat="${c.id}" title="${S.lang === "en" ? (collapsed ? "Expand" : "Collapse") : (collapsed ? "展开" : "收起")}">${collapsed ? "▸" : "▾"}</span>`
      : `<span class="tw"></span>`;
    let h = `<div class="side-item ${depth ? "child" : ""} ${collapsed ? "collapsed" : ""}" ${draggable} data-cat="${c.id}" title="${esc(path)}" style="padding-left:${10 + depth * 16}px">${tw}<span class="dot" style="--c:${esc(c.color || "#4f8cff")}"></span><span class="tree-label" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c.name)}</span>${hk}<span class="cnt">${c.count}</span></div>`;
    if (hasKids && !collapsed) h += c.children.map((s) => renderCat(s, depth + 1)).join("");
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
    const todo = [];
    for (const tr of $$("#soundRows tr")) {
      const s = S.lib.sounds.find((x) => x.id === tr.dataset.id); const cell = tr.querySelector("[data-wave]"); if (!s || !cell || cell.dataset.done || s.missing) continue;
      cell.dataset.done = "1";
      const key = s.path + "@" + (s.durationMs || 0);
      if (S.waveCache.has(key)) { cell.innerHTML = miniWaveSvg(s, S.waveCache.get(key)); continue; }
      todo.push({ s, cell, key });
    }
    let idx = 0;
    const worker = async () => {
      while (idx < todo.length) {
        const item = todo[idx++];
        try {
          const p = await api(`/api/sounds/${item.s.id}/waveform?points=48`);
          S.waveCache.set(item.key, p);
          if (document.contains(item.cell)) item.cell.innerHTML = miniWaveSvg(item.s, p);
        } catch (_) {}
      }
    };
    // 并发上限 3：避免首屏一次性上百条整段解码把 CPU/GIL 打满、饿死音频回调
    await Promise.all(Array.from({ length: 3 }, worker));
    if (S.waveCache.size > 3000) S.waveCache.clear();
  }
  function rowHtml(s, i) {
    const hkBar = (S.lib?.hotbar?.hotkeys || []).find((h) => h.soundId === s.id)?.hotkey;
    const hkObj = s.hotkey || hkBar;
    const hk = hkObj ? `<span class="hk" data-hk="${s.id}" title="${hkBar && !s.hotkey ? (S.lang === "en" ? "Hotbar hotkey" : "热栏热键") : ""}">${esc(hkLabel(hkObj))}</span>` : `<span class="hk" data-hk="${s.id}" style="opacity:.45">${T("设置")}</span>`;
    const folder = s.path.split(/[\\/]/).slice(-2, -1)[0] || "";
    const catChain = catPathName(s.categoryId) || folder;
    const dur = s.durationMs ? `<span class="dur ${s.isVideo ? "video" : ""}" title="${s.isVideo ? (S.lang === "en" ? "Video (audio auto-extracted)" : "视频文件（自动提取音轨）") : "音频"}">${fmt(s.durationMs)}</span>` : `<span class="dur" style="opacity:.5">--:--</span>`;
    const tags = (s.tags || []).map((t) => `<span class="tag" data-tagjump="${esc(t)}" style="padding:0 6px;font-size:10px;line-height:15px">${esc(t)}</span>`).join("");
    const badges = `${s.volume != null ? `<span class="badge vol" title="${S.lang === "en" ? "Custom volume" : "单独音量"} ${Math.round(s.volume * 100)}%">${Math.round(s.volume * 100)}%</span>` : ""}${s.playMode ? `<span class="badge mode-${s.playMode}">${{ mic: "🎙", speakers: "🔊", both: "🎙🔊" }[s.playMode]}</span>` : ""}`;
    const added = s.addedAt ? new Date(s.addedAt).toLocaleDateString() : "";
    return `<tr draggable="true" data-id="${s.id}" class="${S.selected.has(s.id) ? "selected" : ""} ${s.missing ? "missing" : ""}">
      <td class="c-idx" data-col="idx">${i + 1}</td>
      <td class="c-name" data-col="title"><div class="name">${s.favorite ? '<span class="fav">★</span>' : ""}${s.isVideo ? '<span class="video">视频</span>' : ""}<span class="title" title="${esc(s.path)}">${esc(s.title)}</span>${badges}${s.missing ? '<span class="missing">文件丢失</span>' : ""}${tags}</div></td>
      <td class="c-wave" data-col="wave" data-wave style="width:100px"></td>
      <td class="c-dur" data-col="duration">${dur}</td>
      <td class="c-hotkey" data-col="hotkey">${hk}</td>
      <td class="c-count" data-col="playcount">${s.playCount || 0}</td>
      <td class="c-added" data-col="added" style="color:var(--fg-3);font-size:11px">${added}</td>
      <td class="c-path" data-col="path" title="${esc(s.path)}">${esc(catChain)}</td></tr>`;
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

