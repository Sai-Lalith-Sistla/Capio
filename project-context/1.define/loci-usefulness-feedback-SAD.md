---
name: Loci — Content Usefulness Feedback
type: SAD
status: Approved
author: product-mgr
date: 2026-06-10
prd: loci-usefulness-feedback-PRD.md
---

# SAD — Loci: Content Usefulness Feedback

## Overview

Add a `deprioritized_at` column to `bth_image_tbl`, a new `/deprioritize` endpoint, modify the existing `/unread` endpoint to also clear deprioritisation, update the recommender sort order, and replace the "Mark as unread" button in `loci.html` with the two-button feedback UI.

## Components affected

| Component | Change |
|---|---|
| `bth_image_tbl` | Add `deprioritized_at TEXT NULL` column |
| `backend/db.py` | `ALTER TABLE` on startup (backfill NULL for existing rows) |
| `backend/api.py` | New `POST /api/batches/{id}/deprioritize`; modify `POST /api/batches/{id}/unread` |
| `backend/recommender.py` | Sort deprioritised batches to end of results |
| `backend/static/loci.html` | Replace "Mark as unread" with usefulness feedback UI |

## New API endpoint

| Method | Path | Description |
|---|---|---|
| POST | `/api/batches/{id}/deprioritize` | Sets `deprioritized_at = utcnow()` for the given batch |

**Request:** no body required
**Response:** `{ "status": "deprioritized" }` (TOON)
**Error:** 404 if batch not found

## Modified API endpoint

`POST /api/batches/{id}/unread` — existing behaviour preserved, one addition:
- Also sets `deprioritized_at = NULL` (clears any prior deprioritisation)

This makes ✓ fully reversible regardless of the note's prior state.

## DB schema changes

```sql
ALTER TABLE bth_image_tbl ADD COLUMN deprioritized_at TEXT NULL;
```

Added to `db.init_db()` as a safe `ALTER TABLE … ADD COLUMN IF NOT EXISTS` (SQLite-safe pattern: catch `OperationalError` if column already exists). Existing rows default to NULL — no backfill needed.

Also update `fts_batches` rebuild in `db.rebuild_fts()` — no change needed (deprioritized_at is not an FTS field).

## Recommender changes (`backend/recommender.py`)

Current sort: RFM score descending, unread bonus applied.

New sort: same RFM scoring, but **after scoring**, partition results into two groups:
1. `deprioritized_at IS NULL` — sorted by RFM score as today
2. `deprioritized_at IS NOT NULL` — sorted by RFM score among themselves, appended after group 1

Both groups returned in a single flat list. The API response shape does not change — just the order and a new `deprioritized` boolean field per item so the frontend can apply the muted style.

## Frontend changes (`backend/static/loci.html`)

**Remove:** "Mark as unread" button and its click handler (`POST /api/batches/{id}/unread`)

**Add:** Feedback prompt + two buttons in the same toolbar position

```html
<span class="useful-label">Is this markdown useful?</span>
<button class="btn-useful tick" title="Useful">✓</button>
<button class="btn-useful cross" title="Not useful">✗</button>
```

**Tick handler:** calls `POST /api/batches/{id}/unread` → closes panel → refreshes card list
**Cross handler:** calls `POST /api/batches/{id}/deprioritize` → closes panel → refreshes card list

**Mobile (< 640px):** `.useful-label` shows "Useful?" via CSS:
```css
@media (max-width: 640px) {
  .useful-label::before { content: "Useful?"; }
}
/* desktop */
.useful-label::before { content: "Is this markdown useful?"; }
```

**Deprioritised card style:**
```css
.recommendation-card.deprioritized {
  opacity: 0.45;
}
```
No teal unread badge on deprioritised cards. The `deprioritized` field from the API response drives this class.

## Edge cases

| Case | Handling |
|---|---|
| User crosses then ticks same note | ✓ clears `deprioritized_at`; net result: unread, not deprioritised |
| User ticks an already-unread note | `last_viewed_at` already NULL — no-op on DB, panel closes cleanly |
| Batch has no MD file (OCR fallback) | Buttons still shown — feedback is about content, not render format |
| Network error on tick/cross | Show inline error in toolbar; panel stays open for retry |

## Migration / rollout plan

No data migration needed. `deprioritized_at` defaults NULL for all existing rows. The `ALTER TABLE` runs at server startup via `init_db()` — safe to run against an existing database.

## Open questions

- *(none)*
