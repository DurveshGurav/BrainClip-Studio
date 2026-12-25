// BrainClip Studio - frontend logic. Talks to Python via the local server (/api/<method> and /poll), see app.py.
(function () {
  const $ = (sel) => document.querySelector(sel);

  // ---- Python bridge (instead of pywebview): each api().method(args) -> POST /api/method ----
  const TOKEN = new URLSearchParams(location.search).get("t") || sessionStorage.getItem("gtc_t") || "";
  if (TOKEN) sessionStorage.setItem("gtc_t", TOKEN);
  function call(name, args) {
    return fetch("/api/" + name, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-GTC-Token": TOKEN },
      body: JSON.stringify({ args: args }),
    }).then((r) => r.json()).then((j) => {
      if (j.error) throw new Error(j.error);
      return j.result;
    });
  }
  const apiProxy = new Proxy({}, { get: (_t, name) => (...args) => call(name, args) });
  const api = () => apiProxy;

  let lastEventId = 0;
  async function pollLoop() {
    let fails = 0;
    for (;;) {
      try {
        const r = await fetch("/poll?since=" + lastEventId, { headers: { "X-GTC-Token": TOKEN } });
        const j = await r.json();
        fails = 0;
        for (const ev of (j.events || [])) {
          lastEventId = ev.id;
          try { window.gtc.onEvent(ev.event, ev.data); } catch (e) { console.error(e); }
        }
      } catch (e) {
        fails += 1;
        if (fails === 6) { const el = document.getElementById("run-status"); if (el) el.textContent = "Connection to the app was lost. Close the window and reopen BrainClip Studio."; }
        await new Promise((res) => setTimeout(res, 1500));
      }
    }
  }
  window.addEventListener("beforeunload", () => { try { navigator.sendBeacon("/bye?t=" + encodeURIComponent(TOKEN)); } catch (e) {} });

  let ready = false;     // setup (libraries) complete?
  let running = false;

  // ---------------- theme ----------------
  function applyTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    $("#theme-toggle").textContent = t === "dark" ? "🌙" : "☀";
  }
  function setTheme(t) {
    applyTheme(t);
    api().set_theme(t);
  }

  // ---------------- screen switching ----------------
  function showScreen(id) {
    ["screen-groq", "screen-app"].forEach((s) => $("#" + s).classList.toggle("hidden", s !== id));
  }
  function showPage(name) {
    document.querySelectorAll(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + name));
    document.querySelectorAll(".nav-item[data-page]").forEach((b) => b.classList.toggle("active", b.dataset.page === name));
    if (name === "home") refreshHome();
    if (name === "projects") refreshProjects();
  }

  // ---------------- groq key screen ----------------
  function wireGroq() {
    $("#groq-save-btn").addEventListener("click", saveGroqKey);
    $("#groq-signup-btn").addEventListener("click", () => api().open_groq_signup());
  }
  function saveGroqKey() {
    const key = $("#groq-key").value.trim();
    const msg = $("#groq-msg");
    msg.textContent = "Checking...";
    msg.className = "msg";
    api().save_groq_key(key).then((res) => {
      msg.textContent = res.message;
      msg.className = "msg " + (res.ok ? "ok" : "err");
      if (res.ok) setTimeout(enterApp, 300);
    });
  }

  // ---------------- boot sequence ----------------
  function startApp() {
    api().groq_status().then((s) => {
      if (s.saved) enterApp(); else showScreen("screen-groq");
    });
  }

  function enterApp() {
    showScreen("screen-app");
    api().get_settings().then((s) => applyTheme(s.theme || "dark"));
    api().caption_styles().then((styles) => {
      [$("#opt-caption"), $("#live-opt-caption"), document.getElementById("ed-caption-style")].forEach((sel) => {
        if (!sel) return;
        sel.innerHTML = "";
        styles.forEach((s) => {
          const o = document.createElement("option");
          o.value = s.id; o.textContent = s.label;
          sel.appendChild(o);
        });
      });
      renderCaptionGallery(styles);
      refreshHome();
    });
  }

  let booted = false;
  function boot() {
    if (booted) return;
    booted = true;
    wireGroq();
    wireApp();
    wireTemplates();
    wireAppearance();
    wireHome();
    wireEditor();
    refreshProjects();
    startApp();
  }

  // ---------------- main app wiring ----------------


  // ---------- Live dashboard ----------
  let liveSession = { clips: 0, scoreSum: 0, scoreN: 0, startedAt: 0, timer: null };
  function liveFmt(sec){ sec = Math.max(0, Math.floor(sec)); return String(Math.floor(sec/60)).padStart(2,"0") + ":" + String(sec%60).padStart(2,"0"); }
  function liveStage(name){
    const order = ["resolve","record","transcribe","brain","cut","ready"];
    const idx = order.indexOf(name); if (idx < 0) return;
    document.querySelectorAll("#live-stages li").forEach((li) => {
      const i = order.indexOf(li.dataset.stage);
      li.classList.toggle("active", i === idx);
      li.classList.toggle("done", i < idx);
    });
  }
  function liveStageFromStatus(text){
    const t = String(text || "").toLowerCase();
    const chunk = t.match(/chunk\s+(\d+)/);
    if (chunk) { const el = document.getElementById("live-stat-chunk"); if (el) el.textContent = "#" + chunk[1]; }
    if (/record/.test(t)) liveStage("record");
    else if (/transcript|whisper|listening|audio/.test(t)) liveStage("transcribe");
    else if (/brain|score|moment/.test(t)) liveStage("brain");
    else if (/clip|cut|render|export/.test(t)) liveStage("cut");
    else if (/link|resolve|start/.test(t)) liveStage("resolve");
    else if (/stopped|finished|done|ready/.test(t)) liveStage("ready");
  }
  function liveSessionReset(){
    liveSession = { clips: 0, scoreSum: 0, scoreN: 0, startedAt: Date.now(), timer: liveSession.timer };
    const c = document.getElementById("live-stat-clips"); if (c) c.textContent = "0";
    const s = document.getElementById("live-stat-score"); if (s) s.textContent = "—";
    const ch = document.getElementById("live-stat-chunk"); if (ch) ch.textContent = "—";
    liveStage("resolve");
    if (liveSession.timer) clearInterval(liveSession.timer);
    liveSession.timer = setInterval(() => {
      const e = liveFmt((Date.now() - liveSession.startedAt) / 1000);
      const u = document.getElementById("live-stat-uptime"); if (u) u.textContent = e;
      const el = document.getElementById("live-elapsed"); if (el) el.textContent = "Elapsed " + e;
    }, 1000);
  }
  function liveSessionStop(){
    if (liveSession.timer) { clearInterval(liveSession.timer); liveSession.timer = null; }
  }
  function liveSessionClip(score){
    liveSession.clips += 1;
    if (score != null && !isNaN(score)) { liveSession.scoreSum += Number(score); liveSession.scoreN += 1; }
    const c = document.getElementById("live-stat-clips"); if (c) c.textContent = String(liveSession.clips);
    const s = document.getElementById("live-stat-score");
    if (s) s.textContent = liveSession.scoreN ? String(Math.round(liveSession.scoreSum / liveSession.scoreN)) : "—";
  }
  function liveDetectPlatform(url){
    const u = String(url || "").toLowerCase();
    if (/youtube\.com|youtu\.be/.test(u)) return "youtube";
    if (/twitch\.tv/.test(u)) return "twitch";
    if (/kick\.com/.test(u)) return "kick";
    return "";
  }
  function wireLiveDashboard(){
    const urlInput = document.getElementById("live-url");
    const detect = document.getElementById("live-detect");
    const chips = document.querySelectorAll("#live-platforms .live-chip");
    const names = { youtube: "▶ YouTube detected", twitch: "🟣 Twitch detected", kick: "🟢 Kick detected" };
    function refresh(){
      const p = liveDetectPlatform(urlInput ? urlInput.value : "");
      chips.forEach((ch) => ch.classList.toggle("active", ch.dataset.platform === p));
      if (detect) detect.textContent = p ? names[p] : "Add a URL — platform auto-detects";
    }
    if (urlInput) urlInput.addEventListener("input", refresh);
    chips.forEach((ch) => ch.addEventListener("click", () => {
      chips.forEach((x) => x.classList.toggle("active", x === ch));
      if (detect) detect.textContent = names[ch.dataset.platform].replace("detected", "selected") + " — now add a live URL for that platform";
      if (urlInput) urlInput.focus();
    }));
    const slider = document.getElementById("live-opt-min-score");
    const sliderVal = document.getElementById("live-min-score-val");
    if (slider && sliderVal) slider.addEventListener("input", () => { sliderVal.textContent = slider.value; });
    // caption style quick pick (first 6 styles from the real dropdown)
    const sel = document.getElementById("live-opt-caption");
    const quick = document.getElementById("live-quick-styles");
    function buildQuick(){
      if (!sel || !quick || !sel.options.length) return;
      quick.innerHTML = "";
      Array.from(sel.options).slice(0, 6).forEach((o) => {
        const b = document.createElement("button");
        b.type = "button"; b.textContent = o.textContent;
        b.classList.toggle("active", sel.value === o.value);
        b.addEventListener("click", () => {
          sel.value = o.value;
          const capOn = document.getElementById("live-opt-captions-on");
          if (capOn && !capOn.checked) { capOn.checked = true; capOn.dispatchEvent(new Event("change")); }
          buildQuick();
        });
        quick.appendChild(b);
      });
    }
    if (sel) { sel.addEventListener("change", buildQuick); new MutationObserver(buildQuick).observe(sel, { childList: true }); buildQuick(); }
    refresh();
  }

  function wireApp() {
    wireLiveDashboard();
    $("#hamburger").addEventListener("click", () => $("#sidebar").classList.toggle("collapsed"));
    $("#theme-toggle").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      setTheme(cur === "dark" ? "light" : "dark");
    });
    document.querySelectorAll(".nav-item[data-page]").forEach((b) =>
      b.addEventListener("click", () => showPage(b.dataset.page)));
    document.querySelectorAll("[data-goto]").forEach((b) =>
      b.addEventListener("click", () => showPage(b.dataset.goto)));
    document.querySelectorAll("[data-scroll]").forEach((b) =>
      b.addEventListener("click", () => {
        const el = document.getElementById(b.dataset.scroll);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      }));
    document.querySelectorAll("[data-theme-set]").forEach((b) =>
      b.addEventListener("click", () => setTheme(b.dataset.themeSet)));

    $("#browse-btn").addEventListener("click", () => {
      api().pick_file().then((p) => { if (p) $("#src").value = p; });
    });
    $("#open-folder-btn").addEventListener("click", () => api().open_folder());
    $("#open-folder-btn2").addEventListener("click", () => api().open_folder());

    $("#start-btn").addEventListener("click", startJob);
    // live stream
    const liveStartBtn = document.getElementById("live-start-btn");
    const liveStopBtn = document.getElementById("live-stop-btn");
    if(liveStartBtn){ liveStartBtn.addEventListener("click", () => {
      const url = document.getElementById("live-url")?.value?.trim();
      if(!url){ alert("Please enter a live stream URL!"); return; }
      liveStartBtn.disabled = true; liveStopBtn.disabled = false;
      liveStartBtn.textContent = "⏺ Capturing...";
      logTarget = "live";
      const llb = document.getElementById("live-log-box"); if (llb) llb.textContent = "";
      const lpb = document.getElementById("live-progressbar"); if (lpb) lpb.classList.remove("idle");
      setRunStatus("Starting live capture...");
      liveSessionReset();
      document.getElementById("live-results-box").innerHTML = "<p class='muted'>Live capture is running - clips will appear here with score badges after the first chunk.</p>";
      api().start_live({
        src: url,
        n: $("#live-opt-n")?.value, min: $("#live-opt-min")?.value, max: $("#live-opt-max")?.value,
        layout: $("#live-opt-layout")?.value, model: $("#live-opt-model")?.value,
        title_on: $("#live-opt-title")?.value === "on", caption_style: $("#live-opt-caption")?.value,
        captions_on: document.getElementById('live-opt-captions-on')?.checked !== false,
        ratio: $("#live-opt-ratio")?.value || "9:16",
        chunk_min: $("#live-opt-chunk")?.value || 5,
        brain_mode: $("#live-opt-brain-mode")?.value || "balanced",
        brain_preset: "stream",
        min_score: $("#live-opt-min-score")?.value,
        content_mode: $("#live-opt-content-mode")?.value || "stream",
      }).then(r => {
        if(!r.ok){ alert(r.message); document.getElementById("live-progressbar")?.classList.add("idle"); liveStartBtn.disabled=false; liveStopBtn.disabled=true; liveStartBtn.textContent="⏺ Start Live Capture"; liveSessionStop(); }
      });
    }); }
    if(liveStopBtn){ liveStopBtn.addEventListener("click", () => {
      api().stop_live().then(() => {
        liveStartBtn.disabled=false; liveStopBtn.disabled=true;
        liveStartBtn.textContent="⏺ Start Live Capture";
        const lpb2 = document.getElementById("live-progressbar"); if (lpb2) lpb2.classList.add("idle"); liveSessionStop();
          });
    }); }
    // caption toggle
    const capToggle = document.getElementById('opt-captions-on');
    const capField = document.getElementById('caption-style-field');
    if (capToggle && capField) {
      capToggle.addEventListener('change', () => {
        capField.style.opacity = capToggle.checked ? '1' : '0.4';
        capField.style.pointerEvents = capToggle.checked ? '' : 'none';
      });
    }
    const liveCapToggle = document.getElementById('live-opt-captions-on');
    const liveCapField = document.getElementById('live-caption-style-field');
    if (liveCapToggle && liveCapField) {
      liveCapToggle.addEventListener('change', () => {
        liveCapField.style.opacity = liveCapToggle.checked ? '1' : '0.4';
        liveCapField.style.pointerEvents = liveCapToggle.checked ? '' : 'none';
      });
    }
    $("#stop-btn").addEventListener("click", () => api().stop_job());

    document.querySelectorAll(".tab-btn").forEach((b) =>
      b.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach((x) => x.classList.toggle("active", x === b));
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + b.dataset.tab));
      }));

    // settings screen groq re-entry
    $("#set-groq-save").addEventListener("click", () => {
      const key = $("#set-groq-key").value.trim();
      const msg = $("#set-groq-msg");
      api().save_groq_key(key).then((res) => {
        msg.textContent = res.message;
        msg.className = "msg " + (res.ok ? "ok" : "err");
        if (res.ok) $("#set-groq-key").value = "";
      });
    });

    // blocked-download modal
    $("#blocked-browse").addEventListener("click", () => {
      api().pick_file().then((p) => { if (p) $("#blocked-path").value = p; });
    });
    $("#blocked-go").addEventListener("click", () => {
      const p = $("#blocked-path").value.trim();
      if (!p) return;
      $("#blocked-modal").classList.add("hidden");
      $("#src").value = p;
      startJob({ srcOverride: p });
    });
    $("#blocked-retry").addEventListener("click", () => {
      $("#blocked-modal").classList.add("hidden");
      startJob({ browserCookies: true });
    });
    $("#blocked-cancel").addEventListener("click", () => $("#blocked-modal").classList.add("hidden"));
  }

  function startJob(opts) {
    opts = opts || {};
    if (running) return;
    const params = {
      src: opts.srcOverride || $("#src").value,
      n: $("#opt-n").value, min: $("#opt-min").value, max: $("#opt-max").value,
      layout: $("#opt-layout").value, model: $("#opt-model").value,
      title_on: $("#opt-title").value === "on", caption_style: $("#opt-caption").value,
      captions_on: document.getElementById('opt-captions-on')?.checked !== false,
      ratio: $("#opt-ratio")?.value || "9:16",
      browser_cookies: !!opts.browserCookies,
      brain_mode: document.getElementById("opt-brain-mode")?.value || "balanced",
      brain_preset: document.getElementById("opt-brain-preset")?.value || "balanced",
      min_score: Number(document.getElementById("opt-min-score")?.value || 0) || null,
      remove_pauses: document.getElementById("opt-remove-pauses")?.checked !== false,
      remove_fillers: !!document.getElementById("opt-remove-fillers")?.checked,
      face_zoom: !!document.getElementById("opt-face-zoom")?.checked,
      content_mode: document.getElementById("opt-content-mode")?.value || "general",
      facecam_corner: document.getElementById("opt-facecam-corner")?.value || "tr",
      stream_split: document.getElementById("opt-stream-split")?.value || "top",
      speaker_switch: document.getElementById("opt-speaker-switch")?.checked !== false,
      peak_zoom: document.getElementById("opt-peak-zoom")?.checked !== false,
      chat_hook: !!document.getElementById("opt-chat-hook")?.checked,
      post_caption: document.getElementById("opt-post-caption")?.value || "",
      caption_color: appearance.caption_color || "",
      caption_size: appearance.caption_size || 100,
      caption_y: appearance.caption_y || 0,
      title_color: appearance.title_color || "",
      title_size: appearance.title_size || 100,
    };
    logTarget = "clip";
    $("#log-box").textContent = "";
    showPage("clip");
    document.querySelector('.tab-btn[data-tab="log"]').click();
    api().start_job(params).then((res) => {
      if (!res.ok) { setRunStatus(res.message, true); return; }
      running = true;
      setButtons();
      $("#progressbar").classList.remove("idle");
      setRunStatus("Starting...");
    });
  }

  function setButtons() {
    $("#start-btn").disabled = !ready || running;
    $("#stop-btn").disabled = !running;
  }
  let logTarget = "clip";  // "clip" or "live" - which panel shows progress
  function setRunStatus(text, isErr) {
    if (logTarget === "live") liveStageFromStatus(text);
    const el = logTarget === "live" ? document.getElementById("live-status") : $("#run-status");
    if (!el) return;
    el.textContent = text;
    el.style.color = isErr ? "var(--danger)" : "";
  }
  function appendLog(line) {
    const box = logTarget === "live" ? document.getElementById("live-log-box") : $("#log-box");
    if (!box) return;
    box.textContent += line;
    box.scrollTop = box.scrollHeight;
  }

  function renderResults(clips, outdir) {
    const box = $("#results-box");
    box.innerHTML = "";
    if (!clips.length) { box.innerHTML = '<p class="muted">No results found.</p>'; return; }
    clips.forEach((c) => {
      const div = document.createElement("div");
      div.className = "clip-card";
      const brainBadge = c.brain_score != null ? `<span class="clip-score brain-score">🧠 ${c.brain_score}/100 ${c.brain_grade || ""}</span>` : "";
      let sub = {};
      try { sub = JSON.parse((c.brain_subscores || "{}").replace(/'/g, '"').replace(/None/g, "null")); } catch (e) {}
      const bars = Object.entries(sub).filter(([, v]) => v != null).map(([k, v]) =>
        `<div class="brain-bar-row"><span>${k}</span><div class="brain-bar"><i style="width:${v}%"></i></div><b>${v}</b></div>`).join("");
      let hookOpts = []; try { hookOpts = JSON.parse(c.hook_options || "[]"); } catch (e) {}
      const hooksHtml = hookOpts.length ? `<div class="hook-options"><b>🪝 Hook options</b>` +
        hookOpts.map((h, i) => `<label class="hook-opt"><input type="radio" name="hook-${c.n}" ${i === 0 ? "checked" : ""} value="${h.replace(/"/g, "&quot;")}"><span>${h}</span></label>`).join("") +
        `<button class="btn btn-secondary btn-copy-hook">Copy selected hook</button></div>` : "";
      let ret = []; try { ret = JSON.parse(c.retention || "[]"); } catch (e) {}
      let retHtml = "";
      if (ret.length > 1) {
        const W = 520, H = 90, pts = ret.map((v, i) => `${(i / (ret.length - 1) * W).toFixed(1)},${(H - v / 100 * H).toFixed(1)}`).join(" ");
        const dips = ret.map((v, i) => v < 55 ? `<circle cx="${(i / (ret.length - 1) * W).toFixed(1)}" cy="${(H - v / 100 * H).toFixed(1)}" r="4" class="ret-dip"><title>${i}s boring - consider cutting</title></circle>` : "").join("");
        retHtml = `<div class="retention"><b>📉 Retention Graph</b> <span class="muted">red dot = boring second, consider cutting</span>
          <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><polyline points="${pts}"/>${dips}</svg></div>`;
      }
      const metaBits = [];
      if (c.best_start_shift) metaBits.push(`⏩ Best Start ${c.best_start_shift > 0 ? "+" : ""}${c.best_start_shift}s`);
      if (c.tightened_saved) metaBits.push(`✂️ ${c.tightened_saved}s of silence/filler cut`);
      if (c.face_mode && c.face_mode !== "off") metaBits.push(`🎯 Face zoom: ${c.face_mode}`);
      if (c.content_mode && c.content_mode !== "general") metaBits.push(`🎬 ${c.content_mode} mode${c.mode_note ? " · " + c.mode_note : ""}`);
      div.innerHTML = `<h4>Clip ${c.n}: ${c.title || c.name}<span class="clip-score">${c.score}/100</span>${brainBadge}</h4>
        ${metaBits.length ? `<p class="brain-line">${metaBits.join(" · ")}</p>` : ""}
        ${bars ? `<div class="brain-panel">${bars}</div>` : ""}
        ${retHtml}${hooksHtml}
        ${c.brain_reasons ? `<p class="brain-line">✅ ${c.brain_reasons}</p>` : ""}
        ${c.brain_warnings ? `<p class="brain-line warn">⚠️ ${c.brain_warnings}</p>` : ""}
        ${c.brain_fixes ? `<p class="brain-line fix">🔧 ${c.brain_fixes}</p>` : ""}
        <div class="clip-actions">
          <button class="btn btn-primary btn-edit-clip">✏️ Edit</button>
          <button class="btn btn-secondary btn-copy-desc">Copy description + hashtags</button>
          <button class="btn btn-secondary btn-copy-tags">Copy tags</button>
        </div>`;
      const hookBtn = div.querySelector(".btn-copy-hook");
      if (hookBtn) hookBtn.addEventListener("click", () => {
        const sel = div.querySelector(`input[name="hook-${c.n}"]:checked`);
        if (sel) copyText(sel.value);
      });
      const editBtn = div.querySelector(".btn-edit-clip");
      if (editBtn) editBtn.addEventListener("click", () => {
        const sep = outdir.includes("\\") ? "\\" : "/";
        openEditor(outdir.replace(/[\\/]+$/, "") + sep + c.name, c.title || "");
      });
      div.querySelector(".btn-copy-desc").addEventListener("click", () => copyText(c.description + "\n\n"));
      div.querySelector(".btn-copy-tags").addEventListener("click", () => copyText(c.tags));
      box.appendChild(div);
    });
    document.querySelector('.tab-btn[data-tab="results"]').click();
  }
  function copyText(t) {
    navigator.clipboard.writeText(t).catch(() => {});
  }

  function showBlocked(failed) {
    $("#blocked-title").textContent = failed ? "Video could not be downloaded" : "YouTube blocked the download";
    $("#blocked-msg").textContent = failed
      ? "The video could not be downloaded. Download the video from somewhere, then enter its path below."
      : "Could not sign in to YouTube. Download the video from somewhere, then enter its path below.";
    $("#blocked-retry").classList.toggle("hidden", failed);
    $("#blocked-path").value = "";
    $("#blocked-modal").classList.remove("hidden");
  }

  // ---------------- events pushed from Python ----------------
  window.gtc = {
    onEvent(event, data) {
      data = data || {};
      switch (event) {
        case "status":
          setRunStatus(data.text || "");
          break;
        case "log":
          appendLog(data);
          break;
        case "ready":
          ready = true;
          setButtons();
          $("#setup-banner") && $("#setup-banner").classList.add("hidden");
          setRunStatus("Ready! Add a video link and press START.");
          break;
        case "setup_fail":
          setRunStatus(data.text, true);
          break;
        case "need_key":
          running = false; setButtons();
          $("#progressbar").classList.add("idle");
          setRunStatus("Groq key missing or incorrect.", true);
          showPage("settings");
          break;
        case "blocked":
          running = false; setButtons();
          $("#progressbar").classList.add("idle");
          showBlocked(!!data.failed);
          break;
        case "job_error":
          running = false; setButtons();
          $("#progressbar").classList.add("idle");
          setRunStatus(data.message, true);
          // auto show file picker if YouTube download failed
          if (data.message && (data.message.includes("download") || data.message.includes("yt-dlp") || data.message.includes("YouTube") || data.message.includes("403") || data.message.includes("404"))) {
            showBlocked(true);
          }
          break;
        case "live_clip": {
          const lb = document.getElementById("live-results-box");
          if(lb){
            if(lb.querySelector("p.muted")) lb.innerHTML = "";
            const cl = document.createElement("div"); cl.className = "live-clip-card";
            const t = document.createElement("span"); t.className = "live-clip-title";
            t.textContent = "🎬 " + (data.title || "Live Clip");
            const badge = document.createElement("span");
            if (data.brain_score != null) { badge.className = "live-score-badge"; badge.textContent = "🧠 " + data.brain_score + "/100" + (data.brain_grade ? " " + data.brain_grade : ""); }
            else { badge.className = "live-score-badge none"; badge.textContent = "🧠 score —"; }
            cl.appendChild(t); cl.appendChild(badge);
            if(data.file){ const eb=document.createElement("button"); eb.className="btn btn-primary"; eb.textContent="✏️ Edit"; eb.onclick=()=>openEditor(data.file, data.title||""); cl.appendChild(eb);
              const a=document.createElement("button"); a.className="btn btn-secondary"; a.textContent="📂 Folder"; a.onclick=()=>api().open_live_folder(data.folder||""); cl.appendChild(a); }
            lb.prepend(cl);
          }
          liveSessionClip(data.brain_score);
          liveStage("ready");
          break; }
        case "live_done": {
          const sb = document.getElementById("live-start-btn"), xb = document.getElementById("live-stop-btn");
          if (sb) { sb.disabled = false; sb.textContent = "⏺ Start Live Capture"; }
          if (xb) xb.disabled = true;
          { const lpb3 = document.getElementById("live-progressbar"); if (lpb3) lpb3.classList.add("idle"); }
          liveSessionStop();
                break;
        }
        case "editor_progress": {
          edEl("ed-progress-card").classList.remove("hidden");
          edEl("ed-status").textContent = "⏳ " + (data.stage || "Export") + " — " + (data.pct || 0) + "%";
          edEl("ed-progress-fill").style.width = (data.pct || 0) + "%";
          break; }
        case "editor_done": {
          clearInterval(ed.timer);
          ed.lastEdited = data.file || ""; ed.lastFolder = data.folder || "";
          edEl("ed-status").textContent = "✅ Export complete (" + (data.elapsed || 0) + "s)";
          edEl("ed-progress-fill").style.width = "100%";
          edEl("ed-progressbar").classList.add("idle");
          edEl("ed-done-name").textContent = data.name || "";
          edEl("ed-done").classList.remove("hidden");
          const btn = edEl("ed-export-btn");
          btn.disabled = false; btn.textContent = "⬇ Export Edited Clip";
          refreshProjects();
          break; }
        case "editor_error": {
          edExportFailed(data.message || "Export failed.");
          break; }
        case "results":
                running = false; setButtons();
          $("#progressbar").classList.add("idle");
          setRunStatus("Clips ready! Check the Results tab.");
          renderResults(data.clips || [], data.outdir);
          refreshHome();
          break;
      }
    },
  };

  // onEvent can also be called with a string event (data may be a JSON string)
  const _origOnEvent = window.gtc.onEvent;
  window.gtc.onEvent = function (event, data) {
    if (typeof data === "string") { try { data = JSON.parse(data); } catch (e) { /* plain log line */ } }
    _origOnEvent(event, data);
  };

  // ================= BrainClip Studio: Templates + Captions + Appearance =================
  const SETTING_FIELDS = [
    ["n","#opt-n","value"],["min","#opt-min","value"],["max","#opt-max","value"],
    ["ratio","#opt-ratio","value"],["layout","#opt-layout","value"],["title","#opt-title","value"],
    ["captions_on","#opt-captions-on","checked"],["caption_style","#opt-caption","value"],
    ["model","#opt-model","value"],["post_caption","#opt-post-caption","value"],
    ["brain_mode","#opt-brain-mode","value"],["brain_preset","#opt-brain-preset","value"],
    ["min_score","#opt-min-score","value"],["remove_pauses","#opt-remove-pauses","checked"],
    ["remove_fillers","#opt-remove-fillers","checked"],["face_zoom","#opt-face-zoom","checked"],
    ["content_mode","#opt-content-mode","value"],["facecam_corner","#opt-facecam-corner","value"],
    ["stream_split","#opt-stream-split","value"],["speaker_switch","#opt-speaker-switch","checked"],
    ["peak_zoom","#opt-peak-zoom","checked"],["chat_hook","#opt-chat-hook","checked"],
  ];
  function collectSettings() {
    const out = {};
    SETTING_FIELDS.forEach(([key, sel, prop]) => { const el = $(sel); if (el) out[key] = el[prop]; });
    return out;
  }
  function applySettings(s) {
    if (!s) return;
    SETTING_FIELDS.forEach(([key, sel, prop]) => {
      const el = $(sel);
      if (el && s[key] !== undefined) { el[prop] = s[key]; el.dispatchEvent(new Event("change", {bubbles:true})); }
    });
    markSelectedCaption();
  }
  const TEMPLATES = [
    {id:"podcast-pro",icon:"🎙️",name:"Podcast Pro",desc:"Camera switches to whoever is speaking, karaoke captions, hook title - viral podcast style.",grad:"linear-gradient(135deg,#7c3aed,#2563eb)",tags:["Podcast","Speaker switch","Quality"],
     settings:{content_mode:"podcast",brain_preset:"podcast",brain_mode:"quality",caption_style:"podcast_clean",captions_on:true,title:"on",layout:"fill",ratio:"9:16",min:30,max:60,n:4,remove_pauses:true,speaker_switch:true,peak_zoom:true,face_zoom:false}},
    {id:"gaming-viral",icon:"🎮",name:"Gaming Viral",desc:"Facecam corner + gameplay, punch zoom on kill moments, bold captions.",grad:"linear-gradient(135deg,#16a34a,#065f46)",tags:["Gaming","Facecam","Peak zoom"],
     settings:{content_mode:"gaming",brain_preset:"gaming",brain_mode:"balanced",caption_style:"gaming_bold",captions_on:true,title:"on",layout:"fill",ratio:"9:16",min:20,max:45,n:5,facecam_corner:"tr",peak_zoom:true,remove_pauses:true}},
    {id:"stream-highlights",icon:"🔴",name:"Stream Highlights",desc:"Large facecam split, chat hook overlay, reaction zoom.",grad:"linear-gradient(135deg,#dc2626,#7c2d12)",tags:["Stream","Chat hook","Split"],
     settings:{content_mode:"stream",brain_preset:"stream",brain_mode:"balanced",caption_style:"stream_chat",captions_on:true,title:"on",layout:"fill",ratio:"9:16",min:20,max:50,n:5,stream_split:"top",chat_hook:true,peak_zoom:true}},
    {id:"campaign-clip",icon:"🏷️",name:"Campaign Clip",desc:"For brand campaigns - podcast mode + brand tag ready in the post caption. Replace the tag with your own brand.",grad:"linear-gradient(135deg,#f59e0b,#b45309)",tags:["Campaign","Brand tag","Podcast"],
     settings:{content_mode:"podcast",brain_preset:"podcast",brain_mode:"quality",caption_style:"podcast_clean",captions_on:true,title:"on",layout:"fill",ratio:"9:16",min:30,max:60,n:3,speaker_switch:true,peak_zoom:true,post_caption:"Watch till the end! @yourbrand #podcast #reels"}},
    {id:"minimal-clean",icon:"🧹",name:"Minimal Clean",desc:"No captions, no title - just a clean clip. Add your own text later.",grad:"linear-gradient(135deg,#475569,#0f172a)",tags:["No captions","Clean"],
     settings:{content_mode:"general",brain_mode:"balanced",captions_on:false,title:"off",layout:"fill",ratio:"9:16",min:30,max:60,n:4,remove_pauses:true}},
    {id:"motivation",icon:"🔥",name:"Motivation",desc:"Serif captions, strong hook, payoff at the end - for motivational talks.",grad:"linear-gradient(135deg,#ea580c,#991b1b)",tags:["Motivation","Serif","Quality"],
     settings:{content_mode:"general",brain_preset:"reaction",brain_mode:"quality",caption_style:"motivation_serif",captions_on:true,title:"on",layout:"stack",ratio:"9:16",min:30,max:60,n:4,remove_pauses:true,peak_zoom:true}},
    {id:"comedy-punch",icon:"😂",name:"Comedy Punch",desc:"Comic captions, filler cut, fast pace - punchline clips.",grad:"linear-gradient(135deg,#eab308,#f97316)",tags:["Comedy","Fast pace"],
     settings:{content_mode:"general",brain_preset:"reaction",brain_mode:"balanced",caption_style:"comic_burst",captions_on:true,title:"on",layout:"fill",ratio:"9:16",min:15,max:40,n:6,remove_pauses:true,remove_fillers:true,peak_zoom:true}},
    {id:"finance-talk",icon:"💰",name:"Finance Talk",desc:"News-style captions, clean title, number-led hooks on top.",grad:"linear-gradient(135deg,#0f766e,#134e4a)",tags:["Finance","News style"],
     settings:{content_mode:"podcast",brain_preset:"podcast",brain_mode:"quality",caption_style:"news_lower",captions_on:true,title:"on",layout:"stack",ratio:"9:16",min:35,max:70,n:4,speaker_switch:true,remove_pauses:true}},
    {id:"fitness",icon:"💪",name:"Fitness",desc:"Bold pop captions, motion-heavy moments, short energetic clips.",grad:"linear-gradient(135deg,#db2777,#831843)",tags:["Fitness","Short","Bold"],
     settings:{content_mode:"general",brain_preset:"reaction",brain_mode:"balanced",caption_style:"bold_pop",captions_on:true,title:"on",layout:"fill",ratio:"9:16",min:15,max:40,n:6,remove_pauses:true,peak_zoom:true}},
    {id:"news-bite",icon:"📰",name:"News Bite",desc:"Lower-third captions, square-friendly, straight to the point.",grad:"linear-gradient(135deg,#1d4ed8,#172554)",tags:["News","Clean"],
     settings:{content_mode:"general",brain_mode:"balanced",caption_style:"subtitle_classic",captions_on:true,title:"on",layout:"blur",ratio:"4:5",min:25,max:55,n:4,remove_pauses:true}},
    {id:"reaction",icon:"😱",name:"Reaction",desc:"Face zoom + word pop captions - for reaction videos.",grad:"linear-gradient(135deg,#9333ea,#581c87)",tags:["Reaction","Face zoom"],
     settings:{content_mode:"general",brain_preset:"reaction",brain_mode:"balanced",caption_style:"word_pop",captions_on:true,title:"on",layout:"fill",ratio:"9:16",min:15,max:45,n:5,face_zoom:true,peak_zoom:true,remove_pauses:true}},
    {id:"hinglish-viral",icon:"🇮🇳",name:"Viral Pop",desc:"Pop captions, podcast/talk style, hook-first.",grad:"linear-gradient(135deg,#f97316,#16a34a)",tags:["Pop captions","Podcast","Viral"],
     settings:{content_mode:"podcast",brain_preset:"podcast",brain_mode:"balanced",caption_style:"hinglish_pop",captions_on:true,title:"on",layout:"fill",ratio:"9:16",min:25,max:55,n:5,speaker_switch:true,remove_pauses:true,peak_zoom:true}},
  ];
  function templateCard(t, custom) {
    const div = document.createElement("div");
    div.className = "template-card";
    div.innerHTML = `<div class="template-swatch" style="background:${t.grad || "linear-gradient(135deg,var(--accent),#7c3aed)"}">${t.icon || "⭐"}</div>
      <h4>${t.name}</h4><p>${t.desc || "My saved settings"}</p>
      <div class="template-tags">${(t.tags || ["Custom"]).map((x) => `<span>${x}</span>`).join("")}</div>
      <div class="template-actions"><button class="btn btn-primary btn-apply-template">Apply</button>
      ${custom ? '<button class="btn btn-ghost btn-delete-template">Delete</button>' : ""}</div>`;
    div.querySelector(".btn-apply-template").addEventListener("click", () => {
      applySettings(t.settings);
      const note = $("#template-applied");
      if (note) note.textContent = "✅ Template applied: " + t.name;
      showPage("clip");
    });
    const del = div.querySelector(".btn-delete-template");
    if (del) del.addEventListener("click", () => {
      const all = loadCustomTemplates().filter((x) => x.id !== t.id);
      localStorage.setItem("brainclip_templates", JSON.stringify(all));
      renderTemplates();
    });
    return div;
  }
  function loadCustomTemplates() {
    try { return JSON.parse(localStorage.getItem("brainclip_templates") || "[]"); } catch (e) { return []; }
  }
  function renderTemplates() {
    const grid = $("#template-grid"); if (!grid) return;
    grid.innerHTML = "";
    TEMPLATES.forEach((t) => grid.appendChild(templateCard(t, false)));
    const cg = $("#custom-template-grid");
    const custom = loadCustomTemplates();
    cg.innerHTML = "";
    custom.forEach((t) => cg.appendChild(templateCard(t, true)));
    const empty = $("#custom-template-empty");
    if (empty) empty.style.display = custom.length ? "none" : "";
    renderHomeTemplates();
    const st = $("#stat-templates");
    if (st) st.textContent = TEMPLATES.length + custom.length;
  }
  function wireTemplates() {
    renderTemplates();
    const btn = $("#save-template-btn");
    if (btn) btn.addEventListener("click", () => {
      const name = prompt("Name your template:", "My Template");
      if (!name) return;
      const all = loadCustomTemplates();
      all.push({id: "custom-" + Date.now(), icon: "⭐", name: name.trim(), desc: "My saved settings", tags: ["Custom"], settings: collectSettings()});
      localStorage.setItem("brainclip_templates", JSON.stringify(all));
      renderTemplates();
      const note = $("#template-applied");
      if (note) note.textContent = "✅ Template saved: " + name.trim();
    });
  }

  // ---- caption gallery ----
  let captionStylesCache = [];
  function markSelectedCaption() {
    const sel = $("#opt-caption");
    document.querySelectorAll(".caption-card").forEach((c) =>
      c.classList.toggle("selected", sel && c.dataset.styleId === sel.value));
  }
  function renderCaptionGallery(styles) {
    captionStylesCache = styles || captionStylesCache;
    const gal = $("#caption-gallery"); if (!gal) return;
    gal.innerHTML = "";
    captionStylesCache.forEach((s) => {
      const pv = s.preview || {};
      const div = document.createElement("div");
      div.className = "caption-card";
      div.dataset.styleId = s.id;
      div.innerHTML = `<div class="caption-preview" style="font-family:${pv.font || "Arial"},sans-serif;color:${pv.fg || "#fff"}">
          <span>WATCH&nbsp;</span><span class="cap-active" style="color:${pv.active || "#ffd700"};background:${pv.bg || "transparent"}">TILL</span><span>&nbsp;THE END</span></div>
        <h4>${s.label}</h4><small>Click to select</small>`;
      div.addEventListener("click", () => {
        const sel = $("#opt-caption");
        if (sel) { sel.value = s.id; sel.dispatchEvent(new Event("change", {bubbles:true})); }
        const live = $("#live-opt-caption");
        if (live) live.value = s.id;
        const capOn = $("#opt-captions-on");
        if (capOn && !capOn.checked) { capOn.checked = true; capOn.dispatchEvent(new Event("change", {bubbles:true})); }
        markSelectedCaption();
        showPage("clip");
      });
      gal.appendChild(div);
    });
    markSelectedCaption();
    renderHomeCaptions();
  }

  // ---- appearance ----
  const APPEARANCE_KEY = "brainclip_appearance";
  let appearance = {accent:"#7c3aed", fontsize:14, compact:false,
    caption_color:"", caption_size:100, caption_y:0, title_color:"", title_size:100};
  function loadAppearance() {
    try { Object.assign(appearance, JSON.parse(localStorage.getItem(APPEARANCE_KEY) || "{}")); } catch (e) {}
    if (appearance.accent === "#ff6b4a") appearance.accent = "#7c3aed"; // new default look
  }
  function saveAppearance() { localStorage.setItem(APPEARANCE_KEY, JSON.stringify(appearance)); }
  function applyAppearance() {
    const root = document.documentElement;
    root.style.setProperty("--accent", appearance.accent);
    root.style.setProperty("--ui-font-size", appearance.fontsize + "px");
    const sb = $("#sidebar");
    if (sb) sb.classList.toggle("collapsed", !!appearance.compact);
    // controls sync
    const set = (sel, v) => { const el = $(sel); if (el) el.value = v; };
    set("#app-accent", appearance.accent);
    set("#app-fontsize", appearance.fontsize);
    set("#app-caption-size", appearance.caption_size);
    set("#app-caption-y", appearance.caption_y);
    set("#app-title-size", appearance.title_size);
    if (appearance.caption_color) set("#app-caption-color", appearance.caption_color);
    if (appearance.title_color) set("#app-title-color", appearance.title_color);
    const compact = $("#app-compact"); if (compact) compact.checked = !!appearance.compact;
    const txt = (sel, v) => { const el = $(sel); if (el) el.textContent = v; };
    txt("#app-fontsize-val", appearance.fontsize + "px");
    txt("#app-caption-size-val", appearance.caption_size + "%");
    txt("#app-caption-y-val", appearance.caption_y ? appearance.caption_y + "%" : "Auto");
    txt("#app-title-size-val", appearance.title_size + "%");
    // live preview
    const hook = $("#preview-hook"), cap = $("#preview-caption");
    if (hook) { hook.style.color = appearance.title_color || "#fff"; hook.style.fontSize = (19 * appearance.title_size / 100) + "px"; }
    if (cap) {
      cap.style.color = appearance.caption_color || "#fff";
      cap.style.fontSize = (20 * appearance.caption_size / 100) + "px";
      cap.style.bottom = appearance.caption_y ? (340 * (100 - appearance.caption_y) / 100 - 14) + "px" : "64px";
    }
  }
  function wireAppearance() {
    loadAppearance();
    document.querySelectorAll("#accent-swatches .swatch").forEach((b) =>
      b.addEventListener("click", () => { appearance.accent = b.dataset.accent; saveAppearance(); applyAppearance(); }));
    const on = (sel, fn) => { const el = $(sel); if (el) el.addEventListener("input", () => { fn(el); saveAppearance(); applyAppearance(); }); };
    on("#app-accent", (el) => appearance.accent = el.value);
    on("#app-fontsize", (el) => appearance.fontsize = Number(el.value));
    on("#app-caption-color", (el) => appearance.caption_color = el.value);
    on("#app-caption-size", (el) => appearance.caption_size = Number(el.value));
    on("#app-caption-y", (el) => appearance.caption_y = Number(el.value));
    on("#app-title-color", (el) => appearance.title_color = el.value);
    on("#app-title-size", (el) => appearance.title_size = Number(el.value));
    const compact = $("#app-compact");
    if (compact) compact.addEventListener("change", () => { appearance.compact = compact.checked; saveAppearance(); applyAppearance(); });
    const cr = $("#app-caption-color-reset");
    if (cr) cr.addEventListener("click", () => { appearance.caption_color = ""; saveAppearance(); applyAppearance(); });
    const tr = $("#app-title-color-reset");
    if (tr) tr.addEventListener("click", () => { appearance.title_color = ""; saveAppearance(); applyAppearance(); });
    applyAppearance();
  }

  // ================= BrainClip Studio: HOME =================
  let homeMode = "general";
  function wireHome() {
    document.querySelectorAll("[data-home-mode]").forEach((b) =>
      b.addEventListener("click", () => {
        homeMode = b.dataset.homeMode;
        document.querySelectorAll("[data-home-mode]").forEach((x) =>
          x.classList.toggle("active", x === b));
      }));
    const create = $("#home-create");
    if (create) create.addEventListener("click", homeCreate);
    const src = $("#home-src");
    if (src) src.addEventListener("keydown", (e) => { if (e.key === "Enter") homeCreate(); });
    const browse = $("#home-browse");
    if (browse) browse.addEventListener("click", () => {
      api().pick_file().then((p) => { if (p && src) src.value = p; });
    });
    const openBtn = $("#home-open-folder");
    if (openBtn) openBtn.addEventListener("click", () => api().open_folder());
    renderHomeTemplates();
    renderHomeCaptions();
  }
  function homeCreate() {
    const src = $("#home-src");
    const link = src ? src.value.trim() : "";
    const msg = $("#home-msg");
    if (!link) {
      if (msg) msg.textContent = "First paste a YouTube link or choose a File 👆";
      if (src) src.focus();
      return;
    }
    if (msg) msg.textContent = "";
    const main = $("#src");
    if (main) main.value = link;
    const modeSel = $("#opt-content-mode");
    if (modeSel) { modeSel.value = homeMode; modeSel.dispatchEvent(new Event("change", {bubbles:true})); }
    const presetSel = $("#opt-brain-preset");
    if (presetSel) presetSel.value = homeMode === "general" ? "balanced" : homeMode;
    showPage("clip");
    const start = $("#start-btn");
    if (start) start.focus();
  }
  function renderHomeTemplates() {
    const strip = $("#home-templates");
    if (!strip || typeof TEMPLATES === "undefined") return;
    strip.innerHTML = "";
    TEMPLATES.slice(0, 8).forEach((t) => {
      const b = document.createElement("button");
      b.className = "home-tpl";
      b.innerHTML = `<div class="home-tpl-swatch" style="background:${t.grad}">${t.icon}</div>
        <div class="home-tpl-body"><b>${t.name}</b><small>${(t.tags || []).join(" · ")}</small><em>Apply →</em></div>`;
      b.addEventListener("click", () => {
        applySettings(t.settings);
        const note = $("#template-applied");
        if (note) note.textContent = "✅ Template applied: " + t.name;
        showPage("clip");
      });
      strip.appendChild(b);
    });
  }
  function renderHomeCaptions() {
    const strip = $("#home-captions");
    if (!strip) return;
    const st = $("#stat-styles");
    if (st && captionStylesCache.length) st.textContent = captionStylesCache.length;
    if (!captionStylesCache.length) {
      strip.innerHTML = '<p class="muted">Loading caption styles...</p>';
      return;
    }
    strip.innerHTML = "";
    captionStylesCache.slice(0, 10).forEach((s) => {
      const pv = s.preview || {};
      const b = document.createElement("button");
      b.className = "home-cap";
      b.innerHTML = `<div class="caption-preview" style="font-family:${pv.font || "Arial"},sans-serif;color:${pv.fg || "#fff"}">
          <span>WATCH&nbsp;</span><span class="cap-active" style="color:${pv.active || "#ffd700"};background:${pv.bg || "transparent"}">TILL</span><span>&nbsp;THE END</span></div>
        <b>${s.label}</b><small>Select →</small>`;
      b.addEventListener("click", () => {
        const sel = $("#opt-caption");
        if (sel) { sel.value = s.id; sel.dispatchEvent(new Event("change", {bubbles:true})); }
        const live = $("#live-opt-caption");
        if (live) live.value = s.id;
        const capOn = $("#opt-captions-on");
        if (capOn && !capOn.checked) { capOn.checked = true; capOn.dispatchEvent(new Event("change", {bubbles:true})); }
        markSelectedCaption();
        showPage("clip");
      });
      strip.appendChild(b);
    });
  }
  function refreshHome() {
    renderHomeTemplates();
    renderHomeCaptions();
    const st = $("#stat-templates");
    if (st) st.textContent = TEMPLATES.length + loadCustomTemplates().length;
    api().home_stats().then((d) => {
      if (!d) return;
      const c = $("#stat-clips"), pr = $("#stat-projects");
      if (c) c.textContent = d.clips;
      if (pr) pr.textContent = d.projects;
      const box = $("#home-recent");
      if (!box) return;
      box.innerHTML = "";
      if (!d.recent || !d.recent.length) {
        box.innerHTML = '<p class="muted">No projects yet. Add a link above and make your first clips ✂️</p>';
        return;
      }
      d.recent.forEach((r) => {
        const b = document.createElement("button");
        b.className = "home-recent-item";
        b.innerHTML = `<span class="home-recent-ic">🎬</span><span><b>${r.name}</b>
          <small>${r.date} · ${r.clips} clip${r.clips === 1 ? "" : "s"}</small></span>
          <span class="home-recent-go">Open →</span>`;
        b.addEventListener("click", () => api().open_live_folder(r.path));
        box.appendChild(b);
      });
    }).catch(() => {
      const box = $("#home-recent");
      if (box) box.innerHTML = '<p class="muted">Could not load recent projects.</p>';
    });
  }


  // ================= Clip Editor =================
  const ed = { path: "", name: "", duration: 0, lines: [], titleX: 0.5, titleY: 0.10,
               capX: 0.5, capY: 0.72, stickerX: 0.5, stickerY: 0.88, timer: null, startedAt: 0,
               lastEdited: "", lastFolder: "", thumbs: [], peaks: [], tool: "media",
               selCap: -1, history: [], future: [], histTimer: null, applying: false,
               splitStage: 0 };
  const edEl = (id) => document.getElementById(id);
  function edFmt(s) { return (Math.round(s * 10) / 10).toFixed(1) + "s"; }
  function edPlace(el, fx, fy) { el.style.left = (fx * 100) + "%"; el.style.top = (fy * 100) + "%"; }
  function edDrag(el, get, set) {
    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      const stage = edEl("ed-stage"), r = stage.getBoundingClientRect();
      const move = (ev) => {
        const fx = Math.max(0.05, Math.min(0.95, (ev.clientX - r.left) / r.width));
        const fy = Math.max(0.04, Math.min(0.96, (ev.clientY - r.top) / r.height));
        set(fx, fy); edPlace(el, fx, fy);
      };
      const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); edPushHistory(); };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    });
  }
  function edSyncOverlays() {
    const title = edEl("ed-title").value.trim();
    const tOv = edEl("ed-title-ov");
    tOv.textContent = title || "HOOK TITLE";
    tOv.style.color = edEl("ed-title-color").value;
    tOv.style.fontSize = (26 * edEl("ed-title-size").value / 100) + "px";
    tOv.classList.toggle("hidden", !edEl("ed-title-on").checked);
    edPlace(tOv, ed.titleX, ed.titleY);
    const lines = edEl("ed-caption-lines").value.split("\n").map((x) => x.trim()).filter(Boolean);
    const cOv = edEl("ed-cap-ov");
    cOv.textContent = (lines[0] || "CAPTION HERE").toUpperCase();
    cOv.style.color = edEl("ed-caption-color").value;
    cOv.style.fontSize = (24 * edEl("ed-caption-size").value / 100) + "px";
    cOv.classList.toggle("hidden", !edEl("ed-captions-on").checked);
    edPlace(cOv, ed.capX, ed.capY);
    const sticker = edEl("ed-sticker").value.trim();
    const sOv = edEl("ed-sticker-ov");
    sOv.textContent = sticker || "@yourhandle";
    sOv.style.color = edEl("ed-sticker-color").value;
    sOv.style.fontSize = (19 * edEl("ed-sticker-size").value / 100) + "px";
    sOv.classList.toggle("hidden", !sticker);
    edPlace(sOv, ed.stickerX, ed.stickerY);
  }
  function edSyncCamera() {
    const zoom = parseFloat(edEl("ed-zoom").value);
    const panX = parseFloat(edEl("ed-pan-x").value) / 100;
    const panY = parseFloat(edEl("ed-pan-y").value) / 100;
    const v = edEl("ed-video");
    v.style.transform = `scale(${zoom}) translate(${-panX * 100 / zoom}%, ${-panY * 100 / zoom}%)`;
    edEl("ed-zoom-val").textContent = zoom.toFixed(2) + "×";
    edEl("ed-panx-val").textContent = edEl("ed-pan-x").value;
    edEl("ed-pany-val").textContent = edEl("ed-pan-y").value;
  }
  function edSyncTimeline() {
    const d = ed.duration || 1;
    const ts = parseFloat(edEl("ed-trim-start").value), te = parseFloat(edEl("ed-trim-end").value);
    edEl("ed-trim-start-val").textContent = edFmt(ts);
    edEl("ed-trim-end-val").textContent = edFmt(te);
    const keep = edEl("ed-tl-keep");
    keep.style.left = (ts / d * 100) + "%"; keep.style.width = (Math.max(te - ts, 0) / d * 100) + "%";
    const cs = parseFloat(edEl("ed-cut-start").value), ce = parseFloat(edEl("ed-cut-end").value);
    edEl("ed-cut-start-val").textContent = edFmt(cs);
    edEl("ed-cut-end-val").textContent = edFmt(ce);
    const cut = edEl("ed-tl-cut");
    const cutOn = edEl("ed-cut-on").checked && ce > cs;
    cut.classList.toggle("hidden", !cutOn);
    if (cutOn) { cut.style.left = (cs / d * 100) + "%"; cut.style.width = ((ce - cs) / d * 100) + "%"; }
    edEl("ed-tl-start").textContent = "0s";
    edEl("ed-tl-end").textContent = edFmt(d);
    edRenderTrackOverlays(ts, te, cs, ce, cutOn);
  }
  function edSetRange(id, max, val) { const el = edEl(id); el.max = max; el.value = val; }
  function openEditor(path, titleHint) {
    if (!path) return;
    showPage("editor");
    edEl("ed-clip-name").textContent = "Loading clip...";
    api().editor_load(path).then((res) => {
      if (!res || !res.ok) { edEl("ed-clip-name").textContent = (res && res.message) || "Could not load the clip."; return; }
      ed.path = res.path; ed.name = res.name; ed.duration = res.duration || 0;
      ed.lines = res.caption_lines || [];
      ed.thumbs = res.thumbs || []; ed.peaks = res.peaks || [];
      ed.selCap = -1; ed.history = []; ed.future = []; ed.splitStage = 0;
      edEl("ed-media-info").innerHTML = "🎬 <b>" + res.name + "</b><br>Duration: " +
        edFmt(ed.duration) + " · 1080×1920 vertical<br>The original stays safe — export creates a new file.";
      ed.titleX = 0.5; ed.titleY = 0.10; ed.capX = 0.5; ed.capY = 0.72; ed.stickerX = 0.5; ed.stickerY = 0.88;
      edEl("ed-clip-name").textContent = "✏️ " + res.name + " · " + edFmt(ed.duration) + " · original stays safe, export creates a new file";
      const v = edEl("ed-video");
      v.src = "/media?path=" + encodeURIComponent(res.path) + "&t=" + encodeURIComponent(TOKEN);
      v.load();
      edEl("ed-empty").classList.add("hidden");
      edEl("ed-play-btn").disabled = false;
      edEl("ed-export-btn").disabled = false;
      edEl("ed-title").value = res.title || titleHint || "";
      edEl("ed-caption-lines").value = ed.lines.map((l) => l.text).join("\n");
      edSetRange("ed-trim-start", ed.duration, 0);
      edSetRange("ed-trim-end", ed.duration, ed.duration);
      edSetRange("ed-cut-start", ed.duration, Math.round(ed.duration * 0.4 * 10) / 10);
      edSetRange("ed-cut-end", ed.duration, Math.round(ed.duration * 0.55 * 10) / 10);
      edEl("ed-cut-on").checked = false;
      edEl("ed-zoom").value = 1; edEl("ed-pan-x").value = 0; edEl("ed-pan-y").value = 0;
      edEl("ed-done").classList.add("hidden");
      edSyncOverlays(); edSyncCamera(); edRenderTimeline(); edSyncTimeline(); edPushHistory(true);
    }).catch((e) => { edEl("ed-clip-name").textContent = "Clip load error: " + e.message; });
  }
  function edCollectParams() {
    const texts = edEl("ed-caption-lines").value.split("\n").map((x) => x.trim()).filter(Boolean);
    const sameCount = texts.length === ed.lines.length;
    const captionLines = texts.map((text, i) => sameCount
      ? { text: text, start: ed.lines[i].start, end: ed.lines[i].end } : { text: text });
    return {
      src: ed.path,
      trim_start: parseFloat(edEl("ed-trim-start").value),
      trim_end: parseFloat(edEl("ed-trim-end").value),
      cut_start: edEl("ed-cut-on").checked ? parseFloat(edEl("ed-cut-start").value) : 0,
      cut_end: edEl("ed-cut-on").checked ? parseFloat(edEl("ed-cut-end").value) : 0,
      speed: parseFloat(edEl("ed-speed").value),
      zoom: parseFloat(edEl("ed-zoom").value),
      pan_x: parseFloat(edEl("ed-pan-x").value) / 100,
      pan_y: parseFloat(edEl("ed-pan-y").value) / 100,
      volume: parseFloat(edEl("ed-volume").value),
      mute: edEl("ed-mute").checked,
      music_file: edEl("ed-music").value,
      music_volume: parseFloat(edEl("ed-music-volume").value),
      title_on: edEl("ed-title-on").checked,
      title: edEl("ed-title").value.trim(),
      title_x: ed.titleX, title_y: ed.titleY,
      title_color: edEl("ed-title-color").value,
      title_size: parseFloat(edEl("ed-title-size").value),
      captions_on: edEl("ed-captions-on").checked,
      caption_style: edEl("ed-caption-style").value || "bold_pop",
      caption_color: edEl("ed-caption-color").value,
      caption_size: parseFloat(edEl("ed-caption-size").value),
      caption_x: ed.capX, caption_y: ed.capY,
      caption_lines: captionLines,
      blur_old: edEl("ed-blur-old").checked,
      sticker_text: edEl("ed-sticker").value.trim(),
      sticker_x: ed.stickerX, sticker_y: ed.stickerY,
      sticker_color: edEl("ed-sticker-color").value,
      sticker_size: parseFloat(edEl("ed-sticker-size").value),
    };
  }
  function edExport() {
    if (!ed.path) return;
    const btn = edEl("ed-export-btn");
    btn.disabled = true; btn.textContent = "⏳ Exporting...";
    edEl("ed-progress-card").classList.remove("hidden");
    edEl("ed-done").classList.add("hidden");
    edEl("ed-progressbar").classList.remove("idle");
    edEl("ed-progress-fill").style.width = "3%";
    edEl("ed-status").textContent = "Starting export...";
    ed.startedAt = Date.now();
    clearInterval(ed.timer);
    ed.timer = setInterval(() => {
      edEl("ed-elapsed").textContent = "Elapsed " + liveFmt((Date.now() - ed.startedAt) / 1000);
    }, 500);
    api().editor_export(edCollectParams()).then((res) => {
      if (!res || !res.ok) edExportFailed((res && res.message) || "Export could not start.");
    }).catch((e) => edExportFailed(e.message));
  }
  function edExportFailed(msg) {
    clearInterval(ed.timer);
    edEl("ed-status").textContent = "❌ " + msg;
    edEl("ed-progressbar").classList.add("idle");
    const btn = edEl("ed-export-btn");
    btn.disabled = false; btn.textContent = "⬇ Export Edited Clip";
  }
  function wireEditor() {
    edDrag(edEl("ed-title-ov"), null, (x, y) => { ed.titleX = x; ed.titleY = y; });
    edDrag(edEl("ed-cap-ov"), null, (x, y) => { ed.capX = x; ed.capY = y; });
    edDrag(edEl("ed-sticker-ov"), null, (x, y) => { ed.stickerX = x; ed.stickerY = y; });
    ["ed-title", "ed-title-on", "ed-title-color", "ed-title-size", "ed-captions-on",
     "ed-caption-color", "ed-caption-size", "ed-caption-lines", "ed-sticker",
     "ed-sticker-color", "ed-sticker-size"].forEach((id) => {
      edEl(id).addEventListener("input", () => {
        edEl("ed-title-size-val").textContent = edEl("ed-title-size").value + "%";
        edEl("ed-caption-size-val").textContent = edEl("ed-caption-size").value + "%";
        edEl("ed-sticker-size-val").textContent = edEl("ed-sticker-size").value + "%";
        edSyncOverlays();
      });
    });
    ["ed-zoom", "ed-pan-x", "ed-pan-y"].forEach((id) =>
      edEl(id).addEventListener("input", edSyncCamera));
    ["ed-trim-start", "ed-trim-end", "ed-cut-start", "ed-cut-end", "ed-cut-on"].forEach((id) =>
      edEl(id).addEventListener("input", edSyncTimeline));
    edEl("ed-volume").addEventListener("input", () => {
      edEl("ed-volume-val").textContent = edEl("ed-volume").value + "%";
      edEl("ed-video").volume = Math.min(1, edEl("ed-volume").value / 100);
    });
    edEl("ed-music-volume").addEventListener("input", () =>
      edEl("ed-music-vol-val").textContent = edEl("ed-music-volume").value + "%");
    edEl("ed-mute").addEventListener("change", () => edEl("ed-video").muted = edEl("ed-mute").checked);
    edEl("ed-safe-on").addEventListener("change", () =>
      edEl("ed-safe").classList.toggle("hidden", !edEl("ed-safe-on").checked));
    const v = edEl("ed-video");
    edEl("ed-play-btn").addEventListener("click", () => { if (v.paused) v.play(); else v.pause(); });
    v.addEventListener("play", () => edEl("ed-play-btn").textContent = "⏸ Pause");
    v.addEventListener("pause", () => edEl("ed-play-btn").textContent = "▶ Play");
    v.addEventListener("timeupdate", () => {
      const d = v.duration || ed.duration || 1;
      edEl("ed-seek").value = (v.currentTime / d * 100).toFixed(1);
      edEl("ed-time").textContent = edFmt(v.currentTime) + " / " + edFmt(d);
      edUpdatePlayhead(v.currentTime);
      const lines = edEl("ed-caption-lines").value.split("\n").map((x) => x.trim()).filter(Boolean);
      if (ed.lines.length && lines.length === ed.lines.length) {
        const cur = ed.lines.findIndex((l) => v.currentTime >= l.start && v.currentTime < l.end);
        if (cur >= 0) { edEl("ed-cap-ov").textContent = lines[cur].toUpperCase();
          if (cur !== ed.selCap) { ed.selCap = cur; edMarkCaptionBlocks(); } }
      }
    });
    edEl("ed-seek").addEventListener("input", () => {
      const d = v.duration || ed.duration || 0;
      if (d) v.currentTime = edEl("ed-seek").value / 100 * d;
    });
    edEl("ed-export-btn").addEventListener("click", edExport);
    edEl("ed-back-btn").addEventListener("click", () => showPage("clip"));
    edEl("ed-open-folder").addEventListener("click", () => api().open_live_folder(ed.lastFolder || ""));
    edEl("ed-edit-again").addEventListener("click", () => { if (ed.lastEdited) openEditor(ed.lastEdited); });
    api().get_music_list().then((res) => {
      const sel = edEl("ed-music");
      (res.tracks || []).forEach((t) => {
        const o = document.createElement("option");
        o.value = t.web || t.file; o.textContent = "🎵 " + t.name;
        sel.appendChild(o);
      });
    }).catch(() => {});
    edSyncOverlays(); edSyncCamera(); edSyncTimeline(); edProInit();
  }

  // ================= v12 Pro Editor: tools, timeline, undo/redo =================
  const ED_INPUTS = ["ed-trim-start","ed-trim-end","ed-cut-on","ed-cut-start","ed-cut-end",
    "ed-speed","ed-zoom","ed-pan-x","ed-pan-y","ed-volume","ed-mute","ed-music",
    "ed-music-volume","ed-title-on","ed-title","ed-title-color","ed-title-size",
    "ed-captions-on","ed-caption-style","ed-caption-color","ed-caption-size",
    "ed-caption-lines","ed-blur-old","ed-sticker","ed-sticker-color","ed-sticker-size"];
  function edSnapshot() {
    const s = { titleX: ed.titleX, titleY: ed.titleY, capX: ed.capX, capY: ed.capY,
                stickerX: ed.stickerX, stickerY: ed.stickerY, vals: {} };
    ED_INPUTS.forEach((id) => { const el = edEl(id);
      s.vals[id] = el.type === "checkbox" ? el.checked : el.value; });
    return JSON.stringify(s);
  }
  function edRestore(snap) {
    const s = JSON.parse(snap); ed.applying = true;
    ed.titleX = s.titleX; ed.titleY = s.titleY; ed.capX = s.capX; ed.capY = s.capY;
    ed.stickerX = s.stickerX; ed.stickerY = s.stickerY;
    ED_INPUTS.forEach((id) => { const el = edEl(id);
      if (el.type === "checkbox") el.checked = !!s.vals[id]; else el.value = s.vals[id]; });
    edEl("ed-title-size-val").textContent = edEl("ed-title-size").value + "%";
    edEl("ed-caption-size-val").textContent = edEl("ed-caption-size").value + "%";
    edEl("ed-sticker-size-val").textContent = edEl("ed-sticker-size").value + "%";
    edEl("ed-volume-val").textContent = edEl("ed-volume").value + "%";
    edEl("ed-music-vol-val").textContent = edEl("ed-music-volume").value + "%";
    edSyncOverlays(); edSyncCamera(); edRenderTimeline(); edSyncTimeline();
    ed.applying = false; edSyncUndoBtns();
  }
  function edSyncUndoBtns() {
    edEl("ed-undo-btn").disabled = ed.history.length < 2;
    edEl("ed-redo-btn").disabled = !ed.future.length;
  }
  function edPushHistory(now) {
    if (ed.applying || !ed.path) return;
    const push = () => { const snap = edSnapshot();
      if (ed.history[ed.history.length - 1] !== snap) {
        ed.history.push(snap); if (ed.history.length > 60) ed.history.shift();
        ed.future = []; }
      edSyncUndoBtns(); };
    if (now) { push(); return; }
    clearTimeout(ed.histTimer); ed.histTimer = setTimeout(push, 450);
  }
  function edUndo() { if (ed.history.length < 2) return;
    ed.future.push(ed.history.pop()); edRestore(ed.history[ed.history.length - 1]); }
  function edRedo() { if (!ed.future.length) return;
    const snap = ed.future.pop(); ed.history.push(snap); edRestore(snap); }
  function edSelectTool(tool) {
    ed.tool = tool;
    document.querySelectorAll(".ed-tool").forEach((b) =>
      b.classList.toggle("active", b.dataset.edTool === tool));
    document.querySelectorAll(".ed-panel").forEach((p) =>
      p.classList.toggle("active", p.dataset.edPanel === tool));
    edEl("ed-title-ov").classList.toggle("selected", tool === "text");
    edEl("ed-sticker-ov").classList.toggle("selected", tool === "text");
    edEl("ed-cap-ov").classList.toggle("selected", tool === "captions");
  }
  function edCaptionSpans() {
    const texts = edEl("ed-caption-lines").value.split("\n").map((x) => x.trim()).filter(Boolean);
    const d = ed.duration || 1;
    if (texts.length && texts.length === ed.lines.length)
      return texts.map((t, i) => ({ text: t, start: ed.lines[i].start, end: ed.lines[i].end }));
    return texts.map((t, i) => ({ text: t, start: d * i / Math.max(texts.length, 1),
                                   end: d * (i + 1) / Math.max(texts.length, 1) }));
  }
  function edMarkCaptionBlocks() {
    document.querySelectorAll(".ed-block-cap").forEach((b, i) =>
      b.classList.toggle("selected", i === ed.selCap));
  }
  function edRenderTimeline() {
    const d = ed.duration || 1;
    // ruler: nice step so ~10 ticks
    const steps = [0.5, 1, 2, 5, 10, 15, 30, 60];
    const step = steps.find((s) => d / s <= 12) || 60;
    const ruler = edEl("ed-ruler"); ruler.innerHTML = "";
    for (let t = 0; t <= d + 0.001; t += step) {
      const tick = document.createElement("span"); tick.className = "tick";
      tick.style.left = (t / d * 100) + "%"; tick.textContent = edFmt(t);
      ruler.appendChild(tick);
    }
    // title track
    const tt = edEl("ed-track-title"); tt.innerHTML = "";
    if (edEl("ed-title-on").checked) {
      const b = document.createElement("div"); b.className = "ed-block ed-block-title";
      b.style.left = "0%"; b.style.width = "100%";
      b.textContent = "T  " + (edEl("ed-title").value.trim() || "HOOK TITLE");
      b.title = "Open the Text panel";
      b.addEventListener("pointerdown", (e) => { e.stopPropagation(); edSelectTool("text"); });
      tt.appendChild(b);
    }
    // caption track
    const ct = edEl("ed-track-captions"); ct.innerHTML = "";
    edCaptionSpans().forEach((sp, i) => {
      const b = document.createElement("div"); b.className = "ed-block ed-block-cap";
      b.style.left = (sp.start / d * 100) + "%";
      b.style.width = Math.max((sp.end - sp.start) / d * 100, 2) + "%";
      b.textContent = sp.text; b.title = sp.text;
      b.addEventListener("pointerdown", (e) => { e.stopPropagation();
        ed.selCap = i; edMarkCaptionBlocks(); edSelectTool("captions");
        const v = edEl("ed-video"); if (v.duration) v.currentTime = Math.min(sp.start + 0.05, d - 0.05);
        const ta = edEl("ed-caption-lines");
        const linesArr = ta.value.split("\n");
        let pos = 0; for (let k = 0; k < i && k < linesArr.length; k++) pos += linesArr[k].length + 1;
        ta.focus(); ta.setSelectionRange(pos, pos + (linesArr[i] || "").length);
      });
      ct.appendChild(b);
    });
    edMarkCaptionBlocks();
    // video filmstrip
    const fs = edEl("ed-filmstrip"); fs.innerHTML = "";
    if (ed.thumbs.length) ed.thumbs.forEach((src) => {
      const img = document.createElement("img"); img.src = src; img.alt = ""; fs.appendChild(img); });
    else { const f = document.createElement("div"); f.className = "ed-film-fallback";
      f.textContent = "🎞 " + (ed.name || "Video"); fs.appendChild(f); }
    // audio waveform
    const at = edEl("ed-track-audio"); at.innerHTML = "";
    if (ed.peaks.length) { const w = document.createElement("div"); w.className = "ed-wave";
      ed.peaks.forEach((p) => { const bar = document.createElement("i");
        bar.style.height = Math.max(8, p * 100) + "%"; w.appendChild(bar); });
      at.appendChild(w); }
    else at.innerHTML = '<div class="ed-wave-empty">🔊 Audio waveform not loaded</div>';
    edUpdatePlayhead(edEl("ed-video").currentTime || 0);
  }
  function edRenderTrackOverlays(ts, te, cs, ce, cutOn) {
    const d = ed.duration || 1;
    const keep = edEl("ed-tl-keep");
    if (!keep) return;
    keep.style.left = (ts / d * 100) + "%";
    keep.style.width = (Math.max(te - ts, 0) / d * 100) + "%";
    const dl = edEl("ed-tl-dim-l"), dr = edEl("ed-tl-dim-r");
    dl.style.left = "0%"; dl.style.width = (ts / d * 100) + "%";
    dr.style.left = (te / d * 100) + "%"; dr.style.width = (Math.max(d - te, 0) / d * 100) + "%";
    edEl("ed-trim-handle-l").style.left = (ts / d * 100) + "%";
    edEl("ed-trim-handle-r").style.left = (te / d * 100) + "%";
    const cut = edEl("ed-tl-cut");
    cut.classList.toggle("hidden", !cutOn);
    if (cutOn) { cut.style.left = (cs / d * 100) + "%";
      cut.style.width = ((ce - cs) / d * 100) + "%"; }
    // title block follows trim
    const tb = document.querySelector(".ed-block-title");
    if (tb) { tb.style.left = (ts / d * 100) + "%";
      tb.style.width = (Math.max(te - ts, 0) / d * 100) + "%"; }
  }
  function edUpdatePlayhead(t) {
    const d = ed.duration || edEl("ed-video").duration || 1;
    const frac = Math.max(0, Math.min(1, t / d));
    edEl("ed-tl-playhead").style.left = `calc(92px + ${frac} * (100% - 92px))`;
  }
  function edSeekFromEvent(e) {
    const lane = edEl("ed-track-video"), r = lane.getBoundingClientRect();
    const d = edEl("ed-video").duration || ed.duration || 0;
    if (!d) return;
    const frac = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
    edEl("ed-video").currentTime = frac * d;
    edUpdatePlayhead(frac * d);
  }
  function edTrimDrag(handleId, inputId) {
    edEl(handleId).addEventListener("pointerdown", (e) => {
      e.preventDefault(); e.stopPropagation();
      const lane = edEl("ed-track-video"), r = lane.getBoundingClientRect();
      const move = (ev) => { const d = ed.duration || 1;
        let t = Math.max(0, Math.min(d, (ev.clientX - r.left) / r.width * d));
        t = Math.round(t * 10) / 10;
        const ts = parseFloat(edEl("ed-trim-start").value), te = parseFloat(edEl("ed-trim-end").value);
        if (inputId === "ed-trim-start") t = Math.min(t, te - 0.5);
        else t = Math.max(t, ts + 0.5);
        edEl(inputId).value = t; edSyncTimeline(); };
      const up = () => { window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up); edPushHistory(); };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    });
  }
  function edProInit() {
    document.querySelectorAll(".ed-tool").forEach((b) =>
      b.addEventListener("click", () => edSelectTool(b.dataset.edTool)));
    edEl("ed-title-ov").addEventListener("pointerdown", () => edSelectTool("text"));
    edEl("ed-sticker-ov").addEventListener("pointerdown", () => edSelectTool("text"));
    edEl("ed-cap-ov").addEventListener("pointerdown", () => edSelectTool("captions"));
    edEl("ed-undo-btn").addEventListener("click", edUndo);
    edEl("ed-redo-btn").addEventListener("click", edRedo);
    const v = edEl("ed-video");
    edEl("ed-skip-back").addEventListener("click", () => { v.currentTime = Math.max(0, v.currentTime - 5); });
    edEl("ed-skip-fwd").addEventListener("click", () => {
      v.currentTime = Math.min(v.duration || ed.duration || 0, v.currentTime + 5); });
    // timeline seek: click + drag on ruler/lanes (not on blocks/handles)
    let seeking = false;
    const seekArea = edEl("ed-tl-inner");
    seekArea.addEventListener("pointerdown", (e) => {
      if (e.target.closest(".ed-block, .ed-trim-handle, .ed-track-label")) return;
      seeking = true; edSeekFromEvent(e); });
    window.addEventListener("pointermove", (e) => { if (seeking) edSeekFromEvent(e); });
    window.addEventListener("pointerup", () => { seeking = false; });
    edTrimDrag("ed-trim-handle-l", "ed-trim-start");
    edTrimDrag("ed-trim-handle-r", "ed-trim-end");
    edEl("ed-tl-zoom").addEventListener("input", () => {
      edEl("ed-tl-inner").style.width = edEl("ed-tl-zoom").value + "%"; });
    edEl("ed-tl-fit").addEventListener("click", () => {
      edEl("ed-tl-zoom").value = 100; edEl("ed-tl-inner").style.width = "100%"; });
    edEl("ed-split-btn").addEventListener("click", () => {
      const t = Math.round((v.currentTime || 0) * 10) / 10, d = ed.duration || 0;
      if (!d) return;
      if (ed.splitStage === 0) {
        edEl("ed-cut-start").value = t; edEl("ed-cut-on").checked = true;
        if (parseFloat(edEl("ed-cut-end").value) <= t)
          edEl("ed-cut-end").value = Math.min(d, t + 2);
        ed.splitStage = 1;
        edEl("ed-split-hint").textContent = "✂ Cut start " + edFmt(t) + " set — move the playhead forward and press Split again (cut end)";
      } else {
        edEl("ed-cut-end").value = Math.max(t, parseFloat(edEl("ed-cut-start").value) + 0.1);
        edEl("ed-cut-on").checked = true; ed.splitStage = 0;
        edEl("ed-split-hint").textContent = "✂ Middle cut ready — the red section will be cut out on export. Turn it off in the Media panel to disable.";
      }
      edSyncTimeline(); edPushHistory();
    });
    // history on any editor control change
    edEl("page-editor").addEventListener("input", (e) => {
      if (["ed-seek", "ed-tl-zoom"].includes(e.target.id)) return;
      if (["ed-caption-lines", "ed-title", "ed-title-on"].includes(e.target.id)) edRenderTimeline();
      edPushHistory();
    });
    edEl("page-editor").addEventListener("change", (e) => {
      if (["ed-seek", "ed-tl-zoom", "ed-safe-on"].includes(e.target.id)) return;
      edPushHistory();
    });
    // keyboard shortcuts (editor page only, not while typing)
    document.addEventListener("keydown", (e) => {
      if (!edEl("page-editor").classList.contains("active")) return;
      const tag = (e.target.tagName || "").toLowerCase();
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault(); if (e.shiftKey) edRedo(); else edUndo(); return; }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
        e.preventDefault(); edRedo(); return; }
      if (["input", "textarea", "select"].includes(tag)) return;
      if (e.code === "Space") { e.preventDefault();
        if (v.paused) v.play(); else v.pause(); }
      else if (e.key === "ArrowLeft") { e.preventDefault();
        v.currentTime = Math.max(0, v.currentTime - (e.shiftKey ? 5 : 1)); }
      else if (e.key === "ArrowRight") { e.preventDefault();
        v.currentTime = Math.min(v.duration || ed.duration || 0,
          v.currentTime + (e.shiftKey ? 5 : 1)); }
    });
    edSelectTool("media"); edRenderTimeline(); edSyncUndoBtns();
  }

  function refreshProjects() {
    const list = edEl("projects-list");
    if (!list) return;
    api().home_stats().then((d) => {
      list.innerHTML = "";
      if (!d.recent || !d.recent.length) {
        list.innerHTML = '<p class="muted">No projects yet. Make some clips first ✂️</p>';
        return;
      }
      d.recent.forEach((r) => {
        const b = document.createElement("button");
        b.className = "home-recent-item";
        b.innerHTML = `<span class="home-recent-ic">🎬</span><span><b>${r.name}</b>
          <small>${r.date} · ${r.clips} clip${r.clips === 1 ? "" : "s"}</small></span>
          <span class="home-recent-go">View clips →</span>`;
        b.addEventListener("click", () => loadProjectClips(r.path));
        list.appendChild(b);
      });
    }).catch(() => { list.innerHTML = '<p class="muted">Could not load projects.</p>'; });
  }
  function loadProjectClips(folder) {
    const box = edEl("project-clips");
    box.innerHTML = '<p class="muted">Loading clips...</p>';
    api().project_clips(folder).then((res) => {
      box.innerHTML = "";
      if (!res.ok || !res.clips.length) {
        box.innerHTML = '<p class="muted">' + ((res && res.message) || "No clips found in this project.") + "</p>";
        return;
      }
      res.clips.forEach((c) => {
        const row = document.createElement("div");
        row.className = "project-clip-row";
        const name = document.createElement("b"); name.textContent = "🎬 " + c.name;
        const size = document.createElement("span"); size.className = "muted"; size.textContent = c.size_mb + " MB";
        const btn = document.createElement("button");
        btn.className = "btn btn-primary"; btn.textContent = "✏️ Edit";
        btn.addEventListener("click", () => openEditor(c.path));
        row.appendChild(name); row.appendChild(size); row.appendChild(btn);
        box.appendChild(row);
      });
    }).catch((e) => { box.innerHTML = '<p class="muted">Error: ' + e.message + "</p>"; });
  }


  boot();
  pollLoop();
})();
