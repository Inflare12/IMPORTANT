const TOKEN_KEY = "rox-session-token";
const token = () => sessionStorage.getItem(TOKEN_KEY) || "";
const message = document.getElementById("message");
const authPanel = document.getElementById("auth-panel");
const dashboard = document.getElementById("dashboard");

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (token()) headers.Authorization = `Bearer ${token()}`;
  const response = await fetch(`/api/account/${path}`, { ...options, headers });
  let data = {};
  try { data = await response.json(); } catch {}
  if (!response.ok) throw new Error(data.error || "Request failed");
  return data;
}

function say(text) { message.textContent = text; }
function formData(form) { return Object.fromEntries(new FormData(form).entries()); }

async function loadDashboard() {
  if (!token()) return;
  try {
    const account = await api("v1/account");
    let subscription = { plan_id: account.entitlements?.plan || "free", status: account.entitlements?.status || "active" };
    let usage = { events: [] };
    try { subscription = await api("v1/subscription"); } catch (error) { say(`Account loaded. Billing is currently unavailable: ${error.message}`); }
    try { usage = await api("v1/usage"); } catch {}

    authPanel.hidden = true;
    dashboard.hidden = false;
    document.getElementById("plan").textContent = subscription.plan_id || account.entitlements?.plan || "free";
    document.getElementById("status").textContent = subscription.status || account.entitlements?.status || "active";
    document.getElementById("credits").textContent = Number(account.credits || 0).toLocaleString();
    document.getElementById("features").textContent = Object.entries(account.entitlements?.features || {}).filter(([,v]) => v).map(([k]) => k).join(" · ") || "Local-first features";
    const events = (usage.events || []).slice(0, 12);
    document.getElementById("usage").innerHTML = events.length
      ? `<ul>${events.map(e => `<li>${escapeHtml(e.model || "ROX")} · ${Number(e.input_tokens || 0)} in / ${Number(e.output_tokens || 0)} out · ${Number(e.estimated_cost || 0)} credits</li>`).join("")}</ul>`
      : "No usage recorded yet.";
    if (!message.textContent.startsWith("Account loaded.")) say("Account ready. Your subscription and credit balance are server-authoritative.");
  } catch (error) {
    sessionStorage.removeItem(TOKEN_KEY);
    authPanel.hidden = false;
    dashboard.hidden = true;
    say(error.message || "Please sign in again.");
  }
}

function escapeHtml(value) {
  return String(value).replace(/[&<>\"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
}

document.getElementById("login-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    const result = await api("v1/auth/login", { method: "POST", body: JSON.stringify(formData(event.currentTarget)) });
    sessionStorage.setItem(TOKEN_KEY, result.token);
    await loadDashboard();
  } catch (error) { say(error.message); }
});

document.getElementById("register-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    await api("v1/auth/register", { method: "POST", body: JSON.stringify(formData(event.currentTarget)) });
    say("Account created. Check your email, verify it, then sign in.");
  } catch (error) { say(error.message); }
});

document.getElementById("verify-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    await api("v1/auth/resend-verification", { method: "POST", body: JSON.stringify(formData(event.currentTarget)) });
    say("If that address has an unverified ROX account, a verification email has been sent.");
  } catch (error) { say(error.message); }
});

document.getElementById("reset-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    await api("v1/auth/request-password-reset", { method: "POST", body: JSON.stringify(formData(event.currentTarget)) });
    say("If that address exists, a password-reset email has been sent.");
  } catch (error) { say(error.message); }
});

for (const button of document.querySelectorAll("[data-plan]")) {
  button.addEventListener("click", async () => {
    try {
      const result = await api("v1/billing/change-plan", { method: "POST", body: JSON.stringify({ plan_id: button.dataset.plan }) });
      say(`Subscription changed to ${result.plan_id}. Stripe webhooks will synchronize entitlements.`);
      await loadDashboard();
    } catch (error) {
      if (error.message === "No active subscription found") {
        try {
          const result = await api("v1/billing/checkout", { method: "POST", body: JSON.stringify({ plan_id: button.dataset.plan }) });
          if (result.checkout_url) window.location.assign(result.checkout_url);
          return;
        } catch (checkoutError) { say(checkoutError.message); return; }
      }
      say(error.message);
    }
  });
}

document.getElementById("portal").addEventListener("click", async () => {
  try { const result = await api("v1/billing/portal", { method: "POST", body: "{}" }); if (result.portal_url) window.location.assign(result.portal_url); }
  catch (error) { say(error.message); }
});

document.getElementById("cancel").addEventListener("click", async () => {
  if (!confirm("Cancel the paid subscription at the end of the current billing period?")) return;
  try { await api("v1/billing/cancel", { method: "POST", body: JSON.stringify({ at_period_end: true }) }); say("Cancellation scheduled. Your paid access remains active until the billing period ends."); await loadDashboard(); }
  catch (error) { say(error.message); }
});

document.getElementById("logout").addEventListener("click", async () => {
  try { await api("v1/auth/logout", { method: "POST", body: "{}" }); } catch {}
  sessionStorage.removeItem(TOKEN_KEY); location.reload();
});

document.getElementById("delete-account").addEventListener("click", async () => {
  if (!confirm("Permanently delete your ROX account and stored server data?")) return;
  try { await api("v1/auth/delete", { method: "POST", body: "{}" }); sessionStorage.removeItem(TOKEN_KEY); location.assign("/"); }
  catch (error) { say(error.message); }
});

loadDashboard();
