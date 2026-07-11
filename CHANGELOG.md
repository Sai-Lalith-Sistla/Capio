# Changelog

All notable changes to Capio are documented here.  
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [2.0.0] — 2026-07-11

### Added

- **Loci reading room** (`/loci`): topic chips, RFM-ranked recommendations, full-screen reading panel with PDF print
- **Topic Knowledge Graph**: force-directed D3 graph of topic co-occurrences — click any node to search, zoom and pan to explore
- **Content usefulness feedback**: tick (✓) resurfaces a note; cross (✗) deprioritises it to the bottom of recommendations
- **Smart Merge**: two-stage Jaccard similarity (`backend/similarity.py`) flags likely duplicate batches — title+gist+author token overlap, then 3-word body shingle overlap; auto-detected candidates shown in Browse
- **FTS5 full-text search**: SQLite virtual table with BM25 ranking across title, gist, author, OCR text, and batch ID; 300 ms debounce, live match count
- **SSE live feed for Steps 3 and 5**: progress streams in real time as each batch completes — batch ID, image count, char count (OCR) or title + platform (LLM)
- **Run All button**: runs pipeline steps 1–5 in sequence, stops on first failure
- **Stats panel**: platform chart, author chart, activity-by-month; drill-down from any bar into a filtered Browse view
- **MCP server** (`backend/mcp_server.py`): exposes `search`, `list_batches`, `get_batch` — connect to Claude Desktop or any MCP-compatible assistant to query your archive in natural language
- **Image viewer modal**: step through batch images one at a time with ‹ › buttons or ← → keyboard; `1 / N` counter
- **Side-by-side compare modal**: inspect two candidate duplicate batches before merging
- **Cross-date merge confirmation**: date mismatch no longer hard-blocks — frontend warns and asks for explicit confirmation
- **Browse mobile reflow**: top-row buttons wrap cleanly at < 640 px
- **`deprioritized_at` column** added to `bth_image_tbl` (safe `ALTER TABLE` migration on startup)
- **`classification_feedback` table**: every platform change (auto or manual) recorded with before/after values and source

### Fixed

- **SQL injection in DELETE statements** (`api.py`, `cleanup_missing.py`): string-interpolated `WHERE id IN (…)` replaced with parameterised placeholders
- **File deleted before DB commits** (`retitle` endpoint): DB write now committed before the archive file is touched
- **Markdown filename collision within same day**: `_unique_md_path` uses `open("x")` (O_CREAT|O_EXCL) in a retry loop — concurrent callers each get a distinct slot atomically
- **No transaction wrapping in merge**: entire merge operation now runs inside a single `with conn:` block; file deletions happen after the transaction commits
- **`GROQ_API_KEY` not validated at startup**: missing key now raises `RuntimeError` at boot rather than `KeyError` at request time
- **Retitle accumulates headers on repeated calls**: old header stripped before prepending the new one; write goes through a temp file + atomic rename

### Changed

- **LLM Step 5 preserves post body verbatim**: `LLM_MAX_TOKENS = -1` removes the 2 000-token cap that caused compression; prompt instructs the model to clean noise only; comments collected under `## Comments` with `**@username:**` prefixes
- **`LLM_MODEL` extracted as a top-level constant** in `api.py`; `LLM_MAX_TOKENS = -1` sentinel controls output cap
- **`db.py` no longer runs `init_db()` at import time**: moved to the FastAPI lifespan startup hook
- **OCR step is now crash-safe**: each batch committed individually inside the loop; re-running after a crash resumes from remaining batches

### New modules

- `backend/similarity.py` — two-stage Jaccard duplicate detection
- `backend/recommender.py` — RFM topic engine: n-gram extraction, sub-phrase elimination, recency/frequency/engagement scoring
- `backend/mcp_server.py` — FastMCP server exposing the archive to AI assistants
- `tests/test_retitle.py` — six tests covering header stripping and accumulation prevention

---

## [1.1.0] — 2026-05-25

### Fixed

- **Regenerate — author not returned** (`backend/api.py`): The `POST /api/batches/{id}/regenerate` endpoint was omitting `author` from its JSON response. The Browse page could not update the author cell after a regenerate without a page reload.
- **Regenerate — author cell not refreshed** (`backend/static/browse.html`): The author `<td>` had no `id`, so the JavaScript update after regenerate silently skipped it. Added `id="author-${batch_id}"` and wired up the live DOM update — author now reflects the new value immediately after regenerate completes.

### Changed

- **README**: Added star prompt to encourage community interest.

---

## [1.0.0] — 2026-05-25

### Summary

First complete release of Capio — a local screenshot-to-searchable-note pipeline.  
Captures images from a phone or desktop, runs GPU-accelerated OCR, classifies the platform (Instagram, LinkedIn, Reddit, etc.), and generates a clean Markdown note via an LLM. Everything is accessible from a mobile-friendly web UI on the local network.

---

### Features

#### Web Interface — 5 pages

| Page | Path | What it does |
|---|---|---|
| Home | `/` | Landing page with feature overview |
| Upload | `/upload` | Drag-and-drop screenshot intake |
| Process | `/process` | Step-by-step pipeline runner |
| Browse | `/browse` | Searchable, filterable archive |
| Clean Up | `/cleanup` | Orphan detection and deletion |

All pages share a consistent single-tier header (56 px) — logo, separator, page name, and a Back button. Fully responsive down to 390 px (Android browser).

#### 5-Step Processing Pipeline

Each step is individually triggerable from the Process page.

**Step 1 — Scan Inbox** (`POST /process/scan-inbox`)  
Walks `backend/inbox/`, registers new images into `img_tbl`, resolves EXIF-based timestamps, and detects duplicate filenames.

**Step 2 — Group Continuous Screenshots** (`POST /process/batch-classify`)  
Groups related screenshots into batches using a 3-signal majority vote:
- Sequential integer suffixes in filenames
- Identical pixel dimensions across all images
- EXIF timestamps within 10 minutes of each other

Batches are stored in `bth_image_tbl`.

**Step 3 — OCR** (`POST /process/ocr`)  
GPU-accelerated EasyOCR (CUDA 12.5, RTX 3060) with automatic CPU fallback.  
Extracts text blocks with bounding boxes and confidence scores.  
Output stored in TOON format (~40% fewer tokens than raw JSON, optimised for LLM consumption).  
Batches with fewer than 20 characters of text are flagged `no_text`.

**Step 4 — Identify Platform** (`POST /process/identify-platform`)  
Keyword-based weighted scorer.  
Recognises 13 platforms: Instagram, Twitter/X, Reddit, LinkedIn, YouTube, Discord, Telegram, WhatsApp, Substack, Medium, Pinterest, Web, Unknown.  
Returns top 2 platforms when scores are within 3 points of each other.  
Minimum threshold of 5 points required to assign a platform.

**Step 5 — Generate Text** (`POST /process/generate-text`)  
Calls Groq API (Llama 4 Scout 17B) with a platform-aware prompt.  
Produces: title, gist, author, and a cleaned-up Markdown body.  
Writes `.md` files to `backend/archive/` using slug-based filenames (`<slug>_<YYYYMMDD>.md`).  
Collision-safe: appends a counter when a filename already exists.

#### Browse & Management

- **List batches** (`GET /api/batches`) — full metadata, newest first
- **Get note** (`GET /api/batches/{id}/md`) — raw Markdown content
- **Reclassify** (`POST /api/batches/{id}/reclassify`) — re-run keyword classifier on existing OCR
- **Manual platform override** (`POST /api/batches/{id}/reclassify/manual`) — user picks platform from a checklist
- **Reclassify all** (`POST /api/batches/reclassify-all`) — bulk re-run on every batch
- **Retitle** (`POST /api/batches/{id}/retitle`) — LLM regenerates title and gist without touching the Markdown body
- **Regenerate** (`POST /api/batches/{id}/regenerate`) — full LLM rerun, writes a new `.md` file
- **Merge batches** (`POST /api/batches/merge`) — combines two or more batches; blocked if images span different calendar dates
- **Classification audit log** — every platform change (auto or manual) recorded in `classification_feedback` table

#### Data & Storage

- SQLite database with three tables: `img_tbl`, `bth_image_tbl`, `classification_feedback`
- Markdown archive at `backend/archive/` — human-readable alongside the database
- Images served directly from `backend/inbox/` via `/inbox-files/`
- Images displayed in a modal viewer (one at a time, keyboard ← → navigation, `1 / N` counter)

#### Cleanup

- Dry-run orphan scan before any deletion
- Detects DB records whose inbox files have been moved or deleted
- Removes matching rows from both `img_tbl` and `bth_image_tbl`

#### Infrastructure

- FastAPI server with lifespan management and CORS
- `GET /health` endpoint
- `GROQ_API_KEY` validated at startup — server refuses to start without it
- Environment-variable driven configuration (see `docs/setup.md`)

---

### Known Limitations

These are tracked for future releases and do not block v1.0 usage.

| Area | Limitation |
|---|---|
| Search | No full-text search — all batches load at once; browser filter is client-side only |
| Pipeline UX | No "Run All" button — each of the 5 steps requires a separate click |
| Retitle | Repeated retitles accumulate extra headers in the `.md` file |
| Cleanup | Does not detect orphaned `.md` files in `archive/` that have no DB record |
| Security | No XSS sanitisation on Markdown rendering; no upload size cap; no LLM prompt-injection guards |
| Pagination | Suitable for hundreds of batches; may slow above ~10,000 |
| Portability | Windows absolute paths stored in DB (relocating the install requires a path fixup) |
| OCR thread safety | EasyOCR reader is a process-wide global — concurrent requests may race |

---

### Planned for Next Release

- Full-text search via SQLite FTS5 (`GET /search?q=`)
- "Run All" one-click pipeline button
- Pagination for large archives
- Color-palette classifier for low-text batches (memes, photos)
- XSS hardening (DOMPurify or CSP headers)
- Folder bulk-import CLI (`backend/ingest.py`)
- Delete confirmation dialogs on Cleanup and Browse pages

---

### Tech Stack

| Layer | Technology |
|---|---|
| OCR | EasyOCR — GPU (CUDA 12.5) with CPU fallback |
| LLM | Groq API — Llama 4 Scout 17B |
| API server | Python 3.10, FastAPI |
| Frontend | Vanilla HTML / CSS / JS, served by FastAPI |
| Database | SQLite (FTS5 planned) |
| Hardware | Windows 11, NVIDIA RTX 3060 6 GB |

---

[2.0.0]: https://github.com/svnsl/capio/releases/tag/v2.0.0
[1.1.0]: https://github.com/svnsl/capio/releases/tag/v1.1.0
[1.0.0]: https://github.com/svnsl/capio/releases/tag/v1.0.0
