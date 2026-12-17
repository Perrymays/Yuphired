(function () {
  var form = document.getElementById("gxForm");
  if (!form) return;
  var msg = form.querySelector("[data-msg]");
  var d = new Date(); var pad = function (n) { return (n < 10 ? "0" : "") + n; };
  form.sign_date.value = d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  function say(t) { msg.textContent = t; msg.classList.add("is-error"); msg.focus(); }
  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var f = form, picks = Array.prototype.map.call(f.querySelectorAll('input[name="commit"]:checked'), function (c) { return c.value; });
    if (!f.company.value.trim() || !f.contact_name.value.trim() || !f.title.value.trim() || !f.email.value.trim()) return say("Please fill in company, contact name, title and work email.");
    if (picks.length !== 4) return say("Please check all four commitments to take the Guarantee.");
    if (!f.signature.value.trim()) return say("Please type your full name as your signature.");
    if (f.signature.value.trim().toLowerCase().replace(/\s+/g, "") !== f.contact_name.value.trim().toLowerCase().replace(/\s+/g, "")) return say("Your typed signature must match the contact name.");
    if (!f.agree.checked) return say("Please confirm you are authorized to sign.");
    var btn = f.querySelector('button[type="submit"]'); btn.disabled = true; msg.textContent = "";
    fetch("/api/guarantee", {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ company: f.company.value, contact_name: f.contact_name.value, title: f.title.value, email: f.email.value,
        website: f.website.value, commitments: picks, signature: f.signature.value, sign_date: f.sign_date.value, agree: true })
    }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (res) {
        btn.disabled = false;
        if (!res.ok || !res.j.ok) return say(res.j.message || "Something went wrong. Please try again.");
        document.getElementById("gxFormCard").hidden = true;
        document.getElementById("gxDoneMsg").textContent = res.j.message || "Thank you.";
        document.getElementById("gxDone").hidden = false;
        document.getElementById("gxDone").scrollIntoView({ block: "start" });
      }).catch(function () { btn.disabled = false; say("Network problem. Please try again."); });
  });
})();
