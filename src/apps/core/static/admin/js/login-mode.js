(function () {
  "use strict";

  // Carry only the typed email across one mode switch in this tab, outside the URL.
  const key = "i2g_admin_login_email:" + document.currentScript.dataset.sessionKey;
  const email = document.getElementById("id_email");
  const link = document.querySelector("[data-login-mode-switch]");
  let savedEmail;
  try {
    savedEmail = sessionStorage.getItem(key);
    sessionStorage.removeItem(key);
  } catch {
    return;
  }
  if (!email || !link) return;

  if (savedEmail && !email.value) {
    email.value = savedEmail;
    if (email.validity.valid) document.getElementById("id_password")?.focus();
  }

  link.addEventListener("click", function (event) {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    try {
      if (email.value) sessionStorage.setItem(key, email.value);
    } catch {
      // The link still works if browser storage is unavailable.
    }
  });
})();
