/* SoundDeck UI · main 模块（由 app.js 拆分，按 index.html 顺序加载，共享全局作用域） */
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
    // 热键 / 自动键开关：先切换按钮状态（乐观更新），接口失败再回滚；后端重新注册热键约需 1 秒，不必让用户等
    const optimisticToggle = (id, key, req) => {
      const b = $(id); const next = !b.classList.contains("on");
      b.classList.toggle("on", next); if (S.state) S.state[key] = next;
      req().catch((e) => { b.classList.toggle("on", !next); if (S.state) S.state[key] = !next; toast("操作失败", e.message, "err"); });
    };
    $("#hotkeyBtn").onclick = () => optimisticToggle("#hotkeyBtn", "hotkeysEnabled", () => api("/api/hotkeys/toggle", "POST", {}));
    $("#autokeyBtn").onclick = () => optimisticToggle("#autokeyBtn", "autokeysEnabled", () => api("/api/settings", "POST", { autokeys: { enabled: !!S.state?.autokeysEnabled } }));
    $("#spkVol").oninput = (e) => api("/api/player/volume", "POST", { value: +e.target.value / 100 });
    $("#micVol").oninput = (e) => api("/api/player/mic_volume", "POST", { value: +e.target.value / 100 });
    const sb = $("#seekbar");
    const seekTo = (e) => { const r = sb.getBoundingClientRect(); const p = (e.clientX - r.left) / r.width; api("/api/player/seek", "POST", { ms: p * (S.state?.durationMs || 0) }); };
    sb.addEventListener("mousedown", (e) => { seekTo(e); const mv = (ev) => seekTo(ev); const up = () => { removeEventListener("mousemove", mv); removeEventListener("mouseup", up); }; addEventListener("mousemove", mv); addEventListener("mouseup", up); });
    $("#search").oninput = (e) => { S.search = e.target.value.trim(); clearTimeout(S.searchTimer); S.searchTimer = setTimeout(renderTable, 180); };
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
    $("#btnAddFiles").onclick = async () => { const files = await pickFiles(); if (files?.length) { try { const r = await api("/api/sounds", "POST", { paths: files }); const sk = r.skipped?.length ? `，${r.skipped.length} 个文件不存在已跳过` : ""; toast("已添加", `${r.added.length} 个声音${sk}`, r.added.length ? "ok" : "warn"); loadLibrary(); } catch (e) { toast("添加失败", e.message, "err"); } } };
    $("#btnAddFolder2").onclick = () => folderDialog();
    $("#btnPackImport").onclick = async () => { const f = await pickFiles(); if (!f?.[0]) return; try { const r = await api("/api/packs/import", "POST", { path: f[0] }); toast("已导入声音包", `新增 ${r.added} 个声音，恢复 ${r.hotkeys} 个热键`, "ok"); loadLibrary(); } catch (e) { toast("导入失败", e.message, "err"); } };
    $("#btnScanAll").onclick = async () => { const r = await api("/api/scan/all", "POST", {}); toast("扫描完成", `新增 ${r.added} · 移除 ${r.removed} · 更新 ${r.updated}`, "ok"); };
    $("#btnImportSoundpad").onclick = async () => { try { const r = await api("/api/import/soundpad", "POST", {}); toast("导入完成", `${r.imported} 个声音`, "ok"); } catch (e) { toast("导入失败", e.message, "err"); } };
    $("#btnHotbarToggle").onclick = (e) => { $("#hotbarWrap").classList.toggle("collapsed"); e.target.textContent = $("#hotbarWrap").classList.contains("collapsed") ? "展开" : "收起"; };
    $("#btnHotbarAddPage").onclick = () => { S.lib.hotbar.pages.push([]); api("/api/hotbar/pages", "POST", { pages: S.lib.hotbar.pages }); loadLibrary(); };
    $("#hotbarPages").onclick = (e) => { if (e.target.dataset.pg !== undefined) { S.page = +e.target.dataset.pg; renderHotbar(); } };
    $("#hotbarGrid").addEventListener("contextmenu", (e) => { const t = e.target.closest("[data-tile]"); if (!t) return; e.preventDefault(); const id = t.dataset.tile; const s = S.lib.sounds.find((x) => x.id === id); const colors = ["#334155", "#4f8cff", "#2fb67c", "#f5a524", "#ef4444", "#8b5cf6", "#0ea5e9"]; showCtx(e.clientX, e.clientY, [{ label: "播放", action: () => play(s) }, { label: "设置热键…", action: async () => { try { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { await api("/api/hotbar/hotkey", "POST", { soundId: id, hotkey: r.hotkey }); loadLibrary(); } else if (r.blocked) toast("该按键不可用", r.blocked, "err"); } catch (e) { toast("设置热键失败", e.message, "err"); } } }, { sep: true }, ...colors.map((c) => ({ label: `颜色 ${c}`, action: () => api("/api/hotbar/color", "POST", { soundId: id, color: c }).then(loadLibrary) })), { label: "移除颜色", action: () => api("/api/hotbar/color", "POST", { soundId: id, color: null }).then(loadLibrary) }, { sep: true }, { label: "从热栏移除", danger: true, action: () => hotbarToggle(id, false) }]); });
    $("#hotbarGrid").onclick = (e) => { if (e.target.id === "tileAdd") { toast("拖动声音到热栏", "或右键声音选择「添加到热栏」"); return; } const t = e.target.closest("[data-tile]"); if (t) play(S.lib.sounds.find((x) => x.id === t.dataset.tile)); };
    $("#soundRows").addEventListener("click", (e) => {
      const tr = e.target.closest("tr"); if (!tr) return;
      const hk = e.target.closest("[data-hk]"); if (hk) { const s = S.lib.sounds.find((x) => x.id === hk.dataset.hk); hotkeyDialog(s); return; }
      selectRow(tr, e);
    });
    $("#soundRows").addEventListener("dblclick", (e) => { const tr = e.target.closest("tr"); if (!tr || e.target.tagName === "INPUT") return; play(S.lib.sounds.find((s) => s.id === tr.dataset.id)); });
    $("#soundRows").addEventListener("contextmenu", (e) => { const tr = e.target.closest("tr"); if (!tr) return; e.preventDefault(); if (!S.selected.has(tr.dataset.id)) selectRow(tr, e); const s = S.lib.sounds.find((x) => x.id === tr.dataset.id); soundCtx(e, s); });
    document.addEventListener("click", (e) => { const tg = e.target.closest("[data-toggle-cat]"); if (tg) { const id = tg.dataset.toggleCat; S.collapsedCats.has(id) ? S.collapsedCats.delete(id) : S.collapsedCats.add(id); renderSidebar(); return; } const cat = e.target.closest("[data-cat]"); if (cat) { S.currentCat = cat.dataset.cat; renderSidebar(); renderTable(); api("/api/select", "POST", { categoryId: S.currentCat.startsWith("__") ? null : S.currentCat }).catch(() => {}); } const fo = e.target.closest("[data-folder]"); if (fo) { const f = S.lib.folders.find((x) => x.id === fo.dataset.folder); S.currentCat = f.categoryId; renderSidebar(); renderTable(); } if (e.target.id === "btnAddCat") { const n = prompt("分类名称：", "新分类"); if (n) api("/api/categories", "POST", { name: n }).then(loadLibrary); } if (e.target.closest("#btnAddFolder")) folderDialog(); });
    $("#categoryTree").addEventListener("contextmenu", (e) => { const el = e.target.closest("[data-cat]"); if (!el) return; e.preventDefault(); const c = catById(el.dataset.cat); showCtx(e.clientX, e.clientY, [{ label: "重命名", action: async () => { const n = prompt("分类名称：", c.name); if (n) { await api(`/api/categories/${c.id}`, "PATCH", { name: n }); loadLibrary(); } } }, { label: "新建子分类", action: async () => { const n = prompt("子分类名称：", "新分类"); if (n) { await api("/api/categories", "POST", { name: n, parentId: c.id }); loadLibrary(); } } }, { label: "设置随机播放热键…", action: async () => { try { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { await api(`/api/categories/${c.id}`, "PATCH", { hotkey: r.hotkey }); loadLibrary(); } else if (r.blocked) toast("该按键不可用", r.blocked, "err"); } catch (e) { toast("设置热键失败", e.message, "err"); } } }, { label: "删除分类（声音移到默认）", danger: true, action: async () => { if (confirm(`删除分类「${c.name}」？`)) { await api(`/api/categories/${c.id}?delete_sounds=false`, "DELETE"); loadLibrary(); } } }]); });
    // 拖拽：声音行 → 分类（跨分类移动）；顶层分类 → 分类（排序）
    const tree = $("#categoryTree");
    tree.addEventListener("dragstart", (e) => {
      const cat = e.target.closest("[data-catdrag]");
      if (cat) { e.dataTransfer.setData("text/cat", cat.dataset.cat); return; }
      const row = e.target.closest("tr[data-id]");
      if (row) e.dataTransfer.setData("text/sid", row.dataset.id);
    });
    tree.addEventListener("dragover", (e) => e.preventDefault());
    tree.addEventListener("drop", async (e) => {
      e.preventDefault();
      const catEl = e.target.closest("[data-cat]");
      const sid = e.dataTransfer.getData("text/sid");
      if (sid && catEl) { await api(`/api/sounds/${sid}`, "PATCH", { categoryId: catEl.dataset.cat }).then(loadLibrary).catch(() => {}); return; }
      const dragCat = e.dataTransfer.getData("text/cat");
      if (dragCat && catEl && dragCat !== catEl.dataset.cat) {
        const roots = S.lib.categories.map((c) => c.id);
        const from = roots.indexOf(dragCat), to = roots.indexOf(catEl.dataset.cat);
        if (from >= 0 && to >= 0) { roots.splice(to, 0, roots.splice(from, 1)[0]); await api("/api/categories/reorder", "POST", { ids: roots }).then(loadLibrary).catch(() => {}); }
      }
    });
    document.addEventListener("click", (e) => { const gp = e.target.closest("[data-group]"); if (gp) { S.currentCat = "__group:" + gp.dataset.group; renderSidebar(); renderTable(); } });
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
    refreshDevices(); // 后台预热设备列表，设置/向导弹窗即时打开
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
    el.onclick = () => { const target = r.installer_url || r.portable_url || r.url; if (window.pywebview?.api?.open_url) window.pywebview.api.open_url(target); else window.open(target, "_blank"); el.remove(); };
    $("#toasts").appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .3s"; setTimeout(() => el.remove(), 300); }, 15000);
  }
  async function checkUpdateOnce() {
    if (!S.lib.settings.updates?.check) return;
    try { const r = await api("/api/update/check"); if (r.update) offerUpdate(r); } catch (e) { /* 静默 */ }
  }

  init();
