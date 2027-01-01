import assert from "node:assert/strict";
import { createHash } from "node:crypto";

process.env.AUTOMATION_TOKEN = "test-only-secret";
process.env.MEDIA_BASE_URL = "https://simplytv-media.example.workers.dev/media";

const [{ default: requests }, { default: episodes }, { default: publish }, { default: viewers }] = await Promise.all([
  import("../netlify/functions/requests.mjs"),
  import("../netlify/functions/episodes.mjs"),
  import("../netlify/functions/publish.mjs"),
  import("../netlify/functions/viewers.mjs"),
]);

async function read(response) {
  return { status: response.status, body: await response.json() };
}
function postRequest(body, ip = "203.0.113.10") {
  return new Request("https://station.test/api/requests", {
    method: "POST",
    headers: { "content-type": "application/json", "x-nf-client-connection-ip": ip },
    body: JSON.stringify(body),
  });
}

const initial = await read(await requests(new Request("https://station.test/api/requests")));
assert.equal(initial.status, 200);
assert.deepEqual(initial.body.requests, []);

const honeypot = await read(await requests(postRequest({ website: "bot-filled" })));
assert.equal(honeypot.status, 201);
assert.equal(honeypot.body.ok, true);
assert.deepEqual((await read(await requests(new Request("https://station.test/api/requests")))).body.requests, []);

const shortIdea = await read(await requests(postRequest({ title: "Short", idea: "too short" }, "203.0.113.20")));
assert.equal(shortIdea.status, 400);

const submitted = await read(await requests(postRequest({
  title: "A Door That Remembers",
  type: "Short story",
  idea: "A quiet door remembers every person who has ever opened it.",
  length: "Under 3 minutes",
  name: "Test visitor",
})));
assert.equal(submitted.status, 201);
assert.ok(submitted.body.request.id);
assert.equal(submitted.body.request.name, "Test visitor");

const formBody = new URLSearchParams({
  title: "No-JavaScript fallback",
  type: "Short story",
  idea: "A paper boat carries an invitation across a quiet room.",
  length: "Under 3 minutes",
  name: "Legacy browser",
  website: "",
}).toString();
const legacyForm = await requests(new Request("https://station.test/api/requests", {
  method: "POST",
  headers: { "content-type": "application/x-www-form-urlencoded", accept: "text/html" },
  body: formBody,
}));
assert.equal(legacyForm.status, 303);
assert.equal(legacyForm.headers.get("location"), "/?legacy=1&submitted=1#requests");

for (let i = 0; i < 5; i++) {
  const response = await read(await requests(postRequest({
    title: `Limit test ${i}`,
    idea: "This is long enough to pass the minimum idea length check.",
  }, "203.0.113.30")));
  assert.equal(response.status, 201);
}
const blocked = await read(await requests(postRequest({
  title: "Limit test sixth",
  idea: "This is long enough to pass the minimum idea length check.",
}, "203.0.113.30")));
assert.equal(blocked.status, 429);

const unauthorized = await read(await publish(new Request("https://station.test/api/publish", {
  method: "POST", headers: { "content-type": "application/json" }, body: "{}",
})));
assert.equal(unauthorized.status, 401);

const invalidMedia = await read(await publish(new Request("https://station.test/api/publish", {
  method: "POST",
  headers: { authorization: "Bearer test-only-secret", "content-type": "application/json" },
  body: JSON.stringify({ id: "safe-id", title: "Unsafe host", script: "script", videoUrl: "https://elsewhere.test/file.webm" }),
})));
assert.equal(invalidMedia.status, 400);

const published = await read(await publish(new Request("https://station.test/api/publish", {
  method: "POST",
  headers: { authorization: "Bearer test-only-secret", "content-type": "application/json" },
  body: JSON.stringify({
    id: "2027-01-01-a1b2c3d4",
    title: "A Door That Remembers",
    logline: "A room shares its memory.",
    script: "(Mara) [curious; eyes on Eli] {MEDIUM CLOSE-UP} I know you.",
    videoUrl: "https://simplytv-media.example.workers.dev/media/episodes/2027-01-01/a1b2c3d4.webm",
    legacyVideoUrl: "https://simplytv-media.example.workers.dev/media/episodes/2027-01-01/a1b2c3d4.mp4",
    durationSeconds: 23,
    requestIds: [submitted.body.request.id],
  }),
})));
assert.equal(published.status, 201);
assert.equal(published.body.episode.requestEdition, true);

const episodeFeed = await read(await episodes(new Request("https://station.test/api/episodes")));
assert.equal(episodeFeed.status, 200);
assert.equal(episodeFeed.body.episodes.length, 1);
assert.equal(episodeFeed.body.episodes[0].title, "A Door That Remembers");
const pending = await read(await requests(new Request("https://station.test/api/requests?pending=1")));
assert.ok(!pending.body.requests.some((item) => item.id === submitted.body.request.id));

// Continuous production keeps a rolling window: publishing past the retention
// limit trims the oldest metadata entries so the feed and Blobs stay bounded.
for (let i = 0; i < 100; i++) {
  const id = `2027-01-02-${String(i).padStart(6, "0")}-abcdef`;
  const response = await read(await publish(new Request("https://station.test/api/publish", {
    method: "POST",
    headers: { authorization: "Bearer test-only-secret", "content-type": "application/json" },
    body: JSON.stringify({
      id,
      title: `Rolling episode ${i}`,
      logline: "A new story in the continuous rotation.",
      script: "(Mara) [curious; eyes on Eli] {MEDIUM CLOSE-UP} Another one, right away.",
      videoUrl: `https://simplytv-media.example.workers.dev/media/episodes/2027-01-02/${id}.webm`,
      legacyVideoUrl: `https://simplytv-media.example.workers.dev/media/episodes/2027-01-02/${id}.mp4`,
      durationSeconds: 23,
    }),
  })));
  assert.equal(response.status, 201);
}
const rolledFeed = await read(await episodes(new Request("https://station.test/api/episodes")));
assert.equal(rolledFeed.status, 200);
assert.equal(rolledFeed.body.episodes.length, 100);
assert.ok(!rolledFeed.body.episodes.some((item) => item.title === "A Door That Remembers"));
assert.ok(rolledFeed.body.episodes.some((item) => item.title === "Rolling episode 99"));

process.env.LIVE_COUNTER_URL = "https://simplytv-media.example.workers.dev";
process.env.LIVE_COUNTER_TOKEN = "live-counter-test-token";
const realFetch = globalThis.fetch;
const upstreamCalls = [];
globalThis.fetch = async (url, options) => {
  upstreamCalls.push({ url: String(url), options });
  return new Response(JSON.stringify({ activeViewers: 3, asOf: "2027-01-01T15:00:00.000Z", activeWindowSeconds: 150 }), {
    status: 200, headers: { "content-type": "application/json" },
  });
};
const firstResponse = await viewers(new Request("https://station.test/api/viewers", { method: "POST" }));
const firstHeartbeat = await read(firstResponse);
assert.equal(firstHeartbeat.status, 200);
assert.equal(firstHeartbeat.body.activeViewers, 3);
const cookieHeader = firstResponse.headers.get("set-cookie");
assert.ok(cookieHeader && cookieHeader.indexOf("HttpOnly") >= 0 && cookieHeader.indexOf("Secure") >= 0);
const cookiePair = cookieHeader.split(";")[0];
const secondResponse = await viewers(new Request("https://station.test/api/viewers", {
  method: "POST", headers: { cookie: cookiePair },
}));
const secondHeartbeat = await read(secondResponse);
assert.equal(secondHeartbeat.status, 200);
assert.equal(secondResponse.headers.get("set-cookie"), null);
assert.equal(upstreamCalls.length, 2);
assert.equal(upstreamCalls[0].options.headers.authorization, "Bearer live-counter-test-token");
const firstHash = JSON.parse(upstreamCalls[0].options.body).sessionHash;
const reusedHash = JSON.parse(upstreamCalls[1].options.body).sessionHash;
const cookieToken = cookiePair.split("=")[1];
assert.equal(firstHash, createHash("sha256").update(cookieToken).digest("hex"));
assert.notEqual(firstHash, cookieToken, "the raw browser cookie token must not be forwarded to the Worker");
assert.equal(reusedHash, firstHash);
globalThis.fetch = realFetch;

console.log("Netlify function mock tests passed: shared requests/forms, rate limit, publish auth/media validation, Friday marking, and anonymous viewer leases.");
