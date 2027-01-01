import { createHash, randomBytes } from "node:crypto";

const json = (body, status = 200, extraHeaders = {}) => new Response(JSON.stringify(body), {
  status,
  headers: {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
    ...extraHeaders,
  },
});
const COOKIE_NAME = "simplytv_live";
const COOKIE_RE = new RegExp(`(?:^|;\\s*)${COOKIE_NAME}=([0-9a-f]{64})(?:;|$)`, "i");

export default async (request) => {
  if (request.method !== "POST") return json({ error: "Method not allowed." }, 405);
  const workerUrl = process.env.LIVE_COUNTER_URL;
  const token = process.env.LIVE_COUNTER_TOKEN;
  if (!workerUrl || !token) return json({ error: "Live count is not configured." }, 503);

  let origin;
  try {
    origin = new URL(workerUrl);
    if (origin.protocol !== "https:") return json({ error: "Live count endpoint must use HTTPS." }, 503);
  } catch {
    return json({ error: "Live count endpoint is invalid." }, 503);
  }

  const cookieHeader = request.headers.get("cookie") || "";
  const match = COOKIE_RE.exec(cookieHeader);
  const hasCookie = Boolean(match);
  const sessionToken = hasCookie ? match[1].toLowerCase() : randomBytes(32).toString("hex");
  const sessionHash = createHash("sha256").update(sessionToken).digest("hex");

  try {
    const upstream = await fetch(new URL("/live", origin), {
      method: "POST",
      headers: {
        "content-type": "application/json",
        authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ sessionHash }),
      signal: AbortSignal.timeout(10000),
    });
    let data;
    try { data = await upstream.json(); }
    catch { return json({ error: "Live count service returned an unreadable response." }, 502); }
    if (!upstream.ok) return json({ error: data.error || "Live count service is unavailable." }, 502);

    const headers = hasCookie ? {} : {
      "set-cookie": `${COOKIE_NAME}=${sessionToken}; Path=/; Max-Age=86400; HttpOnly; Secure; SameSite=Lax`,
    };
    return json({
      activeViewers: Math.max(0, Number(data.activeViewers) || 0),
      asOf: String(data.asOf || new Date().toISOString()),
      activeWindowSeconds: Math.max(30, Math.min(600, Number(data.activeWindowSeconds) || 150)),
    }, 200, headers);
  } catch (error) {
    return json({ error: "Live count service is temporarily unreachable." }, 502);
  }
};
