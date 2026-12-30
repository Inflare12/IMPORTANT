export default async function handler(req, res) {
  const upstream = String(process.env.ROX_AUTH_API_URL || "").replace(/\/$/, "");
  if (!upstream) return res.status(503).json({ error: "account_api_not_configured" });

  const path = Array.isArray(req.query.path) ? req.query.path.join("/") : String(req.query.path || "");
  if (!path.startsWith("v1/")) return res.status(404).json({ error: "not_found" });

  // Stripe signatures require the exact raw request body. This JSON proxy parses/re-serializes
  // bodies, so webhooks must be configured directly against the ROX API service instead.
  if (path === "v1/billing/webhook") return res.status(404).json({ error: "not_found" });

  const headers = { "Content-Type": "application/json", Accept: "application/json" };
  if (req.headers.authorization) headers.Authorization = req.headers.authorization;
  if (req.headers["x-request-id"]) headers["X-Request-ID"] = req.headers["x-request-id"];

  const init = { method: req.method, headers };
  if (!["GET", "HEAD", "OPTIONS"].includes(req.method)) init.body = JSON.stringify(req.body || {});

  try {
    const response = await fetch(`${upstream}/${path}`, init);
    const text = await response.text();
    res.status(response.status);
    res.setHeader("Content-Type", response.headers.get("content-type") || "application/json");
    res.setHeader("Cache-Control", "no-store");
    return res.send(text);
  } catch {
    return res.status(502).json({ error: "account_api_unreachable" });
  }
}
