import { getStore } from "@netlify/blobs";

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status,
  headers: {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
  },
});

export default async (request) => {
  if (request.method !== "GET") return json({ error: "Method not allowed." }, 405);
  const db = getStore("simplytv-shared");
  const { blobs } = await db.list({ prefix: "episodes/" });
  const rows = await Promise.all(blobs.map(({ key }) => db.get(key, { type: "json" })));
  const episodes = rows
    .filter((row) => row && typeof row === "object" && typeof row.videoUrl === "string")
    .sort((a, b) => String(b.created).localeCompare(String(a.created)));
  return json({ episodes: episodes.slice(0, 100) });
};
