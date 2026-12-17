(function () {
  var form = document.getElementById("optinForm");
  if (!form) return;
  var msg = form.querySelector("[data-msg]");
  var btn = form.querySelector('button[type="submit"]');
  function say(t, ok) {
    msg.textContent = t;
    msg.classList.toggle("is-error", !ok);
    msg.classList.toggle("is-ok", !!ok);
  }
  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var email = form.email.value.trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(email)) { say("Please enter a valid email address.", false); msg.focus(); form.email.focus(); return; }
    if (!form.consent.checked) { say("Please tick the box to say it's OK to email you. We only write to people who opt in.", false); msg.focus(); return; }
    btn.disabled = true; say("", false); msg.classList.remove("is-error");
    fetch("/api/employer-updates", {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: email, name: form.name.value, company: form.company.value, consent: true,
        source: form.getAttribute("data-source") || "", hp: form.hp.value })
    }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (res) {
        btn.disabled = false;
        if (!res.ok || !res.j.ok) { say(res.j.message || "Something went wrong. Please try again.", false); msg.focus(); return; }
        say(res.j.message || "Thanks! You're on the list.", true);
        form.reset(); msg.focus();
      }).catch(function () { btn.disabled = false; say("Network problem. Please try again.", false); msg.focus(); });
  });
})();
