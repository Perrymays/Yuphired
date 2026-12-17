/* YupHired accounts: header menu, sign-up / sign-in / settings forms, tracker + creator sync.
   Talks to /api/auth/*, /api/account/*, /api/unsubscribe. Session lives in an HttpOnly cookie
   (JavaScript never sees it). */
(function () {
  "use strict";
  var TRACKER_KEY = "yuphired-mock-apps";
  var CREATOR_KEY = "yuphired-creator-token";
  var HINT_KEY = "yuphired-signed-in";      // "1" when a session probably exists (only avoids header flicker)
  var SNAP_KEY = "yuphired-tracker-synced"; // last tracker JSON that matched the server
  var user = null;
  var pushTimer = null;
  var applyingRemote = false;

  function $(sel, root) { return (root || document).querySelector(sel); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function lsDel(k) { try { localStorage.removeItem(k); } catch (e) {} }

  function api(path, method, body) {
    var opts = { method: method || "GET", credentials: "same-origin", cache: "no-store", headers: {} };
    if (body !== undefined || opts.method !== "GET") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body || {});
    }
    return fetch(path, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { d._status = r.status; return d; });
    }).catch(function () {
      return { ok: false, _status: 0, message: "We couldn't reach YupHired. Check your connection and try again." };
    });
  }

  function safeNext() {
    var n = new URLSearchParams(location.search).get("next") || "";
    if (/^\/?jobs\/yh-\d+[a-z0-9\-]*(#[a-z0-9\-]*)?$/i.test(n)) return "/" + n.replace(/^\//, "");
    return /^[a-z0-9_\-]+\.html(\?[^#]*)?(#.*)?$/i.test(n) ? n : (user && user.role === "employer" ? "employer.html" : "account.html");
  }

  /* ---------- shared job loader: feed jobs.json + direct YupHired postings ---------- */
  window.YH_loadJobs = function () {
    var feed = fetch("jobs.json", { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error("jobs.json " + r.status); return r.json(); });
    var direct = fetch("/api/jobs/direct", { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : { jobs: [] }; }).catch(function () { return { jobs: [] }; });
    return Promise.all([feed.catch(function (e) { return { jobs: [], _error: e }; }), direct]).then(function (res) {
      var data = res[0] || {}; var d = (res[1] && res[1].jobs) || [];
      if (data._error && !d.length) throw data._error;
      data.direct_count = d.length;
      data.jobs = d.concat(Array.isArray(data.jobs) ? data.jobs : []);
      return data;
    });
  };

  /* ---------- tracker sync (additive: wraps localStorage writes, does not touch app.js) ---------- */
  try {
    var origSet = Storage.prototype.setItem;
    Storage.prototype.setItem = function (k, v) {
      origSet.apply(this, arguments);
      if (this === window.localStorage && k === TRACKER_KEY && !applyingRemote) schedulePush();
      if (this === window.localStorage && k === CREATOR_KEY && user && v) api("/api/account/creator", "POST", { token: String(v) });
    };
  } catch (e) {}

  function readLocalTracker() {
    try { var d = JSON.parse(lsGet(TRACKER_KEY) || "[]"); return Array.isArray(d) ? d : []; } catch (e) { return []; }
  }
  function schedulePush() {
    if (!user) return;
    clearTimeout(pushTimer);
    pushTimer = setTimeout(pushTracker, 1200);
  }
  function pushTracker() {
    if (!user) return Promise.resolve();
    clearTimeout(pushTimer);
    var raw = JSON.stringify(readLocalTracker());
    return api("/api/account/tracker", "PUT", { extras: JSON.parse(raw) }).then(function (r) {
      if (r.ok) lsSet(SNAP_KEY, raw);
    });
  }
  function jobKey(e) { return ((e.title || "") + "|" + (e.company || "")).toLowerCase(); }
  function syncTracker() {
    return api("/api/account/tracker").then(function (r) {
      if (!r.ok) return false;
      var server = Array.isArray(r.extras) ? r.extras : [];
      var local = readLocalTracker();
      var snap = lsGet(SNAP_KEY);
      var localEdited = JSON.stringify(local) !== snap;
      var map = {}; var order = [];
      function put(e, preferThis) {
        var k = jobKey(e);
        if (!map[k]) { map[k] = e; order.push(k); } else if (preferThis) { map[k] = e; }
      }
      // Items on both sides: this device wins only if it was edited since the last sync.
      server.forEach(function (e) { put(e, false); });
      local.forEach(function (e) { put(e, localEdited); });
      var merged = order.map(function (k) { return map[k]; });
      var mergedRaw = JSON.stringify(merged);
      var changedLocal = mergedRaw !== JSON.stringify(local);
      var changedServer = mergedRaw !== JSON.stringify(server);
      if (changedLocal) { applyingRemote = true; lsSet(TRACKER_KEY, mergedRaw); applyingRemote = false; }
      var p = changedServer ? api("/api/account/tracker", "PUT", { extras: merged }) : Promise.resolve({ ok: true });
      return p.then(function () {
        lsSet(SNAP_KEY, mergedRaw);
        return changedLocal;
      });
    });
  }
  function syncCreator(acct) {
    var local = lsGet(CREATOR_KEY);
    if (local && local !== acct.creator_token) {
      return api("/api/account/creator", "POST", { token: local }).then(function () { return false; });
    }
    if (!local && acct.creator_token) {
      lsSet(CREATOR_KEY, acct.creator_token);
      return Promise.resolve(true);
    }
    return Promise.resolve(false);
  }
  function runSync() {
    return Promise.all([api("/api/account"), syncTracker()]).then(function (res) {
      var acct = res[0];
      var trackerChanged = res[1];
      var p = acct.ok ? syncCreator(acct.user) : Promise.resolve(false);
      return p.then(function (creatorChanged) {
        var onTracker = !!document.getElementById("trackerApp");
        var onCreator = /creator\.html$/i.test(location.pathname);
        var flag = "yuphired-sync-reload";
        if (((trackerChanged && onTracker) || (creatorChanged && onCreator)) && !sessionStorage.getItem(flag)) {
          try { sessionStorage.setItem(flag, "1"); } catch (e) {}
          location.reload();
          return;
        }
        try { sessionStorage.removeItem(flag); } catch (e) {}
      });
    });
  }

  /* ---------- header ---------- */
  function renderHeader() {
    var host = $("[data-auth-nav]");
    if (!host) return;
    if (user || lsGet(HINT_KEY) === "1" && user !== false) {
      host.innerHTML =
        '<div class="acct-menu">' +
        '<button type="button" class="btn btn-ghost btn-sm acct-btn" aria-expanded="false" aria-controls="acctPanel" id="acctBtn">' +
        '<span class="acct-dot" aria-hidden="true"></span>My account <span aria-hidden="true">▾</span></button>' +
        '<div class="acct-panel" id="acctPanel" hidden>' +
        '<p class="acct-email">' + (user ? esc(user.email) : "Signed in") + '</p>' +
        (user && user.role === "employer"
          ? '<a href="employer.html">Employer dashboard</a><a href="employer.html#post">Post a job</a>'
          : '<a href="tracker.html">My tracker &amp; applications</a><a href="creator.html">Resume Creator</a>') +
        '<a href="account.html">Account &amp; email settings</a>' +
        '<button type="button" data-signout>Sign out</button>' +
        '</div></div>';
      var btn = $("#acctBtn"), panel = $("#acctPanel");
      btn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        var open = panel.hidden;
        panel.hidden = !open;
        btn.setAttribute("aria-expanded", String(open));
      });
      document.addEventListener("click", function (ev) {
        if (!panel.hidden && !host.contains(ev.target)) { panel.hidden = true; btn.setAttribute("aria-expanded", "false"); }
      });
      document.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape" && !panel.hidden) { panel.hidden = true; btn.setAttribute("aria-expanded", "false"); btn.focus(); }
      });
    } else {
      host.innerHTML =
        '<a class="auth-link" href="login.html">Sign in</a>' +
        '<a class="btn btn-green btn-sm" href="signup.html">Sign up free</a>';
    }
  }

  function signOut() {
    return pushTracker().then(function () { return api("/api/auth/logout", "POST"); }).then(function () {
      user = null;
      lsDel(HINT_KEY); lsDel(SNAP_KEY); lsDel(TRACKER_KEY); lsDel(CREATOR_KEY);
      location.href = "/";
    });
  }
  document.addEventListener("click", function (ev) {
    var t = ev.target.closest && ev.target.closest("[data-signout]");
    if (t) { ev.preventDefault(); t.disabled = true; signOut(); }
  });

  /* ---------- forms ---------- */
  function setMsg(form, text, kind) {
    var box = $("[data-msg]", form);
    if (!box) return;
    box.textContent = text || "";
    box.className = "auth-msg" + (text ? " is-" + (kind || "error") : "");
    if (text && kind === "error") box.focus();
  }
  function busy(form, on) {
    var b = $("[type=submit]", form);
    if (b) { b.disabled = on; b.dataset.label = b.dataset.label || b.textContent; b.textContent = on ? "One moment…" : b.dataset.label; }
  }
  function wireShowPassword() {
    document.querySelectorAll("[data-show-pw]").forEach(function (cb) {
      cb.addEventListener("change", function () {
        document.querySelectorAll(cb.getAttribute("data-show-pw")).forEach(function (i) { i.type = cb.checked ? "text" : "password"; });
      });
    });
  }

  function initSignup() {
    var form = $("#signupForm");
    if (!form) return;
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      setMsg(form, "");
      var f = new FormData(form);
      var email = String(f.get("email") || "").trim();
      var pw = String(f.get("password") || "");
      if (!email) { setMsg(form, "Enter your email address."); $("#su-email").focus(); return; }
      if (pw.length < 10) { setMsg(form, "Use a password with at least 10 characters."); $("#su-pass").focus(); return; }
      if (!form.elements.accept_terms.checked) { setMsg(form, "Please agree to the Terms and Privacy Policy to create an account."); form.elements.accept_terms.focus(); return; }
      busy(form, true);
      api("/api/auth/signup", "POST", {
        email: email, password: pw, accept_terms: true,
        marketing_opt_in: form.elements.marketing_opt_in.checked === true,
        website: String(f.get("website") || "")
      }).then(function (r) {
        busy(form, false);
        if (r.ok && r.user && r.user.email) {
          lsSet(HINT_KEY, "1");
          var dest = safeNext();
          location.href = dest + (dest.indexOf("?") < 0 && dest === "account.html" ? "?welcome=1" : "");
        } else if (r.ok) {
          setMsg(form, "Thanks!", "ok");
        } else {
          setMsg(form, r.message || "We couldn't create your account. Please try again.");
        }
      });
    });
  }

  function initLogin() {
    var form = $("#loginForm");
    if (!form) return;
    var forgotBtn = $("#forgotToggle"), forgot = $("#forgotBox");
    if (forgotBtn) forgotBtn.addEventListener("click", function () {
      var open = forgot.hidden;
      forgot.hidden = !open;
      forgotBtn.setAttribute("aria-expanded", String(open));
    });
    var ff = $("#forgotForm");
    if (ff) ff.addEventListener("submit", function (ev) {
      ev.preventDefault();
      busy(ff, true);
      api("/api/auth/forgot", "POST", { email: ff.elements.email.value }).then(function (r) {
        busy(ff, false);
        setMsg(ff, r.message || "Something went wrong.", r.ok ? "ok" : "error");
      });
    });
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      setMsg(form, "");
      var f = new FormData(form);
      busy(form, true);
      api("/api/auth/login", "POST", { email: String(f.get("email") || ""), password: String(f.get("password") || "") }).then(function (r) {
        busy(form, false);
        if (r.ok) { lsSet(HINT_KEY, "1"); user = r.user || null; location.href = safeNext(); }
        else setMsg(form, r.message || "We couldn't sign you in.");
      });
    });
  }

  function initReset() {
    var form = $("#resetForm");
    if (!form) return;
    var token = (location.hash.match(/t=([^&]+)/) || [])[1] || "";
    if (!token) { setMsg(form, "This reset link is missing its token. Ask support for a new one."); }
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      setMsg(form, "");
      busy(form, true);
      api("/api/auth/reset", "POST", { token: decodeURIComponent(token), password: form.elements.password.value }).then(function (r) {
        busy(form, false);
        if (r.ok) { setMsg(form, r.message + " Redirecting to sign in…", "ok"); setTimeout(function () { location.href = "login.html"; }, 1500); }
        else setMsg(form, r.message || "We couldn't reset your password.");
      });
    });
  }

  function initUnsubscribe() {
    var box = $("#unsubResult");
    if (!box) return;
    var q = new URLSearchParams(location.search).get("t") || (location.hash.match(/t=([^&]+)/) || [])[1] || "";
    if (!q) { box.textContent = "This unsubscribe link is missing its token. You can also turn emails off any time in your account settings."; return; }
    api("/api/unsubscribe", "POST", { token: decodeURIComponent(q) }).then(function (r) {
      box.textContent = r.ok ? "You're unsubscribed. YupHired won't send you marketing email." : (r.message || "This unsubscribe link is not valid.");
      box.className = "auth-msg is-" + (r.ok ? "ok" : "error");
    });
  }

  function initAccount() {
    var root = $("#accountRoot");
    if (!root) return;
    api("/api/auth/me").then(function (m) {
      if (!(m.ok && m.user)) return { ok: false };
      return api("/api/account");
    }).then(function (r) {
      if (!r.ok) { location.replace("login.html?next=account.html"); return; }
      var u = r.user;
      $("#acct-email").textContent = u.email;
      $("#acct-since").textContent = (u.created_at || "").slice(0, 10);
      $("#mk-opt").checked = !!u.marketing_opt_in;
      $("#acct-creator").textContent = u.has_creator_access ? "Linked to your account — it follows you to any device." : "Not linked yet. If you buy the AI Resume Creator while signed in, access is saved to your account.";
      root.hidden = false;
      if (new URLSearchParams(location.search).get("welcome")) $("#welcome").hidden = false;
    });
    var mk = $("#mkForm");
    mk.addEventListener("submit", function (ev) {
      ev.preventDefault();
      busy(mk, true);
      api("/api/account/marketing", "POST", { marketing_opt_in: $("#mk-opt").checked }).then(function (r) {
        busy(mk, false);
        setMsg(mk, r.ok ? (r.user.marketing_opt_in ? "Saved. You're on the YupHired email list. You can turn this off any time." : "Saved. You won't get marketing email.") : (r.message || "We couldn't save that."), r.ok ? "ok" : "error");
      });
    });
    var pw = $("#pwForm");
    pw.addEventListener("submit", function (ev) {
      ev.preventDefault();
      busy(pw, true);
      api("/api/account/password", "POST", { current_password: pw.elements.current.value, new_password: pw.elements.next.value }).then(function (r) {
        busy(pw, false);
        if (r.ok) pw.reset();
        setMsg(pw, r.message || "Done.", r.ok ? "ok" : "error");
      });
    });
    var del = $("#delForm");
    del.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (!window.confirm("Delete your YupHired account and saved data? This cannot be undone.")) return;
      busy(del, true);
      api("/api/account/delete", "POST", { password: del.elements.password.value }).then(function (r) {
        busy(del, false);
        if (r.ok) {
          lsDel(HINT_KEY); lsDel(SNAP_KEY); lsDel(TRACKER_KEY); lsDel(CREATOR_KEY);
          user = null;
          sessionStorage.setItem("yuphired-toast", "Your account and saved data were deleted.");
          location.href = "/";
        } else setMsg(del, r.message || "We couldn't delete the account.");
      });
    });
  }

  function trackerNudge() {
    var app = document.getElementById("trackerApp");
    if (!app || user) return;
    var n = document.createElement("aside");
    n.className = "auth-nudge";
    n.setAttribute("aria-label", "Save your tracker");
    n.innerHTML = '<p><strong>Keep your tracker on every device.</strong> It is saved only in this browser right now. A free YupHired account syncs it for you.</p>' +
      '<a class="btn btn-green btn-sm" href="signup.html?next=tracker.html">Create free account</a> <a class="btn btn-ghost btn-sm" href="login.html?next=tracker.html">Sign in</a>';
    app.parentNode.insertBefore(n, app);
  }

  /* ---------- tracker: applications made on YupHired (employer status, 14-day clock) ---------- */
  function yhApplications() {
    var app = document.getElementById("trackerApp");
    if (!app || !user || user.role === "employer") return;
    api("/api/applications").then(function (r) {
      if (!r.ok) return;
      var sec = document.createElement("section");
      sec.className = "panel yh-apps"; sec.id = "yhApps"; sec.setAttribute("aria-labelledby", "yhAppsH");
      var list = r.applications || [];
      function clock(a) {
        if (a.answered) return '<span class="clock clock-ok">' + (a.answered_late ? "Answered late" : "Answered within 14 days") + "</span>";
        if (a.overdue) return '<span class="clock clock-over">Overdue: no reply after ' + a.days_since_applied + " days</span>";
        return '<span class="clock">Day ' + a.days_since_applied + " of 14 · reply due in " + a.days_left + " day" + (a.days_left === 1 ? "" : "s") + "</span>";
      }
      sec.innerHTML = '<h2 id="yhAppsH">Applications on YupHired</h2>' +
        '<p class="fine">Jobs you applied to on YupHired. The employer sets the status, and the <a href="no-ghosting.html">14-day reply standard</a> applies.</p>' +
        (list.length ? '<div class="table-wrap"><table class="app-table"><thead><tr><th scope="col">Job</th><th scope="col">Company</th><th scope="col">Applied</th><th scope="col">Employer status</th><th scope="col">14-day reply</th></tr></thead><tbody>' +
          list.map(function (a) {
            return "<tr><td>" + (a.job_open ? '<a href="' + esc(a.job_url) + '">' + esc(a.title) + "</a>" : esc(a.title)) + "</td><td>" + esc(a.company) + "</td><td>" + esc((a.applied_at || "").slice(0, 10)) +
              '</td><td><span class="status-pill st-' + esc(a.status) + '">' + esc(a.status_label) + "</span></td><td>" + clock(a) + "</td></tr>";
          }).join("") + "</tbody></table></div>"
          : '<p>You haven\'t applied on YupHired yet. Look for jobs marked <span class="badge badge-direct">Posted directly on YupHired</span>.</p>');
      app.parentNode.insertBefore(sec, app);
    });
  }

  /* ---------- boot ---------- */
  wireShowPassword();
  renderHeader(); // instant, from the hint
  api("/api/auth/me").then(function (r) {
    user = r.ok && r.user ? r.user : false;
    if (user) lsSet(HINT_KEY, "1"); else lsDel(HINT_KEY);
    renderHeader();
    if (user) {
      if (/(login|signup)\.html$/i.test(location.pathname)) { location.replace(safeNext()); return; }
      runSync();
      yhApplications();
    } else {
      trackerNudge();
    }
  });
  initSignup(); initLogin(); initReset(); initUnsubscribe(); initAccount();
  window.addEventListener("pagehide", function () { if (user && pushTimer) pushTracker(); });
})();
