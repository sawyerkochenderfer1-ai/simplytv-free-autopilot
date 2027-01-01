import { randomUUID, createHash } from "node:crypto";
import { getStore } from "@netlify/blobs";

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status,
  headers: {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
  },
});
const clean = (value, max) => String(value ?? "")
  .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, "")
  .trim()
  .slice(0, max);
const store = () => getStore("simplytv-shared");

async function listRequests({ pendingOnly = false } = {}) {
  const db = store();
  const { blobs } = await db.list({ prefix: "requests/" });
  const rows = await Promise.all(blobs.map(({ key }) => db.get(key, { type: "json" })));
  return rows
    .filter(Boolean)
    .filter((row) => !pendingOnly || !row.usedByEpisode)
    .sort((a, b) => String(b.created).localeCompare(String(a.created)));
}

async function bestEffortRateLimit(request, db) {
  // Netlify supplies this at the edge. Store a salted hash, never the raw IP.
  const ip = request.headers.get("x-nf-client-connection-ip");
  if (!ip) return false;
  const salt = process.env.RATE_LIMIT_SALT || "simplytv-rate-limit";
  const digest = createHash("sha256").update(`${salt}:${ip}`).digest("hex").slice(0, 24);
  const day = new Date().toISOString().slice(0, 10);
  const key = `rate/${day}/${digest}`;
  const current = await db.get(key, { type: "json" });
  const count = Number(current?.count || 0);
  if (count >= 5) return true;
  // Best-effort only: concurrent posts can race without a transactional DB.
  await db.setJSON(key, { count: count + 1, updated: new Date().toISOString() });
  return false;
}

export default async (request) => {
  const db = store();
  if (request.method === "GET") {
    const url = new URL(request.url);
    const pendingOnly = url.searchParams.get("pending") === "1";
    const requests = await listRequests({ pendingOnly });
    return json({ requests: requests.slice(0, 200) });
  }
  if (request.method !== "POST") return json({ error: "Method not allowed." }, 405);

  let input;
  const contentType = request.headers.get("content-type") || "";
  const formSubmission = contentType.indexOf("application/x-www-form-urlencoded") === 0
    || contentType.indexOf("multipart/form-data") === 0;
  const acceptsHtml = /text\/html/i.test(request.headers.get("accept") || "");
  const formError = (message, status) => new Response(
    `<!doctype html><html><head><meta charset=\"utf-8\"><title>SimplyTV request</title></head><body style=\"font:16px Arial,sans-serif;margin:24px\"><h1>SimplyTV</h1><p>${message}</p><p><a href=\"/?legacy=1#requests\">Return to the request form</a></p></body></html>`,
    { status, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } },
  );
  const formSuccess = () => new Response(null, {
    status: 303,
    headers: { location: "/?legacy=1&submitted=1#requests", "cache-control": "no-store" },
  });
  try {
    if (contentType.indexOf("application/json") === 0) {
      input = await request.json();
    } else if (contentType.indexOf("application/x-www-form-urlencoded") === 0) {
      const params = new URLSearchParams(await request.text());
      input = {};
      for (const [key, value] of params.entries()) input[key] = value;
    } else if (contentType.indexOf("multipart/form-data") === 0) {
      const form = await request.formData();
      input = Object.fromEntries(form.entries());
    } else {
      return formSubmission && acceptsHtml
        ? formError("This browser sent an unsupported form format.", 400)
        : json({ error: "Send a JSON object or a standard web form." }, 400);
    }
  } catch {
    return formSubmission && acceptsHtml
      ? formError("The form data could not be read.", 400)
      : json({ error: "Send a valid JSON object or web form." }, 400);
  }
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    return formSubmission && acceptsHtml
      ? formError("The form data was incomplete.", 400)
      : json({ error: "Send a JSON object." }, 400);
  }

  // A hidden honeypot catches simple form-filling bots without friction.
  if (clean(input.website, 120)) return formSubmission && acceptsHtml ? formSuccess() : json({ ok: true }, 201);
  if (await bestEffortRateLimit(request, db)) {
    return formSubmission && acceptsHtml
      ? formError("Please wait until tomorrow before sending another idea.", 429)
      : json({ error: "Please wait until tomorrow before sending another idea." }, 429);
  }

  const title = clean(input.title, 70);
  const type = clean(input.type, 40) || "Other";
  const idea = clean(input.idea, 800);
  const length = clean(input.length, 50) || "Any length";
  const name = clean(input.name, 36) || "Anonymous";
  if (!title || idea.length < 12) {
    return formSubmission && acceptsHtml
      ? formError("Add a title and an idea of at least 12 characters.", 400)
      : json({ error: "Add a title and an idea of at least 12 characters." }, 400);
  }
  const entry = {
    id: randomUUID(), title, type, idea, length, name,
    created: new Date().toISOString(), usedByEpisode: null,
  };
  await db.setJSON(`requests/${entry.id}`, entry);
  return formSubmission && acceptsHtml ? formSuccess() : json({ ok: true, request: entry }, 201);
};
