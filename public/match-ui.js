/* YupHired Resume Match UI — all work stays in this browser. */
(function () {
  "use strict";
  var ASSET_V = "20261128-2116";
  var form = document.getElementById("matchForm");
  if (!form || typeof YupHiredMatch === "undefined") return;

  var resumeText = document.getElementById("resumeText");
  var jobText = document.getElementById("jobText");
  var fileInput = document.getElementById("resumeFile");
  var fileName = document.getElementById("fileName");
  var statusEl = document.getElementById("matchStatus");
  var results = document.getElementById("matchResults");
  var jobSearch = document.getElementById("jobSearch");
  var jobList = document.getElementById("jobPickerList");
  var jobPicked = document.getElementById("jobPicked");
  var ready = false;
  var jobs = [];
  var selectedJob = null;
  var lastResult = null;
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (window.pdfjsLib) {
    pdfjsLib.GlobalWorkerOptions.workerSrc = "vendor/pdf.worker.min.js?v=" + ASSET_V;
  }

  function setStatus(msg) {
    if (statusEl) statusEl.textContent = msg || "";
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }

  Promise.all([
    fetch("data/skills.json?v=" + ASSET_V).then(function (r) { if (!r.ok) throw new Error("skills"); return r.json(); }),
    fetch("data/en-words.txt?v=" + ASSET_V).then(function (r) { if (!r.ok) throw new Error("words"); return r.text(); }),
    fetch("data/misspellings.json?v=" + ASSET_V).then(function (r) { if (!r.ok) throw new Error("typos"); return r.json(); }),
    (window.YH_loadJobs ? window.YH_loadJobs() : fetch("jobs.json", { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : { jobs: [] }; })).catch(function () { return { jobs: [] }; })
  ]).then(function (pack) {
    var words = pack[1].split(/\n/).filter(Boolean);
    YupHiredMatch.setResources({ skills: pack[0], words: words, typos: pack[2] });
    jobs = (pack[3] && pack[3].jobs) || [];
    ready = true;
    setStatus("Ready. Your resume stays in this browser.");
    var id = new URLSearchParams(location.search).get("id");
    if (id) selectJobById(id);
  }).catch(function (err) {
    console.error("Resume Match resources:", err);
    setStatus("We couldn’t load the match data. Refresh the page and try again.");
  });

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
    var text = YupHiredMatch.stripHtml(raw);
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
      if (fileName) fileName.textContent = name + " — read in this browser only; not uploaded or stored.";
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

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (!ready) {
      setStatus("Still loading match data… try again in a moment.");
      return;
    }
    var resume = (resumeText && resumeText.value || "").trim();
    var job = (jobText && jobText.value || "").trim();
    if (!resume) { setStatus("Add your resume (upload or paste) first."); return; }
    if (!job) { setStatus("Pick a live job or paste a job description first."); return; }
    setStatus("Comparing keywords…");
    var jobTitle = selectedJob && selectedJob.title;
    if (!jobTitle) {
      var first = job.split("\n")[0] || "";
      jobTitle = first.length < 80 ? first : "";
    }
    try {
      lastResult = YupHiredMatch.scoreResume(resume, job, { jobTitle: jobTitle });
      renderResults(lastResult);
      setStatus("Done. Your resume was not uploaded or stored.");
      if (results) results.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
    } catch (err) {
      console.error(err);
      setStatus("Something went wrong while scoring. Try again, or paste the text instead of a file.");
    }
  });

  function chipList(items, cls) {
    if (!items.length) return '<p class="fine">None</p>';
    return '<ul class="kw-list">' + items.map(function (k) {
      return '<li class="' + cls + '">' + esc(k.label) + "</li>";
    }).join("") + "</ul>";
  }

  function circumference(score) {
    var r = 54;
    var c = 2 * Math.PI * r;
    var s = score == null ? 0 : Math.max(0, Math.min(100, score));
    return { dash: ((s / 100) * c).toFixed(1), gap: (c - (s / 100) * c).toFixed(1), c: c.toFixed(1) };
  }

  function renderResults(r) {
    if (!results) return;
    results.hidden = false;
    var scoreLabel = r.score == null ? "—" : String(r.score);
    var ring = circumference(r.score);
    var bandClass = "band-" + r.bandKey;
    var html = "";
    html += '<div class="score-panel" id="matchScorePanel">';
    html += '<div class="badge-row" style="margin-bottom:14px">';
    html += '<span class="badge ' + bandClass + '">' + esc(r.band) + "</span>";
    html += '<span class="badge badge-score">For your own use</span>';
    html += "</div>";
    html += '<div class="score-head">';
    html += '<div class="score-ring ' + bandClass + '"><svg viewBox="0 0 132 132" aria-hidden="true">';
    html += '<circle cx="66" cy="66" r="54" fill="none" stroke="#e7e3d9" stroke-width="10"/>';
    html += '<circle cx="66" cy="66" r="54" fill="none" stroke="currentColor" stroke-width="10" stroke-linecap="round" stroke-dasharray="' + ring.dash + " " + ring.gap + '"/>';
    html += '</svg><div class="num">' + esc(scoreLabel) + "<small>/100</small></div></div>";
    html += '<div class="bars">';
    html += '<p class="score-band-lead">' + esc(r.band) + (r.score == null ? "" : " · " + r.score + "/100") + "</p>";
    html += '<p class="score-explain" id="matchExplanation">' + esc(r.explanation) + "</p>";
    var a = r.arithmetic || {};
    if (a.totalRequired || a.totalPreferred) {
      var reqPct = a.totalRequired ? Math.round(100 * a.matchedRequired / a.totalRequired) : 0;
      var prefPct = a.totalPreferred ? Math.round(100 * a.matchedPreferred / a.totalPreferred) : 0;
      html += '<div class="bar-row"><label>Required keywords (×3)</label><span class="pts">' + a.matchedRequired + " / " + a.totalRequired + "</span>";
      html += '<div class="bar-track"><div class="bar-fill" style="width:' + reqPct + '%"></div></div></div>';
      if (a.totalPreferred) {
        html += '<div class="bar-row"><label>Preferred keywords (×1)</label><span class="pts">' + a.matchedPreferred + " / " + a.totalPreferred + "</span>";
        html += '<div class="bar-track"><div class="bar-fill" style="width:' + prefPct + '%"></div></div></div>';
      }
    }
    html += "</div></div></div>";

    html += '<div class="disclaimer"><strong>Important disclaimer</strong> YupHired makes no guarantees of employment. Resume Match compares your resume to the job’s required and preferred keywords and gives a personal keyword-overlap score for your own use. It is not hiring advice, and not a prediction that you will or will not be hired. It’s to be used as a personal gauge only. Employers do not see this score or use it to rank candidates. Your resume stays in your browser; we don’t upload or store it.</div>';

    var creatorHref = "creator.html";
    if (selectedJob && selectedJob.id) creatorHref += "?id=" + encodeURIComponent(selectedJob.id);
    var low = r.score != null && r.score < 70;
    var ctaTitle = low ? "Boost your match" : "Polish it further";
    var ctaBody = low
      ? "Invest in your future. For $10 one-time, the AI Resume Creator (powered by Grok) can draft a tailored resume that weaves in this job’s keywords only where your real experience supports them."
      : "Your keyword overlap is already in a stronger range. Invest in your future — for $10 one-time, the AI Resume Creator (powered by Grok) can polish a tailored, ATS-friendly draft without inventing experience.";
    try {
      sessionStorage.setItem("yuphired-creator-draft", JSON.stringify({
        resume: (resumeText && resumeText.value) || "",
        job: (jobText && jobText.value) || "",
        jobId: selectedJob && selectedJob.id,
        score: r.score
      }));
    } catch (err) {}
    html += '<section class="creator-cta" id="creatorCta">';
    html += "<div><p class=\"kicker\" style=\"color:#fde68a;margin:0 0 6px\">AI Resume Creator · Powered by Grok</p>";
    html += "<h2>" + ctaTitle + "</h2><p>" + ctaBody + "</p></div>";
    html += '<div class="cta-actions"><a class="btn btn-primary" id="openCreator" href="' + creatorHref + '">Invest in your future — $10</a></div></section>';

    html += '<div class="fix-grid kw-grid">';
    html += '<div class="fix-card" id="requiredKeywords"><h3>Required keywords</h3>';
    html += "<h4>Matched</h4>" + chipList(r.required.filter(function (k) { return k.matched; }), "kw-hit");
    html += "<h4>Missing</h4>" + chipList(r.missingRequired, "kw-miss");
    html += "</div>";
    html += '<div class="fix-card" id="preferredKeywords"><h3>Preferred keywords</h3>';
    if (!r.preferred.length) html += '<p class="fine">No preferred section was found in this posting.</p>';
    else {
      html += "<h4>Matched</h4>" + chipList(r.preferred.filter(function (k) { return k.matched; }), "kw-hit");
      html += "<h4>Missing</h4>" + chipList(r.missingPreferred, "kw-miss");
    }
    html += "</div>";
    html += '<div class="fix-card" id="misspellings"><h3>Likely misspellings</h3>';
    if (!r.misspellings.length) html += '<p class="fine">No likely misspellings were flagged.</p>';
    else {
      html += "<ul>" + r.misspellings.map(function (m) {
        return "<li><span class=\"misspell\">" + esc(m.word) + "</span> → " + esc(m.suggestion) + "</li>";
      }).join("") + "</ul>";
    }
    html += "</div></div>";

    html += '<div class="fix-grid" style="grid-template-columns:1fr 1fr">';
    html += '<div class="fix-card" id="suggestions"><h3>Suggested fixes</h3><ul>' +
      r.suggestions.map(function (s) { return "<li>" + esc(s) + "</li>"; }).join("") + "</ul></div>";
    html += '<div class="fix-card"><h3>Other notes</h3>';
    if (r.tips && r.tips.length) html += "<ul>" + r.tips.map(function (s) { return "<li>" + esc(s) + "</li>"; }).join("") + "</ul>";
    else html += '<p class="fine">No extra notes. These notes are not part of the keyword score.</p>';
    html += "</div></div>";

    html += '<section class="pro-block" id="tailored"><h2>Tailored resume suggestions</h2>';
    html += '<p class="fine">These are prompts, not a rewritten resume. Only use a bullet if the experience is real. They are starting points for you to review and edit — not a professional writing service, and they do not guarantee interviews or employment.</p>';
    if (!r.tailoredBullets.length) html += '<p class="fine">No missing keywords to weave in. If you apply, keep your examples specific and honest.</p>';
    else html += '<div class="resume-preview"><ul>' + r.tailoredBullets.map(function (s) { return "<li>" + esc(s) + "</li>"; }).join("") + "</ul></div>";
    html += "</section>";

    html += '<section class="pro-block" id="questions"><h2>Potential interview questions</h2>';
    html += '<p class="fine">Drawn from this posting’s top keywords and responsibilities. Practicing them can help you feel more prepared. It does not guarantee an interview or an offer.</p>';
    html += '<ul class="q-list">' + r.questions.map(function (q) {
      return "<li><strong>" + esc(q.q) + "</strong><span>" + esc(q.why || "") + "</span></li>";
    }).join("") + "</ul></section>";

    html += '<p class="match-save-row"><button type="button" class="btn btn-primary" id="saveMatchTracker">Save to my tracker</button> <span class="fine">Adds the job title, company, date, and this score to the browser-only tracker. No application is sent.</span></p>';

    results.innerHTML = html;
    var save = document.getElementById("saveMatchTracker");
    if (save) save.addEventListener("click", saveToTracker);
  }

  function saveToTracker() {
    if (!window.YupHired || !YupHired.addToTracker) {
      setStatus("The tracker isn’t available on this page.");
      return;
    }
    var title = selectedJob && selectedJob.title;
    var company = selectedJob && selectedJob.company;
    if (!title && jobText && jobText.value) {
      var line = jobText.value.split("\n")[0] || "Pasted job description";
      if (line.indexOf(" — ") >= 0) {
        var parts = line.split(" — ");
        title = parts[0];
        company = parts.slice(1).join(" — ");
      } else title = line.slice(0, 80);
    }
    var result = YupHired.addToTracker({
      id: selectedJob && selectedJob.id,
      title: title || "Untitled role",
      company: company || "Company not listed",
      score: lastResult ? lastResult.score : "",
      resumeLabel: "Resume used for keyword match"
    });
    var msg = result === "already"
      ? "That job is already in your tracker."
      : "Saved to your tracker in this browser, with the match score. No application was sent.";
    try { sessionStorage.setItem("yuphired-toast", msg); } catch (err) {}
    window.location.href = "tracker.html";
  }
})();
