/* SoundDeck UI · settings 模块（由 app.js 拆分，按 index.html 顺序加载，共享全局作用域） */
  // ---------- 设置 ----------
  // ---------- 语音触发面板 ----------
  let voiceTimer = null;
  function renderVoiceLive(data) {
    if (data.text && $("#v_text")) $("#v_text").textContent = data.text;
    if (data.hit) {
      if ($("#v_hit")) { $("#v_hit").textContent = `→ 已播放「${data.hit.title}」`; setTimeout(() => { if ($("#v_hit")) $("#v_hit").textContent = ""; }, 3000); }
      // 命中回显：不依赖设置面板是否打开，全局弹一条带来源标识的提示
      toast(S.lang === "en" ? "Voice trigger" : "🎙 语音触发", data.hit.title, "ok");
    }
    if (data.status === "error" && $("#v_status")) $("#v_status").textContent = "状态：错误 — " + (data.error || "");
  }
  async function bindVoice() {
    const m = $("#modal") || document;
    const en = S.lang === "en";
    const paint = (v) => {
      if (!$("#v_enable", m)) return;
      $("#v_enable", m).classList.toggle("on", !!v.enabled);
      const sel = $("#v_device", m); sel.innerHTML = `<option value="">${en ? "System default" : "跟随系统默认"}</option>` + (v.devices || []).map((d) => `<option value="${esc(d.name)}" ${v.device === d.name ? "selected" : ""}>${esc(d.name)}${d.default ? (en ? " (default)" : "（默认）") : ""}</option>`).join("");
      if (v.mode) $("#v_mode", m).value = v.mode;
      if (v.cooldown != null) $("#v_cool", m).value = v.cooldown;
      const stMap = { off: en ? "Off" : "已关闭", starting: en ? "Starting…" : "正在加载模型…", listening: en ? "Listening" : "正在监听", error: en ? "Error" : "错误", downloading: en ? "Downloading model…" : "正在下载模型…" };
      if ($("#v_status", m)) $("#v_status", m).textContent = (en ? "Status: " : "状态：") + (stMap[v.status] || v.status) + (v.error ? " — " + v.error : "");
      if (v.lastText && $("#v_text", m)) $("#v_text", m).textContent = v.lastText;
      $("#v_model", m).textContent = v.model.found ? (en ? "Model ready (offline)" : "模型已就绪（离线可用）") : (en ? "Model not installed" : "模型未安装");
      $("#v_dl", m).style.display = v.model.found || v.status === "downloading" ? "none" : "";
      $("#v_bar", m).style.display = v.status === "downloading" ? "" : "none";
      if (v.status === "downloading") $("#v_prog", m).style.width = (v.model.downloadProgress || 0) + "%";
      $("#v_triggers", m).innerHTML = (v.triggers || []).length ? `<div class="section">${en ? "Sounds with trigger phrases" : "已设置触发词的声音"}</div>` + v.triggers.map((t) => `<div class="hbar"><span class="n">${esc(t.title)}</span><span class="c" style="min-width:auto;padding:0 8px">${esc(t.trigger)}</span></div>`).join("") : "";
    };
    try { paint(await api("/api/voice/status")); } catch (e) { if ($("#v_status", m)) $("#v_status", m).textContent = e.message; }
    clearInterval(voiceTimer); voiceTimer = setInterval(async () => { if (!$("#v_enable", m)) { clearInterval(voiceTimer); return; } try { paint(await api("/api/voice/status")); } catch {} }, 4000);
    $("#v_enable", m).onclick = async () => { const next = !$("#v_enable", m).classList.contains("on"); $("#v_enable", m).classList.toggle("on", next); try { paint(await api("/api/voice/enable", "POST", { enabled: next })); toast(en ? (next ? "Voice trigger on" : "Voice trigger off") : (next ? "语音触发已开启" : "语音触发已关闭"), "", "ok"); } catch (e) { toast(en ? "Failed" : "操作失败", e.message, "err"); } };
    $("#v_device", m).onchange = (e) => api("/api/voice/config", "POST", { device: e.target.value }).then(paint).catch((err) => toast(en ? "Failed" : "设置失败", err.message, "err"));
    $("#v_mode", m).onchange = (e) => api("/api/voice/config", "POST", { mode: e.target.value }).then(paint).catch(() => {});
    $("#v_cool", m).onchange = (e) => api("/api/voice/config", "POST", { cooldown: +e.target.value || 2 }).then(paint).catch(() => {});
    $("#v_dl", m).onclick = async () => { const b = $("#v_dl", m); b.disabled = true; if ($("#v_status", m)) $("#v_status", m).textContent = en ? "Status: Downloading model…" : "状态：正在下载模型…"; $("#v_bar", m).style.display = ""; const tick = setInterval(async () => { try { const v = await api("/api/voice/status"); $("#v_prog", m).style.width = (v.model.downloadProgress || 0) + "%"; } catch {} }, 800); try { paint(await api("/api/voice/model/download", "POST", {})); toast(en ? "Model downloaded" : "模型下载完成", "", "ok"); } catch (e) { toast(en ? "Download failed" : "下载失败", e.message, "err"); } clearInterval(tick); b.disabled = false; };
  }

  async function settingsDialog(tab = "audio") {
    const L = S.lib, st = L.settings;
    let dev = S.devCache?.dev || { devices: [], mic: null };
    let recs = S.devCache?.recs || [];
    const opt = (list, cur, key = "id", name = "name") => list.map((d) => `<option value="${esc(d[key])}" ${d[key] === cur ? "selected" : ""}>${esc(d[name])}</option>`).join("");
    const tabs = [["audio", T("播放与音频")], ["devices", T("设备")], ["hotkeys", T("热键")], ["voice", T("语音触发")], ["vk", T("语音按键")], ["autokeys", T("Auto Keys")], ["recorder", T("录音")], ["interface", T("界面")], ["remote", T("遥控与启动")], ["storage", T("缓存与日志")], ["about", T("关于")]];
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
          <div id="hkConflicts"></div>
          <div class="field"><label>启用全局热键</label><div class="v"><div class="switch ${st.hotkeys_enabled ? "on" : ""}" data-k="hotkeys_enabled"></div></div></div>
          <div class="field"><label>热键透传给前台程序</label><div class="v"><div class="switch ${st.pass_hotkeys ? "on" : ""}" data-k="pass_hotkeys"></div><span class="hint">默认拦截（如 W 触发声音时游戏不会收到 W）</span></div></div>
          <div class="field"><label>小键盘数字码</label><div class="v"><div class="switch ${st.numpad.enabled ? "on" : ""}" data-k="numpad.enabled"></div><select id="s_nummod">${["alt", "ctrl", "ctrl+alt"].map((x) => `<option ${st.numpad.modifier === x ? "selected" : ""}>${x}</option>`).join("")}</select><span class="hint">按住修饰键输入数字，松开即播放对应编号的热键</span></div></div>
          <div class="field"><label>索引热键</label><div class="v"><div class="switch ${st.index_hotkeys.enabled ? "on" : ""}" data-k="index_hotkeys.enabled"></div><select id="s_idxmod">${["ctrl+alt", "alt", "ctrl"].map((x) => `<option ${st.index_hotkeys.modifier === x ? "selected" : ""}>${x}</option>`).join("")}</select><span class="hint">按住修饰键输入 N → 播放列表第 N 个声音</span></div></div>
          <div class="field"><label>所有分类共用行热键</label><div class="v"><div class="switch ${st.same_hotkeys_all_categories ? "on" : ""}" data-k="same_hotkeys_all_categories"></div><span class="hint">${S.lang === "en" ? "A row hotkey plays the same row in the current category" : "开启后：行热键播放「当前分类」同一行的声音"}</span></div></div>
          <div class="section">特殊热键</div>
          <div class="note">点击右侧按钮录制。特殊热键优先于声音热键。</div>
          ${Object.entries(specialNames).map(([k, n]) => `<div class="field"><label>${n}</label><div class="v"><span class="hk" id="sh_${k}" style="display:inline-block;padding:3px 8px;border:1px solid var(--line-2);border-radius:6px;min-width:80px">${esc(hkLabel(sh[k])) || "未设置"}</span><button class="btn" data-sh="${k}">录制</button><button class="btn ghost" data-shclear="${k}">清除</button></div></div>`).join("")}`,
        voice: `
          <div class="field"><label>${S.lang === "en" ? "Enable voice trigger" : "启用语音触发"}</label><div class="v"><div class="switch ${st.voice?.enabled ? "on" : ""}" id="v_enable"></div><span class="hint">${S.lang === "en" ? "Say a sound's trigger phrase to play it. Offline (Vosk), nothing is uploaded." : "对着麦克风说出某个声音的触发词即播放。离线识别（Vosk），不上传任何音频。"}</span></div></div>
          <div class="field"><label>${S.lang === "en" ? "Microphone" : "识别麦克风"}</label><div class="v"><select id="v_device"></select><span class="hint">${S.lang === "en" ? "Default = system default input" : "默认跟随系统输入设备"}</span></div></div>
          <div class="field"><label>${S.lang === "en" ? "Play to" : "播放到"}</label><div class="v"><select id="v_mode"><option value="both">扬声器 + 麦克风</option><option value="speakers">仅扬声器</option><option value="mic">仅麦克风</option></select><span>${S.lang === "en" ? "Cooldown" : "冷却"}</span><input type="number" id="v_cool" min="0.5" max="30" step="0.5" style="width:70px"><span class="hint">${S.lang === "en" ? "seconds between repeat triggers" : "秒内不重复触发"}</span></div></div>
          <div class="section">${S.lang === "en" ? "Model" : "识别模型"}</div>
          <div class="field"><label></label><div class="v"><span id="v_model"></span> <button class="btn" id="v_dl" style="display:none">${S.lang === "en" ? "Download model (42 MB)" : "下载模型（约 42MB）"}</button><div class="bar" id="v_bar" style="display:none;margin-top:6px"><i id="v_prog"></i></div></div></div>
          <div class="section">${S.lang === "en" ? "Live test" : "实时测试"}</div>
          <div class="note" id="v_status">${S.lang === "en" ? "Status: loading…" : "状态：读取中…"}</div>
          <div class="field"><label>${S.lang === "en" ? "Heard" : "听到的内容"}</label><div class="v"><span id="v_text" style="font-weight:600">—</span><span class="hint" id="v_hit"></span></div></div>
          <div class="note">${S.lang === "en" ? "Set a trigger phrase per sound: right-click a sound → \u201cVoice trigger…\u201d. Short, distinctive words (2–4 characters) work best; separate alternatives with commas." : "在声音上右键 →「语音触发词…」为每个声音设置触发词。建议 2～4 个字、不易误触发的词，多个词用逗号分隔。"}</div>
          <div id="v_triggers"></div>`,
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
          <div class="field"><label>悬浮窗透明度</label><div class="v"><input type="range" id="s_opacity" min="40" max="100" value="${Math.round((st.ui.overlay_opacity ?? 0.92) * 100)}"><span id="s_opacityV">${Math.round((st.ui.overlay_opacity ?? 0.92) * 100)}%</span></div></div>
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
          <div class="field"><label>保持常亮</label><div class="v"><span class="hint">${S.lang === "en" ? "While SoundDeck runs, the PC will not sleep or turn off the display, and the phone remote screen stays on. No extra setup needed." : "使用期间电脑不会自动熄屏或休眠，手机遥控页面也会保持屏幕常亮，无需额外设置。"}</span></div></div>
          <div class="field"><label>检查更新</label><div class="v"><div class="switch ${st.updates.check ? "on" : ""}" data-k="updates.check"></div><button class="btn" id="s_updnow">${S.lang === "en" ? "Check now" : "立即检查"}</button><span class="upd-note" id="s_updnote"></span></div></div>
          <div class="field"><label></label><div class="v"><button class="btn" id="s_connect">打开连接中心（二维码）</button><button class="btn" id="s_logs">${S.lang === "en" ? "Open log folder" : "打开日志文件夹"}</button><span class="hint">${S.lang === "en" ? "app.log records API calls, file dialogs, scan/delete and UI errors" : "app.log 记录接口调用、文件对话框、扫描 / 删除与界面报错，反馈问题时请附上"}</span></div></div>
          <div class="section">配置迁移</div>
          <div class="field"><label>导出配置</label><div class="v"><button class="btn" id="s_export">导出 SoundDeck.json</button><span class="hint">含声音库、热键、热栏、任务流、设置</span></div></div>
          <div class="field"><label>导入配置</label><div class="v"><button class="btn" id="s_import">选择 SoundDeck.json 并合并</button><span class="hint">合并到当前库（按文件路径去重）</span></div></div>`,
        storage: `
          <div class="section">${S.lang === "en" ? "Cache health" : "缓存健康度"}</div>
          <div id="stCache" class="note">${S.lang === "en" ? "Loading…" : "读取中…"}</div>
          <div class="field"><label></label><div class="v"><button class="btn" id="s_cachecheck">${S.lang === "en" ? "Self-check" : "自检"}</button><button class="btn" id="s_cacheclean">${S.lang === "en" ? "Clean cache" : "清理缓存"}</button></div></div>
          <div class="section">${S.lang === "en" ? "Logs" : "日志"}</div>
          <div class="field"><label></label><div class="v"><button class="btn" id="s_logview">${S.lang === "en" ? "View log" : "查看日志"}</button><button class="btn" id="s_logs">${S.lang === "en" ? "Open log folder" : "打开日志文件夹"}</button><span class="hint">${S.lang === "en" ? "app.log records API calls, file dialogs, scan/delete and UI errors" : "app.log 记录接口调用、文件对话框、扫描 / 删除与界面报错，反馈问题时请附上"}</span></div></div>`,
        vk: `<div id="vkBody"></div>`,
        about: `<div class="about-hero"><div class="ah-logo">▶</div><div><div class="ah-name">SoundDeck</div><div class="ah-ver">v1.7.1</div></div></div><div class="note">面向语音聊天与游戏的本地声音板：文件夹库自动识别与实时同步、原名保留与同步重命名、EBU R128 归一化、虚拟麦克风多路输出、Auto Keys、热栏、TTS、录音器、编辑器（切片/撤销/精确选区）、局域网遥控、兼容 Soundpad 遥控协议的接入接口、播放队列与任务流、拼音首字母搜索、统计面板、悬浮窗、淡入淡出、多主题、中英双语、Freesound / UwUpad 音效库。<br/>音频引擎：BASS / BASSWASAPI / BASSMIX（un4seen，32-bit 浮点混音）。视频解码：ffmpeg（imageio-ffmpeg）。</div>`,
      };
      body.innerHTML = T[t] || "";
      if (t === "hotkeys") loadConflicts();
      if (t === "storage") loadStorage();
      $$(".switch[data-k]", body).forEach((el) => el.onclick = () => el.classList.toggle("on"));
      bindBody(); // 每个标签页的按钮只存在于该页，切换后必须重新绑定
    };
    async function loadConflicts() {
      const box = $("#hkConflicts", m);
      if (!box) return;
      try {
        const r = await api("/api/hotkeys/conflicts");
        const cs = r.conflicts || [];
        if (!cs.length) { box.innerHTML = ""; return; }
        const en = S.lang === "en";
        box.innerHTML = `<div class="note" style="color:#f5a524">${en ? "Conflicting hotkeys:" : "检测到热键冲突（同一按键会触发多个对象）："}<ul style="margin:6px 0 0 18px">${cs.map((c) => `<li><b>${esc(c.label)}</b> — ${c.owners.map((o) => `${esc(o.type)}·${esc(o.name)}`).join("、")}</li>`).join("")}</ul></div>`;
      } catch (e) { box.innerHTML = ""; }
    }
    function fmtBytes(b) { return b >= 1048576 ? (b / 1048576).toFixed(1) + " MB" : Math.max(0, Math.round(b / 1024)) + " KB"; }
    async function loadStorage() {
      const box = $("#stCache", m); if (!box) return;
      const en = S.lang === "en";
      try {
        const r = await api("/api/cache/status");
        const last = r.lastCheck ? new Date(r.lastCheck * 1000).toLocaleString() : (en ? "never" : "未自检");
        const rows = [
          [en ? "Transcode cache" : "转码缓存", `${r.cacheFiles} ${en ? "files" : "个"} · ${fmtBytes(r.cacheBytes)}`],
          [en ? "Backups" : "备份", `${r.backupFiles} ${en ? "files" : "个"} · ${fmtBytes(r.backupBytes)}`],
          [en ? "Hit rate" : "缓存命中率", r.hitRate == null ? "—" : r.hitRate + "%"],
          [en ? "Hits / misses" : "命中 / 未命中", `${r.cacheHits} / ${r.cacheMisses}`],
          [en ? "Missing sounds" : "库内缺失", `${r.missingCount}`],
          [en ? "Corrupt cache" : "损坏缓存", `${r.corruptCount}`],
          [en ? "Last check" : "上次自检", last],
        ];
        box.innerHTML = rows.map(([k, v]) => `<div class="field"><label>${k}</label><div class="v"><span>${v}</span></div></div>`).join("");
      } catch (e) { box.innerHTML = `<div class="note" style="color:var(--danger)">${esc(e.message)}</div>`; }
    }
    function logDialog() {
      const en = S.lang === "en";
      const lm = modal(`<div class="modal-h">${en ? "Log" : "日志"}<span class="x tb">✕</span></div><div class="modal-b"><div class="v" style="margin-bottom:8px"><button class="btn" id="lgRefresh">${en ? "Refresh" : "刷新"}</button></div><pre id="lgBody" style="white-space:pre-wrap;word-break:break-word;max-height:60vh;overflow:auto;font-size:12px;margin:0"></pre></div>`, "lg");
      const load = async () => {
        try { const r = await api("/api/logs?lines=300"); $("#lgBody", lm).textContent = (r.lines || []).join("\n"); }
        catch (e) { $("#lgBody", lm).textContent = e.message; }
      };
      $("#lgRefresh", lm).onclick = load; load();
    }
    body.dataset.tab = tab; render();
    // 设备列表后台刷新：弹窗已即时打开，数据到位后若仍在「设备」页则重绘
    refreshDevices().then((c) => { dev = c.dev; recs = c.recs; if (body.dataset.tab === "devices" && document.body.contains(body)) render(); });
    $$(".tab", m).forEach((el) => el.onclick = () => { $$(".tab", m).forEach((x) => x.classList.remove("on")); el.classList.add("on"); body.dataset.tab = el.dataset.tab; render(); });
    // 标签页内的按钮：存在才绑定（之前对不存在的元素直接赋 onclick 会抛 TypeError，导致后面的「保存」等按钮全部失效）
    function on(id, fn) { const el = $("#" + id, m); if (el) el.onclick = fn; }
    function bindBody() {
      on("s_refresh", async () => { const b = $("#s_refresh", m); if (b) { b.disabled = true; b.textContent = "…"; } const c = await refreshDevices(true); dev = c.dev; recs = c.recs; render(); });
      if ($("#v_enable", m)) bindVoice();
      if ($("#vkBody", m)) bindVk();
      on("s_updnow", async () => { const b = $("#s_updnow", m); b.disabled = true; try { const r = await api("/api/update/check?force=1"); $("#s_updnote", m).textContent = updateNote(r); if (r.update) offerUpdate(r); } catch (e) { $("#s_updnote", m).textContent = T("检查失败"); } b.disabled = false; });
      on("s_measure", async () => { try { const r = await api("/api/voice/measure", "POST", { seconds: 5 }); $("#s_voice", m).textContent = r.lufs; toast("语音响度", `${r.lufs} LUFS（${r.device}）`, "ok"); } catch (e) { toast("测量失败", e.message, "err"); } });
      on("s_vas_pick", async () => { const f = await pickFiles(); if (f && f[0]) $("#s_vas", m).value = f[0]; });
      on("s_testspk", () => api("/api/sounds/" + (S.lib.sounds[0]?.id || "") + "/play", "POST", { mode: "speakers" }).catch(() => {}));
      on("s_testmic", () => api("/api/sounds/" + (S.lib.sounds[0]?.id || "") + "/play", "POST", { mode: "mic" }).catch(() => {}));
      on("s_vbcable", (e) => { e?.preventDefault?.(); if (window.pywebview?.api?.open_url) window.pywebview.api.open_url("https://vb-audio.com/Cable/"); else window.open("https://vb-audio.com/Cable/", "_blank"); });
      on("s_dirpick", async () => { const p = await pickFolder(); if (p) $("#s_dir", m).value = p; });
      on("s_connect", () => { closeModal(); connectDialog(); });
      on("s_logs", () => api("/api/logs/open", "POST", {}).catch((e) => toast(T("打开日志文件夹"), e.message, "err")));
      on("s_logview", () => logDialog());
      on("s_cachecheck", async () => { const b = $("#s_cachecheck", m); if (b) { b.disabled = true; b.textContent = "…"; } try { const r = await api("/api/cache/check", "POST", {}); toast(T("自检完成"), T(`缺失 ${r.missingCount} 个 · 损坏 ${r.corruptCount} 个`), r.missingCount || r.corruptCount ? "err" : "ok"); } catch (e) { toast(T("自检失败"), e.message, "err"); } loadStorage(); if (b) { b.disabled = false; b.textContent = T("自检"); } });
      on("s_cacheclean", async () => { const b = $("#s_cacheclean", m); if (b) { b.disabled = true; b.textContent = "…"; } try { const r = await api("/api/cache/cleanup", "POST", {}); toast(T("清理完成"), T(`删除 ${r.cache?.removed || 0} 个缓存`), "ok"); } catch (e) { toast(T("清理失败"), e.message, "err"); } loadStorage(); if (b) { b.disabled = false; b.textContent = T("清理缓存"); } });
      on("akAdd", () => { const stt = S.lib.settings; stt.autokeys.rules = stt.autokeys.rules || []; stt.autokeys.rules.push({ id: Date.now(), enabled: true, key: "V", only_hotkey: true, how: "hold", when: "always", apps: [], lead_ms: 120, tail_ms: 500 }); settingsDialog("autokeys"); });
      $$("[data-sh]", body).forEach((b) => b.onclick = async () => { try { const r = await api("/api/hotkeys/capture", "POST", {}); if (r.hotkey) { sh[b.dataset.sh] = r.hotkey; $("#sh_" + b.dataset.sh, m).textContent = r.label; } else if (r.blocked) toast("该按键不可用", r.blocked, "err"); } catch (e) { toast("设置热键失败", e.message, "err"); } });
      $$("[data-shclear]", body).forEach((b) => b.onclick = () => { delete sh[b.dataset.shclear]; $("#sh_" + b.dataset.shclear, m).textContent = "未设置"; });
      $$("[data-akdel]", body).forEach((b) => b.onclick = () => { S.lib.settings.autokeys.rules.splice(+b.dataset.akdel, 1); settingsDialog("autokeys"); });
      const cols = $("#s_columns", m); if (cols) cols.onclick = columnDialog;
      const wz = $("#s_wizard", m); if (wz) wz.onclick = () => { closeModal(); wizard(); };
      $("#s_fadein", m)?.addEventListener("input", (e) => { $("#s_fadeinv", m).textContent = e.target.value + " ms"; });
      $("#s_fadeout", m)?.addEventListener("input", (e) => { $("#s_fadeoutv", m).textContent = e.target.value + " ms"; });
      $("#s_previewvol", m)?.addEventListener("input", (e) => { $("#s_previewvolv", m).textContent = e.target.value + "%"; });
      $("#s_micboost", m)?.addEventListener("input", (e) => { const v = $("#s_boostv", m); if (v) v.textContent = e.target.value + " dB"; });
      on("s_export", async () => { try { const cfg = await api("/api/config/export"); const target = await pickSave("SoundDeck.json"); if (!target) { const blob = new Blob([JSON.stringify(cfg)], { type: "application/json" }); const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "SoundDeck.json"; a.click(); return; } await api("/api/config/write", "POST", { path: target.replace(/\.json$/i, "") + ".json", data: cfg }); toast("已导出", target, "ok"); } catch (e) { toast("导出失败", e.message, "err"); } });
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
      if (g("s_density")) { const thm = $(".swatch.on", m)?.dataset.thm || st.theme; set("theme", thm); set("density", g("s_density")); set("language", g("s_language")); set("ui.show_hotbar", sw("ui.show_hotbar")); set("ui.hotbar_rows", +g("s_hbrows")); set("ui.overlay_mode", g("s_overlay")); set("ui.show_waveform", sw("ui.show_waveform")); if (g("s_opacity") !== undefined && g("s_opacity") !== null) set("ui.overlay_opacity", (+g("s_opacity")) / 100); }
      if (g("s_port") !== undefined && g("s_port") !== null && body.dataset.tab === "remote") { set("remote.enabled", sw("remote.enabled")); set("remote.port", +g("s_port")); set("autostart", sw("autostart")); set("silent_start", sw("silent_start")); set("updates.check", sw("updates.check")); }
      try { await api("/api/settings", "POST", patch); if (patch.autostart !== undefined) await api("/api/autostart", "POST", { enabled: patch.autostart }); toast(T("设置已保存"), "", "ok"); applyTheme(patch.theme || st.theme); if (patch.density) document.body.dataset.density = patch.density; if (patch.language && patch.language !== S.lang) { location.reload(); return; } closeModal(); loadLibrary(); }
      catch (e) { toast("保存失败", e.message, "err"); }
    };
    $$("[data-thm]", m).forEach((el) => el.onclick = () => { $$("[data-thm]", m).forEach((x) => x.classList.remove("on")); el.classList.add("on"); });
    const op = $("#s_opacity", m); if (op) op.oninput = () => { $("#s_opacityV", m).textContent = op.value + "%"; };
  }
  function akRuleHtml(r, i) {
    return `<div class="rule" data-ak="${r.id || i}"><div class="rh"><b>规则 ${i + 1}</b><span class="del" data-akdel="${i}">删除</span></div>
      <div class="kv"><div class="field"><label>按键</label><div class="v"><input type="text" class="ak-key" value="${esc(r.key)}"></div></div>
      <div class="field"><label>按法</label><div class="v"><select class="ak-how"><option value="hold" ${r.how === "hold" ? "selected" : ""}>按住直到播完</option><option value="before_after" ${r.how === "before_after" ? "selected" : ""}>播放前后各按一下</option></select></div></div>
      <div class="field"><label>条件</label><div class="v"><select class="ak-when">${[["always", "总是"], ["fullscreen", "前台全屏时"], ["apps_running", "某些程序在运行时"], ["apps_foreground", "某些程序在前台时"]].map(([v, n]) => `<option value="${v}" ${r.when === v ? "selected" : ""}>${n}</option>`).join("")}</select></div></div>
      <div class="field"><label>程序（逗号分隔）</label><div class="v"><input type="text" class="ak-apps" value="${esc((r.apps || []).join(", "))}" placeholder="csgo.exe, discord.exe"></div></div>
      <div class="field"><label>提前量 ms</label><div class="v"><input type="number" class="ak-lead" value="${r.lead_ms ?? 120}"></div></div>
      <div class="field"><label>仅热键触发时</label><div class="v"><input type="checkbox" class="ak-only" ${r.only_hotkey !== false ? "checked" : ""}></div></div></div></div>`;
  }
  // ---------- 语音按键（VoiceKeys）面板 ----------
  // 宏序列（macro）步骤编辑器后置，暂不暴露；横向滚轮底层接口未开放，先只留上下。
  const VK_TYPES = [["key", "单击组合键"], ["mouse", "鼠标点击"], ["hold", "长按"], ["repeat", "连发"], ["wheel", "滚轮"]];
  const VK_MOUSE = [["left", "左键"], ["right", "右键"], ["middle", "中键"], ["x1", "侧键 1"], ["x2", "侧键 2"]];
  const VK_WHEEL = [["up", "上滚"], ["down", "下滚"]];

  async function bindVk() {
    const m = $("#modal") || document;
    try {
      const [status, profiles] = await Promise.all([api("/api/vk/status"), api("/api/vk/profiles")]);
      VK.status = status || {};
      VK.profiles = profiles || [];
      if (!VK.curId || !VK.profiles.find((p) => p.id === VK.curId)) VK.curId = VK.profiles[0]?.id || null;
    } catch (e) {
      $("#vkBody", m).innerHTML = `<div class="note" style="color:var(--danger)">${esc(e.message)}</div>`;
      return;
    }
    renderVk();
  }

  function vkRuleHtml(rule, i) {
    const a = rule.action || {};
    const keys = (a.keys || []).join(", ");
    const opt = (list, cur) => list.map(([v, n]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${n}</option>`).join("");
    const cur = a.type || "key";
    const rows = {
      key: `<div class="field vk-args" data-args="key"><label>组合键</label><div class="v"><input type="text" class="vk-keys" value="${esc(keys)}" placeholder="ctrl, shift, a"><span class="hint">修饰键：ctrl/alt/shift/win，逗号分隔</span></div></div>`,
      mouse: `<div class="field vk-args" data-args="mouse"><label>鼠标键</label><div class="v"><select class="vk-btn">${opt(VK_MOUSE, a.button || "left")}</select></div></div>`,
      hold: `<div class="field vk-args" data-args="hold"><label>长按</label><div class="v"><input type="text" class="vk-keys" value="${esc(keys)}" placeholder="w"><input type="number" class="vk-hold" value="${a.holdMs ?? 300}" min="0"><span class="hint">毫秒后松开</span></div></div>`,
      repeat: `<div class="field vk-args" data-args="repeat"><label>连发</label><div class="v"><input type="text" class="vk-keys" value="${esc(keys)}" placeholder="空格"><input type="number" class="vk-times" value="${a.repeat?.times ?? 3}" min="1"><input type="number" class="vk-int" value="${a.repeat?.intervalMs ?? 120}" min="20"><span class="hint">次数 / 间隔 ms</span></div></div>`,
      wheel: `<div class="field vk-args" data-args="wheel"><label>滚轮方向</label><div class="v"><select class="vk-wheel">${opt(VK_WHEEL, a.wheel || "down")}</select></div></div>`,
      macro: `<div class="field vk-args" data-args="macro"><label>宏序列</label><div class="v"><input type="text" class="vk-macro" placeholder="步骤编辑器后续版本开放" disabled><span class="hint">当前版本暂不执行宏序列</span></div></div>`,
    };
    const argHtml = Object.keys(rows).map((k) => k === cur ? rows[k] : rows[k].replace('data-args="', 'style="display:none" data-args="')).join("");
    return `<div class="rule" data-vkrule="${i}" data-rid="${esc(rule.id || "")}">
      <div class="rh"><b>规则 ${i + 1}</b><span class="hint">启用</span><input type="checkbox" class="vk-en" ${rule.enabled !== false ? "checked" : ""}><span class="del" data-vkdel="${i}">删除</span></div>
      <div class="kv">
        <div class="field"><label>触发短语</label><div class="v"><input type="text" class="vk-ph" value="${esc((rule.phrases || []).join(", "))}" placeholder="开火, 跳跃"></div></div>
        <div class="field"><label>动作类型</label><div class="v"><select class="vk-type">${VK_TYPES.map(([v, n]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${n}</option>`).join("")}</select></div></div>
        ${argHtml}
      </div></div>`;
  }

  function renderVk() {
    const m = $("#modal") || document;
    const st = VK.status || {};
    const p = VK.profiles.find((x) => x.id === VK.curId) || null;
    const body = $("#vkBody", m);
    body.innerHTML = `
      <div class="field"><label>启用语音按键</label><div class="v"><div class="switch ${st.enabled ? "on" : ""}" id="vkEnable"></div><span class="hint">说出短语自动按游戏按键；默认关闭，仅在绑定进程内生效</span></div></div>
      <div class="field"><label>冷却（秒）</label><div class="v"><input type="number" id="vkCool" min="0.5" max="30" step="0.5" value="${st.cooldown ?? 2}"><span class="hint">同一规则在冷却内不重复触发</span></div></div>
      <div class="field"><label>当前匹配</label><div class="v"><span id="vkMatch">${esc(st.matchedProfileName || st.currentProcess || "—")}</span></div></div>
      <div class="section">游戏配置（Profile）</div>
      <div class="field"><label>选择配置</label><div class="v">
        <select id="vkProfile">${VK.profiles.map((x) => `<option value="${esc(x.id)}" ${x.id === VK.curId ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select>
        <button class="btn" id="vkNew">新建</button>
        <button class="btn ghost" id="vkRename">改名</button>
        <button class="btn ghost" id="vkDel">删除</button>
      </div></div>
      <div class="field"><label>绑定进程（逗号分隔）</label><div class="v"><input type="text" id="vkProcs" value="${esc((p?.processes || []).join(", "))}" placeholder="csgo.exe, valorant.exe"><span class="hint">前台为这些进程时才使用本配置；留空 = 兜底默认配置</span></div></div>
      <div class="section">语音按键规则</div>
      <div id="vkRules">${(p?.rules || []).map((r, i) => vkRuleHtml(r, i)).join("") || '<div class="note">暂无规则：说出短语 → 按组合键 / 鼠标 / 宏序列。</div>'}</div>
      <button class="btn" id="vkRuleAdd">＋ 添加规则</button>
      <div class="note">命中预览：<span id="vkLastText">${esc(st.lastText || "—")}</span> <span id="vkLastHit"></span></div>`;

    $("#vkEnable", m).onclick = async () => {
      const next = !$("#vkEnable", m).classList.contains("on");
      $("#vkEnable", m).classList.toggle("on", next);
      try { await api("/api/vk/enable", "POST", { enabled: next }); toast("语音按键", next ? "已开启" : "已关闭", "ok"); }
      catch (e) { toast("操作失败", e.message, "err"); renderVk(); }
    };
    $("#vkCool", m).onchange = async (e) => { try { await api("/api/vk/settings", "POST", { cooldown: +e.target.value || 2 }); } catch (err) { toast("保存失败", err.message, "err"); } };
    $("#vkProfile", m).onchange = (e) => { VK.curId = e.target.value; renderVk(); };
    $("#vkNew", m).onclick = async () => {
      try {
        const saved = await api("/api/vk/profiles", "POST", { name: "新游戏配置", processes: [], rules: [] });
        VK.profiles.push(saved); VK.curId = saved.id; renderVk();
      } catch (e) { toast("新建失败", e.message, "err"); }
    };
    $("#vkRename", m).onclick = () => {
      if (!p) return;
      const name = prompt("配置名称：", p.name);
      if (name == null) return;
      p.name = name.trim() || p.name;
      saveVkProfile().then(() => renderVk());
    };
    $("#vkDel", m).onclick = async () => {
      if (!p) return;
      if (!confirm(`删除配置「${p.name}」及其全部规则？`)) return;
      try {
        await api("/api/vk/profiles/" + encodeURIComponent(p.id), "DELETE");
        VK.profiles = VK.profiles.filter((x) => x.id !== p.id);
        VK.curId = VK.profiles[0]?.id || null; renderVk();
      } catch (e) { toast("删除失败", e.message, "err"); }
    };
    $("#vkProcs", m).onchange = saveVkProfile;
    $("#vkRuleAdd", m).onclick = () => {
      if (!p) { toast("请先新建游戏配置", "", "err"); return; }
      p.rules = p.rules || [];
      p.rules.push({ id: "", phrases: [], enabled: true, action: { type: "key", keys: [], button: "left", wheel: "down", holdMs: 300, repeat: { times: 3, intervalMs: 120 }, macro: [] } });
      renderVk(); saveVkProfile();
    };
    $$("[data-vkdel]", body).forEach((b) => b.onclick = () => {
      if (!p) return;
      p.rules.splice(+b.dataset.vkdel, 1); renderVk(); saveVkProfile();
    });
    $$(".vk-type", body).forEach((sel) => sel.onchange = () => {
      const el = sel.closest(".rule"); if (!el) return;
      $$(".vk-args", el).forEach((f) => f.style.display = f.dataset.args === sel.value ? "" : "none");
    });
  }

  function collectVkRules() {
    const m = $("#modal") || document;
    return $$("#vkRules .rule", m).map((el) => {
      const type = $(".vk-type", el).value;
      const usesKeys = ["key", "hold", "repeat"].includes(type);
      const keysEl = $(".vk-keys", el);
      const keys = usesKeys ? (keysEl ? keysEl.value : "").split(",").map((s) => s.trim()).filter(Boolean) : [];
      const action = { type, keys, button: $(".vk-btn", el)?.value || "left", wheel: $(".vk-wheel", el)?.value || "down", holdMs: +($(".vk-hold", el)?.value || 0) || 0, repeat: { times: +($(".vk-times", el)?.value || 1) || 1, intervalMs: +($(".vk-int", el)?.value || 120) || 120 }, macro: [] };
      return { id: el.dataset.rid || undefined, phrases: ($(".vk-ph", el).value || "").split(",").map((s) => s.trim()).filter(Boolean), enabled: $(".vk-en", el).checked, action, note: "" };
    });
  }

  async function saveVkProfile() {
    const m = $("#modal") || document;
    const p = VK.profiles.find((x) => x.id === VK.curId); if (!p) return;
    p.processes = ($("#vkProcs", m).value || "").split(",").map((s) => s.trim()).filter(Boolean);
    p.rules = collectVkRules();
    try {
      const saved = await api("/api/vk/profiles", "POST", p);
      const idx = VK.profiles.findIndex((x) => x.id === saved.id);
      VK.profiles[idx] = saved;
    } catch (e) { toast("保存失败", e.message, "err"); }
  }

  function applyTheme(t) {
    document.documentElement.dataset.theme = ["light", "sakura", "cyber", "ocean"].includes(t) ? t : "dark";
    document.body.classList.toggle("light", t === "light");
  }
  window.applyTheme = applyTheme;

