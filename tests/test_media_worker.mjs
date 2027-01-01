import assert from "node:assert/strict";
import worker, { LiveCounter } from "../cloudflare/media/src/index.js";

const bytes = new TextEncoder().encode("0123456789");
const calls = [];
const mediaEnv = {
  B2_ENDPOINT: "s3.us-west-004.backblazeb2.com",
  B2_REGION: "us-west-004",
  B2_BUCKET: "simplytv-media",
  B2_ACCESS_KEY_ID: "test-key-id",
  B2_SECRET_ACCESS_KEY: "test-secret",
};

let forcedRangeMisses = 0;
const realFetch = globalThis.fetch;
globalThis.fetch = async (url, options = {}) => {
  calls.push({ url: String(url), method: options.method, headers: new Headers(options.headers) });
  const target = new URL(String(url));
  const headers = new Headers(options.headers);
  const range = headers.get("range");
  if (target.hostname !== "simplytv-media.s3.us-west-004.backblazeb2.com") {
    throw new Error(`Unexpected upstream host: ${target.hostname}`);
  }
  if (target.pathname !== "/episodes/test.webm") {
    return new Response("<Error><Code>NoSuchKey</Code></Error>", { status: 404, headers: { "content-type": "application/xml" } });
  }
  if (range && forcedRangeMisses > 0) {
    forcedRangeMisses -= 1;
    return new Response(bytes, { status: 200, headers: { "content-type": "video/webm", "content-length": String(bytes.length) } });
  }
  if (!range) {
    return new Response(bytes, {
      status: 200,
      headers: { "content-type": "video/webm", "content-length": String(bytes.length), etag: '"test-etag"' },
    });
  }
  const match = /^bytes=(\d+)-(\d+)$/.exec(range);
  const start = Number(match[1]);
  const requestedEnd = match[2] === "" ? bytes.length - 1 : Number(match[2]);
  if (start >= bytes.length || requestedEnd < start) {
    return new Response("<Error><Code>InvalidRange</Code></Error>", {
      status: 416,
      headers: { "content-type": "application/xml", "content-range": `bytes */${bytes.length}` },
    });
  }
  const end = Math.min(requestedEnd, bytes.length - 1);
  const slice = bytes.slice(start, end + 1);
  return new Response(slice, {
    status: 206,
    headers: {
      "content-type": "video/webm",
      "content-length": String(slice.length),
      "content-range": `bytes ${start}-${end}/${bytes.length}`,
      etag: '"test-etag"',
    },
  });
};

let response = await worker.fetch(new Request("https://media.test/media/episodes/test.webm"), mediaEnv);
assert.equal(response.status, 200);
assert.equal(response.headers.get("content-type"), "video/webm");
assert.equal(response.headers.get("accept-ranges"), "bytes");
assert.equal(response.headers.get("cache-control"), "public, max-age=31536000, immutable");
assert.equal(await response.text(), "0123456789");
let signed = calls.at(-1);
assert.equal(signed.method, "GET");
assert.equal(signed.headers.get("range"), null);
assert.match(signed.headers.get("authorization") || "", /^AWS4-HMAC-SHA256 Credential=test-key-id\/\d{8}\/us-west-004\/s3\/aws4_request/);
assert.ok(signed.headers.get("x-amz-date"));
assert.ok(signed.headers.get("x-amz-content-sha256"));

response = await worker.fetch(new Request("https://media.test/media/episodes/test.webm", {
  headers: { range: "bytes=2-5" },
}), mediaEnv);
assert.equal(response.status, 206);
assert.equal(response.headers.get("content-range"), "bytes 2-5/10");
assert.equal(response.headers.get("content-length"), "4");
assert.equal(await response.text(), "2345");
assert.equal(calls.at(-1).headers.get("range"), "bytes=2-5");

forcedRangeMisses = 1;
const beforeRetry = calls.length;
response = await worker.fetch(new Request("https://media.test/media/episodes/test.webm", {
  headers: { range: "bytes=2-5" },
}), mediaEnv);
assert.equal(response.status, 206);
assert.equal(await response.text(), "2345");
assert.equal(calls.length - beforeRetry, 2, "a Range response without Content-Range must be retried");

response = await worker.fetch(new Request("https://media.test/media/episodes/test.webm", { method: "HEAD" }), mediaEnv);
assert.equal(response.status, 200);
assert.equal(response.headers.get("content-length"), "10");
assert.equal(response.headers.get("content-type"), "video/webm");
assert.equal(response.headers.get("etag"), '"test-etag"');
assert.equal(response.headers.get("content-range"), null);
assert.equal(await response.text(), "");
signed = calls.at(-1);
assert.equal(signed.method, "GET", "HEAD is fetched as a signed ranged GET to avoid Cloudflare method rewriting");
assert.equal(signed.headers.get("range"), "bytes=0-0");

response = await worker.fetch(new Request("https://media.test/media/episodes/test.webm", {
  headers: { range: "bytes=30-40" },
}), mediaEnv);
assert.equal(response.status, 416);
assert.equal(response.headers.get("content-range"), "bytes */10");

response = await worker.fetch(new Request("https://media.test/media/episodes/missing.webm"), mediaEnv);
assert.equal(response.status, 404);
response = await worker.fetch(new Request("https://media.test/media/../secret"), mediaEnv);
assert.equal(response.status, 404);
response = await worker.fetch(new Request("https://media.test/other"), mediaEnv);
assert.equal(response.status, 404);
response = await worker.fetch(new Request("https://media.test/media/episodes/test.webm", { method: "POST" }), mediaEnv);
assert.equal(response.status, 405);
response = await worker.fetch(new Request("https://media.test/media/episodes/test.webm", { method: "OPTIONS" }), mediaEnv);
assert.equal(response.status, 204);
assert.equal(response.headers.get("access-control-allow-origin"), "*");

response = await worker.fetch(new Request("https://media.test/media/episodes/test.webm"), {});
assert.equal(response.status, 503);

let forwardedId = "";
const liveEnv = {
  LIVE_COUNTER_TOKEN: "worker-only-test-token",
  LIVE_COUNTER: {
    idFromName(name) { forwardedId = name; return { name }; },
    get(id) {
      assert.equal(id.name, "simplytv-live-viewers-v1");
      return { async fetch(req) {
        const body = await req.json();
        return new Response(JSON.stringify({ activeViewers: 7, received: body.sessionHash }), {
          headers: { "content-type": "application/json" },
        });
      } };
    },
  },
};
response = await worker.fetch(new Request("https://media.test/live", {
  method: "POST", headers: { authorization: "Bearer wrong", "content-type": "application/json" }, body: JSON.stringify({ sessionHash: "a".repeat(64) }),
}), liveEnv);
assert.equal(response.status, 401);
response = await worker.fetch(new Request("https://media.test/live", {
  method: "POST", headers: { authorization: "Bearer worker-only-test-token", "content-type": "application/json" }, body: JSON.stringify({ sessionHash: "bad" }),
}), liveEnv);
assert.equal(response.status, 400);
response = await worker.fetch(new Request("https://media.test/live", {
  method: "POST", headers: { authorization: "Bearer worker-only-test-token", "content-type": "application/json" }, body: JSON.stringify({ sessionHash: "a".repeat(64) }),
}), liveEnv);
assert.equal(response.status, 200);
assert.equal((await response.json()).activeViewers, 7);
assert.equal(forwardedId, "simplytv-live-viewers-v1");
globalThis.fetch = realFetch;

class FakeSql {
  constructor() { this.rows = new Map(); }
  exec(query, ...args) {
    if (query.indexOf("INSERT INTO active_sessions") === 0) {
      this.rows.set(args[0], args[1]);
      return { toArray() { return []; } };
    }
    if (query.indexOf("DELETE FROM active_sessions") === 0) {
      for (const [id, lastSeen] of this.rows) if (lastSeen < args[0]) this.rows.delete(id);
      return { toArray() { return []; } };
    }
    if (query.indexOf("SELECT COUNT(*)") === 0) {
      const count = [...this.rows.values()].filter((lastSeen) => lastSeen >= args[0]).length;
      return { toArray() { return [{ active_count: count }]; } };
    }
    return { toArray() { return []; } };
  }
}
const sql = new FakeSql();
const ctx = { storage: { sql }, blockConcurrencyWhile(fn) { return fn(); } };
const counter = new LiveCounter(ctx);
const originalNow = Date.now;
try {
  Date.now = () => 1000000;
  let countResponse = await counter.fetch(new Request("https://live-counter.internal/heartbeat", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ sessionHash: "1".repeat(64) }),
  }));
  assert.equal((await countResponse.json()).activeViewers, 1);
  countResponse = await counter.fetch(new Request("https://live-counter.internal/heartbeat", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ sessionHash: "1".repeat(64) }),
  }));
  assert.equal((await countResponse.json()).activeViewers, 1, "repeated heartbeat for one session must not double-count");
  countResponse = await counter.fetch(new Request("https://live-counter.internal/heartbeat", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ sessionHash: "2".repeat(64) }),
  }));
  assert.equal((await countResponse.json()).activeViewers, 2);
  Date.now = () => 1150000;
  countResponse = await counter.fetch(new Request("https://live-counter.internal/heartbeat", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ sessionHash: "3".repeat(64) }),
  }));
  assert.equal((await countResponse.json()).activeViewers, 3, "sessions exactly 150 seconds old remain inside the lease");
  Date.now = () => 1150001;
  countResponse = await counter.fetch(new Request("https://live-counter.internal/heartbeat", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ sessionHash: "4".repeat(64) }),
  }));
  assert.equal((await countResponse.json()).activeViewers, 2, "sessions older than 150 seconds must expire");
} finally { Date.now = originalNow; }

console.log("Cloudflare Worker mock tests passed: signed private B2 media ranges/CORS/HEAD, token-guarded live route, and 150-second anonymous viewer leases.");
