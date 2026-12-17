/* YupHired front end — live listings from jobs.json; preview-only account tools. */
(function () {
  // --- nationwide location helpers ---
  var YH_STATES = {"AL":"Alabama","AK":"Alaska","AZ":"Arizona","AR":"Arkansas","CA":"California","CO":"Colorado","CT":"Connecticut","DE":"Delaware","DC":"District of Columbia","FL":"Florida","GA":"Georgia","HI":"Hawaii","ID":"Idaho","IL":"Illinois","IN":"Indiana","IA":"Iowa","KS":"Kansas","KY":"Kentucky","LA":"Louisiana","ME":"Maine","MD":"Maryland","MA":"Massachusetts","MI":"Michigan","MN":"Minnesota","MS":"Mississippi","MO":"Missouri","MT":"Montana","NE":"Nebraska","NV":"Nevada","NH":"New Hampshire","NJ":"New Jersey","NM":"New Mexico","NY":"New York","NC":"North Carolina","ND":"North Dakota","OH":"Ohio","OK":"Oklahoma","OR":"Oregon","PA":"Pennsylvania","RI":"Rhode Island","SC":"South Carolina","SD":"South Dakota","TN":"Tennessee","TX":"Texas","UT":"Utah","VT":"Vermont","VA":"Virginia","WA":"Washington","WV":"West Virginia","WI":"Wisconsin","WY":"Wyoming","PR":"Puerto Rico","GU":"Guam","VI":"U.S. Virgin Islands","AS":"American Samoa","MP":"Northern Mariana Islands"};
  var YH_NAME2CODE = {};
  Object.keys(YH_STATES).forEach(function (c) { YH_NAME2CODE[YH_STATES[c].toLowerCase()] = c; });
  YH_NAME2CODE["washington dc"] = "DC"; YH_NAME2CODE["washington, dc"] = "DC"; YH_NAME2CODE["d.c."] = "DC"; YH_NAME2CODE["virgin islands"] = "VI"; YH_NAME2CODE["usvi"] = "VI";
  function yhParseState(s) {
    s = String(s || "").trim();
    if (!s) return "";
    var low = s.toLowerCase().replace(/\s+/g, " ");
    if (YH_NAME2CODE[low]) return YH_NAME2CODE[low];
    if (/^[a-z]{2}$/i.test(s) && YH_STATES[s.toUpperCase()]) return s.toUpperCase();
    var m = s.match(/,\s*([A-Za-z]{2})\b(?![A-Za-z])/);
    if (m && YH_STATES[m[1].toUpperCase()]) return m[1].toUpperCase();
    var names = Object.keys(YH_NAME2CODE).sort(function (a, b) { return b.length - a.length; });
    for (var i = 0; i < names.length; i++) {
      if (names[i].length > 4 && new RegExp("(^|[^a-z])" + names[i].replace(/[.]/g, "\\.") + "([^a-z]|$)").test(low)) return YH_NAME2CODE[names[i]];
    }
    return "";
  }
  function yhJobState(job) { return job.state || (job.is_remote ? "" : yhParseState(job.location)); }
  function yhStateBadge(job) {
    var st = yhJobState(job);
    if (st && !job.is_remote) return '<span class="badge badge-state">' + YH_STATES[st] + "</span>";
    return "";
  }
  window.yhParseState = yhParseState;

  var YH_STATES50 = "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(" ");
  var YH_TERR = ["PR","GU","VI","AS","MP"];
  function yhTrustLine(jobs, data) {
    var n = (jobs || []).length;
    var hours = Number(data && data.refresh_hours) || 6;
    if (!n) return "Listings are updating. Please try again shortly.";
    var st = {};
    var terr = {};
    jobs.forEach(function (j) {
      if (j.is_remote) return;
      var code = (j.state || yhJobState(j) || "").toUpperCase();
      if (YH_STATES50.indexOf(code) >= 0) st[code] = 1;
      if (YH_TERR.indexOf(code) >= 0) terr[code] = 1;
    });
    var nStates = Object.keys(st).length;
    var where;
    if (nStates === 50) {
      where = Object.keys(terr).length ? "across all 50 states and U.S. territories" : "across all 50 states";
    } else if (nStates > 0) {
      where = "in " + nStates + " state" + (nStates === 1 ? "" : "s");
    } else {
      where = "across the United States";
    }
    return n.toLocaleString() + " " + (n === 1 ? "job" : "jobs") + " " + where + ", updated every " + hours + " hours";
  }

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches || window.__SHOT__;
  const STORAGE = "yuphired-mock-apps";

  const btn = document.querySelector(".menu-btn");
  const links = document.getElementById("navLinks");
  if (btn && links) {
    btn.addEventListener("click", () => {
      const open = links.classList.toggle("open");
      btn.setAttribute("aria-expanded", String(open));
    });
    links.querySelectorAll("a").forEach((a) => {
      a.addEventListener("click", () => {
        links.classList.remove("open");
        btn.setAttribute("aria-expanded", "false");
      });
    });
  }

  const hookEl = document.getElementById("heroHook");
  if (hookEl) {
    const hooks = JSON.parse(hookEl.getAttribute("data-hooks") || "[]");
    let i = 0;
    if (hooks.length > 1 && !reduced) {
      setInterval(() => {
        hookEl.classList.add("is-out");
        setTimeout(() => {
          i = (i + 1) % hooks.length;
          hookEl.textContent = hooks[i];
          hookEl.classList.remove("is-out");
        }, 400);
      }, 4200);
    }
  }

  initJobListings();
  initJobPage();
  initMockLinks();
  try {
    const pending = sessionStorage.getItem("yuphired-toast");
    if (pending) {
      sessionStorage.removeItem("yuphired-toast");
      setTimeout(function () { toast(pending); }, 0);
    }
  } catch (err) {}

  const tracker = document.getElementById("trackerApp");
  if (tracker) initTracker(tracker);

  function loadExtras() {
    try {
      const raw = localStorage.getItem(STORAGE);
      const data = raw ? JSON.parse(raw) : [];
      return Array.isArray(data) ? data : [];
    } catch (e) {
      return [];
    }
  }
  function saveExtras(list) {
    try {
      localStorage.setItem(STORAGE, JSON.stringify(list));
    } catch (e) { /* ignore quota / private mode */ }
  }
  function todayISO() {
    const d = new Date();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return d.getFullYear() + "-" + m + "-" + day;
  }
  function sameJob(a, b) {
    return (a.title || "").toLowerCase() === (b.title || "").toLowerCase() &&
      (a.company || "").toLowerCase() === (b.company || "").toLowerCase();
  }

  function initTracker(root) {
    const STATUSES = [
      { value: "applied", label: "Applied — waiting" },
      { value: "phone", label: "Phone screen scheduled" },
      { value: "interviewed", label: "Interviewed — waiting for callback" },
      { value: "offer", label: "Offer made" },
      { value: "accepted", label: "Accepted offer" },
      { value: "declined", label: "Declined offer" },
      { value: "rejected", label: "Rejected" },
      { value: "withdrew", label: "Withdrew" },
      { value: "ghosted", label: "Ghosted — no reply after 14 days" }
    ];
    const REASONS = [
      { value: "low-offer", label: "Low offer" },
      { value: "balance", label: "Poor work/life balance" },
      { value: "hours", label: "Hours not compatible" },
      { value: "commute", label: "Commute/location" },
      { value: "benefits", label: "Benefits inadequate" },
      { value: "remote", label: "Not remote/hybrid" },
      { value: "culture", label: "Company culture/reviews" },
      { value: "better", label: "Better offer elsewhere" },
      { value: "role", label: "Role differed from posting" },
      { value: "other", label: "Other" }
    ];
    const samples = [
      { id: 1, date: "2026-11-21", title: "Senior Product Designer", company: "Palisade Softworks", resume: "Jordan Hale — Designer v3 (Palisade)", status: "applied", reason: "", other: "" },
      { id: 2, date: "2026-11-18", title: "Staff Accountant", company: "Fairweather Credit Union", resume: "Jordan Hale — Finance v2", status: "interviewed", reason: "", other: "" },
      { id: 3, date: "2026-11-14", title: "Customer Success Manager", company: "Brightwick Labs", resume: "Jordan Hale — CS v1", status: "offer", reason: "", other: "" },
      { id: 4, date: "2026-11-08", title: "Marketing Manager", company: "Moss & Quill", resume: "Jordan Hale — Marketing v2", status: "declined", reason: "low-offer", other: "" },
      { id: 5, date: "2026-11-02", title: "Operations Analyst", company: "Copperfinch Transit", resume: "Jordan Hale — Ops v1", status: "ghosted", reason: "", other: "" },
      { id: 6, date: "2026-10-28", title: "Data Analyst", company: "Linden & Pike", resume: "Jordan Hale — Analyst v2", status: "phone", reason: "", other: "" },
      { id: 7, date: "2026-10-22", title: "Frontend Engineer", company: "Palisade Softworks", resume: "Jordan Hale — Engineer v1", status: "rejected", reason: "", other: "" },
      { id: 8, date: "2026-10-15", title: "Office Coordinator", company: "Harborleaf Studio", resume: "Jordan Hale — Admin v1", status: "withdrew", reason: "", other: "" },
      { id: 9, date: "2026-10-09", title: "Product Designer", company: "Kite & Cedar", resume: "Jordan Hale — Designer v2", status: "accepted", reason: "", other: "" }
    ];

    let extras = loadExtras();
    let groupBy = "date";
    const mount = root.querySelector("[data-rows]");
    const seg = root.querySelectorAll("[data-group]");
    const countEl = root.querySelector(".toolbar .fine:last-child") || root.querySelector(".toolbar p.fine:last-of-type");

    function allRows() {
      const extraRows = extras.filter((e) => !samples.some((s) => sameJob(s, e)));
      return samples.concat(extraRows);
    }

    function fmtDate(iso) {
      const [y, m, d] = iso.split("-").map(Number);
      return new Date(y, m - 1, d).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
    }
    function monthLabel(iso) {
      const [y, m] = iso.split("-").map(Number);
      return new Date(y, m - 1, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" });
    }
    function statusLabel(v) {
      return (STATUSES.find((s) => s.value === v) || {}).label || v;
    }
    function reasonLabel(v) {
      return (REASONS.find((s) => s.value === v) || {}).label || v;
    }

    function render() {
      const rows = allRows();
      const sorted = rows.slice().sort((a, b) => b.date.localeCompare(a.date) || a.title.localeCompare(b.title));
      const groups = new Map();
      for (const r of sorted) {
        const key = groupBy === "date" ? monthLabel(r.date) : groupBy === "company" ? r.company : r.title;
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(r);
      }
      mount.innerHTML = "";
      for (const [label, items] of groups) {
        const block = document.createElement("section");
        block.className = "group-block";
        block.innerHTML = "<h2>" + escapeHtml(label) + "</h2>";
        const table = document.createElement("table");
        table.className = "app-table";
        table.innerHTML = "<thead><tr><th>Date</th><th>Job</th><th>Company</th><th>Resume used</th><th>Status</th></tr></thead>";
        const tbody = document.createElement("tbody");
        for (const r of items) tbody.appendChild(rowEl(r));
        table.appendChild(tbody);
        block.appendChild(table);
        mount.appendChild(block);
      }
      if (countEl) {
        const extraN = extras.filter((e) => !samples.some((s) => sameJob(s, e))).length;
        countEl.textContent = rows.length + " applications in this preview (" + samples.length + " sample" + (extraN ? ", " + extraN + " you added in this browser" : "") + "), with resume versions. Sample rows are fictional. Added applications are saved only in this browser.";
      }
    }

    function rowEl(r) {
      const tr = document.createElement("tr");
      const scoreFlag = (r.score === 0 || r.score)
        ? ' <span class="sample-flag">Match ' + escapeHtml(String(r.score)) + "</span>"
        : "";
      const titleCell = r.href
        ? '<a href="' + r.href + '">' + escapeHtml(r.title) + "</a> <span class=\"sample-flag\">" + (r.added ? "Added" : "Sample") + "</span>" + scoreFlag
        : escapeHtml(r.title) + ' <span class="sample-flag">' + (r.added ? "Added" : "Sample") + "</span>" + scoreFlag;
      const statusOpts = STATUSES.map((s) =>
        '<option value="' + s.value + '"' + (r.status === s.value ? " selected" : "") + ">" + s.label + "</option>"
      ).join("");
      const reasonOpts = ['<option value="">Select a reason</option>']
        .concat(REASONS.map((s) => '<option value="' + s.value + '"' + (r.reason === s.value ? " selected" : "") + ">" + s.label + "</option>"))
        .join("");
      const declined = r.status === "declined";
      tr.innerHTML =
        "<td>" + fmtDate(r.date) + "</td>" +
        "<td>" + titleCell + "</td>" +
        "<td>" + escapeHtml(r.company) + "</td>" +
        '<td><span class="resume-chip">' + escapeHtml(r.resume) + "</span></td>" +
        "<td>" +
          '<label class="fine" for="st-' + r.id + '">Status</label> ' +
          '<select id="st-' + r.id + '" data-status="' + r.id + '">' + statusOpts + "</select>" +
          '<span class="status-pill st-' + r.status + '">' + escapeHtml(statusLabel(r.status)) + "</span>" +
          '<div class="reason-wrap"' + (declined ? "" : " hidden") + ' data-reason-wrap="' + r.id + '">' +
            '<label class="fine" for="rs-' + r.id + '">Reason for declining</label>' +
            '<select id="rs-' + r.id + '" data-reason="' + r.id + '">' + reasonOpts + "</select>" +
            '<input class="reason-other" data-other="' + r.id + '" type="text" maxlength="120" placeholder="Tell us a little more" aria-label="Tell us a little more about why you declined" ' + (r.reason === "other" ? "" : "hidden ") + 'value="' + escapeAttr(r.other) + '">' +
          "</div>" +
        "</td>";
      return tr;
    }

    function findRow(id) {
      const sid = String(id);
      return allRows().find((x) => String(x.id) === sid);
    }
    function persistIfExtra(row) {
      if (!row || !row.added) return;
      const i = extras.findIndex((x) => String(x.id) === String(row.id));
      if (i >= 0) extras[i] = row;
      saveExtras(extras);
    }

    mount.addEventListener("change", (e) => {
      const t = e.target;
      const sid = t.getAttribute("data-status");
      const rid = t.getAttribute("data-reason");
      const oid = t.getAttribute("data-other");
      if (sid) {
        const row = findRow(sid);
        if (!row) return;
        row.status = t.value;
        if (row.status !== "declined") { row.reason = ""; row.other = ""; }
        persistIfExtra(row);
        render();
      } else if (rid) {
        const row = findRow(rid);
        if (!row) return;
        row.reason = t.value;
        if (row.reason !== "other") row.other = "";
        persistIfExtra(row);
        render();
      } else if (oid) {
        const row = findRow(oid);
        if (row) {
          row.other = t.value;
          persistIfExtra(row);
        }
      }
    });

    seg.forEach((b) => {
      b.addEventListener("click", () => {
        groupBy = b.getAttribute("data-group");
        seg.forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        render();
      });
    });

    const toolbar = root.querySelector(".toolbar");
    if (toolbar && !root.querySelector(".add-app")) {
      const box = document.createElement("details");
      box.className = "add-app";
      box.innerHTML =
        "<summary>Add an application (saved in this browser; synced to your account if you sign in)</summary>" +
        '<form id="addAppForm">' +
          '<div class="add-grid">' +
            '<div class="field"><label for="addTitle">Job title</label><input id="addTitle" name="title" required maxlength="80" placeholder="e.g. Staff Accountant"></div>' +
            '<div class="field"><label for="addCompany">Company</label><input id="addCompany" name="company" required maxlength="80" placeholder="e.g. Fairweather Credit Union"></div>' +
            '<div class="field"><label for="addDate">Date applied</label><input id="addDate" name="date" type="date" required></div>' +
            '<div class="field"><label for="addResume">Resume used</label><input id="addResume" name="resume" required maxlength="80" placeholder="e.g. Jordan Hale — Finance v2"></div>' +
          "</div>" +
          '<div class="mock-dialog-actions"><button class="btn btn-primary btn-sm" type="submit">Add to tracker</button></div>' +
          '<p class="fine" style="margin-top:8px">This tracker is a preview. The row stays in this browser until you clear site data. Nothing is sent to an employer.</p>' +
        "</form>";
      toolbar.after(box);
      const dateInput = box.querySelector("#addDate");
      if (dateInput) dateInput.value = todayISO();
      box.querySelector("#addAppForm").addEventListener("submit", (e) => {
        e.preventDefault();
        const title = box.querySelector("#addTitle").value.trim();
        const company = box.querySelector("#addCompany").value.trim();
        const date = box.querySelector("#addDate").value;
        const resume = box.querySelector("#addResume").value.trim();
        if (!title || !company || !date || !resume) return;
        const job = { title, company };
        if (allRows().some((r) => sameJob(r, job))) {
          toast("That job is already in your tracker.");
          return;
        }
        extras.push({
          id: "added-" + Date.now(),
          date,
          title,
          company,
          resume,
          status: "applied",
          reason: "",
          other: "",
          added: true
        });
        saveExtras(extras);
        box.querySelector("#addAppForm").reset();
        box.querySelector("#addDate").value = todayISO();
        box.open = false;
        render();
        toast("Added to your tracker in this browser. No application was sent.");
      });
    }

    render();
  }

  function addJobToTracker(job) {
    const extras = loadExtras();
    const row = {
      id: "added-" + (job.id || ("job-" + Date.now())),
      date: todayISO(),
      title: job.title || "Untitled role",
      company: job.company || "Company not listed",
      resume: job.resumeLabel || "",
      status: "applied",
      reason: "",
      other: "",
      href: job.id ? ("job.html?id=" + encodeURIComponent(job.id)) : "",
      score: (job.score === 0 || job.score) ? job.score : "",
      added: true
    };
    if (extras.some((e) => sameJob(e, row))) return "already";
    extras.push(row);
    saveExtras(extras);
    return "added";
  }


  function initJobListings() {
    const featuredWrap = document.getElementById("featuredWrap");
    const featuredGrid = document.getElementById("featuredGrid");
    const grid = document.getElementById("jobGrid");
    const note = document.getElementById("searchResultsNote");
    const attrib = document.getElementById("sourceAttrib");
    const statusEl = document.getElementById("jobsStatus");
    const moreWrap = document.getElementById("showMoreWrap");
    const moreBtn = document.getElementById("showMoreBtn");
    if (!grid) return;

    let allJobs = [];
    let visibleCap = 24;



    const qInput = document.getElementById("q");
    const locInput = document.getElementById("loc");
    const form = document.getElementById("jobSearchForm") || document.querySelector("form.searchbox");
    const countEl = document.getElementById("heroJobCount");
    const quickNav = document.getElementById("quickLinks");
    const quickList = quickNav ? quickNav.querySelector(".quick-list") : null;

    function syncInputsFromUrl() {
      const params = new URLSearchParams(window.location.search);
      if (qInput) qInput.value = params.get("q") || "";
      if (locInput) locInput.value = params.get("loc") || "";
    }
    syncInputsFromUrl();
    const stateSel = document.getElementById("stateSelect");
    if (stateSel) {
      const cur = yhParseState(new URLSearchParams(window.location.search).get("loc") || "");
      if (cur && YH_STATES[cur] && /^[A-Za-z .]+$/.test(new URLSearchParams(window.location.search).get("loc") || "")) stateSel.value = cur;
      stateSel.addEventListener("change", function () {
        if (!stateSel.value) return;
        window.location.href = "/?loc=" + encodeURIComponent(YH_STATES[stateSel.value]) + "#openings";
      });
    }

    function query() {
      const params = new URLSearchParams(window.location.search);
      return {
        q: ((qInput && qInput.value) || params.get("q") || "").trim().toLowerCase(),
        loc: ((locInput && locInput.value) || params.get("loc") || "").trim().toLowerCase(),
        qRaw: ((qInput && qInput.value) || params.get("q") || "").trim(),
        locRaw: ((locInput && locInput.value) || params.get("loc") || "").trim()
      };
    }

    function matches(job, q, loc) {
      const blob = [
        job.title, job.company, job.location, job.category, job.excerpt, job.salary_text, job.source_name
      ].join(" ").toLowerCase();
      if (q && !blob.includes(q)) return false;
      if (!loc) return true;
      if (/\b(remote|worldwide|anywhere)\b/.test(loc)) {
        if (job.is_remote || /\bremote\b/.test(blob)) return true;
        if (/^(remote|worldwide|anywhere)$/.test(loc)) return false;
      }
      const wantSt = yhParseState(loc);
      if (wantSt) {
        if (job.is_remote) return true; // remote (US) roles are open to applicants in every state
        if (yhJobState(job) !== wantSt) return false;
        const city = loc.split(",")[0].trim();
        if (loc.includes(",") && city && !yhParseState(city)) return (job.location || "").toLowerCase().includes(city);
        return true;
      }
      return blob.includes(loc);
    }

    function cardHtml(job) {
      if (job.direct) return directCardHtml(job);
      const href = "job.html?id=" + encodeURIComponent(job.id);
      const badges = [];
      if (yhStateBadge(job)) badges.push(yhStateBadge(job));
      if (job.is_remote) badges.push('<span class="badge badge-remote">Remote (US)</span>');
      if (!job.pay_listed) badges.push('<span class="badge badge-nopay">Pay not listed</span>');
      const salary = job.pay_listed
        ? '<div class="salary">' + escapeHtml(job.salary_text) +
          (job.salary_estimated ? ' <span class="est-flag">Estimated</span>' : "") + "</div>"
        : '<div class="salary salary-missing">Pay not listed</div>';
      return (
        '<a class="job-card" href="' + escapeAttr(href) + '">' +
          '<div class="job-card-top">' +
            '<div class="mono">' + escapeHtml(job.company_initials || "?") + "</div>" +
            "<div>" +
              '<p class="company-name">' + escapeHtml(job.company) + "</p>" +
              (badges.length ? '<div class="badge-row">' + badges.join("") + "</div>" : "") +
            "</div>" +
          "</div>" +
          "<h3>" + escapeHtml(job.title) + "</h3>" +
          '<div class="meta"><span>' + escapeHtml(job.location) + "</span></div>" +
          salary +
          '<div class="card-foot">' +
            '<span class="source-line">' + escapeHtml(sourceLine(job)) + "</span>" +
            '<span class="fine">' + escapeHtml(timeAgo(job.posted_at)) + "</span>" +
          "</div>" +
        "</a>"
      );
    }

    function directCardHtml(job) {
      const emp = job.employer || {};
      return (
        '<a class="job-card is-direct" href="' + escapeAttr(job.url) + '">' +
          '<div class="job-card-top">' +
            '<div class="mono">' + escapeHtml(job.company_initials || "?") + "</div>" +
            "<div>" +
              '<p class="company-name">' + escapeHtml(job.company) + "</p>" +
              '<div class="badge-row"><span class="badge badge-direct">Posted directly on YupHired</span>' + employerBadges(emp) +
                (job.is_remote ? '<span class="badge badge-remote">Remote</span>' : "") + "</div>" +
            "</div>" +
          "</div>" +
          "<h3>" + escapeHtml(job.title) + "</h3>" +
          '<div class="meta"><span>' + escapeHtml(job.location) + "</span>" + (job.employment_type ? "<span>" + escapeHtml(job.employment_type) + "</span>" : "") + "</div>" +
          '<div class="salary">' + escapeHtml(job.salary_text) + "</div>" +
          '<div class="card-foot">' +
            '<span class="source-line">' + (job.reply_standard ? "14-day reply standard" : "Apply on employer site") + "</span>" +
            '<span class="fine">' + escapeHtml(timeAgo(job.posted_at)) + "</span>" +
          "</div>" +
        "</a>"
      );
    }

    function render() {
      const { q, loc, qRaw, locRaw } = query();
      const searching = !!(q || loc);
      const matched = allJobs.filter((j) => matches(j, q, loc));
      const directJobs = !searching ? allJobs.filter((j) => j.direct) : [];
      const texas = !searching ? allJobs.filter((j) => !j.is_remote && !j.direct).slice(0, 12) : [];
      const featuredIds = new Set(texas.map((j) => j.id));
      const directWrap = document.getElementById("directWrap");
      const directGrid = document.getElementById("directGrid");
      if (directWrap && directGrid) {
        directWrap.hidden = !directJobs.length;
        directGrid.innerHTML = directJobs.map(cardHtml).join("");
      }

      if (featuredWrap && featuredGrid) {
        if (texas.length) {
          featuredWrap.hidden = false;
          featuredGrid.innerHTML = texas.map(cardHtml).join("");
        } else {
          featuredWrap.hidden = true;
          featuredGrid.innerHTML = "";
        }
      }

      const rest = searching ? matched.slice().sort((a, b) => (a.is_remote ? 1 : 0) - (b.is_remote ? 1 : 0)) : allJobs.filter((j) => !featuredIds.has(j.id) && !j.direct);
      const shown = rest.slice(0, visibleCap);
      if (!allJobs.length) {
        grid.innerHTML = "";
      } else if (!shown.length && !texas.length && !directJobs.length) {
        grid.innerHTML = '<p class="job-empty">No listings match that search. Try a different title or city, or clear the search.</p>';
      } else {
        grid.innerHTML = shown.map(cardHtml).join("");
      }

      if (moreWrap && moreBtn) {
        const remaining = rest.length - shown.length;
        moreWrap.hidden = remaining <= 0;
        moreBtn.textContent = remaining > 0 ? "Show more listings (" + remaining + " more)" : "Show more listings";
      }

      if (note) {
        if (searching) {
          const bits = [qRaw && ("for “" + qRaw + "”"), locRaw && ("in “" + locRaw + "”")].filter(Boolean).join(" ");
          const stQ = yhParseState(loc);
          const nLocal = stQ ? matched.filter((j) => !j.is_remote).length : 0;
          note.textContent = stQ && matched.length
            ? "Showing " + matched.length + " live listings for " + YH_STATES[stQ] + ": " + nLocal + " on-site in " + YH_STATES[stQ] + (nLocal ? "" : " right now") + " · " + (matched.length - nLocal) + " remote (US) roles open to applicants there."
            : matched.length
            ? "Showing " + matched.length + " live " + (matched.length === 1 ? "listing" : "listings") + (bits ? " " + bits : "") + "."
            : "No live listings match " + [qRaw && ("“" + qRaw + "”"), locRaw && ("in “" + locRaw + "”")].filter(Boolean).join(" ") + ". Try a different title or city, or clear the search.";
        } else {
          const pay = allJobs.filter((j) => j.pay_listed).length;
          note.textContent = allJobs.length
            ? allJobs.length + " live listings · " + pay + " with pay listed · " + directJobs.length + " posted directly on YupHired · " + allJobs.filter((j) => !j.is_remote).length + " on-site · " + allJobs.filter((j) => j.is_remote).length + " remote (US). Listings without pay are marked. The 14-day reply standard applies only to jobs posted directly on YupHired, not to listings from other job boards."
            : "No live listings are loaded yet. Please try again in a few minutes.";
        }
      }

      if (quickList) {
        quickList.querySelectorAll("a").forEach((a) => {
          const aq = (a.getAttribute("data-q") || "").trim();
          const al = (a.getAttribute("data-loc") || "").trim();
          const on = (aq || al) && aq === qRaw && al === locRaw;
          if (on) a.setAttribute("aria-current", "true");
          else a.removeAttribute("aria-current");
        });
      }
    }

    function searchUrl(qRaw, locRaw) {
      const url = new URL(window.location.href);
      if (qRaw) url.searchParams.set("q", qRaw);
      else url.searchParams.delete("q");
      if (locRaw) url.searchParams.set("loc", locRaw);
      else url.searchParams.delete("loc");
      url.hash = "openings";
      return url;
    }

    function applySearch(qRaw, locRaw, push) {
      if (qInput) qInput.value = qRaw || "";
      if (locInput) locInput.value = locRaw || "";
      const url = searchUrl(qRaw || "", locRaw || "");
      if (push === false) history.replaceState({}, "", url);
      else history.pushState({}, "", url);
      visibleCap = 24;
      render();
      const target = document.getElementById("openings");
      if (target) target.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
    }

    function paintQuickCategories(jobs) {
      if (!quickList) return;
      quickList.querySelectorAll('[data-dynamic="1"]').forEach((a) => {
        if (a.parentElement) a.parentElement.remove();
      });
      const counts = new Map();
      jobs.forEach((j) => {
        const raw = (j.category || "").trim();
        if (!raw) return;
        const key = raw.toLowerCase();
        const cur = counts.get(key) || { label: raw, n: 0 };
        if (raw !== raw.toLowerCase()) cur.label = raw;
        cur.n += 1;
        counts.set(key, cur);
      });
      Array.from(counts.values())
        .sort((a, b) => b.n - a.n || a.label.localeCompare(b.label))
        .slice(0, 5)
        .forEach((item) => {
          const li = document.createElement("li");
          const a = document.createElement("a");
          a.href = "/?q=" + encodeURIComponent(item.label) + "#openings";
          a.setAttribute("data-q", item.label);
          a.setAttribute("data-loc", "");
          a.setAttribute("data-dynamic", "1");
          a.textContent = item.label;
          li.appendChild(a);
          quickList.appendChild(li);
        });
    }

    if (statusEl) statusEl.textContent = "Loading live listings…";
    loadAllJobs()
      .then((data) => {
        allJobs = Array.isArray(data.jobs) ? data.jobs : [];
        if (statusEl) statusEl.textContent = "";
        if (attrib) {
          const names = (data.sources_used || []).join(", ");
          attrib.innerHTML = escapeHtml(data.attribution || "") +
            (names ? " Sources in this refresh: " + escapeHtml(names) + "." : "") +
            " Each listing links to the source apply page.";
        }
        if (countEl) {
          countEl.textContent = yhTrustLine(allJobs, data);
        }
        paintQuickCategories(allJobs);
        render();
      })
      .catch((err) => {
        if (statusEl) statusEl.textContent = "We couldn’t load live listings just now. Please refresh the page.";
        if (note) note.textContent = "";
        if (countEl) countEl.textContent = "Live job count is unavailable just now.";
        console.error("YupHired listings:", err);
      });

    if (form) {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        applySearch((qInput && qInput.value) || "", (locInput && locInput.value) || "");
      });
    }
    if (quickNav) {
      quickNav.addEventListener("click", (e) => {
        const a = e.target.closest("a");
        if (!a || !quickNav.contains(a)) return;
        e.preventDefault();
        applySearch(a.getAttribute("data-q") || "", a.getAttribute("data-loc") || "");
      });
    }
    window.addEventListener("popstate", () => {
      syncInputsFromUrl();
      visibleCap = 24;
      render();
    });

    if (moreBtn) {
      moreBtn.addEventListener("click", () => {
        visibleCap += 24;
        render();
      });
    }
  }

  function initJobPage() {
    const root = document.getElementById("jobRoot");
    if (!root) return;
    const params = new URLSearchParams(window.location.search);
    const id = (params.get("id") || "").trim();
    const loading = document.getElementById("jobLoading");
    const missing = document.getElementById("jobMissing");
    const view = document.getElementById("jobView");
    const directId = root.getAttribute("data-direct-id");
    if (directId) {
      if (loading) loading.hidden = true;
      const boot = document.getElementById("directJobData");
      let djob = null;
      try { djob = boot ? JSON.parse(boot.textContent) : null; } catch (e) { djob = null; }
      if (!djob) {
        if (missing) {
          missing.hidden = false;
          const p = missing.querySelector("p");
          if (p) p.textContent = "This job is closed, still waiting for review, or the link is incomplete. Browse current live listings instead.";
        }
        document.title = "Job not available · YupHired";
        return;
      }
      if (view) view.hidden = false;
      paintJob(djob);
      return;
    }
    if (/^yh-\d+$/.test(id)) { window.location.replace("/jobs/" + id); return; }
    if (!id) {
      if (loading) loading.hidden = true;
      if (missing) missing.hidden = false;
      document.title = "Job not found · YupHired";
      return;
    }
    loadAllJobs()
      .then((data) => {
        const job = (data.jobs || []).find((j) => j.id === id);
        if (loading) loading.hidden = true;
        if (!job) {
          if (missing) missing.hidden = false;
          document.title = "Job not found · YupHired";
          return;
        }
        if (view) view.hidden = false;
        paintJob(job);
      })
      .catch((err) => {
        if (loading) loading.hidden = true;
        if (missing) {
          missing.hidden = false;
          const p = missing.querySelector("p");
          if (p) p.textContent = "We couldn’t load this listing just now. Please go back to jobs and try again.";
        }
        console.error("YupHired job page:", err);
      });
  }

  function loadAllJobs() {
    if (window.YH_loadJobs) return window.YH_loadJobs();
    return fetch("jobs.json", { cache: "no-store" }).then((r) => {
      if (!r.ok) throw new Error("jobs.json " + r.status);
      return r.json();
    });
  }

  const CHECK_SVG = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.3 6.4 11.2 12.5 4.8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  function yhBadgeChip(emp) {
    if (!emp || !emp.guarantee_signed) return "";
    var verified = emp.badge === "verified";
    var src = verified ? "/badge/yuphired-badge-verified-96.png" : "/badge/yuphired-badge-96.png";
    var label = verified ? "YupHired badge · Verified" : "YupHired badge";
    var title = verified
      ? "This employer signed the YupHired Guarantee and has kept it: at least 90% of applicants answered within 14 days, across 5 or more applications."
      : "This employer signed the YupHired Guarantee: a pledge to reply within 14 days, show honest pay, and keep listings accurate.";
    return '<span class="badge badge-yhv' + (verified ? " is-verified" : "") + '" title="' + title + '"><img src="' + src + '" alt="" width="18" height="18"> ' + label + "</span>";
  }
  function employerBadges(emp) {
    if (!emp) return "";
    var out = yhBadgeChip(emp);
    if (emp.founding) out += '<span class="badge badge-founding">★ Founding Employer</span>';
    return out;
  }
  window.YH_employerBadges = employerBadges;
  window.YH_yhBadgeChip = yhBadgeChip;

  /* Source label for a listing. Jooble listings say "via Jooble" and name the original board when Jooble gives it. */
  function sourceLine(job) {
    if (job.source === "jooble") {
      return "Listed via Jooble" + (job.original_source ? " · original source: " + job.original_source : "");
    }
    return "Listed on " + (job.source_name || "the source");
  }
  function viaName(job) {
    return job.source === "jooble" ? "via Jooble" : "on " + (job.source_name || "the source");
  }

  /* Urgent, truthful apply CTA: "Click now to apply on X". Closing dates are shown only when the source gives one. */
  function applyCta(job, onYupHired) {
    if (onYupHired) return "Click now to apply on YupHired";
    if (job.direct) return "Click now to apply on employer site";
    return "Click now to apply " + viaName(job);
  }
  function closesText(job) {
    var iso = job.expires_at || job.closes_at;
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime()) || d.getTime() < Date.now()) return "";
    return "Closes " + d.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
  }

  function paintJob(job) {
    if (job.direct) { paintDirectJob(job); return; }
    document.title = job.title + " — " + job.company + " · YupHired";
    const desc = document.querySelector('meta[name="description"]');
    if (desc) {
      desc.setAttribute("content",
        (job.title + " at " + job.company + " · " + (job.location || "") +
          (job.pay_listed ? " · " + job.salary_text : " · Pay not listed") +
          ". " + sourceLine(job) + ". " + (closesText(job) ? closesText(job) + " — click now to apply." : "Click now to apply while it\u2019s open.")).slice(0, 300)
      );
    }
    const crumbs = document.getElementById("jobCrumbs");
    if (crumbs) {
      crumbs.innerHTML = '<a href="/">Home</a> · <a href="/#openings">Jobs</a> · ' + escapeHtml(job.title);
    }
    const badges = document.getElementById("jobBadges");
    if (badges) {
      const bits = [];
      if (yhStateBadge(job)) bits.push(yhStateBadge(job));
      if (job.is_remote) bits.push('<span class="badge badge-remote">Remote (US)</span>');
      if (job.pay_listed && job.salary_estimated) bits.push('<span class="badge badge-estimated">Pay estimated</span>');
      if (!job.pay_listed) bits.push('<span class="badge badge-nopay">Pay not listed</span>');
      bits.push('<span class="badge badge-source">' + escapeHtml(sourceLine(job)) + "</span>");
      badges.innerHTML = bits.join("");
    }
    const title = document.getElementById("jobTitle");
    if (title) title.textContent = job.title;
    const meta = document.getElementById("jobMeta");
    if (meta) {
      meta.innerHTML =
        "<span>" + escapeHtml(job.company) + "</span>" +
        "<span>" + escapeHtml(job.location) + "</span>" +
        "<span>" + escapeHtml(timeAgo(job.posted_at)) + "</span>" +
        (closesText(job) ? "<span>" + escapeHtml(closesText(job)) + "</span>" : "") +
        (job.category ? "<span>" + escapeHtml(job.category) + "</span>" : "");
    }
    const salaryBlock = document.getElementById("jobSalary");
    if (salaryBlock) {
      const payLabel = job.salary_estimated
        ? "Salary (estimated by source)"
        : job.pay_listed ? "Salary (from the source listing)" : "Salary";
      const payValue = job.pay_listed
        ? escapeHtml(job.salary_text) + (job.salary_estimated ? ' <span class="est-flag">Estimated</span>' : "")
        : "Pay not listed";
      salaryBlock.innerHTML =
        "<div><dt>" + payLabel + "</dt><dd class=\"" + (job.pay_listed ? "" : "salary-missing") + "\">" + payValue + "</dd></div>" +
        "<div><dt>Source</dt><dd>" + escapeHtml(job.source_name) + (job.source === "jooble" && job.original_source ? " (original source: " + escapeHtml(job.original_source) + ")" : "") + "</dd></div>" +
        "<div><dt>Apply</dt><dd>" + (job.source === "jooble" ? "Via Jooble" : "On " + escapeHtml(job.source_name)) + "</dd></div>";
    }
    const prose = document.getElementById("jobProse");
    if (prose) {
      const html = sanitizeJobHtml(job.description_html || "");
      prose.innerHTML = "<h2>About the role</h2>" + (html || "<p>" + escapeHtml(job.excerpt || "No description excerpt was provided by the source.") + "</p>") +
        '<p class="fine">This description is an excerpt from the original listing. YupHired does not control third-party postings and may not have the full text. Review the source page before you apply.</p>';
    }
    const actions = document.getElementById("jobActions");
    if (actions) {
      actions.innerHTML =
        '<a class="btn btn-primary" href="' + escapeAttr(job.apply_url) + '" rel="noopener" target="_blank">' +
          escapeHtml(applyCta(job, false)) + "</a>" +
        '<a class="btn btn-green" href="match.html?id=' + encodeURIComponent(job.id) + '">Check my match</a>' +
        '<a class="btn btn-ghost" href="creator.html?id=' + encodeURIComponent(job.id) + '">Create a tailored resume</a>' +
        '<button class="btn btn-ghost" type="button" data-save-job="' + escapeAttr(job.id) + '">Save to tracker (preview)</button>';
      const saveBtn = actions.querySelector("[data-save-job]");
      if (saveBtn) {
        saveBtn.addEventListener("click", () => {
          const result = addJobToTracker(job);
          const msg = result === "already"
            ? "That job is already in your tracker."
            : "Saved to your tracker in this browser. This is a preview — no application was sent.";
          try { sessionStorage.setItem("yuphired-toast", msg); } catch (err) {}
          window.location.href = "tracker.html";
        });
      }
    }
    const report = document.getElementById("jobReport");
    if (report) {
      report.innerHTML = 'Apply on the ' + escapeHtml(job.source_name) +
        ' listing. YupHired does not collect applications for third-party jobs, and the <a href="no-ghosting.html">14-day reply standard</a> does not apply to them. <a href="#report">Report this job</a>.';
    }
    const side = document.getElementById("jobSide");
    if (side) {
      let extra = "";
      if (job.source === "usajobs") {
        extra = '<p class="legal-disclaimer">This announcement was retrieved from USAJOBS. YupHired is not operated, sponsored, approved, or endorsed by the U.S. Office of Personnel Management. Always apply on the official USAJOBS listing.</p>';
      }
      if (job.source === "jooble") {
        extra = '<p class="legal-disclaimer">Jobs via <a href="https://jooble.org" rel="noopener" target="_blank">Jooble</a>.' +
          (job.original_source ? " Jooble lists this job from " + escapeHtml(job.original_source) + "." : "") +
          " The text above is the short excerpt Jooble provides. Apply through the Jooble link.</p>";
      }
      if (job.source === "adzuna") {
        extra = '<p class="legal-disclaimer">Jobs by <a href="https://www.adzuna.com" rel="noopener" target="_blank">Adzuna</a>. ' +
          (job.salary_estimated ? "Salary figures marked estimated are Adzuna predicted (Jobsworth) figures, not employer-posted pay. " : "") +
          "Apply on the Adzuna listing.</p>";
      }
      side.innerHTML =
        '<div class="side-company">' +
          '<div class="mono lg">' + escapeHtml(job.company_initials || "?") + "</div>" +
          "<div><h3>" + escapeHtml(job.company) + "</h3>" +
            '<div class="badge-row" style="margin-top:6px"><span class="badge badge-source">Third-party listing</span></div>' +
          "</div></div>" +
        "<ul class=\"promise-list\">" +
          "<li>This role is listed " + (job.source === "jooble" ? "via" : "on") + " <a href=\"" + escapeAttr(job.apply_url) + "\" rel=\"noopener\" target=\"_blank\">" + escapeHtml(job.source_name) + "</a>" + (job.source === "jooble" && job.original_source ? " (original source: " + escapeHtml(job.original_source) + ")" : "") + ".</li>" +
          "<li>YupHired does not verify this employer or control this posting.</li>" +
          "<li>The 14-day reply standard and employer badges apply only to jobs posted directly on YupHired, not to this listing. <a href=\"no-ghosting.html\">How our no-ghosting standard works</a>.</li>" +
          "<li>Apply on the source or employer site. YupHired does not collect that application.</li>" +
        "</ul>" +
        '<a class="btn btn-primary btn-block" style="margin-top:20px" href="' + escapeAttr(job.apply_url) + '" rel="noopener" target="_blank">' +
          escapeHtml(applyCta(job, false)) + "</a>" +
        '<a class="btn btn-green btn-block" style="margin-top:10px" href="match.html?id=' + encodeURIComponent(job.id) + '">Check my match</a>' +
        '<a class="btn btn-ghost btn-block" style="margin-top:10px" href="creator.html?id=' + encodeURIComponent(job.id) + '">AI Resume Creator — $10</a>' +
        extra;
    }
  }

  /* ---------- direct YupHired postings: job page + apply ---------- */
  function paintDirectJob(job) {
    const emp = job.employer || {};
    const crumbs = document.getElementById("jobCrumbs");
    if (crumbs) crumbs.innerHTML = '<a href="/">Home</a> · <a href="/#openings">Jobs</a> · ' + escapeHtml(job.title);
    const badges = document.getElementById("jobBadges");
    if (badges) {
      badges.innerHTML = '<span class="badge badge-direct">Posted directly on YupHired</span>' + employerBadges(emp) +
        yhStateBadge(job) + (job.is_remote ? '<span class="badge badge-remote">Remote (US)</span>' : "");
    }
    const title = document.getElementById("jobTitle");
    if (title) title.textContent = job.title;
    const meta = document.getElementById("jobMeta");
    if (meta) {
      meta.innerHTML = '<span><a href="' + escapeAttr(emp.profile_url || "#") + '">' + escapeHtml(job.company) + "</a></span>" +
        "<span>" + escapeHtml(job.location) + "</span>" + "<span>" + escapeHtml(timeAgo(job.posted_at)) + "</span>" +
        (job.employment_type ? "<span>" + escapeHtml(job.employment_type) + "</span>" : "");
    }
    const salaryBlock = document.getElementById("jobSalary");
    if (salaryBlock) {
      salaryBlock.innerHTML = "<div><dt>Pay (posted by the employer)</dt><dd>" + escapeHtml(job.salary_text) + "</dd></div>" +
        "<div><dt>Work type</dt><dd>" + escapeHtml(({ onsite: "On-site", hybrid: "Hybrid", remote: "Remote (US)" })[job.work_type] || "") + "</dd></div>" +
        "<div><dt>Apply</dt><dd>" + (job.apply_mode === "yuphired" ? "On YupHired" : "On the employer's site") + "</dd></div>";
    }
    const prose = document.getElementById("jobProse");
    if (prose) prose.innerHTML = sanitizeJobHtml(job.description_html || "");
    const onSite = job.apply_mode === "yuphired";
    const actions = document.getElementById("jobActions");
    if (actions) {
      actions.innerHTML = (onSite
        ? '<a class="btn btn-primary" href="#apply">Click now to apply on YupHired</a>'
        : '<a class="btn btn-primary" href="' + escapeAttr(job.apply_url) + '" rel="noopener" target="_blank">Click now to apply on employer site</a>') +
        '<a class="btn btn-green" href="match.html?id=' + encodeURIComponent(job.id) + '">Check my match</a>' +
        '<a class="btn btn-ghost" href="creator.html?id=' + encodeURIComponent(job.id) + '">Create a tailored resume</a>';
    }
    const report = document.getElementById("jobReport");
    if (report) {
      report.innerHTML = (onSite
        ? 'This employer agreed to give every YupHired applicant a status update within 14 days. <a href="no-ghosting.html">How our no-ghosting standard works</a>. '
        : 'This job takes applications on the employer\u2019s site, so YupHired can\u2019t track replies and the 14-day standard is not measured. ') +
        'Something wrong? <a href="mailto:michael.perry@theboaco.com?subject=' + encodeURIComponent("Report job " + job.id) + '">Report this job</a>.';
    }
    const side = document.getElementById("jobSide");
    if (side) {
      const st = emp.stats || {};
      const rate = st.counted >= st.badge_min_apps && st.on_time_rate != null
        ? st.on_time_rate + "% of applicants answered within 14 days (" + st.answered_on_time + " of " + st.counted + ")."
        : "New employer: not enough applications yet to show a response rate.";
      side.innerHTML = '<div class="side-company"><div class="mono lg">' + escapeHtml(job.company_initials || "?") + "</div>" +
        '<div><h3><a href="' + escapeAttr(emp.profile_url || "#") + '">' + escapeHtml(job.company) + "</a></h3>" +
        '<div class="badge-row" style="margin-top:6px">' + employerBadges(emp) + "</div></div></div>" +
        '<ul class="promise-list">' +
          "<li>Posted directly on YupHired by the employer, with a required pay range.</li>" +
          (onSite ? "<li>You get a status update within 14 days: Reviewing, Interview, Not moving forward or Hired. It shows in your tracker.</li>" : "<li>Applications go to the employer's own site.</li>") +
          "<li>" + escapeHtml(rate) + "</li>" +
          '<li><a href="no-ghosting.html">How our no-ghosting standard works</a></li>' +
        "</ul>" +
        (onSite ? '<a class="btn btn-primary btn-block" style="margin-top:20px" href="#apply">Click now to apply on YupHired</a>'
                : '<a class="btn btn-primary btn-block" style="margin-top:20px" href="' + escapeAttr(job.apply_url) + '" rel="noopener" target="_blank">Click now to apply on employer site</a>') +
        '<a class="btn btn-green btn-block" style="margin-top:10px" href="match.html?id=' + encodeURIComponent(job.id) + '">Check my match</a>';
    }
    if (onSite) buildApplyPanel(job);
  }

  function buildApplyPanel(job) {
    const view = document.getElementById("jobView");
    if (!view || document.getElementById("apply")) return;
    const sec = document.createElement("section");
    sec.className = "panel apply-panel";
    sec.id = "apply";
    sec.setAttribute("aria-labelledby", "applyH");
    sec.innerHTML = '<h2 id="applyH">Apply on YupHired</h2><p class="fine" role="status">Checking your account…</p>';
    view.parentNode.insertBefore(sec, view.nextSibling);
    const nextPath = (window.location.pathname.replace(/^\//, "")) + "#apply";
    fetch("/api/jobs/" + encodeURIComponent(job.id) + "/my-application", { credentials: "same-origin", cache: "no-store" })
      .then((r) => r.json()).catch(() => ({ ok: false }))
      .then((r) => {
        if (!r || !r.ok || !r.role) {
          sec.innerHTML = '<h2 id="applyH">Apply on YupHired</h2>' +
            "<p>Applying takes a free job seeker account, so " + escapeHtml(job.company) + " can send you a status update and you can track it.</p>" +
            '<p><a class="btn btn-primary" href="signup.html?next=' + encodeURIComponent(nextPath) + '">Create free account and apply</a> ' +
            '<a class="btn btn-ghost" href="login.html?next=' + encodeURIComponent(nextPath) + '">Sign in</a></p>';
          return;
        }
        if (r.role === "employer") {
          sec.innerHTML = '<h2 id="applyH">Apply on YupHired</h2><p>You\u2019re signed in with an employer account. Sign in with a job seeker account to apply.</p>';
          return;
        }
        if (r.application) paintApplied(sec, r.application);
        else paintApplyForm(sec, job);
        if (location.hash === "#apply") sec.scrollIntoView({ block: "start" });
      });
  }

  function paintApplied(sec, a) {
    const clock = a.answered ? (a.answered_late ? "Answered late" : "Answered within 14 days")
      : a.overdue ? "Overdue: no reply after " + a.days_since_applied + " days" : "Reply due in " + a.days_left + " day" + (a.days_left === 1 ? "" : "s");
    sec.innerHTML = '<h2 id="applyH">You applied</h2>' +
      '<p>Applied ' + escapeHtml(new Date(a.applied_at).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })) +
      '. Employer status: <span class="status-pill st-' + escapeAttr(a.status) + '">' + escapeHtml(a.status_label) + '</span> · <span class="clock' + (a.overdue ? " clock-over" : "") + '">' + escapeHtml(clock) + "</span></p>" +
      '<p><a class="btn btn-ghost" href="tracker.html">Open my tracker</a></p>';
  }

  function loadScriptOnce(src) {
    return new Promise((resolve, reject) => {
      if (document.querySelector('script[data-src="' + src + '"]')) { resolve(); return; }
      const s = document.createElement("script");
      s.src = src; s.setAttribute("data-src", src);
      s.onload = () => resolve(); s.onerror = () => reject(new Error("load " + src));
      document.head.appendChild(s);
    });
  }

  function readResumeFile(file) {
    const name = (file.name || "").toLowerCase();
    if (file.size > 5 * 1024 * 1024) return Promise.reject(new Error("That file is over 5 MB. Paste your resume instead."));
    if (/\.txt$/.test(name) || file.type === "text/plain") return file.text();
    if (/\.pdf$/.test(name)) {
      return loadScriptOnce("vendor/pdf.min.js").then(() => {
        window.pdfjsLib.GlobalWorkerOptions.workerSrc = "vendor/pdf.worker.min.js";
        return file.arrayBuffer();
      }).then((buf) => window.pdfjsLib.getDocument({ data: buf }).promise).then(async (pdf) => {
        let out = "";
        for (let i = 1; i <= Math.min(pdf.numPages, 10); i++) {
          const page = await pdf.getPage(i);
          const tc = await page.getTextContent();
          let lastY = null;
          tc.items.forEach((it) => {
            const y = it.transform ? it.transform[5] : null;
            if (lastY !== null && y !== null && Math.abs(y - lastY) > 2) out += "\n"; else if (out && !out.endsWith("\n")) out += " ";
            out += it.str; lastY = y;
          });
          out += "\n\n";
        }
        return out;
      });
    }
    if (/\.docx$/.test(name)) {
      return loadScriptOnce("vendor/mammoth.browser.min.js").then(() => file.arrayBuffer())
        .then((buf) => window.mammoth.extractRawText({ arrayBuffer: buf })).then((r) => r.value || "");
    }
    return Promise.reject(new Error("Use a PDF, Word (.docx) or text file, or paste your resume."));
  }

  function paintApplyForm(sec, job) {
    sec.innerHTML = '<h2 id="applyH">Apply on YupHired</h2>' +
      '<form id="applyForm" novalidate>' +
        '<div class="field"><label for="ap-file">Upload your resume <span class="fine">(PDF, Word .docx or .txt)</span></label>' +
          '<input id="ap-file" type="file" accept=".pdf,.docx,.txt,application/pdf,text/plain,application/vnd.openxmlformats-officedocument.wordprocessingml.document"></div>' +
        '<div class="field"><label for="ap-resume">Resume text <span class="fine">(filled from your file, or paste it)</span></label>' +
          '<textarea id="ap-resume" name="resume_text" rows="10" maxlength="40000" required></textarea></div>' +
        '<div class="field"><label for="ap-note">Note to ' + escapeHtml(job.company) + ' <span class="fine">(optional)</span></label>' +
          '<textarea id="ap-note" name="note" rows="3" maxlength="2000" placeholder="Why you\u2019re a fit, availability…"></textarea></div>' +
        '<div class="hp" aria-hidden="true"><label>Leave this empty <input name="fax" tabindex="-1" autocomplete="off"></label></div>' +
        '<label class="check"><input type="checkbox" name="share_consent" required> <span>Share my resume, note and account email with <strong>' + escapeHtml(job.company) + "</strong> for this job. YupHired shares them only with this employer. " +
          '<a href="privacy.html">Privacy</a></span></label>' +
        '<p class="auth-msg" data-msg role="alert" tabindex="-1"></p>' +
        '<button class="btn btn-primary" type="submit">Send application</button>' +
        '<p class="fine">The employer is expected to give you a status update within 14 days. YupHired does not guarantee interviews or employment.</p>' +
      "</form>";
    const form = sec.querySelector("#applyForm");
    const msg = form.querySelector("[data-msg]");
    let fileName = "";
    function say(t, ok) { msg.textContent = t; msg.className = "auth-msg " + (ok ? "is-ok" : "is-error"); try { msg.focus(); } catch (e) {} }
    form.querySelector("#ap-file").addEventListener("change", (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      fileName = f.name.slice(0, 120);
      msg.textContent = "Reading " + f.name + "…"; msg.className = "auth-msg";
      readResumeFile(f).then((txt) => {
        const clean = String(txt || "").replace(/\r/g, "").replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
        if (clean.length < 80) { say("We couldn\u2019t read much text from that file. Paste your resume instead."); return; }
        form.querySelector("#ap-resume").value = clean.slice(0, 40000);
        say("Resume loaded from " + f.name + ". Check the text below before sending.", true);
      }).catch((err) => say(err.message || "We couldn\u2019t read that file. Paste your resume instead."));
    });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const fd = new FormData(form);
      const btn = form.querySelector("button[type=submit]");
      btn.disabled = true;
      fetch("/api/jobs/" + encodeURIComponent(job.id) + "/apply", {
        method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ resume_text: String(fd.get("resume_text") || ""), note: String(fd.get("note") || ""), resume_name: fileName,
          share_consent: !!fd.get("share_consent"), fax: String(fd.get("fax") || "") })
      }).then((r) => r.json().catch(() => ({}))).catch(() => ({ ok: false, message: "We couldn\u2019t reach YupHired. Try again." }))
        .then((r) => {
          btn.disabled = false;
          if (!r.ok) { say(r.message || "We couldn\u2019t send your application."); return; }
          sec.innerHTML = '<h2 id="applyH" tabindex="-1">Application sent</h2><p>' + escapeHtml(r.message || "") + '</p><p><a class="btn btn-primary" href="tracker.html">Open my tracker</a></p>';
          const h = sec.querySelector("#applyH"); if (h) h.focus();
        });
    });
  }


  function timeAgo(iso) {
    if (!iso) return "Date not listed";
    const t = Date.parse(iso);
    if (!isFinite(t)) return "Date not listed";
    const days = Math.round((Date.now() - t) / 86400000);
    if (days <= 0) return "Posted today";
    if (days === 1) return "Posted yesterday";
    if (days < 14) return "Posted " + days + " days ago";
    const d = new Date(t);
    return "Posted " + d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  }

  function sanitizeJobHtml(html) {
    const wrap = document.createElement("div");
    wrap.innerHTML = html || "";
    const allowed = /^(P|BR|UL|OL|LI|STRONG|EM|B|I|U|H2|H3|H4|H5|BLOCKQUOTE|SPAN|A)$/;
    (function clean(node) {
      [...node.children].forEach((el) => {
        clean(el);
        if (!allowed.test(el.tagName)) {
          el.replaceWith(...el.childNodes);
          return;
        }
        [...el.attributes].forEach((attr) => {
          const n = attr.name.toLowerCase();
          if (n.startsWith("on") || n === "style" || n === "src" || (el.tagName !== "A" && n === "href")) {
            el.removeAttribute(attr.name);
          }
        });
        if (el.tagName === "A") {
          const href = el.getAttribute("href") || "";
          if (!/^https?:\/\//i.test(href)) el.removeAttribute("href");
          el.setAttribute("target", "_blank");
          el.setAttribute("rel", "noopener");
        }
      });
    })(wrap);
    return wrap.innerHTML;
  }

  function initMockLinks() {

    document.addEventListener("click", (e) => {
      const a = e.target.closest("a");
      if (!a) return;
      const href = a.getAttribute("href") || "";
      if (a.hasAttribute("data-save-tracker")) {
        e.preventDefault();
        toast("Saving live jobs is available on each job page. The tracker itself is still a preview.");
        return;
      }
      if (href === "#signin") {
        e.preventDefault();
        openMock("signin");
      } else if (href === "#signup") {
        e.preventDefault();
        openMock("signup");
      } else if (href === "#report") {
        e.preventDefault();
        openMock("report");
      }
    });

    // If someone lands on a leftover hash, open the matching dialog.
    const hash = (location.hash || "").toLowerCase();
    if (["#signin", "#signup", "#report"].includes(hash)) {
      const kind = hash.slice(1);
      setTimeout(() => openMock(kind), 0);
    }
  }

  let dialog;
  function ensureDialog() {
    if (dialog) return dialog;
    dialog = document.createElement("dialog");
    dialog.className = "mock-dialog";
    dialog.setAttribute("aria-labelledby", "mockDialogTitle");
    dialog.innerHTML = '<div class="mock-dialog-card"><h2 id="mockDialogTitle"></h2><div id="mockDialogBody"></div><div class="mock-dialog-actions" id="mockDialogActions"></div></div>';
    document.body.appendChild(dialog);
    dialog.addEventListener("click", (e) => {
      if (e.target === dialog) dialog.close();
    });
    return dialog;
  }

  function openMock(kind, extras = {}) {
    const d = ensureDialog();
    const title = d.querySelector("#mockDialogTitle");
    const body = d.querySelector("#mockDialogBody");
    const actions = d.querySelector("#mockDialogActions");
    actions.innerHTML = "";
    body.innerHTML = "";

    function closeBtn(label) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn-ghost btn-sm";
      b.textContent = label || "Close";
      b.addEventListener("click", () => d.close());
      return b;
    }

    if (kind === "signin") {
      title.textContent = "Sign in";
      body.innerHTML =
        '<p>Sign in is coming soon. Nothing you enter is sent or stored on a server.</p>' +
        '<form id="mockSigninForm">' +
          '<div class="field"><label for="mockEmail">Email</label><input id="mockEmail" type="email" autocomplete="username" required placeholder="you@example.com"></div>' +
          '<div class="field"><label for="mockPass">Password</label><input id="mockPass" type="password" autocomplete="current-password" required minlength="8" placeholder="At least 8 characters"></div>' +
        "</form>";
      const submit = document.createElement("button");
      submit.type = "submit";
      submit.setAttribute("form", "mockSigninForm");
      submit.className = "btn btn-primary btn-sm";
      submit.textContent = "Try a preview sign-in";
      body.querySelector("#mockSigninForm").addEventListener("submit", (e) => {
        e.preventDefault();
        d.close();
        toast("Preview only — no account was created or signed in.");
      });
      actions.append(submit, closeBtn("Cancel"));
    } else if (kind === "signup") {
      title.textContent = "YupHired is free";
      body.innerHTML =
        "<p>Every tool yet is free for job seekers, and employers can post at no charge. No payment is collected.</p>" +
        "<p>Accounts are not live yet. When sign-up is built, it will not be required to use the free tools in this preview.</p>";
      const toFree = document.createElement("a");
      toFree.className = "btn btn-primary btn-sm";
      toFree.href = "pricing.html";
      toFree.textContent = "See what’s included";
      toFree.addEventListener("click", (e) => {
        e.preventDefault();
        d.close();
        if (!location.pathname.endsWith("pricing.html")) location.href = "pricing.html";
      });
      actions.append(toFree, closeBtn());
    } else if (kind === "apply") {
      title.textContent = "Apply on the source site";
      body.innerHTML =
        "<p>Live listings are filled on the source or employer site. Use the “Click now to apply” button on the job page. YupHired does not collect applications for third-party jobs.</p>";
      const toJobs = document.createElement("a");
      toJobs.className = "btn btn-primary btn-sm";
      toJobs.href = "/#openings";
      toJobs.textContent = "Back to jobs";
      actions.append(toJobs, closeBtn("Close"));
    } else if (kind === "report") {
      title.textContent = "Report this job";
      body.innerHTML =
        "<p>Payment requests and off-platform chat are not allowed on YupHired. This report form is a preview and is not submitted to a review team.</p>" +
        '<form id="mockReportForm">' +
          '<div class="field"><label for="reportReason">What’s wrong?</label>' +
          '<select id="reportReason" required>' +
            '<option value="">Select a reason</option>' +
            '<option value="pay">Asked for payment or personal banking details</option>' +
            '<option value="chat">Asked to continue off the platform</option>' +
            '<option value="fake">Looks fake or misleading</option>' +
            '<option value="pay-missing">Pay is missing or not as listed</option>' +
            '<option value="other">Other</option>' +
          "</select></div>" +
          '<div class="field"><label for="reportNote">Optional details</label><input id="reportNote" maxlength="200" placeholder="Anything we should know"></div>' +
        "</form>";
      const submit = document.createElement("button");
      submit.type = "submit";
      submit.setAttribute("form", "mockReportForm");
      submit.className = "btn btn-primary btn-sm";
      submit.textContent = "Send preview report";
      body.querySelector("#mockReportForm").addEventListener("submit", (e) => {
        e.preventDefault();
        d.close();
        toast("Preview only — no report was sent.");
      });
      actions.append(submit, closeBtn("Cancel"));
    } else if (kind === "postjob") {
      title.textContent = "Post a job";
      body.innerHTML =
        "<p>Employer posting is free, and a salary range is required. This form is a preview — it does not publish a listing or create an employer account.</p>" +
        '<form id="mockPostForm">' +
          '<div class="field"><label for="postCompany">Company name</label><input id="postCompany" required maxlength="80" placeholder="Your company name"></div>' +
          '<div class="field"><label for="postTitle">Job title</label><input id="postTitle" required maxlength="80" placeholder="Senior Product Designer"></div>' +
          '<div class="field"><label for="postPayMin">Salary range (USD)</label><div style="display:grid;grid-template-columns:1fr 1fr;gap:8px"><input id="postPayMin" type="number" min="0" step="1000" required placeholder="Minimum" aria-label="Minimum salary"><input id="postPayMax" type="number" min="0" step="1000" required placeholder="Maximum" aria-label="Maximum salary"></div></div>' +
          '<div class="field"><label for="postLoc">Location</label><input id="postLoc" required maxlength="80" placeholder="City, State · or Remote (US)"></div>' +
        "</form>";
      const submit = document.createElement("button");
      submit.type = "submit";
      submit.setAttribute("form", "mockPostForm");
      submit.className = "btn btn-primary btn-sm";
      submit.textContent = "Preview publish";
      body.querySelector("#mockPostForm").addEventListener("submit", (e) => {
        e.preventDefault();
        const min = Number(body.querySelector("#postPayMin").value);
        const max = Number(body.querySelector("#postPayMax").value);
        if (!(max >= min)) {
          toast("The maximum salary needs to be at least the minimum.");
          return;
        }
        d.close();
        toast("Preview only — no job was published, and no employer account was created.");
      });
      actions.append(submit, closeBtn("Cancel"));
    }

    if (typeof d.showModal === "function") d.showModal();
    else d.setAttribute("open", "");
    const first = d.querySelector("input, select, button, a");
    if (first) first.focus();
  }

  function toast(message) {
    document.querySelectorAll(".mock-toast").forEach((n) => n.remove());
    const el = document.createElement("div");
    el.className = "mock-toast";
    el.setAttribute("role", "status");
    el.textContent = message;
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 5200);
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function escapeAttr(s) { return escapeHtml(s); }

  window.YupHired = window.YupHired || {};
  window.YupHired.addToTracker = addJobToTracker;
})();

