import { getStore } from "@netlify/blobs";

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});
const EPISODE_RETENTION = Math.max(1, Number(process.env.EPISODE_RETENTION) || 100);

const clean = (value, max) => String(value ?? "")
  .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, "")
  .trim()
  .slice(0, max);

function validMediaUrl(value, base) {
  try {
    const root = new URL(base);
    const url = new URL(value);
    const rootPath = root.pathname.replace(/\/+$/, "");
    return url.protocol === "https:" && url.origin === root.origin
      && url.pathname.startsWith(`${rootPath}/`) && !url.search && !url.hash
      && !url.username && !url.password;
  } catch {
    return false;
  }
}

export default async (request) => {
  if (request.method !== "POST") return json({ error: "Method not allowed." }, 405);
  const secret = process.env.AUTOMATION_TOKEN;
  if (!secret) return json({ error: "Automation is not configured." }, 503);
  if (request.headers.get("authorization") !== `Bearer ${secret}`) {
    return json({ error: "Unauthorized." }, 401);
  }
  let input;
  try { input = await request.json(); }
  catch { return json({ error: "Send a JSON request." }, 400); }
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    return json({ error: "Send a JSON object." }, 400);
  }

  const id = clean(input.id, 100);
  const title = clean(input.title, 100);
  const logline = clean(input.logline, 320);
  const script = clean(input.script, 16000);
  const videoUrl = clean(input.videoUrl, 1000);
  const legacyVideoUrl = clean(input.legacyVideoUrl, 1000);
  const mediaBase = process.env.MEDIA_BASE_URL;
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/.test(id) || !title || !script
      || !mediaBase || !validMediaUrl(videoUrl, mediaBase) || !validMediaUrl(legacyVideoUrl, mediaBase)) {
    return json({ error: "Episode metadata is incomplete or a video URL is not from the configured HTTPS media host." }, 400);
  }
  const requestIds = Array.isArray(input.requestIds)
    ? [...new Set(input.requestIds.map((x) => clean(x, 80)).filter((x) => /^[0-9a-f-]{36}$/i.test(x)))].slice(0, 100)
    : [];
  const episode = {
    id,
    title,
    logline,
    script,
    videoUrl,
    legacyVideoUrl,
    created: new Date().toISOString(),
    durationSeconds: Math.max(1, Math.min(180, Number(input.durationSeconds) || 40)),
    format: "silent-captioned Human-model short",
    requestIds,
    requestEdition: requestIds.length > 0,
  };

  const db = getStore("simplytv-shared");
  await db.setJSON(`episodes/${id}`, episode);
  for (const requestId of requestIds) {
    const key = `requests/${requestId}`;
    const entry = await db.get(key, { type: "json" });
    if (entry && !entry.usedByEpisode) {
      await db.setJSON(key, { ...entry, usedByEpisode: id });
    }
  }
  // Continuous production rolls through many episodes; keep only the newest window
  // so Netlify Blobs stays small. Pipeline media retention uses the same limit.
  // New ids start with the Central date and HHMMSS, so sorted keys are chronological.
  const { blobs } = await db.list({ prefix: "episodes/" });
  if (blobs.length > EPISODE_RETENTION) {
    const keys = blobs.map(({ key }) => key).sort();
    const excess = keys.slice(0, keys.length - EPISODE_RETENTION);
    const keepKey = `episodes/${id}`;
    await Promise.all(excess.filter((key) => key !== keepKey).map((key) => db.delete(key)));
  }
  return json({ ok: true, episode }, 201);
};
