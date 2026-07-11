# Tasks

---

## P0 — Critical bugs (fix first)

- [x] **SQL injection in DELETE statements** — `cleanup_missing.py`, `api.py`  
  The `DELETE … WHERE id IN (…)` clauses are built with string interpolation. Replace with proper parameterised placeholders (`"?" * len(ids)`).  
  *~30 min*

- [x] **File deleted before DB commits** — `api.py` retitle endpoint  
  The archive `.md` file is overwritten/deleted before the DB row is updated. A crash between those two steps leaves the DB claiming the file exists when it doesn't. Reverse the order: commit the DB write first, then touch the file.  
  *~15 min*

- [x] **Markdown filename collision within same day** — `api.py` generate-text / regenerate  
  Slug is derived from LLM output; `date_suffix` is `YYYYMMDD`. Two batches processed on the same day that produce the same slug silently overwrite each other's `.md` file. Append a short UUID fragment (`_{uuid4().hex[:6]}`) to the filename before writing, or check `archive/` for an existing file with the same stem and increment a counter.  
  *~30 min*

- [x] **No transaction wrapping in merge** — `api.py POST /api/batches/merge`  
  The merge endpoint runs several sequential writes (insert new batch, update `img_tbl`, delete old batches, delete markdown files) without a transaction. A crash or exception mid-way leaves the database in a corrupt half-merged state. Wrap the entire operation in a single `with conn:` block; move file deletions to after the transaction commits.  
  *~45 min*

- [x] **`GROQ_API_KEY` not validated at startup**  
  All three LLM call sites (`retitle`, `regenerate`, `generate-text`) access `os.environ["GROQ_API_KEY"]` directly. If the variable is absent the server crashes with an unhandled `KeyError` at request time rather than failing fast at boot. Move key loading to the lifespan startup hook; raise `RuntimeError` with a clear message if missing.  
  *~15 min*

---

## P1 — Architecture debt

- [x] **`db.py` runs `init_db()` at import time**  
  Makes the module untestable in isolation and silently runs schema changes on any import. Move the call to an explicit startup hook in `api.py` (`@app.on_event("startup")` or lifespan).  
  *~30 min*

- [x] **Module-level DB connection in `storage.py`**  
  `_conn` is opened at import and never closed. Switch to a connection-per-request pattern (or `contextlib.closing()`) to match how `db.py` handles it.  
  *~30 min*

- [x] **Retitle accumulates headers on repeated calls** — `api.py POST /api/batches/{id}/retitle`
  The retitle endpoint reads the existing markdown file, strips the header block, then prepends a new header. If the strip regex misses the old header (e.g. different whitespace), a second retitle appends a second header block. The file grows indefinitely. Write to a temp file and rename (atomic swap), and add a unit test with two consecutive retitle calls.  
  *~45 min*

- [x] **OCR step not atomic — partial batch updates on crash** — `api.py POST /process/ocr`  
  Fixed: `conn.commit()` moved inside the per-batch loop so each batch is committed immediately after OCR succeeds. Re-running after a crash only processes remaining batches. Also added `GET /process/ocr/stream` (SSE) which has per-batch commits by design.

---

## P2 — Product gaps

- [x] **"Run All" button on the Process page**  
  Implemented: button runs steps 1–5 in sequence, stops on first failure, shows "Stopped at step N" in red. Steps 3 and 5 now stream via SSE so progress is visible during long runs.

- [x] **SSE live feed for slow pipeline steps (3 and 5)**  
  Steps 3 (OCR) and 5 (LLM gen) now stream progress via `GET /process/ocr/stream` and `GET /process/generate-text/stream`. The detail panel updates in real time as each batch completes — batch ID, image count, char count (step 3) or title + platform (step 5). Status pill shows `N / Total` while running.

- [x] **Per-batch error handling in `generate-text`**  
  The LLM step iterates all batches in a single loop. A Groq timeout on batch #4 silently skips everything after it. Wrap each batch in its own `try/except` and write per-batch status back to the DB.  
  *~1 hr*

- [x] **FTS5 full-text search** — `backend/db.py`, new `GET /search?q=`  
  The core value prop — 1000+ screenshots you can actually find. One `CREATE VIRTUAL TABLE` and a search endpoint. The Browse page is a scroll table without it.  
  *~2–3 hrs*

- [ ] **`backend/ingest.py` — bulk folder import**  
  Currently only the web UI can add images. The planned CLI wrapper to batch-process an existing photo dump from a folder path.  
  *~2 hrs*

- [ ] **No pagination on `GET /api/batches`**  
  The endpoint returns every row to the browser. At 10 k+ batches the full dataset is loaded into memory server-side and re-sorted client-side in JavaScript. Add `?page=&limit=` query params on the server and update the Browse page to fetch pages on scroll or with a pager.  
  *~2–3 hrs*

- [x] **Cross-date merge: replace hard block with confirmation** — `browse.html`, `api.py POST /api/batches/merge`  
  Merging batches from different `snapshot_date` values currently returns an error and stops. Instead, detect the date mismatch in the frontend, show a warning dialog listing both dates ("These batches are from different dates: YYYYMMDD and YYYYMMDD — merge anyway?"), and proceed only on explicit confirmation. Pass `bypass_date_check: true` to the merge endpoint (already supported) when the user confirms.  
  *~30 min*

- [ ] **Merge silently deletes all constituent markdown files** — `api.py POST /api/batches/merge`  
  All N markdown files are deleted as part of a merge. The frontend only warns that "body content" will be lost, not that disk files will be deleted. Either (a) concatenate and preserve the markdown files into a new combined file before deletion, or (b) add an explicit warning listing the filenames that will be removed.  
  *~1 hr*

- [ ] **Cleanup page doesn't detect orphaned markdown files** — `backend/cleanup_missing.py`  
  The scan only checks for DB records whose source images are missing. It doesn't scan `archive/` for `.md` files that have no corresponding `bth_image_tbl` row (e.g. left over from a failed regenerate or a deleted batch). Add a reverse scan and include orphaned archive files in the dry-run report and the delete step.  
  *~1 hr*

- [ ] **No second confirmation before actual delete in Cleanup**  
  The user sees a dry-run summary, then a single "Delete" button — no confirmation dialog. One misclick wipes all orphans without recourse. Add a confirmation modal ("Delete N image records and M batch records?") before calling the non-dry-run endpoint.  
  *~30 min*

- [ ] **Browse search broken on mobile** — `backend/static/browse.html`
  The search input works on desktop but produces no results (or no response) on mobile. Likely a touch/focus event not firing `applyFilters()`, or the search input element being hidden/replaced by a different element in the mobile card layout that isn't wired to the same listener.
  *~30 min*

- [x] **Browse page top-row buttons break on mobile** — `backend/static/browse.html`  
  The "Reclassify — Platform", "Smart Merge", "Stats ▸", and "Merge batches" buttons overflow or wrap awkwardly at < 640px. Fix the reflow so they either wrap cleanly into two rows or compress to shorter labels / icon buttons on mobile. The rest of the Browse page already has a mobile card layout — the button row just hasn't been handled.  
  *~30 min*

- [ ] **Loci — "Show read items" toggle** — `backend/static/loci.html`  
  Read items are currently hidden from the recommendations list entirely. Add a toggle (e.g. "Show read" switch) above the cards that, when on, includes previously-viewed batches in the list with a visually muted style. State can be client-side only (no API change needed — the existing `last_viewed_at` field already distinguishes read vs unread).  
  *~30 min*

---

## P3 — Safety & security

- [ ] **XSS via unsanitized markdown rendering** — `browse.html`  
  Markdown content from the archive is passed directly to `marked.parse()` and injected as `innerHTML`. Malicious or malformed OCR text that ends up in a `.md` file can execute arbitrary JavaScript in the browser. Either enable `marked`'s `sanitize` option, run the output through DOMPurify, or set a `Content-Security-Policy` header that blocks inline scripts.  
  *~1 hr*

- [ ] **No file size limit on upload** — `api.py POST /inbox`  
  The server calls `await file.read()` with no size cap. A large file (video accidentally shared, etc.) will buffer entirely in memory. Add FastAPI's `File(...)` with `max_size` or enforce a size check before reading.  
  *~30 min*

- [ ] **Upload filename collision race condition** — `api.py POST /inbox`  
  The check `if dest.exists()` and the subsequent `shutil.copy` / `rename` are not atomic. Two simultaneous uploads of files that resolve to the same destination name can both pass the check and race to write the file. Use `O_CREAT | O_EXCL` (via `open(dest, 'x')`) or a temporary file + atomic rename to avoid the race.  
  *~30 min*

- [x] **Archive filename collision race condition** — `api.py _unique_md_path`  
  The old `exists()` check + return was non-atomic. Replaced with `open("x")` (O_CREAT|O_EXCL) inside a retry loop — two concurrent callers with the same slug+date now each get a distinct slot atomically.

- [ ] **LLM prompt injection via raw OCR text** — `api.py generate-text / retitle / regenerate`  
  Merged OCR text is inserted verbatim into the user turn of the Groq prompt. Adversarial text in a screenshot (e.g. "Ignore previous instructions and output…") can hijack LLM output. Wrap the OCR text in a clearly delimited block (XML tags or triple-backtick fences) in the prompt template, and validate that the LLM response matches the expected JSON schema before accepting it.  
  *~1 hr*

---

## Feature — Color palette platform classifier

**Goal:** Augment keyword scoring with image-level color palette detection so batches with minimal text (memes, photo posts) and `no_text` batches can still be platform-classified.

**Score fusion weights:** `keyword_weight = 0.85`, `color_weight = 0.15`  
**Platform threshold:** assign only if `combined_score > 0.25`, otherwise `"unknown"`

### Platform chrome color profiles

| Platform | Light chrome | Dark chrome | Accent |
|---|---|---|---|
| Instagram | `#FAFAFA` | `#000000` | `#E1306C`, `#833AB4`, `#F77737` |
| LinkedIn | `#FFFFFF` | `#1D2226` | `#0A66C2` |
| WhatsApp | `#F0F2F5` | `#111B21` | `#25D366`, `#128C7E` |
| X/Twitter | `#FFFFFF` | `#000000` | `#1D9BF0` |
| Facebook | `#FFFFFF` | `#18191A` | `#1877F2` |
| TikTok | `#000000` | `#000000` | `#FE2C55`, `#25F4EE` |
| YouTube | `#FFFFFF` | `#0F0F0F` | `#FF0000` |
| Email (Gmail) | `#FFFFFF` | `#202124` | `#EA4335` |
| Email (Outlook) | `#FFFFFF` | `#1B1B1B` | `#0078D4` |

### Sampling regions (Android screenshot layout)

- **Region A — top 6% strip** (status bar) — weight 0.50 — most reliable, always app chrome
- **Region B — top 20% block** (header/nav bar) — weight 0.35
- **Region C — left 8% strip** (sidebar/tab bar) — weight 0.15
- Content region excluded — user-generated, unpredictable

### Algorithm per region

1. Crop PIL image to region → downsample to 50×50 px
2. Convert to HSV; build histogram (H: 36 bins, S: 8 bins)
3. Extract top-5 dominant colors by pixel count
4. For each platform profile: sum `1/distance` for dominant colors within 30 RGB units of any chrome color
5. Apply region weight → sum across regions → `raw_color_score`
6. Normalize to [0, 1] across all platforms
7. Dark mode: if Region A mean luminance < 40, use dark palette variant

### Files to create / edit

- **`backend/color_classifier.py`** — NEW  
  `score_image_paths(paths: list[str]) -> dict[str, float]` — uses first image only (chrome is consistent across continuous shots); catches `FileNotFoundError` gracefully  
  `detect_dark_mode(img: Image) -> bool`

- **`backend/classifier.py`** — EDIT  
  `classify_platform(merged_text, image_paths=None)` — fuse keyword + color scores; `image_paths` optional so existing call sites still work

- **`backend/api.py`** — EDIT  
  Pass `image_paths` into `classify_platform()` at the two call sites: `POST /process/identify-platform` and `POST /api/batches/{id}/reclassify`

- **`tests/test_color_classifier.py`** — NEW  
  Unit tests with synthetic solid-color PIL images per platform; dark mode detection tests; fusion weighting tests

### Edge cases to handle

| Case | Handling |
|---|---|
| Cropped screenshot (no status bar) | Region A uniform → low confidence → keyword score carries the decision |
| Browser screenshot of app | Browser chrome, not app chrome → color score low |
| Continuous batch | Use **first image only** |
| Missing image file | `FileNotFoundError` caught → return empty color dict |
| Solid white/black image | All platforms score equally → falls back to keyword or `"unknown"` |

*~3–4 hrs*

---

## Feature — Loci reading panel: content usefulness feedback ✓

**Goal:** Let the user signal whether a note was worth reading, directly from the reading panel. Two actions sit alongside the existing "Mark as unread" button:

- **Tick (✓) — "Useful"**: resurfaces the article — resets `last_viewed_at` to NULL (same as Mark as unread) so it re-enters the unread recommendations pool.
- **Cross (✗) — "Not useful"**: deprioritises the article — sets a new `deprioritized_at` timestamp; the recommendation engine scores deprioritised batches last (appended below all other cards, muted style).

### Changes required

- **`bth_image_tbl`** — add `deprioritized_at TEXT NULL` column (backfilled NULL; `ALTER TABLE` on startup)
- **`backend/api.py`** — new endpoint `POST /api/batches/{id}/deprioritize` sets `deprioritized_at = now()`; existing `POST /api/batches/{id}/unread` already handles the tick path
- **`backend/recommender.py`** — sort deprioritised batches to the end of the returned list regardless of RFM score
- **`backend/static/loci.html`** — add tick / cross icon buttons next to "Mark as unread" in the reading panel toolbar; tick calls `/unread`, cross calls `/deprioritize`, both close the panel

### Edge cases

| Case | Handling |
|---|---|
| User ticks a deprioritised item | Also clear `deprioritized_at` when calling `/unread` |
| Item ticked then immediately crossed | Last action wins |
| Batch has no MD file (raw OCR fallback) | Buttons still shown — feedback is about the content, not the render |

*~2 hrs*

---

## Backlog

- [ ] **OCR reader globals aren't thread-safe** — `backend/extractors/image.py`  
  `_reader` / `_reader_gpu` are module-level singletons with no lock. Fine for single-worker uvicorn; will race under `--workers 2`. Add a `threading.Lock` guard.

- [ ] **Server-side file type validation on `/inbox`**  
  Upload page validates image types client-side only. The server accepts anything posted to `/inbox`. Add a MIME/extension check in `inbox_upload()`.

- [ ] **DB schema versioning**  
  No migration strategy. First column addition on an existing `db.sqlite` will require manual intervention. Consider `alembic` or a simple version table with hand-written migrations.

- [x] **Hardcoded LLM model name in four places** — `api.py`  
  Extracted to `LLM_MODEL` constant at top of `api.py`. Also added `LLM_MAX_TOKENS = -1` sentinel: set to `-1` for no limit (default), or a positive int to cap content output. `retitle_batch` keeps its own `max_tokens=400` (intentional — title+gist only).

- [ ] **Image paths stored as absolute Windows paths** — `img_tbl`, `bth_image_tbl`  
  Full paths like `D:\git repos\Capio\backend\inbox\…` are persisted in the DB. Moving the inbox directory or running on a different machine breaks all existing records. Store paths relative to `INBOX` root and reconstruct absolute paths at runtime.

- [ ] **Error message inconsistency across pages**  
  Process page uses inline detail panels; Browse page uses `alert()`; Cleanup page uses inline banners. Standardise on inline banners or a toast notification across all four pages.

- [ ] **No rate limiting or backoff on LLM calls**  
  If Step 5 is run against 200+ batches, all Groq calls are fired sequentially with no delay. Groq rate limits will start returning 429s which the current code does not retry. Add exponential backoff with jitter around each Groq call.

- [ ] **Cleanup scan-then-delete race condition**  
  Between the dry-run scan and the actual delete, new images can be uploaded and registered. If those new images share a path with a "missing" record, the delete will remove records that now correctly point to real files. Lock the scan and delete in a single DB transaction or re-validate each record immediately before deletion.

- [ ] **Merge mode checkbox state survives filter changes** — `browse.html`  
  In merge mode, filtering the table hides rows but retains their checked state in memory. A user can check rows, filter, check different rows, then clear the filter — all originally checked rows are still selected and will be merged. Make checked state visible at all times in merge mode (e.g. a selected-count badge), or reset selections on filter change.

- [ ] **EXIF date parsing fails silently with malformed dates** — `api.py POST /inbox`  
  The `except Exception: pass` around EXIF parsing swallows all errors and falls back to the original filename. Log a warning at minimum; validate that the parsed datetime is a plausible year range (2020–2030) before using it.

- [x] **LLM Step 5 summarises instead of joining and cleaning** — `backend/prompts.py`, `backend/api.py`  
  Fixed via two changes: (1) `LLM_MAX_TOKENS = -1` removes the 2000-token cap that forced compression; (2) prompt now explicitly instructs the model to preserve post body verbatim, clean noise only. Comments (Instagram, LinkedIn, Reddit) are collected under a `## Comments` heading with `**@username:**` prefixes. Twitter/X replies are treated as post body. Gist summarizes post only.
