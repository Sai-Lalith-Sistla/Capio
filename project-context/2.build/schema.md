# Database Schema

← [Project overview](../../CLAUDE.md) | [Pipeline detail](./pipeline.md)

Database: `backend/db.sqlite` (SQLite)  
Schema is initialised on server startup by the `lifespan` hook in `backend/api.py`, which calls `db.init_db()` and `storage.init_storage()`. Neither module runs schema changes at import time.

---

## `img_tbl` — Individual images

One row per image file registered from the inbox.

| Column | Type | Description |
|---|---|---|
| `id` | INTEGER PK | Auto-increment |
| `filename` | TEXT UNIQUE | Filename as saved in inbox (EXIF-resolved if applicable) |
| `filepath` | TEXT | Absolute path on disk |
| `batch_id` | TEXT \| NULL | FK → `bth_image_tbl.batch_id`. NULL until Step 2 runs. |
| `ocr_done` | INTEGER | `0` = not yet OCR'd, `1` = OCR complete |
| `added_at` | TEXT | UTC ISO timestamp of when Step 1 registered this file |
| `screenshot_size` | TEXT \| NULL | Size category computed from image dimensions at Step 1. One of `regular` / `scrolling` / `long_scroll` / `landscape`. NULL for rows that predate the column (backfilled on startup). |

**Status flow per row:**
```
added_at + screenshot_size set (Step 1) → batch_id assigned (Step 2) → ocr_done = 1 (Step 3)
```

---

## `bth_image_tbl` — Batches

One row per group of continuous screenshots (or a single screenshot that had no continuous neighbour).

| Column | Type | Description |
|---|---|---|
| `batch_id` | TEXT PK | UUID assigned by Step 2 |
| `image_paths` | TEXT | JSON array of absolute file paths in filename order |
| `json_data` | TEXT \| NULL | Full OCR result as JSON (set by Step 3). Contains `merged_text`, `images[]` |
| `toon_data` | TEXT \| NULL | Same OCR result in TOON format (set by Step 3) |
| `platform` | TEXT \| NULL | JSON array of matched platforms, e.g. `'["instagram","linkedin"]'` or `'["unknown"]'`. Set by Step 4; set back to NULL by Reclassify action. Parse with `json.loads()` when reading. |
| `title` | TEXT \| NULL | LLM-generated title (set by Step 5 or Retitle/Regenerate action) |
| `gist` | TEXT \| NULL | LLM-generated 1–2 sentence summary (set by Step 5 or Retitle/Regenerate action) |
| `author` | TEXT \| NULL | Author name(s) extracted by the LLM, e.g. `"ai priyanshi"`. Multiple authors joined with `;`. NULL when no author was detected. Set by Step 5 and Regenerate; backfilled from existing MD files on server startup. |
| `md_filename` | TEXT \| NULL | Filename of the Markdown note in `backend/archive/` (set by Step 5 or Regenerate action) |
| `processed_at` | TEXT \| NULL | UTC ISO timestamp of last write (updated by Steps 3 and 5, Regenerate, and Merge) |
| `snapshot_date` | TEXT \| NULL | Date the screenshots were taken, as `YYYYMMDD` — parsed from the `Screenshot_YYYYMMDD_` filename of the first image in the batch. Set by Step 2. Backfilled for existing batches on server startup. |
| `llm_error` | TEXT \| NULL | Error message from the last failed Groq call, or NULL on success. Set by Step 5; cleared on next successful run. |
| `no_text` | INTEGER | `1` if merged OCR text is shorter than 20 characters (blank/unreadable image). Step 5 skips batches with `no_text = 1`. Default `0`. |
| `last_viewed_at` | TEXT \| NULL | UTC ISO timestamp of the last time the user opened this batch in the Loci reading panel. NULL = never viewed. Set by `POST /api/batches/{id}/viewed`. Used by the recommendation engine (unread bonus/viewed penalty). |
| `deprioritized_at` | TEXT \| NULL | UTC ISO timestamp set when the user marks a batch "Not useful" (✗) in the Loci reading panel. NULL = not deprioritised. Set by `POST /api/batches/{id}/deprioritize`; cleared to NULL by `POST /api/batches/{id}/unread`. Deprioritised batches are sorted to the end of recommendations regardless of RFM score. |
| `screenshot_size` | TEXT \| NULL | Highest-ranked size category across all images in the batch. One of `regular` / `scrolling` / `long_scroll` / `landscape`. Hierarchy for aggregation: `long_scroll > scrolling > regular > landscape`. Set by Step 2; backfilled on startup for existing rows. |

**Status flow per row:**
```
image_paths + snapshot_date + screenshot_size set (Step 2)
  → json_data + toon_data + no_text set (Step 3)
    → platform set (Step 4)          ← nulled by /reclassify
      → title + gist + author + md_filename set (Step 5 / /regenerate)
        → last_viewed_at stamped on read (POST /api/batches/{id}/viewed)
          → deprioritized_at set on ✗ (POST /api/batches/{id}/deprioritize)
          ← deprioritized_at + last_viewed_at cleared on ✓ (POST /api/batches/{id}/unread)
```

---

## `fts_batches` — Full-text search index

FTS5 virtual table that mirrors searchable fields from `bth_image_tbl`. Kept in sync automatically via three triggers (`fts_ai`, `fts_au`, `fts_ad` — after insert, update, delete). Also rebuilt in full on every server startup via `db.rebuild_fts()` to catch rows that predate the triggers.

| Column | Indexed | Description |
|---|---|---|
| `batch_id` | No (`UNINDEXED`) | FK back to `bth_image_tbl` |
| `title` | Yes | LLM-generated title |
| `gist` | Yes | LLM-generated summary |
| `author` | Yes | Author name(s) |
| `merged_text` | Yes | Full concatenated OCR text from `json_data->'$.merged_text'` |

The `rowid` of each FTS row is the same as the `rowid` of the corresponding `bth_image_tbl` row, allowing a direct JOIN.

```sql
-- FTS5 search example (AND query)
SELECT b.batch_id, b.title, b.gist
FROM fts_batches f
JOIN bth_image_tbl b ON b.rowid = f.rowid
WHERE fts_batches MATCH '"remote" "work"'
ORDER BY rank;
```

---

## `received_files` — Upload dedup log

Used by the legacy `/upload` endpoint (SHA-256 deduplication, saves to `uploads/`). Not part of the main inbox pipeline. Rows are also deleted by `DELETE /api/batches/{batch_id}` so that the same filenames can be re-imported after a batch is removed.

| Column | Type | Description |
|---|---|---|
| `id` | INTEGER PK | Auto-increment |
| `filename` | TEXT | Original filename from uploader |
| `hash` | TEXT UNIQUE | SHA-256 hex digest |
| `saved_as` | TEXT | Final filename in `uploads/` (may differ if collision) |
| `received_at` | TEXT | UTC ISO timestamp |

---

## Useful queries

```sql
-- How many images have been processed end-to-end?
SELECT COUNT(*) FROM img_tbl WHERE ocr_done = 1;

-- Which batches are waiting for OCR?
SELECT batch_id, image_paths FROM bth_image_tbl WHERE json_data IS NULL;

-- All completed notes with platform and gist
SELECT batch_id, snapshot_date, platform, title, gist, md_filename
FROM bth_image_tbl
WHERE md_filename IS NOT NULL
ORDER BY snapshot_date DESC, processed_at DESC;

-- All batches from a specific date
SELECT batch_id, title, platform FROM bth_image_tbl
WHERE snapshot_date = '20260524';

-- Batches waiting for platform classification
SELECT batch_id FROM bth_image_tbl
WHERE json_data IS NOT NULL AND platform IS NULL;

-- Batches with OCR done but not yet sent to LLM
SELECT batch_id, platform FROM bth_image_tbl
WHERE json_data IS NOT NULL AND md_filename IS NULL;

-- Unread batches (never opened in Loci reading panel)
SELECT batch_id, title, snapshot_date FROM bth_image_tbl
WHERE last_viewed_at IS NULL AND title IS NOT NULL
ORDER BY snapshot_date DESC;

-- Recently viewed (last 48 h — these are deprioritised by the recommender)
SELECT batch_id, title, last_viewed_at FROM bth_image_tbl
WHERE last_viewed_at >= datetime('now', '-2 days')
ORDER BY last_viewed_at DESC;

-- Batches marked "Not useful" (sorted to bottom of Loci recommendations)
SELECT batch_id, title, deprioritized_at FROM bth_image_tbl
WHERE deprioritized_at IS NOT NULL
ORDER BY deprioritized_at DESC;

-- Orphaned img_tbl rows (file no longer on disk — run cleanup to remove)
SELECT id, filename, filepath FROM img_tbl;
-- (verify each filepath with Path(filepath).exists() in Python,
--  or use POST /cleanup/missing?dry_run=true)

-- Platform breakdown (each tag counted individually — multi-tag batches count in both)
SELECT je.value AS platform, COUNT(*) AS count
FROM bth_image_tbl, json_each(COALESCE(bth_image_tbl.platform, '["unknown"]')) je
GROUP BY je.value
ORDER BY count DESC;

-- Ambiguous batches (classifier was uncertain — 2+ platform tags)
SELECT batch_id, platform, title FROM bth_image_tbl
WHERE json_array_length(platform) > 1
ORDER BY processed_at DESC;

-- Batches containing a specific platform tag (regardless of order or other tags)
SELECT batch_id, platform, title FROM bth_image_tbl
WHERE EXISTS (SELECT 1 FROM json_each(bth_image_tbl.platform) WHERE value = 'instagram');

-- Screenshot size breakdown across all batches
SELECT screenshot_size, COUNT(*) AS count
FROM bth_image_tbl
WHERE screenshot_size IS NOT NULL
GROUP BY screenshot_size
ORDER BY count DESC;

-- All long-scroll batches (useful for reviewing OCR quality on tall images)
SELECT batch_id, title, snapshot_date FROM bth_image_tbl
WHERE screenshot_size = 'long_scroll' AND title IS NOT NULL
ORDER BY snapshot_date DESC;

-- Activity by month (processed batches only)
SELECT substr(processed_at, 1, 7) AS month, COUNT(*) AS count
FROM bth_image_tbl
WHERE processed_at IS NOT NULL
GROUP BY month
ORDER BY month;
```
