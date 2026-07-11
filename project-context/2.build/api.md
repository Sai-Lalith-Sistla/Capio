# API Reference

← [Project overview](../../CLAUDE.md) | [Pipeline detail](./pipeline.md)

Base URL: `http://localhost:8008`

---

## Pages

| Method | Path | Description |
|---|---|---|
| GET | `/` | Home page (5 cards) |
| GET | `/upload` | Upload page |
| GET | `/process` | Process pipeline page |
| GET | `/browse` | Browse all batches in `bth_image_tbl` |
| GET | `/cleanup` | Clean Up page (orphan detection + deletion) |
| GET | `/loci` | Loci reading room — topic discovery + recommendations |

---

## Static files

### `GET /inbox-files/{filename}`
Serves images directly from `backend/inbox/`. Used by the Browse page image viewer — filenames are derived from the `image_paths` column in `bth_image_tbl`.

```
/inbox-files/Screenshot_20260423_125726.jpg
```

---

## Health

### `GET /health`
```json
{ "status": "ok" }
```

---

## Upload

### `POST /inbox`
Upload an image to the inbox. The filename is resolved from EXIF `DateTimeOriginal` when present, giving stable `Screenshot_YYYYMMDD_HHMMSS.jpg` names regardless of what the client sends.

**Request:** `multipart/form-data`, field `file`

**Responses:**
```json
{ "status": "saved",  "filename": "Screenshot_20260423_125726.jpg" }
{ "status": "exists", "filename": "Screenshot_20260423_125726.jpg" }
```

### `POST /upload`
Legacy endpoint — saves to `uploads/` with SHA-256 deduplication. Not used by the main pipeline.

**Request:** `multipart/form-data`, field `file`

**Responses:**
```json
{ "status": "received", "saved_as": "Screenshot_20260423_125726.jpg" }
{ "status": "duplicate" }
```

---

## Pipeline

Steps 1, 2, and 4 are regular `POST` endpoints — they return JSON when the full step completes.
Steps 3 and 5 each have a regular `POST` endpoint (for programmatic/CLI use) **and** a streaming `GET /…/stream` endpoint used by the Process page UI, which pushes Server-Sent Events as each batch finishes — so the user sees live progress rather than waiting for the full step.

Run in order (1 → 5). See [pipeline.md](./pipeline.md) for full detail on each step.

### `POST /process/scan-inbox`
Scans `backend/inbox/` and registers new images in `img_tbl`.
```json
{ "added": 12, "already_registered": 3 }
```

### `POST /process/batch-classify`
Groups continuous screenshots and assigns `batch_id` values. Writes to `bth_image_tbl`.
```json
{ "batches_created": 4, "images_grouped": 12 }
```

**Error — files missing from inbox:**
```json
{
  "detail": {
    "error": "file_not_found",
    "missing": ["D:/git repos/Capio/backend/inbox/Screenshot_001.jpg"],
    "message": "1 file(s) not found in inbox — they may have been deleted manually."
  }
}
```

### `POST /process/ocr`
Runs EasyOCR on all unprocessed batches in one blocking call. Saves `json_data`, `toon_data`, and `ocr_done` to the DB. Each batch is committed individually — a crash mid-loop leaves already-processed batches intact; re-running resumes from where it stopped.

```json
{
  "batches_processed": 4,
  "no_text_count": 1,
  "summary": [
    { "batch_id": "8fedb560", "image_count": 3, "char_count": 1240, "no_text": false }
  ]
}
```
Same `file_not_found` error structure as above.

### `GET /process/ocr/stream` *(SSE — used by Process page)*
Streaming version of the OCR step. Returns `text/event-stream`. Each event is a JSON object on a `data:` line, terminated by `\n\n`.

| Query param | Type | Default | Description |
|---|---|---|---|
| `batch_ids` | string | `""` | Comma-separated list of batch UUIDs. When provided, only those batches are processed instead of all with `json_data IS NULL`. Used by the Browse page Re-process flow. |

**Event types:**

| `type` | When | Fields |
|---|---|---|
| `progress` | Batch about to start | `n`, `total`, `batch_id` |
| `batch` | Batch finished | `n`, `total`, `batch_id`, `status` (`done`/`error`), `image_count`, `char_count`, `no_text` (or `error` on failure) |
| `done` | All batches finished | `processed`, `errors`, `no_text` |
| `error` | Fatal pre-flight error | `error` (`file_not_found`), `missing`, `message` |

```
data: {"type":"progress","n":1,"total":4,"batch_id":"8fedb560"}

data: {"type":"batch","n":1,"total":4,"batch_id":"8fedb560","status":"done","image_count":3,"char_count":1240,"no_text":false}

data: {"type":"done","processed":4,"errors":0,"no_text":1}
```

### `POST /process/identify-platform`
Multi-label classification — every platform with a keyword match is included. Result stored as a JSON array in `bth_image_tbl.platform`.

| Query param | Type | Default | Description |
|---|---|---|---|
| `batch_ids` | string | `""` | Comma-separated batch UUIDs. When provided, only those batches are classified instead of all with `platform IS NULL`. Used by the Browse page Re-process flow. |

```json
{
  "classified": 4,
  "results": [
    { "batch_id": "8fedb560", "platform": ["instagram"], "image_count": 3 },
    { "batch_id": "9acd1234", "platform": ["instagram", "linkedin"], "image_count": 2 }
  ]
}
```

### `POST /process/generate-text`
Sends merged OCR text to Groq for LLM cleanup. Writes `.md` notes to `backend/archive/`. Requires `GROQ_API_KEY`.

Each batch is processed and committed individually — a Groq failure on one batch is recorded in `errors[]` and the loop continues.

```json
{
  "processed": 3,
  "notes": [
    {
      "batch_id": "8fedb560",
      "title": "Post about remote work burnout",
      "gist": "Thread on managing energy as a remote engineer.",
      "platform": "linkedin",
      "md_filename": "remote-work-burnout_20260524.md"
    }
  ],
  "errors": [
    { "batch_id": "9acd1234", "error": "Connection timeout" }
  ]
}
```

### `GET /process/generate-text/stream` *(SSE — used by Process page)*
Streaming version of the LLM generation step. Same SSE protocol as the OCR stream.

| Query param | Type | Default | Description |
|---|---|---|---|
| `batch_ids` | string | `""` | Comma-separated batch UUIDs. When provided, only those batches are sent to Groq instead of all with `md_filename IS NULL`. Used by the Browse page Re-process flow. |

**Event types:**

| `type` | When | Fields |
|---|---|---|
| `progress` | Batch about to start | `n`, `total`, `batch_id` |
| `batch` | Batch finished | `n`, `total`, `batch_id`, `status` (`done`/`error`), `title`, `gist`, `platform`, `md_filename` (or `error` on failure) |
| `done` | All batches finished | `processed`, `errors` |

```
data: {"type":"progress","n":1,"total":3,"batch_id":"8fedb560"}

data: {"type":"batch","n":1,"total":3,"batch_id":"8fedb560","status":"done","title":"Post about remote work burnout","gist":"Thread on managing energy as a remote engineer.","platform":"linkedin","md_filename":"remote-work-burnout_20260524.md"}

data: {"type":"done","processed":3,"errors":0}
```

---

## Search

### `GET /search`
Searches across title, gist, author, raw OCR text (`merged_text`), and batch ID. FTS5 results (sorted by relevance rank) are returned first, followed by any batch ID substring matches not already in the FTS5 result set.

| Query param | Type | Default | Description |
|---|---|---|---|
| `q` | string | required | Raw search text. Common stopwords ("about", "the", "and", etc.) are stripped before the FTS5 query is built; remaining words are AND-matched. The server also runs a LIKE substring match against `batch_id`. |
| `limit` | int | `20` | Max results to return (capped at 100 on server, Browse page requests 500). |

```json
{
  "query": "remote work",
  "count": 3,
  "results": [
    {
      "batch_id": "8fedb560-...",
      "title": "Post about remote work burnout",
      "gist": "Thread on managing energy as a remote engineer.",
      "author": "ai priyanshi",
      "platform": "[\"linkedin\"]",
      "image_paths": "[\"D:/...\"]",
      "md_filename": "remote-work-burnout_20260524.md",
      "processed_at": "2026-05-24T10:32:00+00:00",
      "no_text": 0,
      "snapshot_date": "20260524"
    }
  ]
}
```

**Errors:**
- `422` — `q` is empty or missing
- Returns `{"count": 0, "results": []}` for any malformed FTS5 query syntax (no 4xx)

The FTS index (`fts_batches`) is kept in sync with `bth_image_tbl` via INSERT/UPDATE/DELETE triggers. It is also rebuilt in full on server startup to catch any rows that predate the triggers. See [schema.md](./schema.md) for the full index structure.

---

## Browse API

### `GET /api/stats`
Returns aggregate statistics derived from `bth_image_tbl` and `img_tbl`. Used by the Stats panel on the Browse page. Platform counts are expanded via `json_each()` so a batch tagged `["instagram","web"]` contributes +1 to both platforms — no combined entries appear.

```json
{
  "total_batches": 123,
  "total_images": 456,
  "platforms": [
    { "platform": "instagram", "count": 82 },
    { "platform": "web",       "count": 55 },
    { "platform": "linkedin",  "count": 34 }
  ],
  "by_month": [
    { "month": "2026-01", "count": 12 },
    { "month": "2026-02", "count": 28 }
  ],
  "top_authors": [
    { "author": "ai priyanshi", "count": 14 },
    { "author": "techcrunch",   "count": 9  }
  ]
}
```

`by_month` only includes months where at least one batch was processed (`processed_at IS NOT NULL`). `top_authors` is capped at 10, ordered by count descending. Batches with no detected author are excluded from `top_authors`.

---

### `GET /api/batches`
Returns all rows from `bth_image_tbl`, newest first.

```json
[
  {
    "batch_id": "8fedb560-...",
    "image_paths": "[\"D:/...\"]",
    "json_data": "{...}",
    "toon_data": "batch_id: ...",
    "platform": "[\"instagram\"]",
    "title": "Post about ...",
    "gist": "...",
    "author": "ai priyanshi",
    "md_filename": "remote-work-burnout_20260524.md",
    "processed_at": "2026-05-24T10:32:00+00:00",
    "no_text": 0,
    "snapshot_date": "20260524",
    "screenshot_size": "regular"
  }
]
```

`snapshot_date` is `YYYYMMDD` parsed from the `Screenshot_YYYYMMDD_` filename of the first image in the batch. `null` if the filename doesn't match the pattern.

`no_text` is `1` when merged OCR text is shorter than 20 characters (blank or unreadable image); `0` otherwise.

`screenshot_size` is one of `"regular"` / `"scrolling"` / `"long_scroll"` / `"landscape"` — the highest-ranked size category across all images in the batch. `null` for batches that predate the column. Used by the Browse page size filter.

---

### `POST /admin/backfill-screenshot-sizes`
One-shot backfill — classifies `screenshot_size` for any `img_tbl` rows where it is `null`, then aggregates to `bth_image_tbl`. Safe to call multiple times; only touches rows with `null` values. Runs automatically on server startup.

```json
{ "img_tbl_updated": 517, "bth_image_tbl_updated": 345 }
```

---

### `POST /api/batches/{batch_id}/reclassify`
Re-runs keyword classification on the batch's stored OCR text and writes the result back to `platform`. Also updates the `**Platform:**` line in the `.md` file if one exists. No request body.

```json
{ "ok": true, "platform": "[\"instagram\"]" }
```

### `POST /api/batches/{batch_id}/reclassify/manual`
Sets the platform to an explicit list chosen by the user. Also updates the `**Platform:**` line in the `.md` file if one exists.

**Request body:**
```json
{ "platforms": ["instagram", "linkedin"] }
```

Valid values: `instagram`, `twitter`, `reddit`, `linkedin`, `youtube`, `discord`, `telegram`, `whatsapp`, `substack`, `medium`, `pinterest`, `email`, `resume`, `web`, `unknown`. At least one required.

```json
{ "ok": true, "platform": "[\"instagram\",\"linkedin\"]" }
```

**Errors:**
- `404` — batch not found
- `422` — empty list, or unrecognised platform name

### `POST /api/batches/reclassify-all`
Re-runs keyword classification on every batch that has OCR data and is not `no_text`. Updates `platform` in the DB and the `**Platform:**` line in any existing `.md` files. No request body.

```json
{ "reclassified": 42 }
```

### `POST /api/batches/reclassify-platform`
Targeted bulk reclassification — re-runs keyword classification on a filtered subset of batches. Called by the **Reclassify — Platform** modal on the Browse page.

**Request body:**
```json
{ "mode": "unknown", "platforms": [] }
```

| Field | Type | Description |
|---|---|---|
| `mode` | string | `"unknown"` — batches tagged `["unknown"]` or with no platform; `"multi"` — batches with 2+ platform tags (ambiguous matches); `"specific"` — batches containing any of the selected platforms |
| `platforms` | list[string] | Required when `mode = "specific"`. One or more platform names. Matching uses `json_each()` — order-independent, and multi-tag batches are included if they contain any of the selected platforms. |

**Response:**
```json
{
  "matched": 18,
  "reclassified": 18,
  "breakdown": {
    "instagram": 10,
    "web": 6,
    "unknown": 2
  }
}
```

`matched` — rows that passed the filter. `reclassified` — rows that were successfully updated (equal to `matched` unless a crash occurs). `breakdown` — count of each new platform tag assigned across all reclassified batches, sorted by count descending. If a batch gets `["instagram","web"]`, both tags are counted.

**Errors:**
- `422` — `mode` is unrecognised, or `mode = "specific"` with an empty `platforms` list

### `POST /api/batches/{batch_id}/retitle`
Re-runs the Groq LLM title/gist for this batch. Only the note body is sent to the LLM — the existing title/gist header is stripped first to avoid anchoring the model on the previous output. Rewrites only the header of the existing `.md` file (body is preserved). Updates `title`, `gist`, `processed_at` in the DB. Requires `GROQ_API_KEY`.

```json
{
  "title": "Updated title",
  "gist": "Updated summary.",
  "md_filename": "remote-work-burnout_20260524.md"
}
```

**Errors:**
- `404` — batch not found, or `.md` file missing from archive
- `422` — batch has no markdown file yet (`md_filename IS NULL`) — run Step 5 first

### `POST /api/batches/{batch_id}/regenerate`
Fully re-runs the LLM for this batch using the stored OCR data — produces a new title, gist, author, and body. Writes the new `.md` file before updating the DB, then deletes the old file. Requires `GROQ_API_KEY`.

```json
{
  "title": "Regenerated title",
  "gist": "Regenerated summary.",
  "author": "genieincodebottle",
  "md_filename": "remote-work-burnout_20260525.md"
}
```

`author` is `null` when no author was detected in the OCR text.

**Errors:**
- `404` — batch not found
- `422` — batch has no OCR data yet (`json_data IS NULL`) — run Step 3 first

### `GET /api/batches/smart-merge-candidates`
Scans all processed batches for likely content duplicates — cases where the same post was screenshotted more than once. Only batches that have a Markdown file (`md_filename IS NOT NULL`) and contain readable text (`no_text = 0`) are considered.

Detection runs in two stages for duplicates, and a separate same-series path for related posts:

| Stage | What's compared | Threshold |
|---|---|---|
| Stage 1 (pre-filter) | Jaccard similarity of word tokens from `title + gist + author`. Same author adds a 0.15 boost. | ≥ 0.30 |
| Stage 2 (full check) | Jaccard similarity of 3-word shingles from the **body only** — everything after the first `---` separator in the MD file. Title, platform, gist, and author header lines are excluded from this comparison. | ≥ 0.65 |

**Same-series detection** runs in parallel and catches pairs that pass Stage 1 but fail Stage 2 — i.e. same author + near-identical title but different content (different parts of a series):

| Signal | Threshold |
|---|---|
| Stage 1 score | ≥ 0.30 |
| Title-only Jaccard (`title_score`) | ≥ 0.80 |
| Same author | exact match (hard gate) |
| Stage 2 score | < 0.65 (content must differ — otherwise it's a duplicate) |

Results are grouped into three tiers based on detection path.

> **Threshold rationale:** Validated against a 303-batch real archive. The score distribution has a natural gap — the closest non-duplicate pair scored 0.12 and the genuine duplicate scored 0.70. The Stage 2 threshold of 0.65 sits cleanly in that gap with no false positives or false negatives observed.

```json
{
  "high_confidence": [
    {
      "batch_id_a": "uuid-1",
      "title_a": "How to Invest in Index Funds",
      "snapshot_date_a": "20260412",
      "batch_id_b": "uuid-2",
      "title_b": "Index Fund Investing Guide",
      "snapshot_date_b": "20260419",
      "score": 0.91
    }
  ],
  "review": [
    {
      "batch_id_a": "uuid-3",
      "title_a": "Morning Routine Tips",
      "snapshot_date_a": "20260501",
      "batch_id_b": "uuid-4",
      "title_b": "5 Morning Habits",
      "snapshot_date_b": "20260508",
      "score": 0.71
    }
  ],
  "same_series": [
    {
      "batch_id_a": "uuid-5",
      "title_a": "Top Interview Questions for Data Science Freshers",
      "snapshot_date_a": "20250515",
      "batch_id_b": "uuid-6",
      "title_b": "Top Interview Questions for Data Science Freshers",
      "snapshot_date_b": "20250813",
      "title_score": 1.0,
      "content_score": 0.0023
    }
  ],
  "total_batches_scanned": 47
}
```

| Tier | Score range | Meaning |
|---|---|---|
| `high_confidence` | Stage 2 ≥ 0.80 | Near-certain duplicates — safe to merge without manual review |
| `review` | Stage 2 0.65–0.79 | Similar content — user should verify before merging |
| `same_series` | Title ≥ 0.80, Stage 2 < 0.65 | Different parts of the same series — merge to consolidate |

The scan is computed on demand (no stored state). Runtime is O(n²) on the number of processed batches — negligible at personal-archive scale.

### `POST /api/batches/merge`
Merges two or more batches into a single new batch. Used by both the manual "Merge batches" mode and the Smart Merge flow.

**Request body:**
```json
{ "batch_ids": ["uuid-1", "uuid-2", "uuid-3"], "bypass_date_check": false }
```

| Field | Type | Default | Description |
|---|---|---|---|
| `batch_ids` | list[string] | required | At least 2 batch UUIDs to merge |
| `bypass_date_check` | bool | `false` | When `true`, skips the `Screenshot_YYYYMMDD_` date-match guard. Set by Smart Merge, which intentionally merges batches captured on different days. |

Images from all selected batches are combined and sorted by their first filename. A new `batch_id` is created; all `img_tbl` rows are re-pointed to it. Any existing `.md` files for the merged batches are deleted. The new batch has no OCR data, platform, or title — run steps 3–5 from the Process page to reprocess.

```json
{ "new_batch_id": "new-uuid", "image_count": 5 }
```

**Errors:**
- `422` — fewer than 2 `batch_ids` supplied, or batches have different `Screenshot_YYYYMMDD_` dates when `bypass_date_check` is `false`
- `404` — one or more `batch_ids` not found

### `POST /api/batches/reprocess/prepare`
Clears all pipeline data for a set of batches so they can be re-run from scratch. Called by the Browse page Re-process flow before streaming OCR, platform, and LLM steps for the selected batches.

Columns nulled on each batch: `json_data`, `toon_data`, `platform`, `title`, `gist`, `author`, `md_filename`, `processed_at`, `no_text`, `llm_error`. Also resets `img_tbl.ocr_done = 0` for all images in those batches, and deletes any existing `.md` files from `backend/archive/`.

**Request body:**
```json
{ "batch_ids": ["uuid-1", "uuid-2"] }
```

```json
{ "prepared": 2, "md_deleted": 2 }
```

`prepared` — number of batch rows cleared. `md_deleted` — number of archive `.md` files deleted.

**Errors:**
- `422` — `batch_ids` is empty
- `404` — none of the supplied IDs exist in `bth_image_tbl`

---

### `GET /api/batches/{batch_id}`
Returns a single batch row. Used by the Clean Up page "Delete Batch by ID" preview step.

```json
{
  "batch_id": "8fedb560-...",
  "image_paths": "[\"D:/...\"]",
  "platform": "[\"instagram\"]",
  "title": "Post about remote work burnout",
  "gist": "Thread on managing energy as a remote engineer.",
  "author": "ai priyanshi",
  "md_filename": "remote-work-burnout_20260524.md",
  "processed_at": "2026-05-24T10:32:00+00:00",
  "snapshot_date": "20260524",
  "no_text": 0
}
```

**Errors:**
- `404` — batch not found

### `DELETE /api/batches/{batch_id}`
Permanently deletes a batch and everything associated with it. Runs in two crash-safe phases so that a server restart mid-delete leaves the system in a state where re-sending the same request completes cleanly.

**Phase 1 — filesystem** (each unlink is `missing_ok`, so re-runs are safe):
1. Delete all image files from `backend/inbox/` (paths from `image_paths`)
2. Delete the archive `.md` file from `backend/archive/` (if one exists)

**Phase 2 — database** (single transaction, committed last):
3. `DELETE FROM img_tbl WHERE batch_id = ?`
4. `DELETE FROM classification_feedback WHERE batch_id = ?`
5. `DELETE FROM received_files WHERE filename IN (...)` — clears upload dedup so the same files can be re-imported later
6. `DELETE FROM bth_image_tbl WHERE batch_id = ?` — the `fts_ad` trigger cascades to `fts_batches` automatically

```json
{
  "deleted": true,
  "batch_id": "8fedb560-...",
  "images_deleted": 3,
  "md_deleted": true,
  "img_rows_deleted": 3
}
```

**Crash-safety guarantee:** If the server dies after Phase 1 but before the Phase 2 commit, the batch row still exists in `bth_image_tbl`. Re-sending `DELETE /api/batches/{id}` re-runs the file unlinks as no-ops (files already gone) and then commits the DB transaction cleanly.

**Errors:**
- `404` — batch not found (also returned if the batch was already fully deleted — safe to treat as success in the UI)

### `GET /api/batches/{batch_id}/md`
Returns the content of the batch's Markdown file from `backend/archive/`. Used by the Browse page MD modal and the Loci reading panel (both render the content as formatted HTML via marked.js).

```json
{
  "filename": "2026-05-24_8fedb560.md",
  "content": "# Title\n\n**Platform:** instagram\n**Author:** ai priyanshi\n..."
}
```

The `**Author:**` line is absent when no author was detected.

**Errors:**
- `404` — no `md_filename` for this batch, or file missing from archive

---

## Loci — Reading Room

### `GET /api/recommendations`
Returns up to 5 recommended batches scored by RFM — Recency (capture date + unread bonus), Frequency (keyword co-occurrence across archive), and Magnitude (content density + completeness). A diversity pass ensures results don't cluster on a single topic.

Weights: R capture recency 0.20 · R unread bonus 0.35 · R viewed penalty −0.20 · F keyword overlap 0.25 · M content density 0.20

```json
[
  {
    "batch_id": "8fedb560-...",
    "title": "Post about remote work burnout",
    "gist": "Thread on managing energy as a remote engineer.",
    "author": "ai priyanshi",
    "platform": "[\"linkedin\"]",
    "image_paths": "[\"D:/...\"]",
    "md_filename": "remote-work-burnout_20260524.md",
    "processed_at": "2026-05-24T10:32:00",
    "snapshot_date": "20260524",
    "last_viewed_at": null,
    "toon_data": "...",
    "json_data": "{...}",
    "no_text": 0,
    "deprioritized": false
  }
]
```

### `GET /api/topics`
Returns the top N topic chips derived from bigrams and trigrams across all batch titles and gists, scored by RFM (F=0.45, R=0.35, M=0.20). Sub-phrase elimination ensures trigrams beat their constituent bigrams. Word-level deduplication ensures no two chips share a word.

| Query param | Type | Default | Description |
|---|---|---|---|
| `n` | int | `5` | Number of chips to return (Loci page requests 10) |

```json
{ "topics": ["Large Language Models", "DSA Problems", "System Design", "Remote Work"] }
```

### `GET /api/knowledge-graph`
Returns nodes and edges for the topic co-occurrence knowledge graph. Nodes are the top N bigrams/trigrams by frequency (minimum 2 occurrences across the archive). Edges connect phrases that appear together in the same batch, weighted by co-occurrence count. At most 150 edges are returned (top by weight). Computed on demand from existing `title` and `gist` data — no DB schema changes required.

| Query param | Type | Default | Description |
|---|---|---|---|
| `n` | int | `60` | Number of top phrases to include as nodes |

```json
{
  "nodes": [
    { "id": "machine learning", "label": "Machine Learning", "count": 45 },
    { "id": "neural network",   "label": "Neural Network",   "count": 28 }
  ],
  "edges": [
    { "source": "machine learning", "target": "neural network", "weight": 12 }
  ]
}
```

- `id` — lowercase phrase used as the FTS search query when a node is clicked
- `label` — display form (acronyms uppercased, other words capitalised)
- `count` — number of batches containing this phrase
- `weight` — number of batches where both phrases co-occur (minimum 2)

Returns `{"nodes": [], "edges": []}` when the archive has fewer than 2 processed batches.

### `POST /api/batches/{batch_id}/viewed`
Stamps `last_viewed_at` on the batch with the current UTC time. Called automatically when the user opens a batch in the Loci reading panel. No request body.

```json
{ "ok": true }
```

### `POST /api/batches/{batch_id}/unread`
Clears `last_viewed_at` to NULL **and** clears `deprioritized_at` to NULL. Resurfaces the batch as fully unread — called by the ✓ (Useful) button in the reading panel. No request body.

### `POST /api/batches/{batch_id}/deprioritize`
Sets `deprioritized_at` to current UTC time. The recommendation engine places deprioritised batches at the end of the list. Called by the ✗ (Not useful) button in the reading panel. No request body.

```json
{ "ok": true }
```

### `GET /api/search-suggestions`
Returns up to 5 search terms guaranteed to return ≥ 1 FTS5 result. Used by the Loci search assistant when a query returns zero results.

First tests individual words from the failed query; fills remaining slots with verified topic chips. Every suggestion is confirmed against FTS5 before being returned — no phantom suggestions.

| Query param | Type | Description |
|---|---|---|
| `q` | string | The query that returned zero results |

```json
{ "suggestions": ["Machine Learning", "Python", "DSA Problems"] }
```

---

## Cleanup

### `POST /cleanup/missing`
Orphaned records accumulate when inbox images are deleted manually after being scanned. Finds DB records whose source files no longer exist in inbox, then optionally deletes them. `bth_image_tbl` rows are deleted first (any batch with at least one missing path), then `img_tbl` rows.

Always run with `dry_run=true` first to preview — the Clean Up page does this automatically on load. Can also be run directly:

```bash
python -m backend.cleanup_missing           # dry run
python -m backend.cleanup_missing --delete  # live delete
```

| Query param | Type | Default | Description |
|---|---|---|---|
| `dry_run` | bool | `false` | Preview without deleting |

```json
{
  "img_rows": 3,
  "batch_rows": 2,
  "missing_images": [
    { "id": 7, "filename": "Screenshot_001.jpg", "filepath": "D:/...", "batch_id": "8fedb560-..." }
  ],
  "orphan_batches": [
    { "batch_id": "8fedb560-...", "missing_paths": ["D:/..."], "total_paths": 3 }
  ],
  "dry_run": true
}
```
