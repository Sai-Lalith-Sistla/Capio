---
name: Bulk Folder Import (ingest.py)
type: PRD
status: Approved
author: product-mgr
date: 2026-06-10
sad: bulk-import-SAD.md
---

# PRD — Bulk Folder Import (`backend/ingest.py`)

## Problem Statement

The only way to add images to Capio today is the web UI upload form — one or a few files at a time. Users with an existing photo dump (hundreds or thousands of screenshots on a PC) have no path to bulk-import them. This is a critical gap for initial onboarding.

## Goals

- Let a user point Capio at a local folder and process everything in it end-to-end
- Reuse the existing 5-step pipeline — no new processing logic
- Report progress per step so a long run is observable

## Non-Goals

- Recursive subfolder traversal (flat folder only — v1)
- Cloud storage import (local paths only)
- Deduplication across runs beyond what the existing inbox scan already provides (unique filename constraint handles this)

## User Stories

- As a user with 500 screenshots on my PC, I want to run one command and have them all processed without clicking through the web UI
- As a user mid-import, I want to see which step is running and how many batches have been processed

## Acceptance Criteria

- [ ] `backend/ingest.py` — CLI entry point: `python -m backend.ingest <folder_path>`
- [ ] Copies all `.jpg`, `.jpeg`, `.png`, `.webp` files from `<folder_path>` into `backend/inbox/` (skips files already present by name)
- [ ] Runs all 5 pipeline steps in order, stopping on any step failure and reporting which step failed and why
- [ ] Prints per-step progress: step name, status (ok / failed / skipped), count of records affected
- [ ] Returns exit code 0 on full success, 1 on any step failure
- [ ] Dry-run mode: `--dry-run` prints what would be copied and how many files, without touching inbox or DB
- [ ] Existing server does not need to be running — `ingest.py` connects to the DB directly

## Open Questions

- Should `ingest.py` also be callable as a FastAPI endpoint (`POST /api/ingest`) for triggering from the web UI? Recommend yes for a v2 addition, out of scope for now.
