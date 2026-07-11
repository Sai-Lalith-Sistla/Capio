# Project Checklist

## Phase 1 — Define
- [ ] MRD (Market Requirements Document)
- [ ] PRD: bulk folder import (`ingest.py`)
- [ ] PRD: server-side pagination
- [ ] PRD: color palette classifier
- [x] Tech stack decision (FastAPI + SQLite FTS5 + EasyOCR + Groq)
- [x] Target architecture defined

## Phase 2 — Build

### Core pipeline (v1.0)
- [x] Upload (`POST /inbox`)
- [x] Scan inbox → `img_tbl`
- [x] Group continuous screenshots → `bth_image_tbl`
- [x] EasyOCR extraction
- [x] Platform classifier (keyword scoring)
- [x] Groq LLM cleanup → title, gist, author, `archive/*.md`

### Browse & search
- [x] FTS5 full-text search
- [x] Browse page (7-column table)
- [x] Platform multi-select filter
- [x] Author multi-select filter
- [x] Sort dropdown (6 options)
- [x] Pagination (5/10/15/25 per page)
- [x] Smart Merge (two-stage Jaccard similarity)
- [x] Side-by-side compare modal
- [x] Stats panel (platform chart, author chart, activity-by-month)
- [x] Drill-down from stats into browse filter
- [x] Image viewer modal

### Process & pipeline UX
- [x] Process page with SSE streaming (steps 3 and 5)
- [x] Run All button (stops on first failure)
- [x] Per-batch commits (crash-safe OCR)

### Other pages
- [x] Loci reading room (topic chips, recommendations, reading panel, PDF print)
- [x] Clean Up page (orphan scan + batch delete by ID)

### Bug fixes (P0)
- [x] SQL injection in DELETE statements
- [x] File deleted before DB commits (retitle endpoint)
- [x] Markdown filename collision within same day
- [x] No transaction wrapping in merge
- [x] `GROQ_API_KEY` not validated at startup

### Architecture debt (P1)
- [x] `db.py` ran `init_db()` at import time
- [x] Module-level DB connection in `storage.py`
- [x] OCR step not atomic on crash
- [x] Retitle accumulates headers on repeated calls

### Product gaps (P2 — pending)
- [ ] `backend/ingest.py` — bulk folder import
- [ ] Server-side pagination on `GET /api/batches`
- [x] Browse page top-row buttons reflow on mobile
- [ ] Browse search non-functional on mobile
- [x] Cross-date merge: replace hard block with confirmation dialog
- [ ] Merge markdown preservation
- [ ] Cleanup: detect orphaned archive `.md` files
- [ ] Delete confirmation modal in Cleanup
- [ ] Loci — "Show read items" toggle

### Safety & security (P3 — pending)
- [ ] XSS via unsanitized markdown in `browse.html`
- [ ] No file size limit on upload
- [ ] Upload filename collision race condition (`/inbox` endpoint — still open)
- [x] Archive filename collision race condition (`_unique_md_path` — fixed with O_CREAT|O_EXCL)
- [ ] LLM prompt injection via raw OCR text

### Pending feature
- [ ] Color palette platform classifier (`backend/color_classifier.py`)
- [x] Loci reading panel: content usefulness feedback (tick/cross + deprioritize)
- [x] Loci — Topic Knowledge Graph (force-directed D3 graph, click-to-search, zoom/pan)

### Backlog
- [ ] OCR reader globals thread-safety
- [ ] Server-side file type validation on upload
- [ ] DB schema versioning
- [x] Hardcoded LLM model name (4 call sites) — extracted `LLM_MODEL` + `LLM_MAX_TOKENS = -1` sentinel
- [ ] Absolute paths in DB
- [ ] Error message inconsistency across pages
- [ ] LLM rate limiting / backoff on Step 5
- [ ] Cleanup scan-then-delete race condition
- [ ] Merge mode checkbox state survives filter changes
- [ ] EXIF date parsing fails silently
- [x] LLM Step 5 — preserve post body verbatim; comments under ## Comments with @username

## Phase 3 — Deliver
- [x] v1.0.0 released
- [x] v1.1.0 released
- [x] v2.0.0 released
- [ ] P3 security audit complete
- [ ] Performance tested at 10k+ batches
- [ ] Deploy config (if moving to cloud)
