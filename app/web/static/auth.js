/* Login / sign-up pages: password strength meter and requirement checklist (same rules as the server). */
(() => {
  const $ = s => document.querySelector(s);
  document.querySelectorAll(".sbtn.off").forEach(a => a.addEventListener("click", e => { e.preventDefault(); alert(a.title); }));
  const pw = $("#password"), list = $(".pwrules"), strength = $("#pwstrength"), btn = $("#signupbtn");
  if (!pw || !list) return;
  const rules = [p => p.length >= 10, p => /\p{Ll}/u.test(p), p => /\p{Lu}/u.test(p), p => /\d/.test(p), p => /[^\p{L}\p{N}\s]/u.test(p)];
  const labels = [[0, "Zu schwach", "s0"], [3, "Schwach", "s1"], [4, "Mittel", "s2"], [5, "Stark", "s3"], [6, "Sehr stark", "s4"]];
  const email = $("#email"), pw2 = $("#password2");
  const update = () => {
    const p = pw.value;
    const ok = rules.map(r => r(p));
    ok.forEach((v, i) => { const li = list.querySelector(`[data-rule="${i}"]`); if (li) li.classList.toggle("met", v); });
    const met = ok.filter(Boolean).length;
    const score = met + (p.length >= 14 ? 1 : 0);   // 0..6
    const [, text, cls] = labels.filter(([min]) => score >= min).pop();
    strength.textContent = p ? "— " + text : ""; strength.className = "pwstrength " + cls;
    const emailOk = !email || /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.value.trim());
    const same = !pw2 || pw2.value === p;
    if (pw2) pw2.setCustomValidity(same ? "" : "Die Passwörter stimmen nicht überein");
    btn.disabled = !(ok.every(Boolean) && emailOk && (!pw2 || pw2.value.length > 0));
  };
  [pw, email, pw2].forEach(el => el && el.addEventListener("input", update));
  update();
})();
