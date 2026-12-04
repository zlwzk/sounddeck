/* SoundDeck UI · panels 模块（由 app.js 拆分，按 index.html 顺序加载，共享全局作用域） */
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
      ${wfs.length ? wfs.map((w) => `<div class="wf-card ${runningId === w.id ? "wf-running" : ""}"><div class="name">${esc(w.name)}${w.schedule?.enabled ? ` <span class="hint" title="${esc(w.schedule.type === "daily" ? (S.lang === "en" ? "Daily " : "每天 ") + w.schedule.time : (S.lang === "en" ? "Every " : "每 ") + w.schedule.intervalMin + (S.lang === "en" ? " min" : " 分钟"))}">⏰</span>` : ""}</div><div class="steps">${(w.steps || []).map((st, i) => { const s = S.lib.sounds.find((x) => x.id === st.soundId); const c = catById(st.categoryId); const en = S.lang === "en"; const lbl = { sound: s ? s.title : "?", random: c ? (en ? "Random in " : "随机：") + c.name : en ? "Random (library)" : "全库随机", delay: en ? "Wait" : "等待", stop_all: en ? "Stop & clear" : "停止并清空", mode: (en ? "Mode → " : "模式 → ") + ({ both: en ? "Both" : "双路", speakers: en ? "Speakers" : "扬声器", mic: en ? "Mic" : "麦克风" }[st.mode] || st.mode), volume: `${st.target === "mic" ? (en ? "Mic" : "麦克风") : (en ? "Speakers" : "扬声器")} ${Math.round((st.volume ?? 1) * 100)}%` }[st.type || "sound"] || st.type; return `${i + 1}. ${esc(lbl)} → ${en ? "wait " : "等 "}${((st.delayMs || 0) / 1000).toFixed(1)}s`; }).join("<br>")}${w.repeat ? `<br>${S.lang === "en" ? "Repeat" : "重复"} ×${w.repeat}` : ""}</div>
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
    const sc = wf?.schedule || null;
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
      <div class="section">${S.lang === "en" ? "Schedule" : "定时触发"}</div>
      <div class="field"><label>${S.lang === "en" ? "Enable schedule" : "启用定时"}</label><div class="v"><div class="switch ${sc?.enabled ? "on" : ""}" id="wfScEn"></div><span class="hint">${S.lang === "en" ? "Runs automatically while SoundDeck is running (e.g. hourly chime)" : "SoundDeck 运行期间自动执行，如整点报时"}</span></div></div>
      <div class="field"><label>${S.lang === "en" ? "Mode" : "方式"}</label><div class="v"><select id="wfScType"><option value="daily" ${sc?.type !== "interval" ? "selected" : ""}>${S.lang === "en" ? "Daily at time" : "每天固定时间"}</option><option value="interval" ${sc?.type === "interval" ? "selected" : ""}>${S.lang === "en" ? "Every N minutes" : "每隔 N 分钟"}</option></select><input type="text" id="wfScTime" value="${esc(sc?.time || "09:00")}" placeholder="HH:MM" style="width:90px"><input type="number" id="wfScInt" min="1" max="1440" value="${sc?.intervalMin || 60}" style="width:90px"><span class="hint">${S.lang === "en" ? "HH:MM / minutes" : "HH:MM 或 分钟数"}</span></div></div>
      <div class="note">${S.lang === "en" ? "Example: applause (wait 2s) → cheer. Great for timing jokes or BGM sequences." : "示例：鼓掌（等 2 秒）→ 欢呼。适合连播梗、串场 BGM、定时提醒。"}</div></div>
      <div class="modal-f">${wf ? `<button class="btn danger" id="wfDel">${S.lang === "en" ? "Delete" : "删除"}</button>` : ""}<button class="btn primary" id="wfSave">${S.lang === "en" ? "Save" : "保存"}</button>${!wf ? `<button class="btn primary" id="wfSaveRun">${S.lang === "en" ? "Save & run" : "保存并运行"}</button>` : ""}</div>`, "lg");
    const collect = () => ({ id: wf?.id, name: $("#wfName", m).value.trim() || "任务流", repeat: +$("#wfRepeat", m).value || 0, schedule: $("#wfScEn", m).classList.contains("on") ? { type: $("#wfScType", m).value, time: $("#wfScTime", m).value.trim() || "09:00", intervalMin: +$("#wfScInt", m).value || 60, enabled: true } : null, steps: $$("[data-step]", m).map((el) => { const t = $(".st-type", el).value; const base = { type: t, delayMs: +$(".st-delay", el).value || 0 }; if (t === "sound") return { ...base, soundId: $(".st-sound", el).value }; if (t === "random") return { ...base, categoryId: $(".st-cat", el).value || undefined }; if (t === "mode") return { ...base, mode: $(".st-mode", el).value }; if (t === "volume") return { ...base, target: $(".st-target", el).value, volume: (+$(".st-vol", el).value || 0) / 100 }; return base; }) });
    $("#wfScEn", m).onclick = (e) => e.target.classList.toggle("on");
    $("#wfAdd", m).onclick = () => { $("#wfSteps", m).insertAdjacentHTML("beforeend", stepHtml({ type: "sound", soundId: S.lib.sounds[0]?.id, delayMs: 0 }, $$("[data-step]", m).length)); };
    $("#wfSteps", m).onclick = (e) => { const row = e.target.closest("[data-step]"); if (!row) return; const rows = $$("[data-step]", m); const i = rows.indexOf(row); if (e.target.classList.contains("st-rm")) row.remove(); else if (e.target.classList.contains("st-up") && i > 0) $("#wfSteps", m).insertBefore(row, rows[i - 1]); else if (e.target.classList.contains("st-down") && i < rows.length - 1) $("#wfSteps", m).insertBefore(rows[i + 1], row); };
    $("#wfSteps", m).onchange = (e) => { if (!e.target.classList.contains("st-type")) return; const row = e.target.closest("[data-step]"); const i = $$("[data-step]", m).indexOf(row); const st = collect().steps[i]; row.outerHTML = stepHtml(st, i); };
    $("#wfSave", m).onclick = async () => { try { await api("/api/workflows", "POST", collect()); toast(S.lang === "en" ? "Saved" : "已保存", "", "ok"); closeModal(); renderDrawer(); } catch (err) { toast(S.lang === "en" ? "Save failed" : "保存失败", err.message, "err"); } };
    const run = $("#wfSaveRun", m); if (run) run.onclick = async () => { try { const w = await api("/api/workflows", "POST", collect()); await api(`/api/workflows/${w.id}/run`, "POST", {}); closeModal(); renderDrawer(); } catch (err) { toast(S.lang === "en" ? "Failed" : "失败", err.message, "err"); } };
    const del = $("#wfDel", m); if (del) del.onclick = async () => { await api(`/api/workflows/${wf.id}`, "DELETE"); closeModal(); renderDrawer(); };
  }

  // ---------- 统计面板 ----------
  function downloadFile(name, text, mime) {
    const b = new Blob([text], { type: mime });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(b);
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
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
      <div class="section">${S.lang === "en" ? "Recent plays" : "播放历史明细"}</div>
      <div id="stHistory"><div class="note">…</div></div>
      <div class="modal-f" style="margin-top:10px"><button class="btn ghost" id="stCsv">${S.lang === "en" ? "Export CSV" : "导出 CSV"}</button><button class="btn ghost" id="stJson">${S.lang === "en" ? "Export JSON" : "导出 JSON"}</button></div>
      <div class="section">${S.lang === "en" ? "Most played" : "最常播放"}</div>
      ${st.top.filter((x) => x.count).map((x, i) => `<div class="hbar"><span class="n">${i + 1}. ${esc(x.title)}</span><div class="bar"><i style="width:${Math.round(x.count / Math.max(1, st.top[0]?.count || 1) * 100)}%"></i></div><span class="c">${x.count}</span></div>`).join("")}
      <div class="section">${S.lang === "en" ? "Never played (cleanup candidates)" : "从未播放（清理候选）"}</div>
      ${st.unused.map((x) => `<div class="hbar"><span class="n">${esc(x.title)}</span><button class="btn ghost" data-unrm="${x.id}" style="height:24px;padding:0 8px">${S.lang === "en" ? "Remove" : "移除"}</button></div>`).join("") || `<div class="note">${S.lang === "en" ? "None" : "没有"}</div>`}
      </div>`, "lg");
    m.onclick = async (e) => { const b = e.target.closest("[data-unrm]"); if (b) { await api(`/api/sounds/${b.dataset.unrm}`, "DELETE"); toast(S.lang === "en" ? "Removed" : "已移除"); statsDialog(); } };
    let hist = [];
    api("/api/history?limit=200").then((r) => {
      hist = r.items || [];
      $("#stHistory").innerHTML = hist.slice(0, 30).map((h) => `<div class="hbar"><span class="n" title="${esc(h.title)}">${esc(h.title)}</span><span class="hint">${esc(h.category)} · ${new Date(h.at).toLocaleString()}</span></div>`).join("") || `<div class="note">${S.lang === "en" ? "No history yet" : "暂无播放记录"}</div>`;
    }).catch(() => {});
    $("#stCsv").onclick = () => {
      const rows = [["时间", "标题", "分类", "触发方式"], ...hist.map((h) => [new Date(h.at).toLocaleString(), h.title, h.category, h.by])];
      downloadFile("sounddeck-history.csv", rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\r\n"), "text/csv;charset=utf-8");
    };
    $("#stJson").onclick = () => downloadFile("sounddeck-history.json", JSON.stringify(hist, null, 2), "application/json");
  }

  // ---------- 音效库市场（Freesound） ----------
  async function marketDialog() {
    const key = S.lib.settings.market?.freesound_key || "";
    const m = modal(`<div class="modal-h">${S.lang === "en" ? "Sound market" : "音效市场"}<span class="x tb">✕</span></div><div class="modal-b">
      <div class="field"><label>${S.lang === "en" ? "Source" : "数据源"}</label><div class="v">
        <select id="mkSrc">
          <option value="freesound">Freesound</option>
          <option value="uwupad">UwUpad</option>
        </select></div></div>
      <div class="field" id="mkKeyRow"><label>API Key</label><div class="v"><input type="text" id="mkKey" value="${esc(key)}" placeholder="${S.lang === "en" ? "Free key from freesound.org/apiv2/apply" : "在 freesound.org/apiv2/apply 免费申请"}"><button class="btn" id="mkSaveKey">${S.lang === "en" ? "Save" : "保存"}</button></div></div>
      <div class="field"><label>${S.lang === "en" ? "Search" : "搜索"}</label><div class="v"><input type="text" id="mkQ" placeholder="${S.lang === "en" ? "e.g. applause, laugh, ding" : "例如：applause, laugh, ding"}" value="applause"><button class="btn primary" id="mkGo">${S.lang === "en" ? "Search" : "搜索"}</button></div></div>
      <div id="mkResults"><div class="note">${S.lang === "en" ? "Downloads go to your recordings folder and are added to the library. Preview MP3 (128k) from Freesound." : "下载的音效保存到录音目录并自动加入库（Freesound 预览 MP3 128k，CC 授权，请遵守各音效许可）。"}</div></div></div>`, "lg");
    const en = S.lang === "en";
    let src = "freesound";
    $("#mkSaveKey", m).onclick = () => api("/api/settings", "POST", { market: { freesound_key: $("#mkKey", m).value.trim() } }).then(() => { S.lib.settings.market = { freesound_key: $("#mkKey", m).value.trim() }; toast(en ? "Saved" : "已保存"); });
    $("#mkSrc", m).onchange = () => {
      src = $("#mkSrc", m).value;
      $("#mkKeyRow", m).style.display = src === "freesound" ? "" : "none";
      $("#mkQ", m).value = "";
      $("#mkResults", m).innerHTML = `<div class="note">${src === "uwupad" ? (en ? "UwUpad: community sound effects, no key required." : "UwUpad：社区音效，无需 Key。") : (en ? "Downloads go to your recordings folder and are added to the library." : "下载的音效保存到录音目录并自动加入库。")}</div>`;
    };
    $("#mkGo", m).onclick = async () => {
      const box = $("#mkResults", m); box.innerHTML = `<div class="note">${en ? "Searching…" : "搜索中…"}</div>`;
      try {
        const q = $("#mkQ", m).value;
        const r = src === "uwupad"
          ? await api(`/api/uwupad/search?q=${encodeURIComponent(q)}`)
          : await api(`/api/market/search?q=${encodeURIComponent(q)}`);
        box.innerHTML = (r.results || []).map((x) => {
          const meta = src === "uwupad"
            ? `${esc(x.user)} · ${x.duration}s · ♥${x.likes} · ⇩${x.downloads}`
            : `${esc(x.user)} · ${x.duration}s · ${esc(x.license)}`;
          const prev = src === "uwupad" ? "" : `<button class="btn" data-mkprev="${esc(x.preview)}">▶</button>`;
          return `<div class="q-item"><span class="t">${esc(x.name)} <span class="hint">${meta}</span></span>${prev}<button class="btn primary" data-mkdl="${x.id}" data-name="${esc(x.name)}" data-ext="${esc(x.extension || "mp3")}">⇩</button></div>`;
        }).join("") || `<div class="note">${en ? "No results" : "没有结果"}</div>`;
      } catch (e) { box.innerHTML = `<div class="note" style="color:var(--danger)">${esc(e.message)}</div>`; }
    };
    let cur = null;
    m.onclick = async (e) => {
      const p = e.target.closest("[data-mkprev]"); if (p) { cur?.pause(); cur = new Audio(p.dataset.mkprev); cur.volume = 0.5; cur.play(); return; }
      const d = e.target.closest("[data-mkdl]"); if (d) {
        d.disabled = true; d.textContent = "…";
        try {
          const url = src === "uwupad" ? "/api/uwupad/download" : "/api/market/download";
          const payload = src === "uwupad" ? { id: d.dataset.mkdl, name: d.dataset.name, extension: d.dataset.ext } : { id: d.dataset.mkdl, name: d.dataset.name };
          const r = await api(url, "POST", payload);
          toast(en ? "Added" : "已加入库", r.title, "ok"); d.textContent = "✓";
        } catch (err) { toast(en ? "Download failed" : "下载失败", err.message, "err"); d.disabled = false; d.textContent = "⇩"; }
      }
    };
    if (src === "freesound" && key) $("#mkGo", m).click();
  }

