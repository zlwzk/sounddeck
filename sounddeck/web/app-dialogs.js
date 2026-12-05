/* SoundDeck UI · dialogs 模块（由 app.js 拆分，按 index.html 顺序加载，共享全局作用域） */
  // ---------- 首次使用向导 ----------
  async function wizard() {
    const st = S.lib.settings;
    const themes = [["dark", "linear-gradient(135deg,#0f1117,#1b2030)"], ["light", "linear-gradient(135deg,#f4f6fb,#dbe7ff)"], ["sakura", "linear-gradient(135deg,#fff0f4,#f08fb0)"], ["cyber", "linear-gradient(135deg,#070b14,#00d4ff)"], ["ocean", "linear-gradient(135deg,#eef6f9,#17b0a3)"]];
    const en = S.lang === "en";
    const m = modal(`<div class="modal-h">${en ? "Welcome to SoundDeck" : "欢迎使用 SoundDeck"}<span class="x tb">✕</span></div><div class="modal-b">
      <div class="wizard-dots">${[1, 2, 3, 4, 5].map((i) => `<i data-dot="${i}" class="${i === 1 ? "on" : ""}"></i>`).join("")}</div>
      <div class="wizard-step on" data-ws="1"><div class="section">${en ? "1 · Theme & language" : "1 · 主题与语言"}</div><div class="theme-swatches">${themes.map(([k, g]) => `<div class="swatch ${st.theme === k ? "on" : ""}" data-theme-pick="${k}" style="background:${g}" title="${k}"></div>`).join("")}</div><div class="field" style="margin-top:12px"><label>${en ? "Language" : "语言"}</label><div class="v"><select id="wzLang"><option value="zh" ${S.lang === "zh" ? "selected" : ""}>中文</option><option value="en" ${S.lang === "en" ? "selected" : ""}>English</option></select></div></div></div>
      <div class="wizard-step" data-ws="2"><div class="section">${en ? "2 · Virtual microphone (so others hear your sounds)" : "2 · 虚拟麦克风（让对方听到音效）"}</div>
        <div class="note" id="wzMicNote">${en ? "Detecting virtual audio device…" : "正在检测虚拟声卡…"}</div>
        <div class="field"><label>${en ? "Mic output" : "虚拟麦输出"}</label><div class="v"><select id="wzMic"><option value="">${en ? "Auto detect" : "自动识别"}</option></select><button class="btn" id="wzVb" style="display:none">${en ? "Open VB-Cable page" : "打开 VB-Cable 页面"}</button></div></div>
        <div class="field"><label>${en ? "Test" : "测试"}</label><div class="v"><button class="btn" id="wzTestMic">🎙 ${en ? "Play test sound to mic" : "向麦克风播放测试音"}</button><span class="hint">${en ? "In your voice app choose 'CABLE Output' as microphone, then play" : "在语音软件里把麦克风设为「CABLE Output」后再点测试"}</span></div></div></div>
      <div class="wizard-step" data-ws="3"><div class="section">${en ? "3 · Add your first folder" : "3 · 添加第一个文件夹"}</div><div class="note">${en ? "Pick a folder of mp3/wav/mp4… SoundDeck indexes it and keeps it in sync automatically." : "选择一个装满 mp3 / wav / mp4 的文件夹，自动识别全部音视频并保持同步（增删改名实时反映）。"}</div><button class="btn primary" id="wzFolder">📂 ${en ? "Choose folder" : "选择文件夹"}</button> <button class="btn" id="wzFiles">＋ ${en ? "Add files" : "添加文件"}</button></div>
      <div class="wizard-step" data-ws="4"><div class="section">${en ? "4 · Set your first hotkey" : "4 · 设置第一个热键"}</div><div class="note">${en ? "Works in any game or app, even fullscreen." : "在任何游戏 / 程序中全局生效，全屏也可用。"}</div><div class="field"><label>${en ? "Sound" : "声音"}</label><div class="v"><select id="wzSound">${S.lib.sounds.slice(0, 200).map((s) => `<option value="${s.id}">${esc(s.title)}</option>`).join("")}</select></div></div><div class="field"><label>${en ? "Hotkey" : "热键"}</label><div class="v"><span class="hk" id="wzHk" style="padding:4px 10px;border:1px solid var(--line-2);border-radius:6px">${en ? "Not set" : "未设置"}</span><button class="btn" id="wzCap">${en ? "Record" : "录制"}</button></div></div></div>
      <div class="wizard-step" data-ws="5"><div class="section">${en ? "5 · All set" : "5 · 一切就绪"}</div><div class="note">${en ? "Tips: hold Ctrl and hover a row to preview · right-click a sound for queue/tags/slice · the ☰ button opens the queue & workflow panel · 📊 shows play statistics." : "小贴士：按住 Ctrl 悬停可试听 · 右键声音可「下一首播放 / 标签 / 切片」· ☰ 打开队列与任务流 · 📊 查看播放统计 · ▮▮ 开关悬浮窗。"}</div></div>
      </div><div class="modal-f"><button class="btn" id="wzSkip">${en ? "Skip" : "跳过"}</button><button class="btn primary" id="wzNext">${en ? "Next" : "下一步"}</button></div>`, "lg");
    // 设备列表后台填充，不阻塞弹窗出现
    api("/api/devices").catch(() => ({ devices: [], mic: null })).then((dev) => {
      const sel = $("#wzMic", m); if (sel) sel.innerHTML = `<option value="">${en ? "Auto detect" : "自动识别"}</option>` + dev.devices.map((d) => `<option value="${esc(d.id)}" ${st.mic_device === d.id ? "selected" : ""}>${esc(d.name)}</option>`).join("");
      const note = $("#wzMicNote", m); if (note) note.innerHTML = dev.mic ? (en ? `Detected: <b>${esc(dev.mic)}</b> ✓` : `已检测到：<b>${esc(dev.mic)}</b> ✓`) : (en ? "Not detected. Install the free VB-Audio Virtual Cable, then select CABLE Input here." : "未检测到虚拟声卡。请安装免费的 VB-Audio Virtual Cable（安装后无需重启），然后在这里选择 CABLE Input。");
      const vb = $("#wzVb", m); if (vb) vb.style.display = dev.mic ? "none" : "";
    });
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
    $("#wzCap", m).onclick = async () => { try { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { hk = r.hotkey; $("#wzHk", m).textContent = r.label; } else if (r.blocked) toast("该按键不可用", r.blocked, "err"); } catch (e) { toast("设置热键失败", e.message, "err"); } };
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
      const lk = (r.locked || []).length;
      toast("已移除", `${(r.removed || ids).length} 个${lk ? `，${lk} 个文件被占用未删除` : ""}`, lk ? "warn" : "ok");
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
    toast("已移动", `${ids.length} 个 → ${(catById(cid) || {}).name || ""}`, "ok");
  }
  async function tagBatchDialog(ids) {
    if (!ids?.length) return;
    const all = new Set(); S.lib.sounds.forEach((x) => (x.tags || []).forEach((t) => all.add(t)));
    const en = S.lang === "en";
    const m = modal(`<div class="modal-h">${en ? "Batch tags" : "批量打标签"}（${ids.length}）<span class="x tb">✕</span></div><div class="modal-b">
      <div class="field"><label>${en ? "Tags" : "标签"}</label><div class="v"><input type="text" id="btTags" placeholder="${en ? "comma separated" : "逗号分隔，例如：鼓掌, 搞笑"}"></div></div>
      <div class="field"><label>${en ? "Mode" : "方式"}</label><div class="v"><select id="btMode"><option value="add">${en ? "Append" : "追加到现有标签"}</option><option value="set">${en ? "Overwrite" : "覆盖为所选标签"}</option><option value="remove">${en ? "Remove" : "移除所选标签"}</option></select></div></div>
      <div id="btSuggest">${[...all].sort().map((t) => `<span class="tag" data-btg="${esc(t)}">${esc(t)}</span>`).join(" ")}</div>
      </div><div class="modal-f"><button class="btn" id="btCancel">${en ? "Cancel" : "取消"}</button><button class="btn primary" id="btSave">${en ? "Apply" : "应用"}</button></div>`, "sm");
    $("#btSuggest", m).onclick = (e) => { const t = e.target.closest("[data-btg]"); if (!t) return; const inp = $("#btTags", m); const parts = inp.value.split(",").map((x) => x.trim()).filter(Boolean); if (!parts.includes(t.dataset.btg)) parts.push(t.dataset.btg); inp.value = parts.join(", "); };
    $("#btCancel", m).onclick = closeModal;
    $("#btSave", m).onclick = async () => {
      const tags = $("#btTags", m).value.split(",").map((x) => x.trim()).filter(Boolean);
      if (!tags.length) { toast(en ? "No tags" : "未填写标签", "", "warn"); return; }
      try { await api("/api/sounds/tags", "POST", { ids, tags, mode: $("#btMode", m).value }); toast(en ? "Applied" : "已应用", `${ids.length} 个`, "ok"); closeModal(); loadLibrary(); }
      catch (e) { toast(en ? "Failed" : "操作失败", e.message, "err"); }
    };
  }
  function moveDialog(ids) {    const cats = S.lib.categories || [];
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
      <button class="btn ghost" id="bbTags">打标签</button>
      <button class="btn ghost" id="bbQueue">加入队列</button>
      <button class="btn ghost" id="bbHotbar">加到热栏</button>
      <button class="btn danger" id="bbDel">从列表移除</button>
      <button class="btn danger" id="bbTrash">移除并回收站文件</button>
      <button class="btn ghost" id="bbClear" title="取消选择 (Esc)">✕</button>`;
    bar.classList.add("show");
    $("#bbMove", bar).onclick = () => batchMove($("#bbCat", bar).value);
    $("#bbFav", bar).onclick = () => batchPatch({ favorite: true }, "已收藏");
    $("#bbTags", bar).onclick = () => tagBatchDialog(batchIds());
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
    const m = modal(`<div class="modal-h">设置热键<span class="x tb">✕</span></div><div class="modal-b"><div class="hotkey-capture" id="hkCap">点击此处，然后按下组合键…</div><div class="note">推荐 Ctrl / Alt / Shift + 字母 / F 键，或鼠标侧键加修饰键；已避开 Alt+F4、Win 组合、Esc、方向键、WASD、空格等系统 / 游戏常用键。Esc 取消。</div></div><div class="modal-f"><button class="btn danger" id="hkClear">清除热键</button><button class="btn" id="hkCancel">取消</button></div>`, "sm");
    const cap = $("#hkCap", m);
    cap.onclick = async () => {
      cap.className = "hotkey-capture wait"; cap.textContent = "请按下组合键…";
      try { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { await api(`/api/sounds/${s.id}`, "PATCH", { hotkey: r.hotkey }); toast("热键已设置", r.label, "ok"); closeModal(); } else if (r.blocked) { cap.className = "hotkey-capture"; cap.textContent = "✕ " + r.blocked; toast("该按键不可用", r.blocked, "err"); } else { cap.className = "hotkey-capture"; cap.textContent = "已取消，点击重试"; } }
      catch (e) { cap.textContent = e.message; cap.className = "hotkey-capture"; }
    };
    $("#hkClear", m).onclick = async () => { await api(`/api/sounds/${s.id}`, "PATCH", { hotkey: null }); closeModal(); };
    $("#hkCancel", m).onclick = closeModal;
  }

  async function voiceTriggerDialog(s) {
    const en = S.lang === "en";
    const m = modal(`<div class="modal-h">${en ? "Voice trigger" : "语音触发词"}<span class="x tb">✕</span></div><div class="modal-b">
      <div class="note">${en ? `Speak this phrase to play “${esc(s.title)}”. Use short, distinctive words; separate alternatives with commas.` : `说出触发词即播放「${esc(s.title)}」。建议 2～4 个字、不易误触发；多个词用逗号分隔。需先在 设置 → 语音触发 中开启。`}</div>
      <div class="field"><label>${en ? "Trigger phrase(s)" : "触发词"}</label><div class="v"><input type="text" id="vtInp" value="${esc(s.voiceTrigger || "")}" placeholder="${en ? "e.g. 鼓掌, applause" : "例如：鼓掌，掌声"}"></div></div>
      <div class="modal-f"><button class="btn danger" id="vtClear">${en ? "Clear" : "清除"}</button><button class="btn primary" id="vtSave">${en ? "Save" : "保存"}</button></div>`, "sm");
    $("#vtSave", m).onclick = async () => { try { await api(`/api/sounds/${s.id}`, "PATCH", { voiceTrigger: $("#vtInp", m).value.trim() }); toast(en ? "Saved" : "已保存", "", "ok"); closeModal(); } catch (e) { toast(en ? "Failed" : "保存失败", e.message, "err"); } };
    $("#vtClear", m).onclick = async () => { await api(`/api/sounds/${s.id}`, "PATCH", { voiceTrigger: "" }); closeModal(); };
    setTimeout(() => $("#vtInp", m)?.focus(), 50);
  }

  // ---------- 添加文件夹库 ----------
  const pickerError = async () => { try { const e = await window.pywebview?.api?.last_error?.(); if (e) toast(T("无法打开文件对话框"), e, "err"); return !!e; } catch { return false; } };
  // 原生对话框：给触发按钮即时反馈（禁用 + …），并防止重复点击叠出多个对话框
  let _picking = false;
  async function withPicker(fn) {
    if (_picking) return null;
    _picking = true;
    const b = document.activeElement;
    const busy = b && b.tagName === "BUTTON";
    let old = "";
    if (busy) { old = b.textContent; b.disabled = true; b.textContent = "…"; }
    try { return await fn(); }
    finally { _picking = false; if (busy) { b.disabled = false; b.textContent = old; } }
  }
  async function pickFolder() {
    if (window.pywebview?.api?.pick_folder) return withPicker(async () => { const r = await window.pywebview.api.pick_folder(); if (r == null) await pickerError(); return r; });
    return prompt("请输入文件夹路径：", "");
  }
  async function pickFiles() {
    if (window.pywebview?.api?.pick_files) return withPicker(async () => { const r = await window.pywebview.api.pick_files(); if (r == null) await pickerError(); return r; });
    return null;
  }
  async function pickSave(name) {
    if (window.pywebview?.api?.pick_save) return withPicker(() => window.pywebview.api.pick_save(name));
    return prompt("另存为路径：", name);
  }
  async function folderDialog(presetPath) {
    const m = modal(`<div class="modal-h">添加文件夹库<span class="x tb">✕</span></div><div class="modal-b">
      <div class="note">选择一个文件夹，SoundDeck 会递归识别其中的音频和视频文件，以文件夹名建立根分类，并把里面的子文件夹按原有层级保留为子分类（侧栏可逐级展开）。文件夹内的增删改名会自动同步；重命名会同步修改源文件名。</div>
      <div class="field"><label>路径</label><div class="v"><input type="text" id="fdPath" placeholder="例如 D:\\Sounds 或 游戏目录" value="${esc(presetPath || "")}"><button class="btn" id="fdBrowse">浏览…</button><button class="btn primary" id="fdPreview">预览</button></div></div>
      <div class="field"><label>包含子文件夹</label><div class="v"><div class="switch on" id="fdRecursive"></div><span class="hint">子文件夹各自成为子分类；关闭则只识别该层</span></div></div>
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
        $("#fdResult", m).innerHTML = `<div class="scan-list"><b>${r.files}</b> 个音视频文件 · 总时长 <b>${r.totalLabel}</b>${r.subdirs.length ? `<br/>子文件夹（将按层级建为子分类）：${r.subdirs.slice(0, 12).map(esc).join("、")}${r.subdirs.length > 12 ? " …" : ""}` : ""}</div>`;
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
    const st = S.state || {};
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
      <div class="field" style="margin-top:10px"><label>语音</label><div class="v"><select id="ttsVoice"></select><button class="btn" id="ttsFav" title="收藏 / 取消收藏当前音色">☆</button></div></div>
      <div class="field"><label>语速 / 音调</label><div class="v"><input type="range" id="ttsRate" min="-10" max="10" value="0"><span id="ttsRateV">0</span><input type="range" id="ttsPitch" min="-10" max="10" value="0"><span id="ttsPitchV">0</span></div></div>
      <audio class="preview" id="ttsAudio" controls style="width:100%;display:none"></audio></div>
      <div class="modal-f"><button class="btn" id="ttsPlay">▶ 试听（扬声器）</button><button class="btn primary" id="ttsAdd">生成并加入列表</button></div>`, "sm");
    let favs = [];
    api("/api/tts/voices").then((r) => {
      favs = r.favorites || [];
      $("#ttsVoice", m).innerHTML = (r.voices || []).map((x) => `<option value="${esc(x.name)}">${favs.includes(x.name) ? "★ " : ""}${esc(x.name)}（${esc(x.lang)}）</option>`).join("");
      syncFavBtn();
    });
    const syncFavBtn = () => { $("#ttsFav", m).textContent = favs.includes($("#ttsVoice", m).value) ? "★" : "☆"; };
    $("#ttsVoice", m).onchange = syncFavBtn;
    $("#ttsFav", m).onclick = async () => {
      const voice = $("#ttsVoice", m).value; if (!voice) return;
      try { const r = await api("/api/tts/fav", "POST", { voice }); favs = r.favorites || []; syncFavBtn(); } catch (e) { toast("操作失败", e.message, "err"); }
    };
    $("#ttsRate", m).oninput = (e) => ($("#ttsRateV", m).textContent = e.target.value);
    $("#ttsPitch", m).oninput = (e) => ($("#ttsPitchV", m).textContent = e.target.value);
    const gen = async () => {
      const body = { text: $("#ttsText", m).value, add: true, voice: $("#ttsVoice", m).value, rate: +$("#ttsRate", m).value, pitch: +$("#ttsPitch", m).value };
      await api("/api/settings", "POST", { tts: { voice: body.voice, rate: body.rate, pitch: body.pitch } });
      return api("/api/tts", "POST", body);
    };
    $("#ttsPlay", m).onclick = async () => { try { const r = await gen(); const a = $("#ttsAudio", m); a.src = "/api/editor/file?path=" + encodeURIComponent(r.path); a.style.display = ""; a.play(); } catch (e) { toast("生成失败", e.message, "err"); } };
    $("#ttsAdd", m).onclick = async () => { try { await gen(); toast("已生成", "已加入声音列表", "ok"); closeModal(); } catch (e) { toast("生成失败", e.message, "err"); } };
  }

