# autoglance — Architecture

Status: proposal, v1 · 2026-12-05
Source of truth for *what* we build: [product-vision.md](product-vision.md). This doc covers *how*.

## Decisions so far

| Decision | Choice |
|---|---|
| Compute platform | **Modal** for everything that computes, plus job state and progress streaming |
| Everything else | Cloudflare (web app, edge, relational DB, public file CDN) |
| Language model | **DeepSeek V4.1 Flash, self-hosted on Modal**. No third-party LLM APIs |
| Page representation | An extracted **page tree**. The model sees a compact tree and rewrites only the nodes that need it |
| Attention | A dedicated **visual eye-attention model** (fixation maps and scanpaths) on Modal GPUs. Not an LLM guess |

## Principles

1. **Modal runs everything that computes:** capture, models, the crowd simulation, rewriting, rendering, orchestration, job state and the live progress stream.
2. **Cloudflare handles the rest:** web app, domain/TLS/WAF, Turnstile, rate limits, D1 for relational data, and R2 + CDN for public files.
3. **The wait is the explanation.** Each animation step in the UI starts only when the matching pipeline stage sends its event. Target: about 90 s end to end.
4. **The eyes and the mind are separate models.** The eye-attention model decides *where people look*. DeepSeek decides *what a given person thinks and does* about what they saw. Neither is asked to do the other's job.
5. **Small edits, not regeneration.** The model rewrites selected nodes of the page tree. The page keeps the customer's brand by construction.
6. **Third-party HTML is hostile.** It loads only in Modal Sandboxes and is shown only on a separate sandboxed preview domain.
7. **Each piece of state has one owner.** Everything else derives from it or caches it by content hash. See [State ownership](#state-ownership).

## State ownership

| State | Owner (only writer) | Everyone else |
|---|---|---|
| A job's progress | The **event log**: `modal.Dict` entries `(job_id, seq) → JobEvent`, appended only by that job's `pipeline` call | The gateway reads it for SSE. Status is the last event, never a separate field |
| A finished analysis | `report.json` in R2: the folded event log, written once by `pipeline` as its last act, then immutable | Share links, history, reloads after the log expires |
| Who ran which analysis | D1 `analyses(id, user_id, url, url_hash, created_at)`, written once by the `api` Worker | Holds no status, so it never needs a webhook to stay correct |
| Which ops the user keeps | D1 `selections(analysis_id, op_ids)`, written by the `api` Worker | Render and score read it as input |
| Rendered and scored variants | R2 at `variants/{snapshot_hash}/{hash(sorted op_ids)}/`, written by `render` and `score` | A pure function of its key, so a retry or a second click rewrites the same bytes |
| Analysis cache | `modal.Dict` `url_hash → analysis_id`, 24 h | Personas, seeds and artifacts live under that analysis. There is no second per-URL persona cache |

Two consequences:
- **Reconnect is replay.** The browser sends `Last-Event-ID`, and the gateway resends from that `seq`. A `modal.Queue` can't do this because `get` removes the item, so a reload or a second tab would lose the skeleton and the hero. Live progress has one reader path: browser → `api` Worker → gateway.
- **Results describe exactly one op set.** The `results` event and `report.json` carry the `op_ids` they were scored on. Accept or discard re-renders at once (no LLM) and marks the numbers as describing the full set. "Re-score" runs one re-visit pass on the kept set, about 20–30 s, and stores it under that set's variant key. We never show numbers for one page beside a different page.

## System overview

```
                    ┌──────────────────────── Cloudflare ────────────────────────┐
 Browser ──HTTPS──▶ │ Worker "web"     static assets: React SPA, fonts            │
   │                │ Worker "api"     Turnstile, rate limit, session, D1, HMAC   │
   │                │ D1               users·analyses·selections·shares·outcomes  │
   │◀──── CDN ───── │ R2 "artifacts"   screenshots, heat maps, tree, report       │
   │                │ Worker "preview" separate domain, sandboxed page iframes    │
   │                └───────────────┬───────────────────────────▲────────────────┘
                                    │ POST /jobs, SSE (HMAC)     │ R2 via CloudBucketMount
                                    ▼                            │
                    ┌──────────────────────────── Modal ─────────┴───────────────┐
                    │ gateway    @asgi_app: create job, SSE replay, re-score       │
                    │ pipeline   orchestrator (.spawn per job)                     │
                    │ capture    Playwright in modal.Sandbox → page tree + shots   │
                    │ eyes       modal.Cls, small GPU: fixation map + scanpaths    │
                    │ llm        modal.Cls, 8× B200/H200: DeepSeek V4.1 Flash      │
                    │            (vLLM/SGLang, OpenAI-compatible, @modal.concurrent)│
                    │ crowd      .map() over ~100 personas → llm (vision)          │
                    │ rewrite    tree diff ops → llm                               │
                    │ render     Sandbox: apply ops to DOM snapshot → shots        │
                    │ score      aggregation, paired stats, calibration            │
                    │ Dict (event log, URL cache) · Volume (weights)               │
                    └──────────────────────────────────────────────────────────────┘
```

## Models on Modal

### DeepSeek V4.1 Flash: one deployment, two jobs

What we know so far, from the Hugging Face model card and the DeepSeek API docs:
- MoE with a 552B backbone and 8B active parameters per token in prefill, 16B in decode. MIT license. 1M context.
- **Multimodal**: it has a vision encoder (image-text-to-text). One deployment can therefore serve both the **crowd** (looking at screenshots) and the **rewrite** (editing the tree). We run one model fleet instead of two.
- Continuous reasoning-effort control (integer 1–100). We use low effort for the many short visitor steps and high effort for the single rewrite call.
- Weights are FP8 with mixed tensor types, roughly 500 GB or more. HF lists vLLM and SGLang serve snippets.

Serving on Modal:
- `@app.cls(gpu="B200:8")` (or `H200:8`). **8×H100 (640 GB) is too small** once the KV cache is included. Exact minimum memory isn't published, so we measure it.
- Weights live in a `modal.Volume`, pre-downloaded by a one-off `modal run` job. They are never baked into the image.
- The OpenAI-compatible server runs inside the Cls via `@modal.web_server`, or through an in-process engine with `@modal.method`. `@modal.concurrent(max_inputs=…)` lets every visitor step and the rewrite share one batched engine.
- **Cold start is minutes, not seconds** (≈500 GB to load). We need `min_containers=1` during serving hours, and the warm pool sets our floor cost. A `modal.Cron` scales it down overnight and back up in the morning. We should also try GPU memory snapshots; if they work at this size, they change the economics.
- Open items to check before we commit: the vLLM/SGLang version that supports V4.1 Flash, the flags for its "DSpark" speculative decoding, how thinking and effort are set through the serve API, and the prompt encoding. The model ships a Python reference encoder, not a Jinja template.

Back-of-envelope throughput: two crowd passes × 100 visitors × about 8 steps gives about 1,600 short multimodal calls per analysis. With only 16B active parameters at decode, one 8-GPU node should handle several analyses at once. That needs load testing.

### Eye-attention model

This is a dedicated gaze-prediction model, run as `@app.cls(gpu="L4")` with a memory snapshot. Input: viewport-sized screenshot tiles (desktop and mobile). Output:
- a **fixation density map** per viewport (the heat map shown in UI step 4),
- **scanpaths**: ordered fixations with durations, sampled several times per viewport.

**Choice: the UEyes models** ([UEyes-CHI2023](https://github.com/YueJiang-nj/UEyes-CHI2023)). They are trained on real eye-tracking of 62 people over 1,980 UIs, webpages included:
- **UMSI++** for **fixation maps**: retraining on UI eye-tracking data raised UMSI's AUC from 0.778 to 0.878.
- **DeepGaze++** for **scanpaths**, from the same repo and the same data.

Why not the others:
- **AGD** fits the job (webpage saliency and scanpaths), but I found no public code or weights.
- **Zero-shot VLM gaze** (asking DeepSeek where people look) loses to trained saliency models in UIGaze, and misses early, bottom-up attention.
- **Plain DeepGaze III** is trained on natural photos, not UIs.

Before we commit: check that the repo ships trained checkpoints and that the license allows commercial use. If either fails, retrain both models on the UEyes dataset ([Zenodo](https://zenodo.org/record/8010312)) in a Modal training job; the code is there. Later, fine-tune on outcomes from our own pages. Pages are tiled into viewport-sized screenshots, matching what the models were trained on. Everything sits behind an `EyeModel` interface.

How it's used:
1. **Heat map**: the aggregate fixation map is what the user sees.
2. **Grounding the crowd**: each visitor's step gets *their* sampled scanpath for the current viewport ("you looked at the headline 600 ms, then the hero image, then the price"). DeepSeek then reasons about reactions, not about where eyes would go.
3. **Persona modulation**: patience and familiarity scale the scanpath length and dwell time. Low-patience visitors get shorter, top-heavy paths.

## Personas

Personas are **parameter vectors first, prose second.** Every trait maps to a number the simulation actually uses. Each persona's bio is written from that vector afterwards, so no trait exists only in its description.

1. **Infer the audience from the page** (one DeepSeek call on the page tree): category, B2C or B2B, price point, language and country. From that it proposes 3–6 **segments with weights**, for example "ready-to-buy repeat customer 15%", "price comparer 30%", "skeptical first-timer 35%" and "browsing from an ad 20%".
2. **Sample 100 people** with stratified, seeded sampling, so even small segments and edge cases (mobile, low patience) are always present:
   - *Context* drawn from real distributions for the inferred country: age band, device and viewport, connection speed.
   - *Behaviour* per segment: intent stage, patience (attention budget in seconds), reading style (scanner or reader), familiarity with the product or brand, price sensitivity, trust threshold, base purchase propensity.
3. **Map traits to simulation knobs:**

   | Trait | Drives |
   |---|---|
   | device | viewport tiles, mobile vs desktop screenshots |
   | patience | step budget and scanpath length (fed to the eye model) |
   | reading style | dwell time on text vs images |
   | intent and propensity | prior on P(convert), so the LLM adjusts a prior instead of inventing a number |
   | trust threshold, price sensitivity | what the LLM is told this person needs to see before buying |
   | age band | legibility (small text and low contrast cost more); otherwise no demographic stereotyping |

4. **Write bios and pick avatars.** One batched, low-effort DeepSeek call writes a short bio and name per persona from its vector. The avatar emoji (as in the Paper designs) comes deterministically from age band and segment. The hero is the persona closest to the biggest segment's centre.
5. **Freeze the crowd.** The same 100 vectors and seeds are used for the before and after passes and for every re-score. They are stored with the analysis.

Later on, calibration from real outcomes adjusts the segment weights and propensity priors. Letting users choose the audience only means overriding step 1.

## Page tree

Capture produces a structured, ID-stable tree of the page. Both the crowd and the rewriter work on it.

```
PageTree
├─ meta: url, title, lang, price(s), primary CTA ids
├─ design_tokens: colors, font families/sizes, spacing scale, radii, button styles   ← "brand kit"
└─ sections[]                 (header, hero, features, social proof, pricing, faq, footer …)
   └─ blocks[]                (heading, paragraph, list, image, button, form, testimonial …)
      └─ node: { id, role, tag, text, attrs, bbox, computed-style refs → design_tokens, children[] }
```

How we build it, inside the capture Sandbox after the page settles:
1. Walk the DOM and the accessibility tree together, and keep only visible, meaningful nodes.
2. Collapse wrapper `div`s. Group nodes into sections using landmarks, headings and vertical layout gaps.
3. Assign each node a stable id and record it as a `data-ag-id` attribute in the self-contained DOM snapshot (CSS and assets inlined, scripts stripped). Ops later target those ids exactly.
4. Cluster computed styles into `design_tokens`, so edits can only use the page's own palette and type.

Typical size is a few thousand tokens for a whole landing page, which is far cheaper than raw HTML.

### Rewriting a little, not everything

The rewrite call gets:
- the **compact tree**: sections and blocks with text, roles and positions, but no full styles,
- the **friction list** from the crowd, each item pinned to node ids ("62% of visitors never saw `n41` (CTA), it's below 2 viewports"),
- the **expanded subtrees** of only the implicated sections,
- the `design_tokens`.

It returns a short list of **typed ops** through JSON-constrained output:

| Op | Example |
|---|---|
| `replace_text(id, text)` | Sharper headline, clearer CTA label |
| `restyle(id, token_refs)` | Make the CTA use the brand's accent colour and a larger size. Only existing tokens are allowed |
| `move(id, after_id)` | Bring the CTA and the price above the fold |
| `clone(id, after_id, overrides)` | Repeat the CTA after the testimonials |
| `insert(after_id, block)` | Add a trust row, built from block types and tokens already on the page |
| `remove(id)` | Drop a distracting banner |

A validator rejects ops that point at unknown ids, use off-palette styles or produce invalid tree structure, and re-prompts once. Each op carries a one-line rationale linked to the friction item it addresses, so the UI can show "why" next to each change. The accept/discard toggles re-apply a subset of ops, which is cheap (render only, no LLM). The numbers follow the op set they were scored on (see [State ownership](#state-ownership)).

## The pipeline

One analysis = `pipeline.run.spawn(job_id, url)`. Stages append typed events to the job's event log. `pipeline` is the log's only writer, so `seq` is a local counter and needs no lock. Parallel stages (2 and 3, and the 100 visits) return results to `pipeline`, which appends them.

| # | Stage | Modal primitive | Output | UI step | Budget |
|---|---|---|---|---|---|
| 1 | **Capture** | `modal.Sandbox` (Playwright Chromium, gVisor, egress limited to public IPs) | Section boxes first (skeleton), then full-page shots for desktop and mobile, the page tree, design tokens and a DOM snapshot | 2 | 5–15 s |
| 2 | **Eyes** | `eyes` Cls (L4) on viewport tiles | Fixation maps and sampled scanpaths | 3–4 | 1–3 s |
| 3 | **Crowd** | `llm` (audience inference, then batched bios) + CPU sampling; runs in parallel with stage 2 | ~100 persona vectors + bios, fixed seeds, one hero (see [Personas](#personas)) | 5–6 | 3–6 s |
| 4 | **Visit** | `visit.map(personas)` → `llm` (vision, low effort) | Per visitor, step by step: viewport image + their scanpath + tree slice → `scroll / click(id) / leave(reason)`, plus an inner monologue line and P(convert) | 6 (grid fills live) | 20–30 s |
| 5 | **Aggregate** | CPU | Crowd heat map, friction points pinned to node ids, baseline metrics | 7 | 1–2 s |
| 6 | **Rewrite** | `llm` (high effort, JSON-constrained) | Validated op list | 7→8 | 15–25 s |
| 7 | **Render** | Sandbox: apply ops to DOM snapshot | Improved screenshots + improved snapshot + improved tree | 8 | 5–10 s |
| 8 | **Re-visit + score** | Eyes on new tiles, then `visit.map` with the **same personas and seeds** | Paired before/after for conversion, revenue per visitor and bounce, with bootstrap intervals | 9 | 20–30 s |

Visitors never run browsers. They step through the captured screenshots and tree, which is what makes 100 visitors × 2 passes fit in the time budget.

**Calibration:** simulated rates are biased. `score` applies a calibration layer (an industry prior at first) that is refit nightly from real outcomes reported by users who shipped. We store those outcomes from day one.

## Modal app layout

```
modal_app/
  app.py         # modal.App, images, secrets, volumes, R2 CloudBucketMount
  gateway.py     # @modal.asgi_app (FastAPI): POST /jobs, GET /jobs/{id}/events (SSE, replays from Last-Event-ID), POST /jobs/{id}/score
  pipeline.py    # orchestrator; sole writer of the event log; writes report.json last
  capture/       # sandbox lifecycle; in-sandbox Playwright script; tree extraction; design tokens
  eyes.py        # EyeModel interface + Cls (fixation maps, scanpaths)
  llm.py         # DeepSeek V4.1 Flash Cls (8× B200), prompt encoding, effort presets
  crowd.py       # persona sampling; visit loop; action schema
  rewrite.py     # prompt assembly from tree + friction; op schema; validator
  render.py      # apply ops → snapshot → screenshots
  score.py       # aggregation, heat map, paired stats, calibration
  publish/       # auto-apply: patches, anchors, the embed script and its endpoint
  schema.py      # pydantic: PageTree, Op, JobEvent, Report  → JSON Schema → TS
  jobs/          # one-off: download weights, fine-tune eye model, nightly calibration (modal.Cron)
```

Modal features used: `Sandbox`, `Cls` with multi-GPU, `@modal.concurrent`, memory/GPU snapshots, `.spawn`, `.map`, `Dict`, `Volume`, `CloudBucketMount` (R2), `Secret`, `Cron`, and optionally `Proxy` (a static egress IP for capture).

## Cloudflare layout

```
web/         # Next.js (App Router, bun) on Workers via @opennextjs/cloudflare
             # pages: / (URL field), /a/[id] (the analysis sequence)
             # route handlers replace the separate "api" Worker:
             #   POST /api/jobs, GET /api/jobs/[id]/events (SSE passthrough), /api/share/[id]
             # bindings: D1, R2, Turnstile, rate limiter, MODAL_GATEWAY_URL, HMAC secret
preview/     # Worker on a separate domain: serves DOM snapshots from R2, strict CSP, sandboxed
```

The "web" and "api" Workers in the overview are one Next.js app.

Flow: the browser calls `POST /api/jobs`. The Worker checks Turnstile and the rate limit, writes a D1 row and makes an HMAC-signed call to the Modal gateway. The browser then opens SSE through the Worker. Images load directly from R2 through the CDN. A disconnected browser loses nothing: it replays the log on reconnect, or reads `report.json` once the job is done. No webhook is needed because D1 holds no job status.

D1: `users`, `analyses`, `selections(analysis_id, op_ids)`, `shares`, `outcomes` (for calibration).

## Frontend (designed in Paper)

The UI is already designed in Paper: file **autoglance**, page *Page 1* (the URL screen) and page *Loading animation* (artboards 01–09, one per step). We build the SPA from it using Paper's exact export (JSX + computed styles). The Paper tokens (`--color-*`, `--text-*`, `--spacing-*` …) become the app's CSS variables one-to-one. Screenshots are only for checking the result.

What the designs require from the backend:

| Artboard | What it needs | How we supply it |
|---|---|---|
| 01 Skeleton | Grey blocks shaped like *this* page: nav, hero text lines, CTAs, image, feature row | `page.layout`: the page tree's block boxes, sent **before** screenshots finish |
| 02 Sales page | The real page at 1440×900 | Above-the-fold desktop screenshot (R2) |
| 03–04 Monitor, heat map | Page in a monitor frame, then soft blurred attention blobs over it | Heat maps are **data, not images**: a fixation grid / weighted points, drawn client-side as blurred radial gradients exactly like the Paper "Heat Map" frame |
| 05 Visitor | One visitor shown as an emoji face + cursor beside the monitor | Persona carries an `avatar` emoji (picked from age band and segment) and the hero's first scanpath, used to animate the cursor |
| 06 100 visitors | 10×10 grid of mini-monitors, each with *its own* heat map and emoji | One shared page thumbnail plus 100 small per-visitor fixation sets (a few hundred bytes each), streamed as `crowd.visit`. Rendering 100 heat-map images server-side would be wasteful |
| 07 Consolidate | Grid fades and collapses into one monitor | `crowd.merged` with the aggregate fixation grid |
| 08 Optimized page | Improved page full-bleed, in the customer's brand | Improved desktop screenshot; live version on the preview domain |
| 09 Results | Improved page in monitor + conversion rate (big), revenue per visitor and bounce rate, each with before value, delta badge and before/after bars | `results` event (below). The Week 1–8 line chart in the Paper design is **dropped for v1**: we have no weekly data |

**Week 1–8 chart:** dropped for now. It would only be honest with real post-launch data, for example from a tracking snippet or outcomes users report back. That data also feeds calibration, so the chart can come back once it exists.

Fonts: PP Neue Machina (display and body) and Inter. Check that the PP Neue Machina licence covers web embedding before launch.

## Event contract (drives the UI)

Every event goes over the wire as `{ seq: number; event: JobEvent }`. `seq` is the SSE `id`, so reconnects resume exactly where they stopped.

```ts
type JobEvent =
  | { t: "page.found";      title: string; favicon?: string }
  | { t: "page.layout";     blocks: { role: BlockRole; box: Box }[]; viewport: Size }   // 01 skeleton
  | { t: "page.captured";   fold: Url; full: Url; thumb: Url; mobile: Url; tree: Url } // 02
  | { t: "attention.map";   grid: FixationGrid }                                       // 03–04
  | { t: "crowd.hero";      persona: Persona /* incl. avatar emoji, bio */; scanpath: Fixation[] } // 05
  | { t: "crowd.visit";     i: number; avatar: string; segment: string;
                            fixations: Fixation[]; outcome: "converted"|"left"|"bounced" }     // 06 ×100, streamed
  | { t: "crowd.merged";    grid: FixationGrid; friction: Friction[] }                 // 07
  | { t: "page.improved";   ops: Op[]; fold: Url; full: Url; preview: Url }            // 08
  | { t: "results";         opIds: OpId[]; before: Metrics; after: Metrics; delta: Deltas; ci: Intervals } // 09
  | { t: "error";           code: "unreachable"|"blocked"|"login_wall"|"timeout"|"internal"; message: string };

type Metrics = { conversionRate: number; revenuePerVisitor: number; bounceRate: number };
```

## Auto-apply

The customer adds one script tag to their site, at the top of `<head>`:

```html
<script src="https://<autoglance-embed>/embed/<site>.js"></script>
```

and picks which pages get which ops. On a matching page the script re-applies those ops to the live DOM. Nothing on the customer's server changes, and removing the tag undoes everything.

- **One patch per page, pinned.** Publishing `(job, op_ids)` to a path builds a `Patch`: the render plan for those ops (`render/plan.py`, the steps `render/apply.js` already runs on the snapshot) plus an **anchor** for every captured node the plan touches. The site config (`site_id → hosts, [path rule → patch]`) is one `modal.Dict` entry, written only by the publish endpoint. Paths match exactly or by `*` glob; an exact path wins.
- **Anchors replace `data-ag-id`.** The live page has no capture ids. Each anchor holds the node's tag, its path of same-tag sibling indexes from `<body>`, its DOM `id` if any, and a hash of its whitespace-collapsed text. They are read from the snapshot with a plain HTML parser (`publish/anchors.py`) and resolved in the browser by the same rules (`publish/embed.js`): DOM id, then path, then a unique exact text match. Text must match exactly.
- **Skip, never guess.** An op whose nodes the script can't find is skipped, and so is any op that builds on it. If the customer edits their headline, the headline ops stop applying and the rest still do. `window.autoglance` lists what was applied and skipped.
- **No flash.** The script hides `<html>` until the ops land, at most 2.5 s, and waits up to 1.5 s after `DOMContentLoaded` for client-rendered nodes.
- **Opt-out.** `?autoglance=off` skips it for one load. It only runs on the site's listed hosts, so staging copies stay untouched.
- **Safety.** The plan executes on the customer's real page, so the patch builder refuses inserts that would create anything but text blocks (no `script`, `iframe`, `form` …) and links that aren't http(s), `mailto:`, `tel:` or relative. The script never uses `innerHTML`, and its config is escaped so it can also be pasted inline.

```
PUT    /sites/{site}/pages        signed   {path, job_id, op_ids?, hosts?} → builds and stores the patch
DELETE /sites/{site}/pages?path=  signed
GET    /sites/{site}              signed
GET    /embed/{site}.js           public, cached 60 s
```

Signed requests use the gateway's HMAC scheme; the web Worker decides who may publish to which site. Build an embed script, plus before/after screenshots, offline with `uv run python -m modal_app.publish <capture dir> --ops ops.json --out out/publish --shots`.

Not yet: a publish UI in the web app (it needs the planned accept/discard `selections`), SPA route changes after the first load, and outcome reporting from the script for calibration.

## Security and abuse

- **SSRF:** capture runs only in Sandboxes with egress limited to public IP ranges, and the IP is re-checked after redirects. No secrets are mounted in capture sandboxes.
- **Hostile pages:** gVisor isolation, hard time and memory caps, and a fresh sandbox per job.
- **Prompt injection from page text:** page content reaches the LLM only as tree data inside clearly delimited fields. Outputs are constrained to the op schema and validated, so a page can't make the model do anything except propose ops on its own nodes.
- **Display:** customer HTML is served only from the preview domain, in sandboxed iframes, with scripts stripped.
- **Cost abuse:** Turnstile, rate limits at the Worker, and the 24 h analysis cache (`url_hash → analysis_id`).

## Cost shape

The cost is dominated by the **DeepSeek warm pool**: one 8× B200 container running during serving hours. Per-analysis marginal cost is small (capture and render sandboxes, a few seconds of L4, and a share of the LLM node), so unit cost depends almost entirely on volume. At low volume, scale-to-zero outside business hours and accepting a slow first run are the main levers. If GPU memory snapshots work for a model this size, cold starts become tolerable and the floor cost drops.

## Open decisions

1. **Crowd model = DeepSeek V4.1 Flash too?** This is recommended: it's multimodal, it's already deployed, and one fleet is simpler and cheaper than two. The alternative is a small dedicated VLM on cheaper GPUs for the crowd. That only pays off if the 8-GPU node can't keep up.
2. **Eye model:** UEyes UMSI++ and DeepGaze++ are chosen. Still to confirm: that checkpoints exist and the licence allows commercial use. Otherwise retrain on the UEyes dataset.
3. **How users take the page away:** live preview, image, or exported HTML / copy-ready change list. The op design supports all three.
4. **Revenue per visitor:** take the price from the page tree, or ask the user inline if none is found.

## Build order

1. Capture sandbox → page tree + design tokens + snapshot; gateway SSE; `api` Worker; bare SPA (steps 1–2)
2. Eye model Cls + heat map UI (steps 3–4)
3. DeepSeek V4.1 Flash on Modal: weights in Volume, serve, load test, effort presets
4. Crowd visit loop with 10 visitors, then 100 (steps 5–7)
5. Rewrite ops + validator + render + accept/discard UI (step 8)
6. Paired re-visit, scoring, results, share links (step 9)
7. Calibration loop, warm-pool scheduling, URL cache
