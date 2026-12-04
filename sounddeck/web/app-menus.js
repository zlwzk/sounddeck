/* SoundDeck UI · menus 模块（由 app.js 拆分，按 index.html 顺序加载，共享全局作用域） */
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
      ...(S.lib.groups || []).map((g) => { const on = (g.soundIds || []).includes(s.id); return { label: `${on ? "✓" : "☆"} ${g.name}`, action: async () => { await api(`/api/groups/${g.id}/toggle`, "POST", { soundId: s.id }); loadLibrary(); } }; }),
      { label: "新建收藏分组…", action: async () => { const n = prompt("分组名称：", "新分组"); if (n) { await api("/api/groups", "POST", { name: n }); loadLibrary(); } } },
      { label: "重命名（同步源文件）", key: "F2", action: () => startRename($(`tr[data-id="${s.id}"]`)) },
      { label: "替换音频…", action: async () => { const f = await pickFiles(); if (f?.[0]) { try { const r = await api(`/api/sounds/${s.id}/replace`, "POST", { path: f[0] }); toast("已替换音频", `${s.title} → ${r.filename}`, "ok"); loadLibrary(); } catch (e) { toast("替换失败", e.message, "err"); } } } },
      { label: "导出为声音包…", action: async () => { const target = await pickSave(s.title + ".sdpack"); if (!target) return; try { const r = await api("/api/packs/export", "POST", { ids: [s.id], path: target }); toast("已导出声音包", r.path, "ok"); } catch (e) { toast("导出失败", e.message, "err"); } } },
      { label: "设置热键…", key: "Ctrl+H", action: () => hotkeyDialog(s) },
      { label: "清除热键", action: s.hotkey ? () => api(`/api/sounds/${s.id}`, "PATCH", { hotkey: null }) : null },
      { label: T("语音触发词…"), action: () => voiceTriggerDialog(s) },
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

