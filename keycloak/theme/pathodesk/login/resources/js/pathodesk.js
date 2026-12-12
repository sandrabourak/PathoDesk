document.addEventListener("DOMContentLoaded", () => {
  const brand = document.getElementById("pd-auth-brand");
  const header = document.getElementById("kc-header-wrapper");
  if (brand && header) header.replaceChildren(brand.content.cloneNode(true));

  const footer = document.querySelector(".pd-auth-footer");
  const card = document.querySelector(".pf-v5-c-login__main");
  if (footer && card) {
    footer.parentElement.hidden = true;
    card.after(footer);
  }

  const title = document.getElementById("kc-page-title");
  const passwordForm = document.getElementById("kc-form-login");
  const passwordHelp = document.getElementById("pd-auth-password-help");
  if (title && passwordForm && passwordHelp) {
    const [intro, guidance] = passwordHelp.content.cloneNode(true).children;
    title.after(intro);
    passwordForm.after(guidance);
  }

  const otp = document.getElementById("otp");
  const otpHelp = document.getElementById("pd-auth-otp-help");
  const otpForm = document.getElementById("kc-otp-login-form");
  if (title && otp && otpHelp && otpForm) {
    const [heading, instructions, verify] = otpHelp.content.cloneNode(true).children;
    title.textContent = heading.textContent;
    title.after(instructions);
    otp.inputMode = "numeric";
    const descriptions = (otp.getAttribute("aria-describedby") ?? "").split(/\s+/).filter(Boolean);
    otp.setAttribute("aria-describedby", [...descriptions, instructions.id].join(" "));
    const submit = otpForm.querySelector("[type=submit]");
    if (submit instanceof HTMLInputElement) submit.value = verify.textContent;
    else if (submit) submit.textContent = verify.textContent;

    const restart = document.getElementById("reset-login");
    if (restart?.getAttribute("aria-label")) {
      restart.className = "pd-auth-restart";
      restart.textContent = restart.getAttribute("aria-label");
      otpForm.after(restart);
    }
  }

  for (const notice of document.querySelectorAll(".pf-v5-c-alert, .pf-v5-c-helper-text__item.pf-m-error")) {
    if (!notice.hasAttribute("role")) {
      notice.setAttribute("role", notice.matches(".pf-m-danger, .pf-m-error") ? "alert" : "status");
    }
  }
});
