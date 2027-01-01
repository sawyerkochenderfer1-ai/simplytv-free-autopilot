# SimplyTV Free Autopilot (staging)

This is an experimental staging copy for SimplyTV's January 1, 2027 launch target. The staging site is deployed on Netlify at `https://simplytv-free-autopilot.netlify.app` with a Cloudflare Worker for the live viewer counter and video delivery. The original `/home/user/SimplyTV.html` remains unchanged; this project is the working copy.

## What is implemented

- `public/index.html` is a table-layout Basic view targeting the iOS 6 / ES5-era compatibility notes on LegacyArena; it uses no CSS variables, grid, flexbox, web fonts, CDN assets, frameworks, or `fetch`. Its executable page code is ES5; a modern-syntax probe is compiled from a string inside `try/catch` so older parsers safely stay on Basic view. Supported modern browsers are redirected to `public/modern.html`; modern browsers also get a link back to Basic view.
- The Basic view uses ES5 XMLHttpRequest for shared requests/episodes. Its request form also has a standard URL-encoded POST fallback for browsers with JavaScript disabled. Both views use the shared Netlify API instead of browser-local request storage. Submissions are public, HTML-escaped on display, and limited to five per IP hash per UTC day on a best-effort basis.
- The pilot includes a 640×360 H.264 Baseline MP4 for older Safari, with WebM retained for modern browsers. The renderer now creates both a high-resolution WebM and a small H.264 Baseline MP4 for each future episode.
- Netlify Functions provide request submission/listing (including a URL-encoded no-JavaScript form path), episode listing, a privacy-preserving live-counter proxy, and a token-protected publish endpoint. Netlify Blobs stores shared request and episode metadata.
- A Cloudflare Worker serves finished videos from a private Backblaze B2 bucket over the S3-compatible API and supports byte ranges for browser playback; a SQLite-backed Durable Object tracks anonymous browser leases for the live count. Cloudflare R2 was not used because activating R2 requires a payment method; Backblaze B2's free tier requires no credit card and supports private buckets, with traffic from B2 to Cloudflare free under the Bandwidth Alliance.
- A GitHub Actions workflow is scheduled for one daily production run. It has a January 1, 2027 Central-time launch gate and safe manual-run defaults.
- `scripts/daily_pipeline.py` asks the configured text-model endpoint for a short script, validates the requested line grammar, invokes the renderer, verifies the video, then (when publishing is enabled) uploads it to S3-compatible object storage (Backblaze B2; `R2_*` environment names are kept for compatibility) and publishes the episode metadata through Netlify.
- `scripts/render_episode.py` stages Mara and Eli as the game's Human models in the Gray-walled Room, with motivated eyelines, camera changes, and burned-in captions. The pipeline outputs silent VP9 WebM plus 640×360 H.264 Baseline MP4; it adds no prototype music.

## Important limits / not yet done

- This is the **staging trial** leading to the January 1, 2027 Central-time launch target. Netlify, Cloudflare Workers/Durable Objects, GitHub Actions, and a private Backblaze B2 bucket are configured, and a manual end-to-end run generated, rendered, uploaded, and published `The Last Light` (2026-12-31) with both WebM and legacy MP4 encodings. The first automatic scheduled run at 15:10 UTC (9:10 a.m. Central) on January 1 has not happened yet; check its result. Free-tier suitability and all account-level quotas should be monitored.
- The site's request board and episodes feed are public as soon as they receive data. The storage bucket itself is private; the Worker is the only public path to videos. Direct Backblaze requests return 401.
- The model provider is a third party. Its no-key `free-ai` endpoint has not been independently verified for availability, privacy terms, or dependable daily use. Friday request titles/categories/ideas (not submitter names) are sent to that endpoint. Avoid collecting or forwarding private information.
- The renderer creates a finished playable video from the game scene; it is not a general AI-video model. AI writes dialogue, while the deterministic renderer maps the beats to supported camera setups, expressions, eyelines, and an optional single prop. It currently supports 6–12 lines, two speaking Humans (Mara/Eli), one Gray Room, silent captions, and no generated voice or soundtrack. The old-browser HTML/MP4 target has not yet been tested on physical iOS 6-era hardware.
- Friday production considers at most 20 of the newest 200 pending requests by default, within a prompt-size budget. It asks the model to weave in as many as practical and checks that at least one supplied request ID is claimed when requests exist; it cannot guarantee every request appears.
- Public posts are immediately retrievable through the board and have no pre-moderation/admin UI. The honeypot and IP-hash limit are basic abuse controls, not a full moderation system.
- Existing browser pages poll on a one-minute interval (paused for hidden tabs); a fresh visit sees the server state on initial load. A network outage can prevent an update or airing.

## Free-tier goal (not a guarantee)

The intended target is zero out-of-pocket cost while each provider's current free quota is sufficient. The user selected a **public** repo, which exposes the complete copied Simply Sandbox source and assets as well as station code. Netlify, Cloudflare, GitHub, and the external model provider can change quotas, enforce limits, or pause service; verify current terms before launch. The live counter sends one heartbeat per browser per minute while its page is open. Cloudflare currently lists 100,000 Durable Object requests/day on Workers Free; roughly 69 sessions active continuously for a full day would use about 99,360 DO requests/day, before any other DO traffic. See [Cloudflare Durable Objects pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/) and monitor usage.

## Publish the source to GitHub (manual step)

This session cannot create a GitHub remote. After downloading and extracting `SimplyTV_Free_Autopilot_Staging.zip`, create an empty **public** GitHub repository, then from the extracted project directory run:

```bash
git init -b main
git add .
git commit -m "Prepare SimplyTV shared station and daily renderer"
git remote add origin https://github.com/<your-account>/<your-repository>.git
git push -u origin main
```

Replace the angle-bracket values on your own machine. The `.gitignore` excludes `.env` and local build/cache files. A public repo exposes the complete copied game source/assets as well as this website and automation code.

## Deploy outline (requires account access)

1. **Netlify static site + Functions**
   - Connect the repository at its root; publish directory is `public`; the included `netlify.toml` defines Functions and `/api/*` routes.
   - Node is pinned by `.nvmrc` / `netlify.toml` to 22.19.0 for the current package engines. Netlify Functions normally follow the build Node version; if overriding the function runtime in Netlify, set `AWS_LAMBDA_JS_RUNTIME=nodejs22.x` in Netlify's UI/CLI/API (not in `netlify.toml`) and redeploy.
   - Add Netlify environment variables in the UI (never commit credentials):
     - `AUTOMATION_TOKEN`: a long random bearer token shared with GitHub Actions.
     - `RATE_LIMIT_SALT`: an independent random salt for hashed-IP request limiting.
     - `MEDIA_BASE_URL`: the HTTPS Worker origin plus `/media`, e.g. `https://simplytv-media.<your-subdomain>.workers.dev/media` (no trailing slash).
     - `LIVE_COUNTER_URL`: the HTTPS Worker origin only (no path), e.g. `https://simplytv-media.<your-subdomain>.workers.dev`.
     - `LIVE_COUNTER_TOKEN`: a long random bearer secret; set the same value as a Cloudflare Worker secret (never commit it).
   - Set `MEDIA_BASE_URL` and `LIVE_COUNTER_URL` from the deployed Worker URL in step 2. Netlify can be connected first, but its video/live APIs stay unavailable until these values and the Worker secret are configured.
   - The counter uses an HttpOnly, one-day random cookie; Netlify hashes it before sending a session token to the Worker. The Durable Object stores only that hash and last-seen time (no visitor IP, name, or user-agent). This describes the counter's own state; hosting providers may process ordinary connection metadata under their policies. A browser is counted as active for 150 seconds after its latest one-minute heartbeat.
   - Netlify Blobs is the draft shared store. Confirm your account's current storage/Function quotas and behavior before opening the board publicly.
2. **Cloudflare video delivery + Backblaze B2 private bucket**
   - Cloudflare R2 requires a payment method even on its free tier. This project uses a **private Backblaze B2 bucket** instead: B2's free tier includes 10 GB of storage and sign-up requires no credit card, and private buckets are allowed without payment history. B2's S3-compatible API is used for uploads, and the Cloudflare Worker signs read-only requests to the private bucket. B2-to-Cloudflare traffic is free under the Bandwidth Alliance.
   - Create a free Backblaze B2 account (no card required), then create a **Private** bucket named `simplytv-media` and note its region (e.g. `us-west-004`; S3 endpoint `https://s3.<region>.backblazeb2.com`).
   - Create two Application Keys scoped to `simplytv-media`: a **Read and Write** key for GitHub Actions uploads and a **Read Only** key for the Worker. Keep both key IDs and secrets out of the repository.
   - In `cloudflare/media/wrangler.jsonc`, set `B2_ENDPOINT` (e.g. `s3.us-west-004.backblazeb2.com`) and `B2_REGION` (e.g. `us-west-004`); `B2_BUCKET` defaults to `simplytv-media`.
   - From `cloudflare/media`, use Node 22.19+, run `npm ci`, `npx wrangler login`, then `npx wrangler deploy` to create the Worker and apply its SQLite Durable Object migration. After that first deploy, run `npx wrangler secret put LIVE_COUNTER_TOKEN`, `npx wrangler secret put B2_ACCESS_KEY_ID`, and `npx wrangler secret put B2_SECRET_ACCESS_KEY` (use the Read Only key for the Worker). Each secret write creates a new Worker version. Use the same `LIVE_COUNTER_TOKEN` in Netlify. Set Netlify `MEDIA_BASE_URL` to the resulting Worker URL plus `/media`, and `LIVE_COUNTER_URL` to the Worker origin only.
3. **GitHub Actions producer**
   - Add repository Actions secrets: `NETLIFY_SITE_URL` (site origin only), `AUTOMATION_TOKEN` (same value as Netlify), `R2_ENDPOINT_URL` (Backblaze S3 endpoint, e.g. `https://s3.us-west-004.backblazeb2.com`), `R2_BUCKET` (`simplytv-media`), `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` (the B2 Read and Write key), and `R2_MEDIA_BASE_URL` (same value as Netlify's `MEDIA_BASE_URL`). `R2_REGION` is optional for Backblaze endpoints because the pipeline infers `us-west-004`-style regions from the endpoint hostname.
   - Enable Actions. The cron is 15:10 UTC daily (9:10 a.m. Central Standard Time / 10:10 a.m. Central Daylight Time); scheduled jobs can run late. It will exit without producing before January 1, 2027 Central time. Manual dispatch defaults to a dry run and no Friday requests; publishing a manual run requires explicitly opting in.
   - The Python renderer runs on a GitHub-hosted Linux runner with an offscreen OpenGL context. The first real Actions run is still an essential compatibility test.
4. **Before launch**
   - Test Netlify `GET /api/requests`, JSON and URL-encoded request submissions, public board rendering, `GET /api/episodes`, `POST /api/viewers` cookie/lease behavior, Worker `HEAD`/range and live-counter token behavior, the publish token, and a full dry-run that creates both video encodings. Try the Basic view on a physical old iPhone/iPad if one is available; a current browser syntax/codec check cannot guarantee iOS 6 hardware playback.

## Local checks

From the project root:

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m py_compile scripts/daily_pipeline.py scripts/render_episode.py
npm run test:api
npm run test:worker
```

The API and Worker tests use in-memory Blobs, a mocked signed B2 upstream, and Durable Object SQL doubles; they verify handler logic but do not replace a live Netlify/Cloudflare/Backblaze integration test. A renderer smoke test needs a manifest JSON and the copied `simply_sandbox` source. It does not call the AI endpoint unless `scripts/daily_pipeline.py` is run. Do not set `SIMPLYTV_PUBLISH=true` locally unless you intend to upload and publish a public episode.
