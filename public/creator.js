/* YupHired AI Resume Creator — checkout, generate, download. */
(function () {
  "use strict";
  var ASSET_V = "20261202-1630";
  var TOKEN_KEY = "yuphired-creator-token";
  var DRAFT_KEY = "yuphired-creator-draft";
  var statusEl = document.getElementById("creatorStatus");
  var paywall = document.getElementById("paywall");
  var studio = document.getElementById("studio");
  if (!statusEl || !paywall || !studio) return;

  var token = loadToken();
  var available = false;
  var remaining = null;
  var dailyLimit = 10;
  var jobs = [];
  var selectedJob = null;
  var matchReady = false;
  var mode = "resume";

  if (window.pdfjsLib) {
    pdfjsLib.GlobalWorkerOptions.workerSrc = "vendor/pdf.worker.min.js?v=" + ASSET_V;
  }

  function setStatus(msg) {
    statusEl.textContent = msg || "";
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }

  function loadToken() {
    try { return localStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; }
  }

  function saveToken(t) {
    token = t || "";
    try {
      if (token) localStorage.setItem(TOKEN_KEY, token);
      else localStorage.removeItem(TOKEN_KEY);
    } catch (e) {}
  }

  function api(path, opts) {
    opts = opts || {};
    var headers = opts.headers || {};
    if (opts.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    if (token && opts.auth !== false) headers.Authorization = "Bearer " + token;
    return fetch(path, {
      method: opts.method || "GET",
      headers: headers,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
      cache: "no-store"
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        data._status = r.status;
        return data;
      });
    });
  }

  function showPaywall() {
    paywall.hidden = false;
    studio.hidden = true;
  }

  function showStudio() {
    paywall.hidden = true;
    studio.hidden = false;
    updateUsage();
  }

  function updateUsage() {
    var line = document.getElementById("usageLine");
    if (!token) return;
    api("/api/usage").then(function (data) {
      if (data._status === 401) {
        saveToken("");
        showPaywall();
        setStatus("Your saved access could not be verified. Restore access with your purchase email.");
        return;
      }
      if (data.ok) {
        remaining = data.remaining;
        dailyLimit = data.daily_limit || dailyLimit;
        if (line) {
          line.textContent = "Purchase restored for " + (data.email || "your account") +
            ". " + remaining + " of " + dailyLimit + " drafts left today.";
        }
        if (data.creator_available === false) {
          setStatus("The creator is temporarily unavailable. Checkout is closed, and new drafts cannot run until it is back.");
        }
      }
    }).catch(function () {});
  }

  /* -------- file + job helpers (same parsers as Resume Match) -------- */
  var resumeText = document.getElementById("resumeText");
  var jobText = document.getElementById("jobText");
  var fileInput = document.getElementById("resumeFile");
  var fileName = document.getElementById("fileName");
  var jobSearch = document.getElementById("jobSearch");
  var jobList = document.getElementById("jobPickerList");
  var jobPicked = document.getElementById("jobPicked");

  function selectJobById(id) {
    var job = null;
    for (var i = 0; i < jobs.length; i++) if (jobs[i].id === id) { job = jobs[i]; break; }
    if (!job) {
      setStatus("That job isn’t in the current listings. Paste a description, or search for another role.");
      return;
    }
    applyJob(job);
  }

  function applyJob(job) {
    selectedJob = job;
    var raw = job.description_html || job.excerpt || "";
    var text = (window.YupHiredMatch && YupHiredMatch.stripHtml) ? YupHiredMatch.stripHtml(raw) : raw;
    var header = (job.title || "") + (job.company ? " — " + job.company : "") + (job.location ? "\n" + job.location : "");
    if (jobText) jobText.value = header + "\n\n" + text;
    if (jobPicked) {
      jobPicked.innerHTML = "Using <strong>" + esc(job.title) + "</strong> at " + esc(job.company) +
        ' · <a href="job.html?id=' + encodeURIComponent(job.id) + '">View listing</a>';
    }
    if (jobSearch) jobSearch.value = job.title + " · " + job.company;
    if (jobList) { jobList.hidden = true; jobList.innerHTML = ""; }
  }

  function renderPicker(q) {
    if (!jobList) return;
    q = (q || "").trim().toLowerCase();
    if (!q) { jobList.hidden = true; jobList.innerHTML = ""; return; }
    var hits = jobs.filter(function (j) {
      return (j.title + " " + j.company + " " + (j.location || "") + " " + (j.category || "")).toLowerCase().indexOf(q) !== -1;
    }).slice(0, 8);
    if (!hits.length) {
      jobList.hidden = false;
      jobList.innerHTML = '<p class="fine" style="margin:8px 12px">No live listings match that search.</p>';
      return;
    }
    jobList.hidden = false;
    jobList.innerHTML = hits.map(function (j) {
      return '<button type="button" class="job-pick" data-id="' + esc(j.id) + '"><strong>' +
        esc(j.title) + "</strong><span>" + esc(j.company) + " · " + esc(j.location || "") + "</span></button>";
    }).join("");
  }

  var pickTimer;
  if (jobSearch) {
    jobSearch.addEventListener("input", function () {
      selectedJob = null;
      clearTimeout(pickTimer);
      var val = jobSearch.value;
      pickTimer = setTimeout(function () { renderPicker(val); }, 120);
    });
    jobSearch.addEventListener("focus", function () {
      if (jobSearch.value.trim()) renderPicker(jobSearch.value);
    });
  }
  if (jobList) {
    jobList.addEventListener("click", function (e) {
      var btn = e.target.closest(".job-pick");
      if (!btn) return;
      selectJobById(btn.getAttribute("data-id"));
    });
  }
  document.addEventListener("click", function (e) {
    if (jobList && !jobList.hidden && !e.target.closest(".job-picker")) {
      jobList.hidden = true;
    }
  });

  if (fileInput) {
    fileInput.addEventListener("change", function () {
      var f = fileInput.files && fileInput.files[0];
      if (!f) return;
      readResumeFile(f);
    });
  }

  function readResumeFile(f) {
    var name = f.name || "resume";
    var ext = name.split(".").pop().toLowerCase();
    if (fileName) fileName.textContent = "Reading " + name + " in this browser…";
    var done = function (text) {
      if (resumeText) resumeText.value = text || "";
      if (fileName) fileName.textContent = name + " — read in this browser. It is sent to xAI only when you generate a draft; YupHired does not store it.";
    };
    var fail = function (msg) {
      if (fileName) fileName.textContent = msg;
    };
    if (ext === "txt" || (f.type && f.type.indexOf("text/") === 0)) {
      var reader = new FileReader();
      reader.onload = function () { done(String(reader.result || "")); };
      reader.onerror = function () { fail("Could not read that text file."); };
      reader.readAsText(f);
      return;
    }
    if (ext === "pdf") {
      if (!window.pdfjsLib) { fail("PDF support didn’t load. Paste your resume or try TXT."); return; }
      f.arrayBuffer().then(function (buf) {
        return pdfjsLib.getDocument({ data: buf }).promise;
      }).then(function (pdf) {
        var pages = [];
        var next = function (i) {
          if (i > pdf.numPages) return Promise.resolve(pages.join("\n"));
          return pdf.getPage(i).then(function (page) {
            return page.getTextContent().then(function (tc) {
              var line = (tc.items || []).map(function (it) { return it.str; }).join(" ");
              pages.push(line);
              return next(i + 1);
            });
          });
        };
        return next(1);
      }).then(done).catch(function (err) {
        console.error(err);
        fail("Could not read that PDF. Try another file or paste the text.");
      });
      return;
    }
    if (ext === "docx") {
      if (!window.mammoth) { fail("DOCX support didn’t load. Paste your resume or try TXT."); return; }
      f.arrayBuffer().then(function (buf) {
        return mammoth.extractRawText({ arrayBuffer: buf });
      }).then(function (res) { done(res.value || ""); })
        .catch(function (err) {
          console.error(err);
          fail("Could not read that Word file. Try .docx, PDF, TXT, or paste the text.");
        });
      return;
    }
    if (ext === "doc") {
      fail("Older .doc files aren’t supported. Save as .docx, PDF, or TXT, or paste the text.");
      return;
    }
    fail("Use a PDF, Word (.docx), or text file — or paste your resume.");
  }

  /* -------- tabs -------- */
  var tabResume = document.getElementById("tabResume");
  var tabGuided = document.getElementById("tabGuided");
  var resumePane = document.getElementById("resumePane");
  var guidedPane = document.getElementById("guidedPane");
  function setMode(next) {
    mode = next;
    if (tabResume) {
      tabResume.classList.toggle("is-active", next === "resume");
      tabResume.setAttribute("aria-selected", next === "resume" ? "true" : "false");
    }
    if (tabGuided) {
      tabGuided.classList.toggle("is-active", next === "guided");
      tabGuided.setAttribute("aria-selected", next === "guided" ? "true" : "false");
    }
    if (resumePane) resumePane.hidden = next !== "resume";
    if (guidedPane) guidedPane.hidden = next !== "guided";
  }
  if (tabResume) tabResume.addEventListener("click", function () { setMode("resume"); });
  if (tabGuided) tabGuided.addEventListener("click", function () { setMode("guided"); });

  function guidedResume() {
    var name = val("gName"), email = val("gEmail"), phone = val("gPhone"), loc = val("gLoc");
    var lines = [];
    if (name) lines.push(name);
    var contact = [email, phone, loc].filter(Boolean).join(" · ");
    if (contact) lines.push(contact);
    lines.push("");
    function block(title, id) {
      var t = val(id);
      if (t) { lines.push(title.toUpperCase()); lines.push(t); lines.push(""); }
    }
    block("Summary", "gSummary");
    block("Skills", "gSkills");
    block("Experience", "gExp");
    block("Education", "gEdu");
    block("Certifications", "gCerts");
    return lines.join("\n").trim();
  }

  function val(id) {
    var el = document.getElementById(id);
    return el ? String(el.value || "").trim() : "";
  }

  function currentResume() {
    if (mode === "guided") return guidedResume();
    return (resumeText && resumeText.value || "").trim();
  }

  /* -------- checkout / restore -------- */
  var checkoutBtn = document.getElementById("checkoutBtn");
  var checkoutNote = document.getElementById("checkoutNote");
  var restoreForm = document.getElementById("restoreForm");

  function setCheckoutEnabled(on, reason) {
    if (checkoutBtn) {
      checkoutBtn.disabled = !on;
      checkoutBtn.setAttribute("aria-disabled", on ? "false" : "true");
    }
    if (checkoutNote) checkoutNote.textContent = reason || "";
  }

  if (checkoutBtn) {
    checkoutBtn.addEventListener("click", function () {
      if (checkoutBtn.disabled) return;
      checkoutBtn.disabled = true;
      setStatus("Starting secure checkout…");
      api("/api/checkout", { method: "POST", body: {}, auth: false }).then(function (data) {
        if (data.ok && data.url) {
          window.location.href = data.url;
          return;
        }
        setCheckoutEnabled(false, data.message || "Checkout is unavailable right now.");
        setStatus(data.message || "Checkout is unavailable right now.");
      }).catch(function () {
        checkoutBtn.disabled = false;
        setStatus("We couldn’t start checkout. Please try again.");
      });
    });
  }

  if (restoreForm) {
    restoreForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var email = val("restoreEmail");
      setStatus("Looking up your purchase…");
      api("/api/restore", { method: "POST", body: { email: email }, auth: false }).then(function (data) {
        if (data.ok && data.token) {
          saveToken(data.token);
          remaining = data.remaining;
          dailyLimit = data.daily_limit || dailyLimit;
          showStudio();
          setStatus("Access restored. Your purchase email is " + (data.email || "on file") + ".");
          return;
        }
        setStatus(data.message || "We couldn’t restore that purchase.");
      }).catch(function () {
        setStatus("We couldn’t look up that purchase right now. Please try again.");
      });
    });
  }

  var signOutBtn = document.getElementById("signOutBtn");
  if (signOutBtn) {
    signOutBtn.addEventListener("click", function () {
      saveToken("");
      showPaywall();
      setStatus("This browser is no longer using a saved purchase. Restore access anytime with your receipt email.");
    });
  }

  /* -------- generate + results -------- */
  var generateBtn = document.getElementById("generateBtn");
  var checkScoreBtn = document.getElementById("checkScoreBtn");
  var results = document.getElementById("creatorResults");
  var scorePanel = document.getElementById("newScore");

  if (generateBtn) {
    generateBtn.addEventListener("click", function () {
      var resume = currentResume();
      var job = (jobText && jobText.value || "").trim();
      if (resume.length < 40) {
        setStatus("Add more of your real work history first — a current resume or the guided form.");
        return;
      }
      if (job.length < 40) {
        setStatus("Pick a live job or paste a job description first.");
        return;
      }
      generateBtn.disabled = true;
      setStatus("Writing your draft with Grok… this can take a minute. Your resume is sent to xAI and is not stored by YupHired.");
      api("/api/generate", {
        method: "POST",
        body: {
          resume_text: resume,
          job_text: job,
          include_cover_letter: !!(document.getElementById("includeCover") && document.getElementById("includeCover").checked)
        }
      }).then(function (data) {
        generateBtn.disabled = false;
        if (data._status === 401) {
          saveToken("");
          showPaywall();
          setStatus(data.message || "Please restore access with your purchase email.");
          return;
        }
        if (!data.ok) {
          setStatus(data.message || "We couldn’t generate a draft just now.");
          if (typeof data.remaining === "number") remaining = data.remaining;
          return;
        }
        remaining = data.remaining;
        dailyLimit = data.daily_limit || dailyLimit;
        renderOutput(data, resume, job);
        setStatus("Draft ready. Review it carefully before you use it. " + remaining + " of " + dailyLimit + " drafts left today.");
        var line = document.getElementById("usageLine");
        if (line) line.textContent = remaining + " of " + dailyLimit + " drafts left today.";
        var jump = scorePanel && !scorePanel.hidden ? scorePanel : results;
        if (jump) jump.scrollIntoView({ behavior: "smooth", block: "start" });
      }).catch(function () {
        generateBtn.disabled = false;
        setStatus("We couldn’t generate a draft just now. Please try again.");
      });
    });
  }

  if (checkScoreBtn) {
    checkScoreBtn.addEventListener("click", function () {
      var resume = currentResume();
      var job = (jobText && jobText.value || "").trim();
      if (resume.length < 40) {
        setStatus("Add more of your real work history first — a current resume or the guided form.");
        return;
      }
      if (job.length < 40) {
        setStatus("Pick a live job or paste a job description first.");
        return;
      }
      if (!matchReady || !window.YupHiredMatch) {
        setStatus("Score data is still loading. Try again in a moment.");
        return;
      }
      var scored = scoreDraft(resume, job);
      if (!scored) {
        setStatus("We couldn’t score that resume just now. Try again, or paste the text.");
        return;
      }
      renderScore(scored, { heading: "Your keyword match score" });
      setStatus("Score updated. This check ran in your browser and was not sent to xAI. It is a personal gauge, not a promise of a hire.");
      if (scorePanel) scorePanel.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  function circumference(score) {

    var r = 54;
    var c = 2 * Math.PI * r;
    var s = score == null ? 0 : Math.max(0, Math.min(100, score));
    return { dash: ((s / 100) * c).toFixed(1), gap: (c - (s / 100) * c).toFixed(1) };
  }

  function scoreDraft(resume, job) {
    if (!matchReady || !window.YupHiredMatch) return null;
    try {
      var jobTitle = selectedJob && selectedJob.title;
      if (!jobTitle) {
        var first = (job || "").split("\n")[0] || "";
        jobTitle = first.length < 80 ? first : "";
      }
      return YupHiredMatch.scoreResume(resume, job, { jobTitle: jobTitle });
    } catch (err) {
      console.error(err);
      return null;
    }
  }

  function renderScore(scored, opts) {
    if (!scorePanel || !scored) return;
    opts = opts || {};
    var heading = opts.heading || "New keyword match score";
    var ring = circumference(scored.score);
    var html = "";
    html += "<h2>" + esc(heading) + "</h2>";
    html += '<p class="fine">Scored with the same free Resume Match tool — required keywords count more than preferred ones. It is a personal gauge, not hiring advice, and not a promise of a hire.</p>';
    html += '<div class="score-head">';
    html += '<div class="score-ring band-' + esc(scored.bandKey) + '"><svg viewBox="0 0 132 132" aria-hidden="true">';
    html += '<circle cx="66" cy="66" r="54" fill="none" stroke="#e7e3d9" stroke-width="10"/>';
    html += '<circle cx="66" cy="66" r="54" fill="none" stroke="currentColor" stroke-width="10" stroke-linecap="round" stroke-dasharray="' + ring.dash + " " + ring.gap + '"/>';
    html += '</svg><div class="num">' + esc(String(scored.score)) + "<small>/100</small></div></div>";
    html += '<div class="bars"><p class="score-band-lead">' + esc(scored.band) + " · " + scored.score + "/100</p>";
    html += '<p class="score-explain">' + esc(scored.explanation) + "</p></div></div>";
    scorePanel.innerHTML = html;
    scorePanel.hidden = false;
  }

  function renderOutput(data, _orig, job) {
    if (!results) return;
    results.hidden = false;
    var resumeOut = data.resume_text || "";
    var cover = data.cover_letter || "";
    var gaps = data.gaps || [];
    var notes = data.notes || "";
    var scored = scoreDraft(resumeOut, job);
    // Score lives in the resume builder area (#newScore), not below the draft.
    if (scored) renderScore(scored, { heading: "New keyword match score" });
    var html = "";
    html += '<section class="pro-block" id="draftOut"><h2>Your tailored draft</h2>';
    html += '<p class="fine">This is an AI draft, powered by Grok. Review every line for accuracy before you send it. Edit it below. YupHired does not guarantee interviews or employment.</p>';
    if (gaps.length) {
      html += '<div class="gaps-box"><h3>Gaps we would not invent</h3><ul>' +
        gaps.map(function (g) { return "<li>" + esc(g) + "</li>"; }).join("") + "</ul></div>";
    }
    if (notes) html += '<p class="fine">' + esc(notes) + "</p>";
    html += '<label class="fine" for="outResume">Resume (editable)</label>';
    html += '<textarea id="outResume" class="out-area">' + esc(resumeOut) + "</textarea>";
    if (cover) {
      html += '<label class="fine" for="outCover">Cover letter (editable)</label>';
      html += '<textarea id="outCover" class="out-area out-cover">' + esc(cover) + "</textarea>";
    } else {
      html += '<textarea id="outCover" hidden></textarea>';
    }
    html += '<div class="cta-actions" style="margin-top:14px">';
    html += '<button type="button" class="btn btn-primary" id="copyDraft">Copy resume</button>';
    html += '<button type="button" class="btn btn-ghost" id="dlDocx">Download .docx</button>';
    html += '<button type="button" class="btn btn-ghost" id="dlPdf">Download PDF</button>';
    if (cover) html += '<button type="button" class="btn btn-ghost" id="copyCover">Copy cover letter</button>';
    html += "</div></section>";


    html += '<div class="disclaimer"><strong>Important disclaimer</strong> AI drafts must be reviewed for accuracy. The creator will not invent experience, but it can still misstate or omit details. You are responsible for the document you send. YupHired does not guarantee interviews or employment.</div>';
    results.innerHTML = html;

    function outResume() { return (document.getElementById("outResume") || {}).value || ""; }
    function outCover() { return (document.getElementById("outCover") || {}).value || ""; }

    var copyBtn = document.getElementById("copyDraft");
    if (copyBtn) copyBtn.addEventListener("click", function () { copyText(outResume(), copyBtn, "Resume copied"); });
    var copyCover = document.getElementById("copyCover");
    if (copyCover) copyCover.addEventListener("click", function () { copyText(outCover(), copyCover, "Cover letter copied"); });
    var dlDocx = document.getElementById("dlDocx");
    if (dlDocx) dlDocx.addEventListener("click", function () {
      downloadBlob(buildDocx(outResume(), outCover()), "yuphired-resume.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
    });
    var dlPdf = document.getElementById("dlPdf");
    if (dlPdf) dlPdf.addEventListener("click", function () {
      downloadBlob(buildPdf(outResume(), outCover()), "yuphired-resume.pdf", "application/pdf");
    });
  }

  function copyText(text, btn, ok) {
    if (!text) return;
    var label = btn.textContent;
    var done = function () { btn.textContent = ok; setTimeout(function () { btn.textContent = label; }, 1600); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () { fallbackCopy(text); done(); });
    } else { fallbackCopy(text); done(); }
  }

  function fallbackCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (e) {}
    document.body.removeChild(ta);
  }

  function downloadBlob(bytes, name, type) {
    var blob = new Blob([bytes], { type: type });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  /* -------- client-side DOCX / PDF -------- */
  var CRC_TABLE = (function () {
    var t = new Uint32Array(256), n, c, k;
    for (n = 0; n < 256; n++) {
      c = n;
      for (k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
      t[n] = c >>> 0;
    }
    return t;
  })();

  function crc32(bytes) {
    var c = 0xFFFFFFFF, i;
    for (i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
    return (c ^ 0xFFFFFFFF) >>> 0;
  }

  function strBytes(s) {
    return new TextEncoder().encode(s);
  }

  function u16(n) { return new Uint8Array([n & 255, (n >>> 8) & 255]); }
  function u32(n) { return new Uint8Array([n & 255, (n >>> 8) & 255, (n >>> 16) & 255, (n >>> 24) & 255]); }

  function concat(parts) {
    var n = 0, i, out, off = 0;
    for (i = 0; i < parts.length; i++) n += parts[i].length;
    out = new Uint8Array(n);
    for (i = 0; i < parts.length; i++) { out.set(parts[i], off); off += parts[i].length; }
    return out;
  }

  function zipStore(files) {
    var locals = [], centrals = [], offset = 0, i, name, data, crc, rec, cen;
    for (i = 0; i < files.length; i++) {
      name = strBytes(files[i].name);
      data = typeof files[i].data === "string" ? strBytes(files[i].data) : files[i].data;
      crc = crc32(data);
      rec = concat([
        strBytes("PK\x03\x04"), u16(20), u16(0), u16(0), u16(0), u16(0),
        u32(crc), u32(data.length), u32(data.length), u16(name.length), u16(0),
        name, data
      ]);
      locals.push(rec);
      cen = concat([
        strBytes("PK\x01\x02"), u16(20), u16(20), u16(0), u16(0), u16(0), u16(0),
        u32(crc), u32(data.length), u32(data.length), u16(name.length), u16(0),
        u16(0), u16(0), u16(0), u32(0), u32(offset), name
      ]);
      centrals.push(cen);
      offset += rec.length;
    }
    var central = concat(centrals);
    var local = concat(locals);
    var end = concat([
      strBytes("PK\x05\x06"), u16(0), u16(0), u16(files.length), u16(files.length),
      u32(central.length), u32(local.length), u16(0)
    ]);
    return concat([local, central, end]);
  }

  function xmlEsc(s) {
    return String(s).replace(/[&<>]/g, function (c) { return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]; });
  }

  function paraXml(line) {
    if (!line) return '<w:p><w:pPr><w:spacing w:after="80"/></w:pPr></w:p>';
    return '<w:p><w:pPr><w:spacing w:after="80"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="21"/><w:szCs w:val="21"/></w:rPr><w:t xml:space="preserve">' + xmlEsc(line) + "</w:t></w:r></w:p>";
  }

  function buildDocx(resume, cover) {
    var body = resume.split(/\r?\n/).map(paraXml).join("");
    if (cover) {
      body += '<w:p><w:r><w:br w:type="page"/></w:r></w:p>';
      body += paraXml("Cover letter");
      body += cover.split(/\r?\n/).map(paraXml).join("");
    }
    var documentXml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' +
      "<w:body>" + body +
      '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="720" w:right="720" w:bottom="720" w:left="720"/></w:sectPr>' +
      "</w:body></w:document>";
    var types = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
      '<Default Extension="xml" ContentType="application/xml"/>' +
      '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>' +
      "</Types>";
    var rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>' +
      "</Relationships>";
    var docRels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>';
    return zipStore([
      { name: "[Content_Types].xml", data: types },
      { name: "_rels/.rels", data: rels },
      { name: "word/_rels/document.xml.rels", data: docRels },
      { name: "word/document.xml", data: documentXml }
    ]);
  }

  function pdfEscape(s) {
    return String(s).replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
  }

  function wrapLines(text, width) {
    var out = [], paras = String(text || "").split(/\r?\n/);
    paras.forEach(function (p) {
      if (!p) { out.push(""); return; }
      var words = p.split(/\s+/), line = "";
      words.forEach(function (w) {
        var next = line ? line + " " + w : w;
        if (next.length > width) {
          if (line) out.push(line);
          while (w.length > width) { out.push(w.slice(0, width)); w = w.slice(width); }
          line = w;
        } else line = next;
      });
      if (line) out.push(line);
    });
    return out;
  }

  function buildPdf(resume, cover) {
    var lines = wrapLines(resume, 90);
    if (cover) {
      lines.push("");
      lines.push("Cover letter");
      lines.push("");
      lines = lines.concat(wrapLines(cover, 90));
    }
    var pages = [];
    var per = 54, i;
    for (i = 0; i < lines.length; i += per) pages.push(lines.slice(i, i + per));
    if (!pages.length) pages = [[""]];
    var objs = [];
    function add(s) { objs.push(s); return objs.length; }
    var objCount = 3 + pages.length * 2; // catalog, pages, font, then page+content pairs
    // We'll assign numbers after building. Use a simpler incremental approach.
    var fontObj = 3;
    var pageIds = [];
    var contentStreams = [];
    pages.forEach(function (pg) {
      var y = 770;
      var cmds = ["BT", "/F1 11 Tf", "14 TL", "48 " + y + " Td"];
      pg.forEach(function (line, idx) {
        if (idx === 0) cmds.push("(" + pdfEscape(line) + ") Tj");
        else cmds.push("T* (" + pdfEscape(line) + ") Tj");
      });
      cmds.push("ET");
      contentStreams.push(cmds.join("\n"));
    });
    // Object numbers: 1 catalog, 2 pages, 3 font, then 4.. page, 5.. content
    var chunks = [];
    function obj(n, body) { chunks.push({ n: n, body: body }); }
    var pageNums = [];
    var next = 4;
    contentStreams.forEach(function (stream) {
      var payload = stream;
      var bytes = unescape(encodeURIComponent(payload));
      var cNum = next + 1;
      var pNum = next;
      pageNums.push(pNum);
      obj(pNum, "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents " + cNum + " 0 R >>");
      obj(cNum, "<< /Length " + bytes.length + " >>\nstream\n" + payload + "\nendstream");
      next += 2;
    });
    obj(1, "<< /Type /Catalog /Pages 2 0 R >>");
    obj(2, "<< /Type /Pages /Kids [" + pageNums.map(function (n) { return n + " 0 R"; }).join(" ") + "] /Count " + pageNums.length + " >>");
    obj(3, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>");
    chunks.sort(function (a, b) { return a.n - b.n; });
    var parts = ["%PDF-1.4\n"];
    var xref = [0];
    var pos = 9; // after header? we'll recompute
    var out = "%PDF-1.4\n";
    var offsets = [0];
    chunks.forEach(function (c) {
      offsets[c.n] = out.length;
      out += c.n + " 0 obj\n" + c.body + "\nendobj\n";
    });
    var max = chunks[chunks.length - 1].n;
    var startxref = out.length;
    var xrefTable = "xref\n0 " + (max + 1) + "\n0000000000 65535 f \n";
    for (i = 1; i <= max; i++) {
      var off = offsets[i] || 0;
      xrefTable += String(off).padStart(10, "0") + " 00000 n \n";
    }
    out += xrefTable;
    out += "trailer\n<< /Size " + (max + 1) + " /Root 1 0 R >>\nstartxref\n" + startxref + "\n%%EOF";
    return strBytes(out);
  }

  /* -------- boot -------- */
  function prefillFromMatch() {
    var params = new URLSearchParams(location.search);
    var id = params.get("id");
    var draft = null;
    try {
      draft = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || "null");
    } catch (e) { draft = null; }
    if (draft && draft.resume && resumeText && !resumeText.value) resumeText.value = draft.resume;
    if (draft && draft.job && jobText && !jobText.value) jobText.value = draft.job;
    if (id) selectJobById(id);
    else if (draft && draft.jobId) selectJobById(draft.jobId);
  }

  function confirmIfNeeded() {
    var params = new URLSearchParams(location.search);
    var sid = params.get("session_id");
    if (params.get("canceled") === "1") {
      setStatus("Checkout was canceled. No charge was made.");
    }
    if (!sid) return Promise.resolve(false);
    setStatus("Confirming your payment…");
    return api("/api/confirm", { method: "POST", body: { session_id: sid }, auth: false }).then(function (data) {
      if (data.ok && data.token) {
        saveToken(data.token);
        remaining = data.remaining;
        dailyLimit = data.daily_limit || dailyLimit;
        setStatus("Payment confirmed. Welcome — you can create a tailored draft below.");
        try {
          history.replaceState({}, "", "creator.html" + (params.get("id") ? ("?id=" + encodeURIComponent(params.get("id"))) : ""));
        } catch (e) {}
        return true;
      }
      setStatus(data.message || "We couldn’t confirm that payment. If you were charged, use Restore access with your receipt email.");
      return false;
    }).catch(function () {
      setStatus("We couldn’t confirm that payment just now. Use Restore access if you already paid.");
      return false;
    });
  }

  function loadResources() {
    var pack = [
      (window.YH_loadJobs ? window.YH_loadJobs() : fetch("jobs.json", { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : { jobs: [] }; })).catch(function () { return { jobs: [] }; })
    ];
    if (window.YupHiredMatch) {
      pack.push(fetch("data/skills.json?v=" + ASSET_V).then(function (r) { return r.ok ? r.json() : []; }));
      pack.push(fetch("data/en-words.txt?v=" + ASSET_V).then(function (r) { return r.ok ? r.text() : ""; }));
      pack.push(fetch("data/misspellings.json?v=" + ASSET_V).then(function (r) { return r.ok ? r.json() : {}; }));
    }
    return Promise.all(pack).then(function (bits) {
      jobs = (bits[0] && bits[0].jobs) || [];
      if (bits[1] && window.YupHiredMatch) {
        YupHiredMatch.setResources({
          skills: bits[1],
          words: String(bits[2] || "").split(/\n/).filter(Boolean),
          typos: bits[3] || {}
        });
        matchReady = true;
      }
    });
  }

  Promise.all([
    api("/api/status", { auth: false }).catch(function () { return { ok: false, creator_available: false }; }),
    loadResources(),
    confirmIfNeeded()
  ]).then(function (bits) {
    var status = bits[0] || {};
    available = !!status.creator_available;
    dailyLimit = status.daily_limit || dailyLimit;
    prefillFromMatch();
    if (token) {
      showStudio();
      if (!available) setStatus("You already have access, but new drafts are temporarily unavailable. You will not be charged again.");
      else if (!statusEl.textContent || statusEl.textContent === "Checking availability…") {
        setStatus("Ready. Review every AI draft before you use it.");
      }
      return;
    }
    showPaywall();
    if (!available) {
      setCheckoutEnabled(false, "The AI Resume Creator is temporarily unavailable. Checkout is disabled so you will not be charged. Please try again later.");
      setStatus("The AI Resume Creator is temporarily unavailable. Checkout is disabled so you will not be charged.");
    } else {
      setCheckoutEnabled(true, "");
      if (!statusEl.textContent || statusEl.textContent === "Checking availability…") {
        setStatus("$10 one-time. Resume Match stays free.");
      }
    }
  }).catch(function (err) {
    console.error(err);
    showPaywall();
    setCheckoutEnabled(false, "We couldn’t reach the creator just now. Checkout is disabled so you will not be charged.");
    setStatus("We couldn’t reach the creator just now.");
  });
})();
