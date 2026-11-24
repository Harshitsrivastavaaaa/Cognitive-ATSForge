(() => {
  const $ = (id) => document.getElementById(id);
  const state = {
    mode: "enhance",            // enhance | tailor | letter
    tone: "professional",
    doc: "resume",              // which document the result panel shows
    docs: { resume: "", letter: "" },
    filename: "resume", running: false, controller: null, view: "preview",
  };
  const current = () => state.docs[state.doc];

  // ------------------------------------------------------------------ markdown -> HTML preview
  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  const isDate = (s) => /\b(19|20)\d{2}\b|present|current/i.test(s);

  function renderDoc(md, letter = false) {
    let html = "", inList = false, seenName = false, inHeader = true, lastGap = true;
    const close = () => { if (inList) { html += "</ul>"; inList = false; } };
    for (const raw of md.split("\n")) {
      const s = raw.trim();
      if (!s) {
        close();
        if (letter && !inHeader && !lastGap) { html += '<div class="gap"></div>'; lastGap = true; }
        continue;
      }
      lastGap = false;
      if (s === "---") { close(); inHeader = false; html += '<hr class="letterhead">'; lastGap = true; continue; }
      if (s.startsWith("# ")) { close(); html += `<h1>${inline(s.slice(2))}</h1>`; seenName = true; continue; }
      if (s.startsWith("## ")) { close(); inHeader = false; html += `<h2>${inline(s.slice(3))}</h2>`; continue; }
      if (s.startsWith("### ")) {
        close(); inHeader = false;
        const parts = s.slice(4).split(/\s+\|\s+/).filter(Boolean);
        const date = parts.length > 1 && isDate(parts[parts.length - 1]) ? parts.pop() : "";
        const title = (parts.shift() || "").replace(/\*\*/g, "");
        html += `<div class="entry"><span><strong>${esc(title)}</strong>${parts.length ? ` <span class="sub">| ${inline(parts.join(" | "))}</span>` : ""}</span><span class="date">${esc(date)}</span></div>`;
        continue;
      }
      const m = !letter && s.match(/^[-*•]\s+(.*)/);
      if (m) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${inline(m[1])}</li>`; continue; }
      close();
      html += inHeader && seenName ? `<div class="contact">${inline(s)}</div>` : `<p>${inline(s)}</p>`;
    }
    close();
    return html;
  }

  // ------------------------------------------------------------------ status / models
  async function loadStatus() {
    try {
      const r = await fetch("/api/status");
      const s = await r.json();
      const sel = $("model");
      sel.innerHTML = "";
      (s.models.length ? s.models : [s.default]).forEach((m) => {
        const o = document.createElement("option");
        o.value = o.textContent = m;
        sel.appendChild(o);
      });
      sel.value = s.default;
      $("statusDot").className = "dot " + (s.ok ? "ok" : "bad");
      if (!s.ok) banner(`Ollama isn't running. Start the Ollama app, then reload this page.<br><span class="small">${esc(s.error)}</span>`);
      else if (!s.has_default) banner(`Recommended model <code>${esc(s.default)}</code> not found. Install it with <code>ollama pull gemma3:1b</code>, or pick another model above.`);
      else hideBanner();
    } catch (e) { banner("Can't reach the Resume Enhancer server. Is <code>python app.py</code> running?"); }
  }
  function banner(html) { $("bannerText").innerHTML = html; $("banner").classList.remove("hidden"); }
  function hideBanner() { $("banner").classList.add("hidden"); }
  const icon = (name, cls = "i sm") => `<svg class="${cls}"><use href="#i-${name}"/></svg>`;

  // ------------------------------------------------------------------ upload
  const drop = $("drop");
  $("file").addEventListener("change", (e) => e.target.files[0] && upload(e.target.files[0]));
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => e.dataTransfer.files[0] && upload(e.dataTransfer.files[0]));

  async function upload(file) {
    const info = $("fileInfo");
    info.className = "file-info busy";
    info.innerHTML = `<span class="spinner"></span><span>Reading ${esc(file.name)}…</span>`;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await fetch("/api/parse", { method: "POST", body: fd });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || "Could not read file");
      state.filename = file.name.replace(/\.[^.]+$/, "");
      $("source").value = d.text;
      $("extractedBox").classList.remove("hidden");
      const words = d.text.split(/\s+/).length;
      info.innerHTML = `${icon("check-circle", "i")}<span><strong>${esc(file.name)}</strong> · ${words} words</span>`;
      $("original").textContent = d.text;
      updateRun();
    } catch (e) {
      info.className = "file-info err";
      info.innerHTML = `${icon("warn", "i")}<span>${esc(e.message)}</span>`;
    }
  }
  $("pasteBtn").addEventListener("click", () => {
    $("extractedBox").classList.remove("hidden");
    $("extractedBox").open = true;
    $("source").focus();
  });
  $("source").addEventListener("input", () => { $("original").textContent = $("source").value; updateRun(); });
  $("jd").addEventListener("input", updateRun);

  // ------------------------------------------------------------------ iOS behaviours
  function syncSegments() {
    document.querySelectorAll(".segmented").forEach((seg) => {
      const btns = [...seg.querySelectorAll("button")];
      const i = Math.max(0, btns.findIndex((b) => b.classList.contains("active")));
      seg.style.setProperty("--n", btns.length);
      seg.style.setProperty("--i", i);
    });
  }
  const navbar = document.querySelector(".navbar");
  const onScroll = () => navbar.classList.toggle("scrolled", window.scrollY > 44);
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  // Light / dark theme toggle (light by default, choice remembered on this device).
  const root = document.documentElement, themeBtn = $("themeBtn");
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  function applyTheme(t, animate) {
    if (animate) { root.classList.add("theme-anim"); setTimeout(() => root.classList.remove("theme-anim"), 400); }
    root.setAttribute("data-theme", t);
    const next = t === "dark" ? "light" : "dark";
    themeBtn.setAttribute("aria-label", `Switch to ${next} mode`);
    themeBtn.title = `Switch to ${next} mode`;
    if (metaTheme) metaTheme.content = t === "dark" ? "#06070C" : "#F7F8FC";
  }
  applyTheme(root.getAttribute("data-theme") === "dark" ? "dark" : "light", false);
  themeBtn.addEventListener("click", () => {
    const t = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    applyTheme(t, true);
    try { localStorage.setItem("theme", t); } catch { /* storage unavailable: still switches for this visit */ }
  });

  let hudTimer;
  function hud(text, iconName = "check") {
    $("hudText").textContent = text;
    $("hud").querySelector("use").setAttribute("href", `#i-${iconName}`);
    $("hud").classList.toggle("warn", iconName === "warn");
    $("hud").classList.add("show");
    clearTimeout(hudTimer);
    hudTimer = setTimeout(() => $("hud").classList.remove("show"), 1400);
  }

  // ------------------------------------------------------------------ mode
  const HELP = {
    enhance: "Rewrites every section with stronger action verbs, cleaner structure and ATS-friendly formatting. Facts stay the same.",
    tailor: "Rewrites your resume to highlight what this job asks for, using its keywords where they truthfully match your experience.",
    letter: "Writes a one-page cover letter for this job from your resume. It features your most relevant achievements and never claims skills you don't have.",
  };
  const RUN_LABEL = { enhance: "Enhance Resume", tailor: "Tailor to This Job", letter: "Write Cover Letter" };

  document.querySelectorAll(".seg-btn").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".seg-btn").forEach((x) => x.classList.toggle("active", x === b));
    state.mode = b.dataset.mode;
    $("jdBox").classList.toggle("hidden", state.mode === "enhance");
    $("letterBox").classList.toggle("hidden", state.mode !== "letter");
    $("summaryCard").classList.toggle("hidden", state.mode === "letter");
    $("modeHelp").textContent = HELP[state.mode];
    syncSegments();
    updateRun();
  }));
  document.querySelectorAll(".tone-btn").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".tone-btn").forEach((x) => x.classList.toggle("active", x === b));
    state.tone = b.dataset.tone;
    syncSegments();
  }));
  function updateRun() {
    const hasText = $("source").value.trim().length > 30 || (state.mode === "letter" && state.docs.resume.length > 30);
    const needJd = state.mode !== "enhance" && $("jd").value.trim().length < 40;
    $("runBtn").disabled = state.running || !hasText || needJd;
    $("runLabel").textContent = state.running ? "Working…" : RUN_LABEL[state.mode];
  }

  // ------------------------------------------------------------------ result views
  document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => setView(t.dataset.view)));
  document.querySelectorAll(".doc-btn").forEach((b) => b.addEventListener("click", () => setDoc(b.dataset.doc)));

  function setDoc(d) {
    if (state.running) return;
    state.doc = d;
    document.querySelectorAll(".doc-btn").forEach((b) => b.classList.toggle("active", b.dataset.doc === d));
    $("editor").value = current();
    $("keywords").classList.toggle("hidden", d !== "resume" || !$("chips").innerHTML);
    $("notes").classList.toggle("hidden", !$("notes").dataset[d]);
    $("notes").innerHTML = $("notes").dataset[d] || "";
    $("exportBar").classList.toggle("hidden", !current());
    setView(state.view);
  }
  function updateDocSwitch() {
    $("docSwitch").classList.toggle("hidden", !state.docs.letter);
    syncSegments();
  }
  function setView(v) {
    state.view = v;
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === v));
    syncSegments();
    const has = !!current() || state.running;
    const letter = state.doc === "letter";
    $("empty").classList.toggle("hidden", has || v === "compare");
    $("preview").classList.toggle("hidden", !has || v !== "preview");
    $("preview").classList.toggle("letter", letter);
    $("editor").classList.toggle("hidden", !has || v !== "edit");
    $("original").classList.toggle("hidden", v !== "compare");
    if (v === "preview" && current()) $("preview").innerHTML = renderDoc(current(), letter);
  }
  $("editor").addEventListener("input", () => { state.docs[state.doc] = $("editor").value; });

  // ------------------------------------------------------------------ run (streaming NDJSON)
  $("runBtn").addEventListener("click", run);
  $("stopBtn").addEventListener("click", () => state.controller && state.controller.abort());

  async function run() {
    const letterMode = state.mode === "letter";
    const target = letterMode ? "letter" : "resume";
    const jd = state.mode !== "enhance" ? $("jd").value : "";
    state.running = true;
    state.docs[target] = "";
    state.doc = target;
    document.querySelectorAll(".doc-btn").forEach((b) => b.classList.toggle("active", b.dataset.doc === target));
    updateRun();
    state.controller = new AbortController();
    const notes = [];
    let header = "", done = [], cur = "", curTitle = "";
    $("notes").classList.add("hidden");
    $("notes").dataset[target] = "";
    $("keywords").classList.toggle("hidden", letterMode || !jd);
    if (!letterMode) { setScore("Before", null); setScore("After", null); $("chips").innerHTML = ""; }
    $("progress").classList.remove("hidden", "finished");
    $("exportBar").classList.add("hidden");
    $("barFill").style.width = "3%";
    $("progressText").textContent = "Starting the local model (first run can take a few seconds)…";
    updateDocSwitch();
    setView("preview");

    const draw = () => {
      const parts = letterMode
        ? [header, ...done, cur]
        : [header, ...done, curTitle ? `## ${curTitle}\n${cur}` : ""];
      $("preview").innerHTML = renderDoc(parts.filter(Boolean).join("\n\n"), letterMode);
      const last = $("preview").lastElementChild;
      if (last) (last.tagName === "UL" ? last.lastElementChild : last).classList.add("cursor");
    };

    const handle = (ev) => {
      switch (ev.type) {
        case "status": $("progressText").textContent = ev.message; break;
        case "keywords": setScore("Before", ev.before.score); chips(ev.keywords, ev.before.found); break;
        case "facts":
          if (ev.company && !$("company").value) $("company").placeholder = ev.company;
          if (ev.highlights && ev.highlights.length)
            notes.push("Featured from your resume: " + ev.highlights.map((h) => `“${h.replace(/\.$/, "")}”`).join(", "));
          break;
        case "header": header = ev.content; draw(); break;
        case "section_start":
          curTitle = ev.title; cur = "";
          $("progressText").textContent = letterMode
            ? `Writing the ${ev.title.toLowerCase()} paragraph (${ev.index + 1} of ${ev.total})…`
            : `Rewriting ${ev.title} (${ev.index + 1} of ${ev.total})…`;
          $("barFill").style.width = `${Math.max(5, (ev.index / ev.total) * 100)}%`;
          break;
        case "token": cur += ev.text; draw(); break;
        case "section_done":
          if (ev.content) done.push(letterMode ? ev.content : `## ${ev.title}\n${ev.content}`);
          curTitle = ""; cur = ""; draw();
          break;
        case "note": notes.push(ev.message); break;
        case "done":
          state.docs[target] = ev.markdown;
          if (ev.after) { setScore("After", ev.after.score); chips(ev.after.found.concat(ev.after.missing), ev.after.found); }
          break;
        case "error": throw new Error(ev.message);
      }
    };

    const url = letterMode ? "/api/cover-letter" : "/api/enhance";
    const body = letterMode
      ? { resume: state.docs.resume || $("source").value, jd, model: $("model").value,
          company: $("company").value.trim(), manager: $("manager").value.trim(), tone: state.tone }
      : { text: $("source").value, jd, model: $("model").value, add_summary: $("addSummary").checked };

    try {
      const r = await fetch(url, {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: state.controller.signal,
        body: JSON.stringify(body),
      });
      if (!r.ok) throw new Error((await r.json()).error || "Request failed");
      const reader = r.body.getReader(), dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done: end } = await reader.read();
        if (end) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
          if (line) handle(JSON.parse(line));
        }
      }
      $("barFill").style.width = "100%";
      $("progressText").textContent = letterMode
        ? "Done. Personalise anything in the Edit tab, then download."
        : "Done. Review it, edit anything in the Edit tab, then download.";
      if (letterMode) hud("Cover letter ready", "letter");
    } catch (e) {
      const partial = [header, ...done].filter(Boolean).join("\n\n");
      if (!state.docs[target]) state.docs[target] = partial;
      if (e.name === "AbortError") $("progressText").textContent = "Stopped. Parts finished so far are kept.";
      else { $("progressText").textContent = ""; banner(esc(e.message)); }
    } finally {
      state.running = false; updateRun();
      $("progress").classList.add("finished");
      const notesHtml = notes.map((n) => `<div class="note">${icon("info", "i")}<span>${esc(n)}</span></div>`).join("");
      $("notes").dataset[target] = notesHtml;
      $("notes").innerHTML = notesHtml;
      $("notes").classList.toggle("hidden", !notes.length);
      $("editor").value = current();
      $("exportBar").classList.toggle("hidden", !current());
      updateDocSwitch();
      setView(state.view === "compare" ? "preview" : state.view);
      setTimeout(() => $("progress").classList.add("hidden"), 4000);
    }
  }

  // Ring gauge: animates the arc and counts the number up.
  function setScore(which, pct) {
    const ring = $(`ring${which}`), num = $(`score${which}`);
    if (pct == null) { ring.style.setProperty("--p", 0); num.textContent = which === "Before" ? "–" : "…"; return; }
    requestAnimationFrame(() => ring.style.setProperty("--p", pct));
    const t0 = performance.now(), dur = 900;
    const step = (t) => {
      const k = Math.min(1, (t - t0) / dur), eased = 1 - Math.pow(1 - k, 3);
      num.textContent = Math.round(pct * eased) + "%";
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function chips(all, found) {
    const f = new Set(found.map((k) => k.toLowerCase()));
    $("chips").innerHTML = all.map((k) => `<span class="chip ${f.has(k.toLowerCase()) ? "hit" : ""}">${f.has(k.toLowerCase()) ? icon("check") : ""}${esc(k)}</span>`).join("");
  }

  // ------------------------------------------------------------------ export (iOS action sheet)
  const sheet = $("sheet");
  function openSheet() {
    $("sheetSub").textContent = state.doc === "letter"
      ? "Choose a format for your cover letter."
      : "Choose a format for your enhanced resume.";
    sheet.hidden = false;
    requestAnimationFrame(() => sheet.classList.add("open"));
    sheet.querySelector(".sheet-opt").focus({ preventScroll: true });
  }
  function closeSheet() {
    sheet.classList.remove("open");
    setTimeout(() => { sheet.hidden = true; }, 280);
  }
  $("downloadBtn").addEventListener("click", openSheet);
  $("sheetCancel").addEventListener("click", closeSheet);
  sheet.addEventListener("click", (e) => { if (e.target === sheet) closeSheet(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !sheet.hidden) closeSheet(); });
  sheet.querySelectorAll(".sheet-opt").forEach((o) => o.addEventListener("click", () => {
    closeSheet();
    download(o.dataset.format);
  }));

  async function download(fmt) {
    const btn = $("downloadBtn"), label = btn.querySelector("span");
    const letter = state.doc === "letter";
    const name = `${state.filename}_${letter ? "cover_letter" : "enhanced"}`;
    btn.disabled = true; label.textContent = "Preparing…";
    try {
      const r = await fetch("/api/export", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ markdown: current(), format: fmt, filename: name, kind: letter ? "letter" : "resume" }),
      });
      if (!r.ok) throw new Error((await r.json()).error || "Export failed");
      const blob = await r.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${name}.${fmt}`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
      hud("Saved", "download");
    } catch (e) { banner(esc(e.message)); }
    finally { btn.disabled = false; label.textContent = "Download"; }
  }
  $("copyBtn").addEventListener("click", async () => {
    const text = current().replace(/^---$/gm, "").replace(/^#{1,3} /gm, "").replace(/\*\*(.+?)\*\*/g, "$1");
    try { await navigator.clipboard.writeText(text); hud("Copied"); return; } catch { /* fall back below */ }
    const ta = Object.assign(document.createElement("textarea"), { value: text });
    ta.style.cssText = "position:fixed;opacity:0;top:0;left:0";
    document.body.appendChild(ta); ta.select();
    const ok = document.execCommand && document.execCommand("copy");
    ta.remove();
    ok ? hud("Copied") : hud("Copy Failed", "warn");
  });

  loadStatus();
  setView("preview");
  syncSegments();
})();
