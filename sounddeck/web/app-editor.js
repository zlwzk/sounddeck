/* SoundDeck UI · editor 模块（由 app.js 拆分，按 index.html 顺序加载，共享全局作用域） */
  // ---------- 编辑器 ----------
  async function editorDialog(s) {
    if (mediaNeedsVideo(s)) { toast("视频文件请先播放一次", "会自动提取音轨后再编辑"); return; }
    const m = modal(`<div class="modal-h">编辑：${esc(s.title)}<span class="x tb">✕</span></div><div class="modal-b"><div class="editor">
      <div class="wave" id="wave"><canvas id="waveCv"></canvas><div class="sel" id="waveSel" style="display:none"></div></div>
      <div class="editor-tools"><button class="btn" id="edPlay">▶ 试听</button><button class="btn" id="edPlaySel">▶ 试听选区</button><button class="btn" id="edCrop">裁切保留选区</button><button class="btn" id="edCut">删除选区</button><button class="btn" id="edFadeIn">淡入 0.5s</button><button class="btn" id="edFadeOut">淡出 0.5s</button><button class="btn" id="edNorm">响度归一化</button><button class="btn" id="edSpeed">变速</button><button class="btn" id="edPitch">变调</button><button class="btn" id="edTrimSil">裁首尾静音</button><button class="btn" id="edRmSil">去中间静音</button><button class="btn" id="edOverlay">叠加音频…</button><button class="btn" id="edUndo">撤销</button></div>
      <div class="ed-sel"><span class="hint">选区精度</span><input type="text" id="edStart" placeholder="开始 mm:ss.mmm"><button class="btn" data-nudge="-10">-10ms</button><button class="btn" data-nudge="10">+10ms</button><span>→</span><input type="text" id="edEnd" placeholder="结束 mm:ss.mmm"><button class="btn" data-nudgeend="-10">-10ms</button><button class="btn" data-nudgeend="10">+10ms</button><button class="btn" id="edZoom">🔍 放大选区</button></div>
      <div class="editor-info"><span id="edInfo"></span></div></div></div>
      <div class="modal-f"><select id="edFmt"><option value="wav">WAV</option><option value="mp3">MP3</option><option value="m4a">M4A</option><option value="flac">FLAC</option></select><button class="btn" id="edSlice" title="把选区另存为新声音并加入库">✂ 选区另存为新声音</button><button class="btn" id="edSaveAs">另存为…</button><button class="btn primary" id="edSave">完成</button></div>`, "lg");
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
      const target = await pickSave(s.title);
      if (!target) return;
      try { const fmt = $("#edFmt", m).value; const out = fmt ? target.replace(/\.[^.]+$/, "." + fmt) : target; await api("/api/editor", "POST", { path, op: "gain", args: { db: 0 }, out_path: out }); toast("已另存", out, "ok"); } catch (e) { toast("保存失败", e.message, "err"); }
    };
    $("#edSave", m).onclick = async () => { closeModal(); toast("完成", "所有编辑已写入源文件", "ok"); };
    await load();
  }
  function mediaNeedsVideo(s) { return /\.(mp4|mkv|webm|mov|avi|wmv|m4v|ts)$/i.test(s.path); }

  // ---------- 连接中心 ----------
  async function connectDialog() {
    const m = modal(`<div class="modal-h">手机遥控 · 连接中心<span class="x tb">✕</span></div><div class="modal-b">
      <div class="qr"><img id="connQr" alt="二维码" style="visibility:hidden" /><div class="urls" id="connUrls"><div class="note">正在读取局域网地址…</div></div></div>
      <div style="margin-top:12px;border-top:1px solid var(--line);padding-top:10px">
        <div class="note" style="margin:0 0 6px">📱 数据线直连（Android）：手机开启「开发者选项 → USB 调试」后插线即可，无需同一 Wi‑Fi，校园网 / 防火墙也不影响。</div>
        <div id="usbStatus"></div>
        <div class="url" id="usbUrlRow" style="display:none;margin-top:6px"><code id="usbUrlCode"></code><button class="mini" id="usbUrlCopy">复制</button></div>
        <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn sm" id="usbBridge">🔌 USB 桥接</button>
          <button class="btn sm" id="usbInstall">⬇ 安装 adb</button>
          <button class="btn sm" id="usbRepair">🛠 修复识别</button>
        </div>
      </div></div><div class="modal-f"><button class="btn" id="connClose">关闭</button></div>`, "sm");

    let usbTimer = null;
    const teardown = () => { if (usbTimer) { clearInterval(usbTimer); usbTimer = null; } };
    $("#connClose", m).onclick = () => { teardown(); closeModal(); };
    $$(".x", m).forEach((b) => b.onclick = () => { teardown(); closeModal(); });

    async function refreshUsb() {
      const st = $("#usbStatus", m);
      const row = $("#usbUrlRow", m);
      const code = $("#usbUrlCode", m);
      if (!st) return;
      try {
        const u = await api("/api/usb/status");
        if (!u.available) {
          st.innerHTML = `<div class="note" style="color:var(--warn)">未安装 adb：点「安装 adb」下载 Google 官方 platform-tools（约 8MB）。</div>`;
          row.style.display = "none";
          return;
        }
        const devs = u.devices || [];
        const head = u.bridged ? `<span style="color:var(--ok)">已桥接</span>` : `<span style="color:var(--warn)">待桥接</span>`;
        const devText = devs.length
          ? devs.map((d) => esc(d.label || d.state)).join("；")
          : "无设备：请插好数据线，并在手机弹出的「允许 USB 调试」中点允许";
        st.innerHTML = `<div class="note">adb 可用 · ${head}</div><div class="note" style="opacity:.75;margin-top:2px">${devText}</div>`;
        if (u.bridged && u.bridge_url) {
          row.style.display = "";
          code.textContent = u.bridge_url;
        } else { row.style.display = "none"; }
      } catch (e) {
        st.innerHTML = `<div class="note" style="color:var(--danger)">${esc(e.message)}</div>`;
      }
    }

    try {
      const r = await api("/api/lan");
      const img = $("#connQr", m); if (img) { img.src = `/api/qr?text=${encodeURIComponent(r.qr)}`; img.style.visibility = ""; }
      const box = $("#connUrls", m); if (box) box.innerHTML = `
        <div class="note" style="margin:0 0 8px">手机与电脑连同一 Wi‑Fi（或连电脑热点），扫码即可打开遥控页；点浏览器「添加到主屏幕」就像 App 一样用，无需再打开网页。</div>
        ${r.addresses.map(([n, ip]) => `<div class="url"><code>http://${ip}:${r.port}/remote?token=${esc(r.token)}</code><button class="mini" data-copy="http://${ip}:${r.port}/remote?token=${esc(r.token)}">复制</button></div>`).join("") || `<div class="note">未检测到局域网地址</div>`}
        <div class="note" style="margin-top:8px">访问口令：<code>${esc(r.token)}</code>　端口：${r.port}</div>
        <div class="note">电脑端所有功能都在本窗口完成，不会自动弹出浏览器。手机端页面是触控优化的大按钮遥控。</div>`;
      $$("[data-copy]", m).forEach((b) => b.onclick = () => { navigator.clipboard.writeText(b.dataset.copy); toast("已复制", b.dataset.copy, "ok"); });
    } catch (e) { const box = $("#connUrls", m); if (box) box.innerHTML = `<div class="note" style="color:var(--danger)">${esc(e.message)}</div>`; }

    $("#usbBridge", m).onclick = async () => { const r = await api("/api/usb/reverse", "POST", {}); toast(r.message, "", r.ok ? "ok" : "err"); refreshUsb(); };
    $("#usbInstall", m).onclick = async () => { toast("正在下载 adb…", "", ""); const r = await api("/api/usb/install", "POST", {}); toast(r.message, "", r.ok ? "ok" : "err"); refreshUsb(); };
    $("#usbRepair", m).onclick = async () => { const r = await api("/api/usb/repair", "POST", {}); toast(r.message, "", r.ok ? "ok" : "err"); refreshUsb(); };
    $("#usbUrlCopy", m).onclick = () => { const u = code.textContent; if (u) { navigator.clipboard.writeText(u); toast("已复制", u, "ok"); } };

    refreshUsb();
    usbTimer = setInterval(refreshUsb, 3000);
  }

