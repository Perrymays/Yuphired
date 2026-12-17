/* YupHired moderation page. The admin token stays in sessionStorage for this tab only. */
(function () {
  "use strict";
  var KEY = "yh-admin-token";
  function $(s) { return document.querySelector(s); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }
  function tok() { try { return sessionStorage.getItem(KEY) || ""; } catch (e) { return ""; } }
  function api(path, method, body) {
    var o = { method: method || "GET", cache: "no-store", headers: { Authorization: "Bearer " + tok() } };
    if (o.method !== "GET") { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(body || {}); }
    return fetch(path, o).then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { d._status = r.status; return d; }); });
  }
  var login = $("#admLogin"), main = $("#admMain");
  login.addEventListener("submit", function (ev) {
    ev.preventDefault();
    try { sessionStorage.setItem(KEY, $("#admTok").value.trim()); } catch (e) {}
    $("#admTok").value = "";
    open();
  });
  $("#admLogout").addEventListener("click", function () { try { sessionStorage.removeItem(KEY); } catch (e) {} location.reload(); });
  $("#admFilter").addEventListener("change", loadJobs);
  function open() {
    api("/api/admin/jobs?status=pending").then(function (r) {
      if (!r.ok) { login.querySelector("[data-msg]").textContent = r._status === 401 ? "That token is not valid." : (r.message || "Could not open moderation."); return; }
      login.hidden = true; main.hidden = false; loadJobs(); loadEmployers();
    });
  }
  function founding(fp) { $("#admFounding").textContent = "Founding Employer spots: " + fp.taken + " of " + fp.cap + " taken, " + fp.left + " left."; }
  function loadJobs() {
    var st = $("#admFilter").value;
    api("/api/admin/jobs?status=" + st).then(function (r) {
      if (!r.ok) return;
      founding(r.founding_program);
      var box = $("#admJobs");
      if (!r.jobs.length) { box.innerHTML = '<p class="fine">Nothing here.</p>'; return; }
      box.innerHTML = r.jobs.map(function (j) {
        var e = j.employer_admin;
        return '<article class="panel adm-job" data-id="' + j.num_id + '">' +
          '<p class="fine">#' + j.num_id + " · " + esc(j.status) + " · submitted " + esc((j.created_at || "").slice(0, 10)) + "</p>" +
          "<h3>" + esc(j.title) + " · " + esc(j.salary_text) + "</h3>" +
          '<p class="fine">' + esc(j.location) + " · " + esc(j.employment_type) + " · " + (j.apply_mode === "yuphired" ? "Apply on YupHired" : "External: " + esc(j.apply_url)) + "</p>" +
          '<p><strong>' + esc(e.company) + "</strong> · " + esc(e.location) + " · " + esc(e.contact_name) + " · " + esc(e.email) +
            ' · <a href="' + esc(e.website) + '" target="_blank" rel="noopener nofollow">' + esc(e.website) + "</a>" +
            (e.is_us ? " · U.S." : "") + (e.founding_requested ? " · asked for Founding spot" : "") + (e.founding ? " · Founding" : "") + (e.trusted ? " · trusted" : "") + "</p>" +
          '<details><summary>Full description</summary><div class="prose">' + j.description_html + "</div></details>" +
          (j.status !== "live" ? '<p class="adm-actions"><button class="btn btn-primary btn-sm" data-approve="' + j.num_id + '">Approve</button> ' +
            '<button class="btn btn-green btn-sm" data-approve-trust="' + j.num_id + '">Approve + trust employer</button> ' +
            '<input class="adm-reason" id="rr-' + j.num_id + '" placeholder="Reason (shown to employer)" aria-label="Reject reason" maxlength="300"> ' +
            '<button class="btn btn-danger btn-sm" data-reject="' + j.num_id + '">Reject</button></p>' : '<p><a href="' + esc(j.url) + '" target="_blank">View live page</a></p>') +
        "</article>";
      }).join("");
    });
  }
  function loadEmployers() {
    api("/api/admin/employers").then(function (r) {
      if (!r.ok) return;
      founding(r.founding_program);
      $("#admEmployers").innerHTML = r.employers.length ? '<div class="table-wrap"><table class="app-table"><thead><tr><th>Company</th><th>Email</th><th>Location</th><th>Badge</th><th>Trusted</th><th>Founding</th></tr></thead><tbody>' +
        r.employers.map(function (e) {
          return "<tr><td>" + esc(e.company) + "</td><td>" + esc(e.email) + "</td><td>" + esc(e.location) + (e.is_us ? "" : " (non-U.S.)") + "</td><td>" + esc(e.badge) + " (" + e.stats.counted + " counted)</td>" +
            '<td><button class="btn btn-ghost btn-sm" data-trust="' + e.id + '" data-on="' + (!e.trusted) + '">' + (e.trusted ? "Yes · untrust" : "No · trust") + "</button></td>" +
            '<td><button class="btn btn-ghost btn-sm" data-founding="' + e.id + '" data-on="' + (!e.founding) + '">' + (e.founding ? "Yes · remove" : (e.founding_requested ? "Requested · grant" : "No · grant")) + "</button></td></tr>";
        }).join("") + "</tbody></table></div>" : '<p class="fine">No employers yet.</p>';
    });
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest && ev.target.closest("[data-approve],[data-approve-trust],[data-reject],[data-trust],[data-founding]");
    if (!b) return;
    b.disabled = true;
    var p;
    if (b.hasAttribute("data-approve")) p = api("/api/admin/jobs/" + b.getAttribute("data-approve") + "/approve", "POST", { trust: false });
    else if (b.hasAttribute("data-approve-trust")) p = api("/api/admin/jobs/" + b.getAttribute("data-approve-trust") + "/approve", "POST", { trust: true });
    else if (b.hasAttribute("data-reject")) { var id = b.getAttribute("data-reject"); p = api("/api/admin/jobs/" + id + "/reject", "POST", { reason: (document.getElementById("rr-" + id) || {}).value || "" }); }
    else if (b.hasAttribute("data-trust")) p = api("/api/admin/employers/" + b.getAttribute("data-trust") + "/trust", "POST", { on: b.getAttribute("data-on") === "true" });
    else p = api("/api/admin/employers/" + b.getAttribute("data-founding") + "/founding", "POST", { on: b.getAttribute("data-on") === "true" });
    p.then(function (r) { if (!r.ok) alert(r.message || "Failed."); loadJobs(); loadEmployers(); });
  });
  if (tok()) open();
})();
