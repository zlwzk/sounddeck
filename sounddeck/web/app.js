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
  };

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
      case "state": S.state = data; renderState(); break;
      case "sound_started": if (data.sound) { S.playingId = data.sound.id; refreshPlayingRow(); } break;
      case "sound_ended": S.playingId = null; refreshPlayingRow(); break;
      case "sound_added": toast("已添加", data.sound?.title || "", "ok"); loadLibrary(); break;
      case "sound_updated": updateRow(data.sound); break;
      case "library_changed": loadLibrary(); break;
      case "error": toast("出错了", data.message, "err"); break;
      case "preparing": toast("正在准备", `正在转换「${data.title}」（视频首次播放需要几秒）`); break;
      case "recording": S.recording = data; if (S.recTimer) renderRecordingPanel(); break;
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
    if (S.lib.settings.theme !== document.documentElement.dataset.theme) applyTheme(S.lib.settings.theme);
  }

  function currentList() {
    const L = S.lib; if (!L) return [];
    if (S.currentCat === "__fav") return L.sounds.filter((s) => s.favorite);
    if (S.currentCat === "__recent") return [...L.sounds].filter((s) => s.lastPlayedAt).sort((a, b) => b.lastPlayedAt - a.lastPlayedAt).slice(0, 30);
    if (S.search) return L.sounds.filter((s) => (s.title + " " + (s.artist || "") + " " + s.path).toLowerCase().includes(S.search.toLowerCase()));
    if (!S.currentCat || S.currentCat === "__all") return L.sounds;
    const ids = catIds(S.currentCat);
    return L.sounds.filter((s) => ids.has(s.categoryId));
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
    const tb = $("#soundRows");
    tb.innerHTML = list.map((s, i) => rowHtml(s, i)).join("");
    $("#emptyState").style.display = list.length ? "none" : "flex";
    const total = list.reduce((a, s) => a + (s.durationMs || 0), 0);
    const videos = list.filter((s) => s.isVideo).length;
    $("#summary").textContent = `${list.length} 个声音 · 总时长 ${fmt(total)}${videos ? ` · 视频 ${videos}` : ""}`;
    refreshPlayingRow();
  }
  function rowHtml(s, i) {
    const hk = s.hotkey ? `<span class="hk" data-hk="${s.id}">${esc(hkLabel(s.hotkey))}</span>` : `<span class="hk" data-hk="${s.id}" style="opacity:.45">设置</span>`;
    const folder = s.path.split(/[\\/]/).slice(-2, -1)[0] || "";
    const dur = s.durationMs ? `<span class="dur ${s.isVideo ? "video" : ""}" title="${s.isVideo ? "视频文件（自动提取音轨）" : "音频"}">${fmt(s.durationMs)}</span>` : `<span class="dur" style="opacity:.5">--:--</span>`;
    return `<tr data-id="${s.id}" class="${S.selected.has(s.id) ? "selected" : ""} ${s.missing ? "missing" : ""}">
      <td class="c-idx">${i + 1}</td>
      <td class="c-name"><div class="name">${s.favorite ? '<span class="fav">★</span>' : ""}${s.isVideo ? '<span class="video">视频</span>' : ""}<span class="title" title="${esc(s.path)}">${esc(s.title)}</span>${s.missing ? '<span class="missing">文件丢失</span>' : ""}</div></td>
      <td class="c-dur">${dur}</td>
      <td class="c-hotkey">${hk}</td>
      <td class="c-count">${s.playCount || 0}</td>
      <td class="c-path" title="${esc(s.path)}">${esc(folder)}</td></tr>`;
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
    showCtx(e.clientX, e.clientY, [
      { label: "播放（扬声器 + 麦克风）", key: "Enter", action: () => play(s, "both") },
      { label: "仅扬声器播放", action: () => play(s, "speakers") },
      { label: "仅麦克风播放", action: () => play(s, "mic") },
      { sep: true },
      { label: s.favorite ? "取消收藏" : "收藏", key: "Ctrl+D", action: () => api(`/api/sounds/${s.id}`, "PATCH", { favorite: !s.favorite }) },
      { label: "重命名（同步源文件）", key: "F2", action: () => startRename($(`tr[data-id="${s.id}"]`)) },
      { label: "设置热键…", key: "Ctrl+H", action: () => hotkeyDialog(s) },
      { label: "清除热键", action: s.hotkey ? () => api(`/api/sounds/${s.id}`, "PATCH", { hotkey: null }) : null },
      { sep: true },
      { label: inHotbar ? "从热栏移除" : "添加到热栏", action: () => hotbarToggle(s.id, !inHotbar) },
      { label: "在资源管理器中显示", key: "Ctrl+E", action: () => api(`/api/sounds/${s.id}/reveal`, "POST", {}) },
      { label: "编辑（裁剪 / 淡入淡出 / 归一化）", key: "Ctrl+O", action: () => editorDialog(s) },
      { sep: true },
      { label: "从列表移除", key: "Del", danger: true, action: () => removeSounds([s.id], false) },
      { label: "移除并把文件放入回收站", key: "Shift+Del", danger: true, action: () => removeSounds([s.id], true) },
    ]);
  }
  async function removeSounds(ids, deleteFile) {
    if (!confirm(deleteFile ? `移除 ${ids.length} 个声音并把源文件放入回收站？` : `从列表移除 ${ids.length} 个声音？（源文件保留）`)) return;
    for (const id of ids) await api(`/api/sounds/${id}?delete_file=${deleteFile}`, "DELETE");
    toast("已移除", `${ids.length} 个`, "ok");
  }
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
      <div class="editor-tools"><button class="btn" id="edPlay">▶ 试听</button><button class="btn" id="edPlaySel">▶ 试听选区</button><button class="btn" id="edCrop">裁切保留选区</button><button class="btn" id="edCut">删除选区</button><button class="btn" id="edFadeIn">淡入 0.5s</button><button class="btn" id="edFadeOut">淡出 0.5s</button><button class="btn" id="edNorm">响度归一化</button><button class="btn" id="edUndo">撤销</button></div>
      <div class="editor-info"><span id="edInfo"></span></div></div></div>
      <div class="modal-f"><select id="edFmt"><option value="">保持原格式</option><option value="wav">WAV</option><option value="mp3">MP3</option><option value="m4a">M4A</option></select><button class="btn" id="edSaveAs">另存为…</button><button class="btn primary" id="edSave">保存（覆盖源文件）</button></div>`, "lg");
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
    function draw() {
      const w = cv.width = wave.clientWidth, h = cv.height = wave.clientHeight;
      ctx.clearRect(0, 0, w, h);
      const mid = h / 2;
      const n = peaks.length; if (!n) return;
      const bw = Math.max(1, w / n);
      peaks.forEach((p, i) => { const x = i * (w / n); ctx.fillStyle = sel && i / n >= sel[0] / dur && i / n <= sel[1] / dur ? "#a78bfa" : "#4f8cff"; ctx.fillRect(x, mid - p * mid * 0.95, bw, Math.max(2, p * mid * 1.9)); });
    }
    let dragX = null;
    wave.onmousedown = (e) => { dragX = e.offsetX; };
    wave.onmousemove = (e) => { if (dragX == null) return; const w = wave.clientWidth; const a = Math.min(dragX, e.offsetX) / w * dur, b = Math.max(dragX, e.offsetX) / w * dur; sel = [a, b]; const el = $("#waveSel", m); el.style.display = ""; el.style.left = Math.min(dragX, e.offsetX) + "px"; el.style.width = Math.abs(e.offsetX - dragX) + "px"; $("#edInfo", m).textContent = `选区 ${fmt(a * 1000)} – ${fmt(b * 1000)}`; };
    wave.onmouseup = () => { dragX = null; if (sel && sel[1] - sel[0] < 0.05) { sel = null; $("#waveSel", m).style.display = "none"; } draw(); };
    const apply = async (op, args) => {
      history.push(path);
      try { const r = await api("/api/editor", "POST", { path, op, args }); path = r.path; sel = null; $("#waveSel", m).style.display = "none"; await load(); api("/api/scan/all", "POST", {}).catch(() => {}); }
      catch (e) { toast("编辑失败", e.message, "err"); }
    };
    $("#edCrop", m).onclick = () => sel && apply("trim", { start: sel[0], end: sel[1] });
    $("#edCut", m).onclick = () => sel && apply("cut", { start: sel[0], end: sel[1] });
    $("#edFadeIn", m).onclick = () => apply("fade_in", { ms: 500 });
    $("#edFadeOut", m).onclick = () => apply("fade_out", { ms: 500 });
    $("#edNorm", m).onclick = () => apply("normalize", { lufs: -23 });
    $("#edUndo", m).onclick = async () => { if (!history.length) return; path = history.pop(); await load(); };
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
    const tabs = [["audio", "播放与音频"], ["devices", "设备"], ["hotkeys", "热键"], ["autokeys", "Auto Keys"], ["recorder", "录音"], ["interface", "界面"], ["remote", "遥控与启动"], ["about", "关于"]];
    const m = modal(`<div class="modal-h">设置<span class="x tb">✕</span></div><div class="tabs">${tabs.map(([k, n]) => `<div class="tab ${k === tab ? "on" : ""}" data-tab="${k}">${n}</div>`).join("")}</div><div class="modal-b" id="setBody"></div><div class="modal-f"><button class="btn primary" id="setSave">保存并关闭</button></div>`, "lg");
    const body = $("#setBody", m);
    const specialNames = { stop: "停止", play_pause: "暂停/继续", prev: "上一首", next: "下一首", random: "分类内随机", random_all: "全库随机", prev_category: "上一个分类", next_category: "下一个分类", start_recording: "开始录音", stop_recording: "停止录音", jump_back: "后退 N 秒", jump_forward: "前进 N 秒", volume_down: "音量 -", volume_up: "音量 +", mute: "静音", mode_default: "模式：双路", mode_speakers: "模式：扬声器", mode_mic: "模式：麦克风", mode_next: "切换模式", toggle_autokeys: "开关 Auto Keys", toggle_hotkeys: "开关热键", repeat: "单曲循环", continue: "连播" };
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
          <div class="field"><label>所有分类共用行热键</label><div class="v"><div class="switch ${st.same_hotkeys_all_categories ? "on" : ""}" data-k="same_hotkeys_all_categories"></div></div></div>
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
          <div class="field"><label>最长录音（秒，0=不限）</label><div class="v"><input type="number" id="s_max" value="${st.recorder.max_seconds}"></div></div>`,
        interface: `
          <div class="field"><label>主题</label><div class="v"><select id="s_theme">${["dark", "light"].map((t) => `<option value="${t}" ${st.theme === t ? "selected" : ""}>${t === "dark" ? "深色" : "浅色"}</option>`).join("")}</select></div></div>
          <div class="field"><label>显示热栏</label><div class="v"><div class="switch ${st.ui.show_hotbar ? "on" : ""}" data-k="ui.show_hotbar"></div></div></div>
          <div class="field"><label>热栏行数</label><div class="v"><input type="range" id="s_hbrows" min="1" max="4" value="${st.ui.hotbar_rows}"></div></div>`,
        remote: `
          <div class="field"><label>启用局域网遥控</label><div class="v"><div class="switch ${st.remote.enabled ? "on" : ""}" data-k="remote.enabled"></div></div></div>
          <div class="field"><label>端口</label><div class="v"><input type="number" id="s_port" value="${st.remote.port || 17890}"><span class="hint">0 = 自动；修改后重启生效</span></div></div>
          <div class="field"><label>开机自启</label><div class="v"><div class="switch ${st.autostart ? "on" : ""}" data-k="autostart"></div></div></div>
          <div class="field"><label>静默启动（关窗口驻留托盘）</label><div class="v"><div class="switch ${st.silent_start ? "on" : ""}" data-k="silent_start"></div></div></div>
          <div class="field"><label>检查更新</label><div class="v"><div class="switch ${st.updates.check ? "on" : ""}" data-k="updates.check"></div></div></div>
          <div class="field"><label></label><div class="v"><button class="btn" id="s_connect">打开连接中心（二维码）</button></div></div>`,
        about: `<div class="section">SoundDeck ${"1.0.0"}</div><div class="note">Soundpad 全功能复刻 + 升级：文件夹库自动识别、原名保留与同步重命名、EBU R128 归一化、虚拟麦克风双路输出、Auto Keys、热栏、TTS、录音器、编辑器、局域网遥控、Soundpad Remote Control 兼容接口。<br/>音频引擎：BASS / BASSWASAPI / BASSMIX（un4seen）。视频解码：ffmpeg（imageio-ffmpeg）。</div>`,
      };
      body.innerHTML = T[t] || "";
      $$(".switch[data-k]", body).forEach((el) => el.onclick = () => el.classList.toggle("on"));
    };
    body.dataset.tab = tab; render();
    $$(".tab", m).forEach((el) => el.onclick = () => { $$(".tab", m).forEach((x) => x.classList.remove("on")); el.classList.add("on"); body.dataset.tab = el.dataset.tab; render(); });
    $("#s_refresh", m).onclick = () => settingsDialog("devices");
    $("#s_measure", m).onclick = async () => { try { const r = await api("/api/voice/measure", "POST", { seconds: 5 }); $("#s_voice", m).textContent = r.lufs; toast("语音响度", `${r.lufs} LUFS（${r.device}）`, "ok"); } catch (e) { toast("测量失败", e.message, "err"); } };
    $("#s_vas_pick", m).onclick = async () => { const f = await pickFiles(); if (f && f[0]) $("#s_vas", m).value = f[0]; };
    $("#s_testspk", m).onclick = () => api("/api/sounds/" + (S.lib.sounds[0]?.id || "") + "/play", "POST", { mode: "speakers" }).catch(() => {});
    $("#s_testmic", m).onclick = () => api("/api/sounds/" + (S.lib.sounds[0]?.id || "") + "/play", "POST", { mode: "mic" }).catch(() => {});
    $("#s_vbcable", m).onclick = () => window.pywebview?.api?.open_url?.("https://vb-audio.com/Cable/");
    $("#s_dirpick", m).onclick = async () => { const p = await pickFolder(); if (p) $("#s_dir", m).value = p; };
    $("#s_connect", m).onclick = () => { closeModal(); connectDialog(); };
    $("#akAdd", m).onclick = () => { const stt = S.lib.settings; stt.autokeys.rules = stt.autokeys.rules || []; stt.autokeys.rules.push({ id: Date.now(), enabled: true, key: "V", only_hotkey: true, how: "hold", when: "always", apps: [], lead_ms: 120, tail_ms: 500 }); settingsDialog("autokeys"); };
    $$("[data-sh]", m).forEach((b) => b.onclick = async () => { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { sh[b.dataset.sh] = r.hotkey; $("#sh_" + b.dataset.sh, m).textContent = r.label; } });
    $$("[data-shclear]", m).forEach((b) => b.onclick = () => { delete sh[b.dataset.shclear]; $("#sh_" + b.dataset.shclear, m).textContent = "未设置"; });
    $$("[data-akdel]", m).forEach((b) => b.onclick = () => { S.lib.settings.autokeys.rules.splice(+b.dataset.akdel, 1); settingsDialog("autokeys"); });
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
      if (g("s_speaker") !== undefined && g("s_speaker") !== null) { set("speaker_device", g("s_speaker") || null); set("mic_device", g("s_mic") || null); set("speaker_volume", (+g("s_spkvol")) / 100); set("mic_volume", (+g("s_micvol")) / 100); set("mic_boost_db", +g("s_micboost")); set("recorder.mic_device", g("s_recmic") || ""); }
      if (sw("hotkeys_enabled") !== undefined) { set("hotkeys_enabled", sw("hotkeys_enabled")); set("pass_hotkeys", sw("pass_hotkeys")); set("numpad.enabled", sw("numpad.enabled")); set("numpad.modifier", g("s_nummod")); set("index_hotkeys.enabled", sw("index_hotkeys.enabled")); set("index_hotkeys.modifier", g("s_idxmod")); set("same_hotkeys_all_categories", sw("same_hotkeys_all_categories")); set("special_hotkeys", sh); }
      if (sw("autokeys.enabled") !== undefined) { set("autokeys.enabled", sw("autokeys.enabled")); const rules = $$(".rule[data-ak]", m).map((el) => ({ id: +el.dataset.ak, enabled: true, key: $(".ak-key", el).value, only_hotkey: $(".ak-only", el).checked, how: $(".ak-how", el).value, when: $(".ak-when", el).value, apps: $(".ak-apps", el).value.split(",").map((s) => s.trim()).filter(Boolean), lead_ms: +$(".ak-lead", el).value, tail_ms: 500 })); set("autokeys.rules", rules); }
      if (g("s_fmt")) { set("recorder.format", g("s_fmt")); set("recorder.dir", g("s_dir")); set("recorder.insert", g("s_insert")); set("recorder.normalize", sw("recorder.normalize")); set("recorder.trim_silence", sw("recorder.trim_silence")); set("recorder.max_seconds", +g("s_max") || 0); }
      if (g("s_theme")) { set("theme", g("s_theme")); set("ui.show_hotbar", sw("ui.show_hotbar")); set("ui.hotbar_rows", +g("s_hbrows")); }
      if (g("s_port") !== undefined && g("s_port") !== null && body.dataset.tab === "remote") { set("remote.enabled", sw("remote.enabled")); set("remote.port", +g("s_port")); set("autostart", sw("autostart")); set("silent_start", sw("silent_start")); set("updates.check", sw("updates.check")); }
      try { await api("/api/settings", "POST", patch); if (patch.autostart !== undefined) await api("/api/autostart", "POST", { enabled: patch.autostart }); toast("设置已保存", "", "ok"); applyTheme(patch.theme || st.theme); closeModal(); loadLibrary(); }
      catch (e) { toast("保存失败", e.message, "err"); }
    };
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
  function applyTheme(t) { document.documentElement.dataset.theme = t === "light" ? "light" : "dark"; }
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
    $("#btnTheme").onclick = async () => { const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; applyTheme(t); await api("/api/settings", "POST", { theme: t }); };
    $("#modeBtn").onclick = async () => { const order = ["both", "speakers", "mic"]; const i = order.indexOf(S.state?.playMode || "both"); const m = order[(i + 1) % 3]; await api("/api/player/mode", "POST", { mode: m }); };
    $("#hotkeyBtn").onclick = () => api("/api/hotkeys/toggle", "POST", {});
    $("#autokeyBtn").onclick = () => api("/api/settings", "POST", { autokeys: { enabled: !S.state?.autokeysEnabled } });
    $("#spkVol").oninput = (e) => api("/api/player/volume", "POST", { value: +e.target.value / 100 });
    $("#micVol").oninput = (e) => api("/api/player/mic_volume", "POST", { value: +e.target.value / 100 });
    const sb = $("#seekbar");
    const seekTo = (e) => { const r = sb.getBoundingClientRect(); const p = (e.clientX - r.left) / r.width; api("/api/player/seek", "POST", { ms: p * (S.state?.durationMs || 0) }); };
    sb.addEventListener("mousedown", (e) => { seekTo(e); const mv = (ev) => seekTo(ev); const up = () => { removeEventListener("mousemove", mv); removeEventListener("mouseup", up); }; addEventListener("mousemove", mv); addEventListener("mouseup", up); });
    $("#search").oninput = (e) => { S.search = e.target.value.trim(); renderTable(); };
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
      else if (e.key === "f" && e.ctrlKey) { e.preventDefault(); $("#search").focus(); }
      else if (e.key === "h" && e.ctrlKey && first) { e.preventDefault(); hotkeyDialog(first); }
      else if (e.key === "d" && e.ctrlKey && first) { e.preventDefault(); api(`/api/sounds/${first.id}`, "PATCH", { favorite: !first.favorite }); }
      else if (e.key === "e" && e.ctrlKey && first) { e.preventDefault(); api(`/api/sounds/${first.id}/reveal`, "POST", {}); }
      else if (e.key === "o" && e.ctrlKey && first) { e.preventDefault(); editorDialog(first); }
      else if (e.key === "r" && e.ctrlKey) { e.preventDefault(); recordDialog(); }
      else if (e.key === "t" && e.ctrlKey) { e.preventDefault(); ttsDialog(); }
      else if (e.key === " ") { e.preventDefault(); api("/api/player/play_pause", "POST", {}); }
    });
  }

  // ---------- 启动 ----------
  async function init() {
    applyTheme(localStorage.getItem("sd-theme") || "dark");
    bind();
    await loadLibrary();
    connect();
    // 调试/深链：#settings=hotkeys、#connect、#record、#tts
    const h = (location.hash || "").replace("#", "");
    if (h.startsWith("settings")) setTimeout(() => settingsDialog(h.split("=")[1] || "audio"), 200);
    else if (h === "connect") setTimeout(connectDialog, 200);
    else if (h === "record") setTimeout(recordDialog, 200);
    else if (h === "tts") setTimeout(ttsDialog, 200);
  }
  init();
})();
