/* YupHired employer side: employer dashboard (employer.html), founding counter
   (founding-employers.html, employer.html) and public employer profiles (company.html). */
(function () {
  "use strict";
  function $(s, r) { return (r || document).querySelector(s); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }
  function api(path, method, body) {
    var o = { method: method || "GET", credentials: "same-origin", cache: "no-store", headers: {} };
    if (o.method !== "GET") { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(body || {}); }
    return fetch(path, o).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { d._status = r.status; return d; });
    }).catch(function () { return { ok: false, _status: 0, message: "We couldn't reach YupHired. Check your connection and try again." }; });
  }
  function setMsg(form, text, kind) {
    var m = form.querySelector("[data-msg]");
    if (!m) return;
    m.textContent = text || "";
    m.className = "auth-msg" + (text ? " is-" + (kind || "error") : "");
    if (text) try { m.focus(); } catch (e) {}
  }
  function busy(form, on) { form.querySelectorAll("button[type=submit]").forEach(function (b) { b.disabled = on; }); }
  function fmtDate(iso) {
    if (!iso) return "";
    return new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  }
  function badgeHtml(emp) {
    if (window.YH_employerBadges && window.YH_employerBadges !== badgeHtml) return window.YH_employerBadges(emp);
    if (!emp) return "";
    var out = "";
    if (emp.guarantee_signed) {
      var verified = emp.badge === "verified";
      var src = verified ? "/badge/yuphired-badge-verified-96.png" : "/badge/yuphired-badge-96.png";
      var label = verified ? "YupHired badge · Verified" : "YupHired badge";
      out += '<span class="badge badge-yhv' + (verified ? " is-verified" : "") + '"><img src="' + src + '" alt="" width="18" height="18"> ' + label + "</span>";
    }
    if (emp.founding) out += '<span class="badge badge-founding">★ Founding Employer</span>';
    return out;
  }
  window.YH_employerBadges = badgeHtml;

  /* ---------- founding counter (any page with #spotsLeft or #foundingLeftGuest) ---------- */
  function paintFounding(f) {
    var left = $("#spotsLeft"), fill = $("#spotsFill"), lbl = $("#spotsLbl"), g = $("#foundingLeftGuest");
    if (left) left.textContent = String(f.left);
    if (lbl) lbl.textContent = "of " + f.cap + " founding spots left";
    if (fill) fill.style.width = Math.round(100 * f.taken / f.cap) + "%";
    if (g) g.textContent = f.left > 0 ? "(" + f.left + " of " + f.cap + " spots left)" : "(all spots are taken)";
    var cta = $("#foundingCta");
    if (cta && f.left <= 0) { cta.textContent = "All founding spots are taken: post free anyway"; }
  }
  if ($("#spotsLeft") || $("#foundingLeftGuest")) {
    api("/api/public/founding").then(function (f) { if (f.ok) paintFounding(f); });
  }

  /* ---------- employer.html ---------- */
  var dash = $("#empDash");
  if (dash) initEmployerPage();

  function initEmployerPage() {
    var loading = $("#empLoading"), guest = $("#empGuest"), seeker = $("#empSeeker");
    var params = new URLSearchParams(location.search);
    if (params.get("founding")) { var fb = $("#es-founding"); if (fb) fb.checked = true; }
    // tabs
    var tS = $("#tabSignup"), tL = $("#tabLogin"), pS = $("#empSignupPane"), pL = $("#empLoginPane");
    function tab(which) {
      var s = which === "signup";
      tS.setAttribute("aria-selected", String(s)); tL.setAttribute("aria-selected", String(!s));
      tS.classList.toggle("is-active", s); tL.classList.toggle("is-active", !s);
      pS.hidden = !s; pL.hidden = s;
    }
    tS.addEventListener("click", function () { tab("signup"); });
    tL.addEventListener("click", function () { tab("login"); });
    tab(params.get("signin") ? "login" : "signup");

    var sf = $("#empSignupForm");
    sf.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var f = new FormData(sf);
      busy(sf, true); setMsg(sf, "");
      api("/api/employer/signup", "POST", {
        company: String(f.get("company") || ""), company_website: String(f.get("company_website") || ""),
        location: String(f.get("location") || [String(f.get("loc_city") || "").trim(), String(f.get("loc_state") || "")].filter(Boolean).join(", ")), contact_name: String(f.get("contact_name") || ""),
        email: String(f.get("email") || ""), password: String(f.get("password") || ""),
        website: String(f.get("website") || ""),
        founding_request: !!f.get("founding_request"), accept_terms: !!f.get("accept_terms"),
        marketing_opt_in: !!f.get("marketing_opt_in")
      }).then(function (r) {
        busy(sf, false);
        if (r.ok) { try { localStorage.setItem("yuphired-signed-in", "1"); } catch (e) {} location.href = "employer.html?welcome=1#post"; }
        else setMsg(sf, r.message || "We couldn't create the account.");
      });
    });
    var lf = $("#empLoginForm");
    lf.addEventListener("submit", function (ev) {
      ev.preventDefault();
      busy(lf, true); setMsg(lf, "");
      api("/api/auth/login", "POST", { email: lf.elements.email.value, password: lf.elements.password.value }).then(function (r) {
        busy(lf, false);
        if (r.ok) { try { localStorage.setItem("yuphired-signed-in", "1"); } catch (e) {} location.reload(); }
        else setMsg(lf, r.message || "We couldn't sign you in.");
      });
    });

    api("/api/auth/me").then(function (m) {
      loading.hidden = true;
      var u = m.ok && m.user;
      if (!u) { guest.hidden = false; return; }
      if (u.role !== "employer") { seeker.hidden = false; return; }
      dash.hidden = false;
      $("#empTitle").textContent = "Employer dashboard";
      $("#empLead").innerHTML = 'Post jobs, answer applicants, and keep your 14-day record. <a href="no-ghosting.html">How the standard works</a>.';
      document.title = "Employer dashboard · YupHired";
      loadMe(); loadJobs(); wirePost(); wireProfile();
      if (params.get("welcome")) toastMsg("Your employer account is ready. Post your first job below.");
    });
  }

  function toastMsg(t) {
    var el = document.createElement("div");
    el.className = "mock-toast"; el.setAttribute("role", "status"); el.textContent = t;
    document.body.appendChild(el);
    setTimeout(function () { el.remove(); }, 5000);
  }

  var me = null;
  function loadMe() {
    return api("/api/employer/me").then(function (r) {
      if (!r.ok) return;
      me = r.employer;
      var st = me.stats, fp = r.founding_program;
      var founding = me.founding
        ? "Founding Employer · free posting through " + fmtDate(me.founding_free_until)
        : me.founding_requested
          ? (me.is_us ? "Founding spot requested · confirmed when your first job is approved (" + fp.left + " of " + fp.cap + " left)"
                       : "Founding spots are for U.S. employers. Update your location to a U.S. state or territory.")
          : "Not in the Founding program · " + fp.left + " of " + fp.cap + ' spots left · <a href="founding-employers.html">Learn more</a>';
      var badgeLine;
      if (me.guarantee_signed && me.badge === "verified") {
        badgeLine = "Your YupHired badge is Verified: you answered at least 90% of applicants within 14 days (5 or more counted applications).";
      } else if (me.guarantee_signed && me.badge === "new") {
        badgeLine = "The YupHired badge is on your direct listings. After 5 counted applications, a Verified check is added if at least 90% are answered within 14 days (" + st.counted + " counted so far).";
      } else if (me.guarantee_signed) {
        badgeLine = "The YupHired badge is on your listings, but the Verified check is off because your on-time rate is below 90%. Answer overdue applicants to earn it back.";
      } else {
        badgeLine = 'Sign the <a href="guarantee.html">YupHired Guarantee of Service</a> to earn the YupHired badge on your direct listings.';
      }
      $("#empSummary").innerHTML =
        '<div class="emp-head"><div class="mono lg">' + esc(me.initials) + '</div><div><h2>' + esc(me.company) + "</h2>" +
        '<div class="badge-row">' + badgeHtml(me) + (me.trusted ? "" : '<span class="badge badge-source">First posts reviewed before going live</span>') + "</div>" +
        '<p class="fine">' + founding + "</p></div></div>" +
        '<div class="metrics emp-metrics">' +
          '<div class="metric"><div class="val">' + (st.on_time_rate == null ? "–" : st.on_time_rate + "%") + '</div><div class="lbl">Answered within 14 days (' + st.answered_on_time + " of " + st.counted + " counted)</div></div>" +
          '<div class="metric"><div class="val' + (st.overdue_unanswered ? " val-bad" : "") + '">' + st.overdue_unanswered + '</div><div class="lbl">Overdue: no status after 14 days</div></div>' +
          '<div class="metric"><div class="val">' + st.waiting_within_window + '</div><div class="lbl">Waiting, still inside 14 days</div></div>' +
          '<div class="metric"><div class="val">' + (st.median_days_to_first_update == null ? "–" : st.median_days_to_first_update + "d") + '</div><div class="lbl">Typical time to first update</div></div>' +
        "</div>" + '<p class="fine">' + esc(badgeLine) + "</p>";
      var pf = $("#profileForm");
      pf.elements.company.value = me.company; pf.elements.company_website.value = me.website;
      pf.elements.location.value = me.location; pf.elements.contact_name.value = me.contact_name;
      $("#pfPublic").href = me.profile_url;
    });
  }

  var STATUS = [["reviewing", "Reviewing"], ["interview", "Interview"], ["not_moving_forward", "Not moving forward"], ["hired", "Hired"]];
  var JOB_STATE = { pending: "Pending review", live: "Live", rejected: "Not approved", closed: "Closed" };

  function loadJobs(openId) {
    return api("/api/employer/jobs").then(function (r) {
      var box = $("#empJobs");
      if (!r.ok) { box.innerHTML = '<p class="fine">' + esc(r.message || "Couldn't load jobs.") + "</p>"; return; }
      if (!r.jobs.length) { box.innerHTML = '<p class="fine">No jobs yet. Post your first job and it will show here.</p>'; return; }
      box.innerHTML = r.jobs.map(function (j) {
        var state = j.expired ? "Expired" : (JOB_STATE[j.status] || j.status);
        var cls = "st-" + (j.expired ? "closed" : j.status);
        return '<article class="emp-job" data-job="' + j.num_id + '">' +
          '<div class="emp-job-top"><div><h3>' + (j.status === "live" && !j.expired ? '<a href="' + esc(j.url) + '">' + esc(j.title) + "</a>" : esc(j.title)) + "</h3>" +
          '<p class="fine">' + esc(j.location) + " · " + esc(j.salary_text) + " · " + (j.apply_mode === "yuphired" ? "Apply on YupHired" : "External apply") + "</p></div>" +
          '<span class="status-pill ' + cls + '">' + esc(state) + "</span></div>" +
          (j.status === "rejected" && j.reject_reason ? '<p class="fine">Reason: ' + esc(j.reject_reason) + "</p>" : "") +
          (j.status === "pending" ? '<p class="fine">A person reviews new employers\' first posts, usually within one business day.</p>' : "") +
          '<p class="emp-job-counts">' + j.applicants + " applicant" + (j.applicants === 1 ? "" : "s") +
            (j.unanswered ? " · " + j.unanswered + " waiting for a status" : "") +
            (j.overdue ? ' · <strong class="overdue">' + j.overdue + " overdue</strong>" : "") + "</p>" +
          '<div class="emp-job-actions">' +
            (j.applicants ? '<button class="btn btn-primary btn-sm" type="button" data-applicants="' + j.num_id + '" aria-expanded="false">Show applicants</button>' : "") +
            (j.status === "live" || j.status === "pending" ? '<button class="btn btn-ghost btn-sm" type="button" data-close="' + j.num_id + '">Close job</button>' : "") +
            (j.status === "closed" && j.posted_at ? '<button class="btn btn-ghost btn-sm" type="button" data-reopen="' + j.num_id + '">Reopen</button>' : "") +
          "</div>" +
          '<div class="emp-applicants" id="apps-' + j.num_id + '" hidden></div>' +
        "</article>";
      }).join("");
      if (openId) {
        var ob = box.querySelector('[data-applicants="' + openId + '"]');
        if (ob) toggleApplicants(ob);
      }
    });
  }

  document.addEventListener("click", function (ev) {
    var b = ev.target.closest && ev.target.closest("[data-applicants],[data-close],[data-reopen],[data-resume]");
    if (!b || !dash) return;
    if (b.hasAttribute("data-applicants")) toggleApplicants(b);
    else if (b.hasAttribute("data-close") || b.hasAttribute("data-reopen")) {
      var id = b.getAttribute("data-close") || b.getAttribute("data-reopen");
      var act = b.hasAttribute("data-close") ? "close" : "reopen";
      if (act === "close" && !window.confirm("Close this job? It will leave the listings. You still owe current applicants a status update.")) return;
      b.disabled = true;
      api("/api/employer/jobs/" + id + "/" + act, "POST", {}).then(function (r) { toastMsg(r.message || "Done."); loadJobs(); loadMe(); });
    } else if (b.hasAttribute("data-resume")) {
      var pre = document.getElementById(b.getAttribute("data-resume"));
      var open = pre.hidden; pre.hidden = !open; b.setAttribute("aria-expanded", String(open));
      b.textContent = open ? "Hide resume" : "View resume";
    }
  });

  function toggleApplicants(btn) {
    var id = btn.getAttribute("data-applicants");
    var box = document.getElementById("apps-" + id);
    if (!box.hidden) { box.hidden = true; btn.setAttribute("aria-expanded", "false"); btn.textContent = "Show applicants"; return; }
    btn.setAttribute("aria-expanded", "true"); btn.textContent = "Hide applicants";
    box.hidden = false; box.innerHTML = '<p class="fine">Loading applicants…</p>';
    api("/api/employer/jobs/" + id + "/applicants").then(function (r) {
      if (!r.ok) { box.innerHTML = '<p class="fine">' + esc(r.message) + "</p>"; return; }
      box.innerHTML = r.applicants.map(function (a) { return applicantHtml(a); }).join("");
      box.querySelectorAll("select[data-app]").forEach(function (sel) {
        sel.addEventListener("change", function () {
          if (!sel.value) return;
          sel.disabled = true;
          api("/api/employer/applications/" + sel.getAttribute("data-app") + "/status", "POST", { status: sel.value }).then(function (res) {
            sel.disabled = false;
            var row = sel.closest(".applicant");
            if (res.ok) {
              toastMsg(res.message);
              loadMe(); loadJobs(id);
            } else toastMsg(res.message || "Couldn't update the status.");
          });
        });
      });
    });
  }
  function findApp(list, id) { for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i]; return {}; }
  function clockHtml(a) {
    if (a.overdue) return '<span class="clock clock-over">Overdue · day ' + a.days_since_applied + " of 14</span>";
    if (!a.answered) return '<span class="clock">Day ' + a.days_since_applied + " of 14 · " + a.days_left + " day" + (a.days_left === 1 ? "" : "s") + " left to reply</span>";
    return '<span class="clock clock-ok">' + (a.answered_late ? "Answered late" : "Answered on time") + " · " + fmtDate(a.first_update_at) + "</span>";
  }
  function applicantHtml(a) {
    var opts = '<option value="">' + (a.answered ? "Change status…" : "Set a status…") + "</option>" +
      STATUS.map(function (s) { return '<option value="' + s[0] + '"' + (a.status === s[0] ? " selected" : "") + ">" + s[1] + "</option>"; }).join("");
    return '<div class="applicant' + (a.overdue ? " is-overdue" : "") + '">' +
      '<div class="applicant-top"><div><strong>' + esc(a.email) + '</strong><p class="fine">Applied ' + fmtDate(a.applied_at) + (a.resume_name ? " · " + esc(a.resume_name) : "") + "</p></div>" + clockHtml(a) + "</div>" +
      (a.note ? '<p class="applicant-note"><span class="fine">Note:</span> ' + esc(a.note) + "</p>" : "") +
      '<div class="applicant-actions"><label class="fine" for="st-' + a.id + '">Status</label> <select id="st-' + a.id + '" data-app="' + a.id + '">' + opts + "</select>" +
      ' <button class="btn btn-ghost btn-sm" type="button" data-resume="res-' + a.id + '" aria-expanded="false">View resume</button></div>' +
      '<pre class="resume-text" id="res-' + a.id + '" hidden>' + esc(a.resume_text) + "</pre>" +
    "</div>";
  }

  function wirePost() {
    var f = $("#postForm");
    var urlWrap = $("#pjUrlWrap");
    function sync() {
      var mode = f.querySelector("input[name=apply_mode]:checked").value;
      urlWrap.hidden = mode !== "external";
    }
    f.querySelectorAll("input[name=apply_mode]").forEach(function (r) { r.addEventListener("change", sync); });
    sync();
    f.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var d = new FormData(f);
      var body = {};
      ["title", "city", "state", "employment_type", "pay_min", "pay_max", "pay_period", "about", "required", "preferred", "apply_url", "fax"].forEach(function (k) { body[k] = String(d.get(k) || ""); });
      body.work_type = String(d.get("work_type") || ""); body.apply_mode = String(d.get("apply_mode") || "");
      body.state = body.state.toUpperCase();
      busy(f, true); setMsg(f, "");
      api("/api/employer/jobs", "POST", body).then(function (r) {
        busy(f, false);
        if (r.ok) { f.reset(); sync(); setMsg(f, r.message, "ok"); loadJobs(); loadMe(); }
        else setMsg(f, r.message || "We couldn't post that job.");
      });
    });
  }
  function wireProfile() {
    var f = $("#profileForm");
    f.addEventListener("submit", function (ev) {
      ev.preventDefault();
      busy(f, true);
      api("/api/employer/profile", "POST", { company: f.elements.company.value, company_website: f.elements.company_website.value, location: f.elements.location.value, contact_name: f.elements.contact_name.value }).then(function (r) {
        busy(f, false); setMsg(f, r.message || (r.ok ? "Saved." : "Couldn't save."), r.ok ? "ok" : "error");
        if (r.ok) loadMe();
      });
    });
  }

  /* ---------- company.html ---------- */
  var coHead = $("#coHead");
  if (coHead) {
    var slug = new URLSearchParams(location.search).get("e") || "";
    api("/api/public/employer?e=" + encodeURIComponent(slug)).then(function (r) {
      if (!r.ok) { coHead.innerHTML = "<h1>Employer not found</h1><p class=\"lead\">This employer has no live jobs on YupHired right now.</p>"; return; }
      var e = r.employer, st = e.stats;
      document.title = e.company + " jobs and response record · YupHired";
      var md = document.querySelector('meta[name="description"]');
      if (md) md.setAttribute("content", e.company + " on YupHired: open jobs with pay and the employer's 14-day reply record.");
      var host = ""; try { host = new URL(e.website).hostname; } catch (x) {}
      coHead.innerHTML = '<div class="org-head"><div class="mono lg">' + esc(e.initials) + '</div><div><div class="badge-row" style="margin-bottom:8px">' + badgeHtml(e) + "</div><h1>" + esc(e.company) + "</h1>" +
        '<div class="meta"><span>' + esc(e.location) + "</span>" + (host ? '<span><a href="' + esc(e.website) + '" rel="noopener nofollow" target="_blank">' + esc(host) + "</a></span>" : "") + "</div></div></div>" +
        '<div class="metrics"><div class="metric"><div class="val">' + (st.counted >= st.badge_min_apps && st.on_time_rate != null ? st.on_time_rate + "%" : "New") + '</div><div class="lbl">' +
          (st.counted >= st.badge_min_apps ? "Applicants answered within 14 days (" + st.answered_on_time + " of " + st.counted + ")" : "Not enough applications yet to show a response rate (" + st.counted + " of " + st.badge_min_apps + " needed)") + "</div></div>" +
        '<div class="metric"><div class="val">' + (st.median_days_to_first_update == null ? "–" : st.median_days_to_first_update + " days") + '</div><div class="lbl">Typical time to a first status update</div></div>' +
        '<div class="metric"><div class="val">' + r.jobs.length + '</div><div class="lbl">Open jobs, each with a posted pay range</div></div></div>';
      var grid = $("#coJobs"); $("#coJobsH").hidden = !r.jobs.length;
      grid.innerHTML = r.jobs.map(function (j) {
        return '<a class="job-card is-direct" href="' + esc(j.url) + '"><div class="badge-row"><span class="badge badge-direct">Posted directly on YupHired</span></div><h3>' + esc(j.title) + '</h3><div class="meta"><span>' + esc(j.location) + '</span></div><div class="salary">' + esc(j.salary_text) + "</div></a>";
      }).join("");
    });
  }
})();
