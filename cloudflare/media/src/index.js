import { AwsClient } from "aws4fetch";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
  "Access-Control-Allow-Headers": "Range, Content-Type",
  "Access-Control-Expose-Headers": "Accept-Ranges, Content-Length, Content-Range, ETag",
  "Cross-Origin-Resource-Policy": "cross-origin",
};
const LIVE_WINDOW_MS = 150000;
const RANGE_RETRY_ATTEMPTS = 3;

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function mediaConfig(env) {
  const endpoint = String(env.B2_ENDPOINT || "").trim().replace(/^https?:\/\//i, "").replace(/\/+$/, "");
  const region = String(env.B2_REGION || "").trim();
  const bucket = String(env.B2_BUCKET || "").trim();
  const accessKeyId = String(env.B2_ACCESS_KEY_ID || "").trim();
  const secretAccessKey = String(env.B2_SECRET_ACCESS_KEY || "").trim();
  if (!endpoint || !region || !bucket || !accessKeyId || !secretAccessKey) return null;
  return { endpoint, region, bucket, accessKeyId, secretAccessKey };
}

function mediaError(status, message) {
  return new Response(message, { status, headers: CORS });
}

// Cloudflare may rewrite HEAD to GET on outbound fetches, which breaks a HEAD signature.
// Every upstream request is therefore signed as a ranged GET; HEAD responses discard the body.
async function fetchFromB2(cfg, key, rangeHeader) {
  const client = new AwsClient({
    accessKeyId: cfg.accessKeyId,
    secretAccessKey: cfg.secretAccessKey,
    service: "s3",
    region: cfg.region,
  });
  const encodedKey = key.split("/").map(encodeURIComponent).join("/");
  const url = `https://${cfg.bucket}.${cfg.endpoint}/${encodedKey}`;
  const requestHeaders = new Headers();
  if (rangeHeader) requestHeaders.set("range", rangeHeader);
  const signed = await client.sign(url, { method: "GET", headers: requestHeaders });

  let attempts = RANGE_RETRY_ATTEMPTS;
  for (;;) {
    const controller = new AbortController();
    const response = await fetch(signed.url, {
      method: signed.method,
      headers: signed.headers,
      signal: controller.signal,
    });
    // Cloudflare occasionally ignores Range on the first outbound request. Retry until
    // Backblaze returns Content-Range so browsers still receive a proper 206 response.
    if (!rangeHeader || response.headers.has("content-range") || !response.ok || attempts <= 1) {
      return response;
    }
    attempts -= 1;
    controller.abort();
  }
}

async function cancelBody(response) {
  try { await response.body?.cancel(); } catch { /* The body may already be closed. */ }
}

function totalFromContentRange(value) {
  const match = /^bytes\s+(?:\d+-\d+|\*)\/(\d+)$/i.exec(String(value || "").trim());
  return match ? match[1] : null;
}

function mediaHeaders(upstream) {
  const headers = new Headers(CORS);
  for (const name of ["content-type", "content-length", "content-range", "etag", "last-modified"]) {
    const value = upstream.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  headers.set("cache-control", "public, max-age=31536000, immutable");
  headers.set("accept-ranges", "bytes");
  return headers;
}

async function handleMedia(request, url, env) {
  const cfg = mediaConfig(env);
  if (!cfg) return mediaError(503, "Media storage is not configured.");

  let key;
  try { key = decodeURIComponent(url.pathname.slice("/media/".length)); }
  catch { return mediaError(404, "Not found"); }
  if (!key || key.startsWith("/") || key.split("/").some((part) => part === "" || part === "." || part === "..")) {
    return mediaError(404, "Not found");
  }

  if (request.method === "HEAD") {
    const upstream = await fetchFromB2(cfg, key, "bytes=0-0");
    const headers = mediaHeaders(upstream);
    if (upstream.ok) {
      const total = totalFromContentRange(upstream.headers.get("content-range"));
      if (total) {
        headers.set("content-length", total);
      } else if (upstream.headers.has("content-range")) {
        headers.delete("content-length");
      }
      headers.delete("content-range");
      await cancelBody(upstream);
      return new Response(null, { status: 200, headers });
    }
    await cancelBody(upstream);
    if (upstream.status === 404) return mediaError(404, "Not found");
    return mediaError(upstream.status === 403 ? 502 : upstream.status, "Media origin error");
  }

  const rangeHeader = request.headers.get("range");
  const upstream = await fetchFromB2(cfg, key, rangeHeader);
  if (upstream.status === 404 || upstream.status === 403 || upstream.status === 401) {
    await cancelBody(upstream);
    return mediaError(upstream.status === 404 ? 404 : 502, upstream.status === 404 ? "Not found" : "Media origin error");
  }
  if (upstream.status === 416) {
    let contentRange = upstream.headers.get("content-range");
    await cancelBody(upstream);
    if (!totalFromContentRange(contentRange)) {
      const probe = await fetchFromB2(cfg, key, "bytes=0-0");
      const total = totalFromContentRange(probe.headers.get("content-range"));
      await cancelBody(probe);
      if (total) contentRange = `bytes */${total}`;
    }
    const headers = new Headers(CORS);
    if (contentRange) headers.set("content-range", contentRange);
    return new Response(null, { status: 416, headers });
  }
  if (upstream.status !== 200 && upstream.status !== 206) {
    await cancelBody(upstream);
    return mediaError(502, "Media origin error");
  }
  return new Response(upstream.body, { status: upstream.status, headers: mediaHeaders(upstream) });
}

async function handleLive(request, env) {
  if (request.method !== "POST") return json({ error: "Method not allowed." }, 405);
  const token = env.LIVE_COUNTER_TOKEN;
  if (!token) return json({ error: "Live counter is not configured." }, 503);
  if (request.headers.get("authorization") !== `Bearer ${token}`) return json({ error: "Unauthorized." }, 401);

  let input;
  try { input = await request.json(); }
  catch { return json({ error: "Send JSON." }, 400); }
  const sessionHash = String(input && input.sessionHash || "");
  if (!/^[0-9a-f]{64}$/i.test(sessionHash)) return json({ error: "Invalid anonymous session." }, 400);
  const id = env.LIVE_COUNTER.idFromName("simplytv-live-viewers-v1");
  const stub = env.LIVE_COUNTER.get(id);
  return stub.fetch(new Request("https://live-counter.internal/heartbeat", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ sessionHash }),
  }));
}

export class LiveCounter {
  constructor(ctx) {
    this.ctx = ctx;
    this.ready = ctx.blockConcurrencyWhile(async () => {
      ctx.storage.sql.exec(
        "CREATE TABLE IF NOT EXISTS active_sessions (session_hash TEXT PRIMARY KEY, last_seen_ms INTEGER NOT NULL)",
      );
      ctx.storage.sql.exec(
        "CREATE INDEX IF NOT EXISTS active_sessions_last_seen_idx ON active_sessions(last_seen_ms)",
      );
    });
  }

  async fetch(request) {
    await this.ready;
    if (request.method !== "POST") return json({ error: "Method not allowed." }, 405);
    let input;
    try { input = await request.json(); }
    catch { return json({ error: "Send JSON." }, 400); }
    const sessionHash = String(input && input.sessionHash || "");
    if (!/^[0-9a-f]{64}$/i.test(sessionHash)) return json({ error: "Invalid anonymous session." }, 400);

    const now = Date.now();
    this.ctx.storage.sql.exec(
      "INSERT INTO active_sessions (session_hash, last_seen_ms) VALUES (?, ?) " +
      "ON CONFLICT(session_hash) DO UPDATE SET last_seen_ms = excluded.last_seen_ms",
      sessionHash,
      now,
    );
    // Keep the table compact; the visible count uses a shorter 150-second lease.
    this.ctx.storage.sql.exec("DELETE FROM active_sessions WHERE last_seen_ms < ?", now - 600000);
    const result = this.ctx.storage.sql.exec(
      "SELECT COUNT(*) AS active_count FROM active_sessions WHERE last_seen_ms >= ?",
      now - LIVE_WINDOW_MS,
    ).toArray();
    const activeViewers = Number(result[0] && result[0].active_count || 0);
    return json({
      activeViewers,
      asOf: new Date(now).toISOString(),
      activeWindowSeconds: LIVE_WINDOW_MS / 1000,
    });
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/live") return handleLive(request, env);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
    if (!new Set(["GET", "HEAD"]).has(request.method)) return mediaError(405, "Method not allowed");
    if (!url.pathname.startsWith("/media/")) return mediaError(404, "Not found");
    return handleMedia(request, url, env);
  },
};
