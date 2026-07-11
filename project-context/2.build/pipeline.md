# Processing Pipeline

← [Project overview](../../CLAUDE.md) | [API reference](./api.md) | [Database schema](./schema.md)

The pipeline converts raw screenshots into clean, searchable Markdown notes.
Each step can be triggered individually from the Process page (`/process`), or run end-to-end with the **▶ Run all** button — which executes steps 1–5 in sequence and stops automatically on any failure, highlighting the step that halted and showing the reason.

---

## Step 1 — Scan inbox

**Endpoint:** `POST /process/scan-inbox`  
**Reads:** `backend/inbox/`  
**Writes:** `img_tbl`

Scans the inbox folder for image files (`.jpg`, `.jpeg`, `.png`, `.webp`).
Each new file gets a row in `img_tbl`. Already-registered files are skipped (unique constraint on `filename`).

Each image is also classified into a **size category** at registration time (stored as `img_tbl.screenshot_size`):

| Category | Condition |
|---|---|
| `landscape` | width > height |
| `regular` | portrait, height ≤ 2.5× width |
| `scrolling` | portrait, height 2.5×–5× width |
| `long_scroll` | portrait, height > 5× width |

> Run this after every new batch of images lands in the inbox.

---

## Step 2 — Batch classify

**Endpoint:** `POST /process/batch-classify`  
**Reads:** `img_tbl` (rows where `batch_id IS NULL`)  
**Writes:** `img_tbl.batch_id`, `bth_image_tbl` (including `snapshot_date` extracted from each batch's first filename)

Groups screenshots that are part of the same scrolled post using **≥ 2 of 3 signals**:

| Signal | How it works |
|---|---|
| Sequential filenames | Numeric suffix increments by 1 (e.g. `shot_1`, `shot_2`) |
| Identical dimensions | All images share the exact same pixel width × height |
| Close EXIF timestamps | `DateTimeOriginal` within 10 minutes of each other |

Android screenshots (`Screenshot_YYYYMMDD_HHMMSS.jpg`) reliably pass signals 2 + 3.

**Grouping algorithm:** Images are sorted by filename, then checked pair-by-pair greedily. If the last image in the current batch + the next candidate passes ≥ 2 signals, the candidate joins the batch. Otherwise, the current batch closes and a new one starts.

Each batch gets a UUID `batch_id`. Solo screenshots (no continuous neighbours) get their own single-image batch. The date portion of the first filename (`Screenshot_YYYYMMDD_...`) is stored as `snapshot_date` — this is the date the screenshots were taken, used by the Browse page for filtering and sorting.

The per-image `screenshot_size` values are aggregated to a single **batch-level size** (`bth_image_tbl.screenshot_size`) using a hierarchy: `long_scroll > scrolling > regular > landscape`. The highest-ranked category across all images in the batch wins — so if any one image is `long_scroll`, the batch is tagged `long_scroll`.

**Guard:** If any registered filepath is missing from disk, the endpoint returns HTTP 422 with a `file_not_found` error listing the missing files. Run cleanup first if this happens.

---

## Step 3 — OCR

**Endpoints:** `POST /process/ocr` (blocking) · `GET /process/ocr/stream` (SSE, used by Process page UI)  
**Reads:** `bth_image_tbl` (rows where `json_data IS NULL`), image files on disk  
**Writes:** `bth_image_tbl.json_data`, `bth_image_tbl.toon_data`, `img_tbl.ocr_done`

Runs EasyOCR (GPU-accelerated on RTX 3060 with CUDA 12.5) on every image in each unprocessed batch.

**Long-image tiling:** EasyOCR's CRAFT detector has a maximum canvas size of 2560 px; a tall image gets rescaled to fit, making text too small to detect reliably. Images taller than 2000 px are automatically sliced into 1500 px strips with 200 px overlap before OCR runs. Strips are merged back in order — overlap blocks whose centre falls in the overlap zone are deduplicated by keeping the block in whichever strip it lands closer to the centre of. This happens transparently; callers see the same result structure regardless of whether tiling was used.

The streaming endpoint (`/stream`) pushes one SSE event per batch as it completes, so the Process page live-feed panel updates in real time — batch ID, image count, char count, and no-text flag — rather than showing a blank spinner for the full duration. Each batch is committed to the DB individually as it finishes; a crash mid-run leaves already-processed batches intact and re-running resumes from the remaining ones.

**`json_data` column** stores:
```json
{
  "batch_id": "uuid",
  "images": [
    { "path": "/inbox/Screenshot_001.jpg", "text": "...", "blocks": [
      { "text": "hello", "confidence": 0.98 }
    ]}
  ],
  "merged_text": "text from all images concatenated with double newlines"
}
```

**`toon_data` column** stores a compact TOON (Token-Oriented Object Notation) representation, ~40% fewer tokens than the equivalent JSON — optimised for LLM consumption.

> EasyOCR loads a neural network model on first call (cached for the rest of the server session). Expect ~10–30 s startup on first batch.

Same `file_not_found` guard as Step 2 — all paths are pre-checked before any OCR starts.

---

## Step 4 — Identify platform

**Endpoint:** `POST /process/identify-platform`  
**Reads:** `bth_image_tbl.json_data` (merged OCR text)  
**Writes:** `bth_image_tbl.platform`

Runs **after grouping** so classification uses the **merged text of the full batch** — not per-image. Keywords like "connections" or "add a comment" often only appear in the last screenshot of a scrolled post.

**Multi-label keyword matching:**

Every platform whose keyword set scores ≥ MIN_SCORE is a candidate. When the top-2 scores are within MULTI_LABEL_GAP (3), both are returned — but only if at least one is a **non-exclusive** platform (`email`, `web`, or `resume`). Native-app platforms (instagram, twitter, reddit, youtube, discord, telegram, whatsapp, substack, medium, pinterest) are **mutually exclusive**: a screenshot can only be one of them at a time, so the higher scorer always wins outright. Valid multi-label examples: `linkedin + email` (LinkedIn notification email), `instagram + resume` (resume screenshotted alongside an IG post). Invalid example: `instagram + medium` — suppressed to `instagram`.

| Platform | Key trigger signals |
|---|---|
| `instagram` | "from create mode" (w5, exclusive UI element), "instagam" OCR typo (w5), instagram, reel/reels, stories, "followed by" |
| `twitter` | retweet, quote tweet, twitter spaces, @username pattern, x.com |
| `reddit` | r/subreddit pattern (w5), u/username pattern (w5), "sending this post to someone" (w5), upvote, downvote, karma |
| `linkedin` | linkedin.com, 1st/2nd/3rd degree + OCR variants (Ist/lst), repost, "about the job", "like·comment·share·send" action bar (w5), "talent acquisition", applicants; `follow` matched by word-boundary regex to exclude "follow-up" |
| `youtube` | N views (K/M pattern, w5), subscribers, subscribed, youtube.com |
| `discord` | "today at HH:MM" timestamp (w5, exclusive format), nitro, voice channel, @everyone |
| `telegram` | t.me/channel link (w5), "pinned message" (w4), forwarded from |
| `whatsapp` | "messages and calls are end-to-end encrypted" (w5), wa.me, disappearing messages |
| `substack` | *.substack.com (w5), restacked, paid subscriber |
| `medium` | "N min read" pattern (w5), member-only, claps, medium.com |
| `pinterest` | "N saves" pattern (w5), pinterest.com, "shop the look", "saved from" |
| `email` | From:/To: with email address (w5/w4), unsubscribe, "view in browser", "sent from my iPhone" |
| `resume` | "curriculum vitae" (w5), "references available upon request" (w5), "work experience" (w4), "professional experience" (w4), gpa, career objective |
| `web` | Fallback — assigned manually or when no platform signals fire |
| `unknown` | None of the above cleared the MIN_SCORE = 5 threshold |

Result is stored as a **JSON array** in the `platform` column (e.g. `'["instagram","linkedin"]'`). If a batch was already classified, this step skips it (`platform IS NULL` filter). To force re-classification, use the **Reclassify** button on the Browse page (sets `platform = NULL`), then re-run this step.

---

## Step 5 — Generate text

**Endpoints:** `POST /process/generate-text` (blocking) · `GET /process/generate-text/stream` (SSE, used by Process page UI)  
**Reads:** `bth_image_tbl` (rows where `md_filename IS NULL`)  
**Writes:** `bth_image_tbl.title`, `.gist`, `.md_filename`, `.processed_at`; Markdown files in `backend/archive/`  
**Requires:** `GROQ_API_KEY` environment variable

The streaming endpoint pushes one SSE event per batch as it completes, showing the generated title and platform badge in the live-feed panel immediately after each Groq call returns. Each batch is committed and its `.md` file written before the event fires; a failure on one batch is streamed as an error row and the loop continues.

Sends the merged OCR text to **Groq** (model controlled by `LLM_MODEL` constant in `api.py`) with a two-message prompt (system + user) that produces:
1. A concise title (5–10 words)
2. A 1–2 sentence gist (post body only — comments excluded)
3. Author name(s) visible in the screenshot, or `null` if none; multiple authors joined with `;`
4. Post body preserved verbatim — OCR noise removed but no rephrasing or condensing
5. Comments (Instagram, LinkedIn, Reddit) appended under a `## Comments` heading, one line per comment formatted as `**@username:** one-sentence paraphrase`; omitted if no comments are present. Twitter/X reply threads are treated as post body and preserved verbatim.

`LLM_MAX_TOKENS` (default `-1` = no limit) controls the output token cap. Set to a positive integer to re-enable a cap.

**Prompt structure (`backend/prompts.py` — `ocr_cleanup_prompt`):**

| Message | Content |
|---|---|
| `system` | Static formatting rules, generic chrome removal instructions, JSON schema |
| `user` | `Platform: <label>` + platform-specific chrome rules + platform-specific author hints + raw OCR text |

The `platform` column (stored as a JSON array string, e.g. `'["instagram"]'`) is parsed to a human-readable label (`"instagram"`) before being passed to the prompt and written to the archive file. Multi-label batches produce `"instagram, linkedin"` and get combined chrome rules and author hints.

**Platform-specific chrome removal** is injected per platform:

| Platform | Extra noise stripped |
|---|---|
| `instagram` | "Follow", "Add a comment", reaction icons, story ring indicators, "Explore", sponsored labels |
| `linkedin` | "Connect", "Message", degree badges (1st/2nd/3rd), reaction type labels, "Promoted", "endorsements" |
| `web` | Cookie banners, newsletter pop-ups, breadcrumb nav, "Read more", "Subscribe", sidebar widgets |
| `email` | Unsubscribe footer, "View in browser", email client UI (From/To/Date/Subject headers), tracking pixel alt text, legal boilerplate |
| `resume` | PDF viewer controls, page numbers ("Page 1 of 2"), watermarks ("Draft", "Confidential"), scroll indicators — all content sections are preserved |

**Platform-specific author extraction hints** are injected alongside chrome rules to help the LLM locate the author in noisy OCR output:

| Platform | Hint |
|---|---|
| `instagram` | Username (lowercase, no spaces) near the top of the post, above the body — extract even when surrounded by status-bar noise |
| `linkedin` | Full name above the post body; ignore job title and connection degree |
| `email` | Sender name or address from the "From:" line; ignore To/Subject/Date headers |
| `resume` | Person's full name at the very top of the resume (most prominent text) — the resume owner, not a recruiter or employer |

Groq's `response_format: json_object` mode ensures the output is always valid JSON. If parsing fails, the raw merged text is saved as-is (fallback).

**Output file:** `backend/archive/<slug>_<YYYYMMDD>.md`

The slug is generated by the LLM from the title (lowercase, hyphens, max 50 chars). Falls back to `<batch_id[:8]>` if the LLM omits it. Filename uniqueness is guaranteed atomically via `open("x")` (O_CREAT|O_EXCL) — if a slot is taken, a counter suffix is appended (`_2`, `_3`, …) and the exclusive-create is retried. This prevents two concurrent callers from claiming the same name.

```markdown
# Title of the note

**Platform:** instagram  
**Author:** ai priyanshi  
**Gist:** One or two sentence summary of the post body.

---

Post body preserved verbatim — only OCR noise removed.

## Comments

**@user1:** Praised the framework and asked for a GitHub link.
**@user2:** Shared a similar experience with FastAPI.
```

The `**Author:**` line is omitted entirely when the LLM returns `null`. The `## Comments` section is omitted when no comments are present or for platforms where comments don't apply (email, resume, web).

**Error isolation:** each batch is processed and committed individually. A Groq failure on one batch is recorded in the `errors[]` response field and the loop continues — earlier batches are not rolled back and later batches are not skipped.

Individual per-batch retitle and regenerate actions are available from the Browse page — see [`POST /api/batches/{id}/retitle`](./api.md#post-apibatchesbatch_idretitle) and [`POST /api/batches/{id}/regenerate`](./api.md#post-apibatchesbatch_idregenerate) in the API reference.

