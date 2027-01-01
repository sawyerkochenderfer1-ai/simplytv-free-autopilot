# SimplyTV Free Autopilot (staging)

This is an experimental staging copy for SimplyTV's January 1, 2027 launch target. It is deployed on Netlify at `https://simplytv-free-autopilot.netlify.app`, backed by a Cloudflare Worker for the live viewer counter and private Backblaze B2 video delivery, with a continuous GitHub Actions producer. The public source repository is `https://github.com/sawyerkochenderfer1-ai/simplytv-free-autopilot` (`main`). The original `/home/user/SimplyTV.html` remains unchanged; this project is the working copy.

## What is implemented

- `public/assets/simplytv-logo.png` is the supplied yellow-to-orange `SIMPLYtv` wordmark with the cream background removed and the artwork trimmed to a transparent RGBA PNG (642×215). It replaces the modern header's `S` brand-mark badge and is used in the modern header/footer and the Basic header. The modern theme no longer renders a `brand-mark` symbol.
- The modern view's hero is a **live channel**: `public/modern.html` loads the latest episodes, starts the newest one muted (the programs are silent captioned shorts), and automatically advances to the next program when each one ends. Newly published episodes join the rotation on the next refresh. The “Play preview” button plays the pilot and then resumes the live rotation.
- `public/index.html` is a table-layout Basic view targeting the iOS 6 / ES5-era compatibility notes on LegacyArena; it uses no CSS variables, grid, flexbox, web fonts, CDN assets, frameworks, or `fetch`. Its executable page code is ES5; a modern-syntax probe is compiled from a string inside `try/catch` so older parsers safely stay on Basic view. Supported modern browsers are redirected to `public/modern.html`; modern browsers also get a link back to Basic view. The Basic view shows the same rolling episode feed and remains a manual, tapped-to-play experience on old devices.
- The Basic view uses ES5 XMLHttpRequest for shared requests/episodes. Its request form also has a standard URL-encoded POST fallback for browsers with JavaScript disabled. Both views use the shared Netlify API instead of browser-local request storage. Submissions are public, HTML-escaped on display, and limited to five per IP hash per UTC day on a best-effort basis.
- The pilot includes a 640×360 H.264 Baseline MP4 for older Safari, with WebM retained for modern browsers. The renderer now creates both a 480p (854×480) VP9 WebM and a small 640×360 H.264 Baseline MP4 for each future episode; the 480p encode cuts file size and bandwidth while keeping the 16:9 picture and readable captions.
- Netlify Functions provide request submission/listing (including a URL-encoded no-JavaScript form path), episode listing, a privacy-preserving live-counter proxy, and a token-protected publish endpoint. Netlify Blobs stores shared request and episode metadata.
- A Cloudflare Worker serves finished videos from a private Backblaze B2 bucket over the S3-compatible API and supports byte ranges for browser playback; a SQLite-backed Durable Object tracks anonymous browser leases for the live count. Cloudflare R2 was not used because activating R2 requires a payment method; Backblaze B2's free tier requires no credit card and supports private buckets, with traffic from B2 to Cloudflare free under the Bandwidth Alliance.
- `scripts/daily_pipeline.py` is a **continuous producer**. Each cycle asks FreeAIKeyAPI's `free-ai` model for a short script, validates the requested line grammar, renders the Gray Room episode, verifies both encodings, uploads them to private B2, and publishes the metadata through Netlify. It then immediately starts the next cycle. Manual/one-shot runs are still available (`SIMPLYTV_MAX_EPISODES=1`, the default outside the scheduled workflow).
- `.github/workflows/continuous-episode.yml` replaces the old once-daily workflow. A cron every five minutes keeps one scheduled run pending in a concurrency group; the active run produces back-to-back for a 315-minute runtime budget inside a 350-minute job timeout, then exits and the pending run starts the next shift. The January 1, 2027 Central-time launch gate skips environment setup before launch. A failed cycle is retried with backoff; three consecutive failures exit the shift so the next scheduled run can retry from scratch. A manual two-episode publish test on January 1, 2027 UTC (December 31 Central) produced `The Last Light` (42.9s) in 143s, then immediately started and published `The Echo Chamber` (38.5s) 130s later, proving back-to-back cycles and live delivery. To keep GitHub from disabling scheduled workflows after 60 days without public-repository activity, the workflow also updates `.github/station-heartbeat` with a small monthly commit (it leaves the public site files untouched).
- **Rolling retention** keeps free-tier storage bounded during continuous operation: the publish Function keeps the newest 100 episode metadata records (override with Netlify `EPISODE_RETENTION`), and the pipeline deletes media beyond the newest 100 episodes (override with `SIMPLYTV_RETENTION_EPISODES`, default 100). New episode IDs start with the Central date and `HHMMSS`, so key order is chronological. Cleanup failures are logged as warnings and do not discard a published episode.
- `scripts/render_episode.py` stages Mara and Eli as the game's Human models in the Gray-walled Room, with motivated eyelines, camera changes, and burned-in captions. The pipeline outputs a silent 854×480 VP9 WebM plus a 640×360 H.264 Baseline MP4; it adds no prototype music. Captions/UI are laid out on a 960×540 canvas and downscaled to 480p. End cards now say `SIMPLYTV ORIGINAL` and `A NEW STORY, BACK-TO-BACK`.

## Free AI 35B launch-readiness test

Tested live on December 31, 2026 (Central) / January 1, 2027 UTC against `https://api.freeaikeyapi.com/v1`:

- `GET /models` returned `200` with model `free-ai` (`owned_by: freeaikeyapi.com`).
- Browser preflight `OPTIONS /chat/completions` returned `204` with `Access-Control-Allow-Origin: *`, `Access-Control-Allow-Methods: GET, POST, OPTIONS`, and `Access-Control-Allow-Headers` including `Content-Type`; the response also exposes the `X-RateLimit-*` and `Retry-After` headers. This matches the Script Lab browser code.
- A simple chat completion returned `READY` in about 1.8 seconds (`200`, `free-ai`).
- A full production prompt (SimplyTV system prompt plus the episode request, `max_tokens: 2400`, temperature 0.95) returned `200` in about 9.3 seconds with `finish_reason: stop`, 1,670 total tokens (1,365 prompt / 305 completion), and passed the pipeline's validation as a valid 8-line episode (`The Last Echo`, prop `lamp`).
- The provider's public FAQ lists per-IP limits of 1 request/second, 2 concurrent requests, and 10,000 requests or 10,000,000 tokens per day, with `503` when its 16 parallel slots are busy and `429` + `Retry-After` when a limit is exceeded. It has no paid tier or uptime guarantee and says prompts are processed by a third party. The pipeline retries `429`/`503` responses and invalid drafts, and the Script Lab has a 3-attempt retry and a local sample script fallback.

This confirms the endpoint works now for launch; it is a third-party free service, so availability can still change.

## Important limits / not yet done

- This is the **staging trial** leading to the January 1, 2027 Central-time launch target. Netlify, Cloudflare Workers/Durable Objects, GitHub Actions, and the private Backblaze B2 bucket are configured. A manual end-to-end run published `The Last Light` (2026-12-31) with both WebM and legacy MP4 encodings. Scheduled continuous shifts are gated until 00:00 Central on January 1, 2027; check the first few scheduled shifts and the Actions queue after launch. Free-tier suitability and all account-level quotas should be monitored.
- The continuous producer needs the B2 Application Key used by GitHub Actions to allow listing and deleting objects for retention cleanup (the key should be Read and Write, which includes list/delete; the Worker's separate key should stay Read Only). If cleanup cannot delete, the warning is logged but storage can grow past B2's free 10 GB.
- Continuous cadence is limited by FreeAI latency, software OpenGL rendering, and GitHub Actions runner availability; it is not a hard real-time guarantee. The staging test averaged about 2.2 minutes per 38–43s episode, or roughly 25–30 episodes per hour (episodes are shorter than the production cycle, so the live channel repeats its recent rotation when it catches up). A 315-minute shift yields roughly 130–140 episodes before handing off. GitHub cron events can be delayed or dropped under load. Three consecutive failed cycles exit the shift; the next scheduled run retries, and an outage of any dependency pauses production until it recovers.
- The model provider is a third party. Its no-key `free-ai` endpoint was verified for connectivity and one valid production draft, but availability, privacy terms, and long-run throughput are not guaranteed. Friday request titles/categories/ideas (not submitter names) are sent to that endpoint; avoid collecting or forwarding private information. The pipeline has retries but no local fallback script if the provider is down for an extended period.
- The site's request board and episodes feed are public as soon as they receive data. The storage bucket itself is private; the Worker is the only public path to videos. Direct Backblaze requests return 401.
- The renderer creates a finished playable video from the game scene; it is not a general AI-video model. AI writes dialogue, while the deterministic renderer maps the beats to supported camera setups, expressions, eyelines, and an optional single prop. It currently supports 6–12 lines, two speaking Humans (Mara/Eli), one Gray Room, silent captions, and no generated voice or soundtrack. The old-browser HTML/MP4 target has not yet been tested on physical iOS 6-era hardware.
- Friday production considers at most 20 of the newest 200 pending requests by default, within a prompt-size budget. It asks the model to weave in as many as practical and checks that at least one supplied request ID is claimed when requests exist; it cannot guarantee every request appears. Because the station now runs continuously, Friday can produce multiple request editions as requests remain pending.
- Public posts are immediately retrievable through the board and have no pre-moderation/admin UI. The honeypot and IP-hash limit are basic abuse controls, not a full moderation system.
- Existing browser pages poll on a one-minute interval (paused for hidden tabs); a fresh visit sees the server state on initial load. The live channel advances locally between refreshes; a network outage can prevent new episodes from appearing or airing.
- The live channel plays up to the newest 12 episodes from the shared feed and marks each played ID so it can rotate through the backlog; if there are no episodes it loops the pilot. Autoplay is muted and browsers that block autoplay show a “Press play” hint until the viewer starts playback.

## Free-tier goal (not a guarantee)

The intended target is zero out-of-pocket cost while each provider's current free quota is sufficient. The user selected a **public** repo, which exposes the complete copied Simply Sandbox source and assets as well as station code. Netlify, Cloudflare, GitHub, and the external model provider can change quotas, enforce limits, or pause service; verify current terms before launch.

- Rolling retention of 100 episodes keeps a few hundred MB in B2 (earlier 540p episodes were 3.2–5.8 MB WebM + 0.24–0.43 MB MP4; new 480p WebM encodes are smaller) and 100 small metadata records in Netlify Blobs, well inside B2's free 10 GB storage allowance; B2 Class A/B/C API calls are listed as free for pay-as-you-go accounts and traffic to Cloudflare is free under the Bandwidth Alliance, though legacy free-account daily API caps may still apply and should be monitored. Deleted episodes may remain at the Worker edge cache until evicted, but they are no longer in the newest feed.
- GitHub Actions standard runners are free for public repositories; each continuous shift is capped at a 315-minute runtime budget with a 350-minute job timeout, and the five-minute cron re-queues the next shift. Monitor Actions usage and policy changes.
- The live counter sends one heartbeat per browser per minute while its page is open. Cloudflare currently lists 100,000 Durable Object requests/day on Workers Free; roughly 69 sessions active continuously for a full day would use about 99,360 DO requests/day, before any other DO traffic. See [Cloudflare Durable Objects pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/) and monitor usage.
- FreeAIKeyAPI documents 1 request/second, 2 concurrent requests, and 10,000 requests or 10,000,000 tokens/day per IP; one production draft used about 1,670 tokens. At the observed 25–30 episodes/hour (about 50,000 tokens/hour even with occasional draft retries), token and request use are far below those daily allowances.

## Source repository

The public repository is already connected at `https://github.com/sawyerkochenderfer1-ai/simplytv-free-autopilot` on branch `main`. For a fresh clone or another account:

```bash
git init -b main
git add .
git commit -m "Prepare SimplyTV continuous station"
git remote add origin https://github.com/<your-account>/<your-repository>.git
git push -u origin main
```

Replace the angle-bracket values on your own machine. The `.gitignore` excludes `.env` and local build/cache files. Any public repo exposes the complete copied game source/assets as well as this website and automation code.

## Deploy outline (requires account access)

1. **Netlify static site + Functions**
   - Connect the repository at its root; publish directory is `public`; the included `netlify.toml` defines Functions and `/api/*` routes. For the current site, deploy with the Netlify CLI (`netlify deploy --prod`) or connect the repo.
   - Node is pinned by `.nvmrc` / `netlify.toml` to 22.19.0 for the current package engines. Netlify Functions normally follow the build Node version; if overriding the function runtime in Netlify, set `AWS_LAMBDA_JS_RUNTIME=nodejs22.x` in Netlify's UI/CLI/API (not in `netlify.toml`) and redeploy.
   - Add Netlify environment variables in the UI (never commit credentials):
     - `AUTOMATION_TOKEN`: a long random bearer token shared with GitHub Actions.
     - `RATE_LIMIT_SALT`: an independent random salt for hashed-IP request limiting.
     - `MEDIA_BASE_URL`: the HTTPS Worker origin plus `/media`, e.g. `https://simplytv-media.<your-subdomain>.workers.dev/media` (no trailing slash).
     - `LIVE_COUNTER_URL`: the HTTPS Worker origin only (no path), e.g. `https://simplytv-media.<your-subdomain>.workers.dev`.
     - `LIVE_COUNTER_TOKEN`: a long random bearer secret; set the same value as a Cloudflare Worker secret (never commit it).
     - `EPISODE_RETENTION` (optional, default `100`): number of newest episode metadata records kept; keep equal to the producer's `SIMPLYTV_RETENTION_EPISODES`.
   - Set `MEDIA_BASE_URL` and `LIVE_COUNTER_URL` from the deployed Worker URL in step 2. Netlify can be connected first, but its video/live APIs stay unavailable until these values and the Worker secret are configured.
   - The counter uses an HttpOnly, one-day random cookie; Netlify hashes it before sending a session token to the Worker. The Durable Object stores only that hash and last-seen time (no visitor IP, name, or user-agent). This describes the counter's own state; hosting providers may process ordinary connection metadata under their policies. A browser is counted as active for 150 seconds after its latest one-minute heartbeat.
   - Netlify Blobs is the draft shared store. Confirm your account's current storage/Function quotas and behavior before opening the board publicly.
2. **Cloudflare video delivery + Backblaze B2 private bucket**
   - Cloudflare R2 requires a payment method even on its free tier. This project uses a **private Backblaze B2 bucket** instead: B2's free tier includes 10 GB of storage and sign-up requires no credit card, and private buckets are allowed without payment history. B2's S3-compatible API is used for uploads, and the Cloudflare Worker signs read-only requests to the private bucket. B2-to-Cloudflare traffic is free under the Bandwidth Alliance.
   - Create a free Backblaze B2 account (no card required), then create a **Private** bucket named `simplytv-media` and note its region (e.g. `us-west-004`; S3 endpoint `https://s3.<region>.backblazeb2.com`).
   - Create two Application Keys scoped to `simplytv-media`: a **Read and Write** key for GitHub Actions uploads and retention deletes (it also needs list access), and a **Read Only** key for the Worker. Keep both key IDs and secrets out of the repository.
   - In `cloudflare/media/wrangler.jsonc`, set `B2_ENDPOINT` (e.g. `s3.us-west-004.backblazeb2.com`) and `B2_REGION` (e.g. `us-west-004`); `B2_BUCKET` defaults to `simplytv-media`.
   - From `cloudflare/media`, use Node 22.19+, run `npm ci`, `npx wrangler login`, then `npx wrangler deploy` to create the Worker and apply its SQLite Durable Object migration. After that first deploy, run `npx wrangler secret put LIVE_COUNTER_TOKEN`, `npx wrangler secret put B2_ACCESS_KEY_ID`, and `npx wrangler secret put B2_SECRET_ACCESS_KEY` (use the Read Only key for the Worker). Each secret write creates a new Worker version. Use the same `LIVE_COUNTER_TOKEN` in Netlify. Set Netlify `MEDIA_BASE_URL` to the resulting Worker URL plus `/media`, and `LIVE_COUNTER_URL` to the Worker origin only.
3. **GitHub Actions producer**
   - Add repository Actions secrets: `NETLIFY_SITE_URL` (site origin only), `AUTOMATION_TOKEN` (same value as Netlify), `R2_ENDPOINT_URL` (Backblaze S3 endpoint, e.g. `https://s3.us-west-004.backblazeb2.com`), `R2_BUCKET` (`simplytv-media`), `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` (the B2 Read and Write key), and `R2_MEDIA_BASE_URL` (same value as Netlify's `MEDIA_BASE_URL`). `R2_REGION` is optional for Backblaze endpoints because the pipeline infers `us-west-004`-style regions from the endpoint hostname.
   - Enable Actions. The `continuous-episode.yml` workflow is scheduled every five minutes; prelaunch runs skip after the January 1, 2027 Central-time launch gate. Once running, a shift produces back-to-back for 315 minutes inside a 350-minute job timeout and hands off to the pending scheduled shift. The workflow requests `contents: write` only so the monthly `.github/station-heartbeat` commit can keep GitHub's 60-day scheduled-workflow inactivity rule from disabling the station. Manual dispatch defaults to a safe one-episode dry run; set `run_before_launch` and `publish_episode` to opt in to a manual publish, and use `max_episodes=0` with `max_runtime_minutes=315` for a manual continuous shift.
   - The Python renderer runs on a GitHub-hosted Linux runner with an offscreen OpenGL context (`xvfb-run`). The first continuous shift after launch is the key end-to-end test.
4. **Before launch**
   - Test Netlify `GET /api/requests`, JSON and URL-encoded request submissions, public board rendering, `GET /api/episodes`, `POST /api/viewers` cookie/lease behavior, Worker `HEAD`/range and live-counter token behavior, the publish token, and a full dry-run that creates both video encodings. Try the Basic view on a physical old iPhone/iPad if one is available; a current browser syntax/codec check cannot guarantee iOS 6 hardware playback.
   - After launch, watch the first two continuous shifts and verify rolling retention once more than 100 episodes exist (older metadata and B2 objects should disappear while the newest feed and videos stay playable).

## Local checks

From the project root:

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m py_compile scripts/daily_pipeline.py scripts/render_episode.py
npm run test:api
npm run test:worker
```

`tzdata` is included in `requirements.txt` so `ZoneInfo("America/Chicago")` works on Windows as well as Linux. The API and Worker tests use in-memory Blobs, a mocked signed B2 upstream, and Durable Object SQL doubles; they verify handler logic but do not replace a live Netlify/Cloudflare/Backblaze integration test. A renderer smoke test needs a manifest JSON and the copied `simply_sandbox` source. It does not call the AI endpoint unless `scripts/daily_pipeline.py` is run. Do not set `SIMPLYTV_PUBLISH=true` locally unless you intend to upload and publish a public episode.
