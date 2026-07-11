---
name: Server-Side Pagination on GET /api/batches
type: SAD
status: Approved
prd: server-pagination-PRD.md
date: 2026-06-10
---

# SAD — Server-Side Pagination on `GET /api/batches`

## Overview

Add `page`, `limit`, `sort`, `platform`, and `author` query params to `GET /api/batches`. Response gains a `total` field. Browse page JS is updated to fetch one page at a time, passing current filter/sort state as URL params (persisted across refresh).

## Components affected

| Component | Change |
|---|---|
| `backend/api.py` | EDIT — `GET /api/batches` gains query params; SQL gains ORDER BY, LIMIT, OFFSET, WHERE |
| `backend/static/browse.html` | EDIT — JS fetches one page at a time; URL params track state |

## New API shape

```
GET /api/batches?page=1&limit=25&sort=newest&platform=instagram,linkedin&author=John
```

**Response:**
```json
{
  "total": 342,
  "page": 1,
  "limit": 25,
  "items": [ ...batch objects... ]
}
```

## SQL changes (`api.py`)

```python
# Sort mapping
SORT_MAP = {
    "newest":          "processed_at DESC",
    "oldest":          "processed_at ASC",
    "snapshot_newest": "snapshot_date DESC",
    "snapshot_oldest": "snapshot_date ASC",
    "title_asc":       "title ASC",
    "title_desc":      "title DESC",
    "author_asc":      "author ASC",
    "author_desc":     "author DESC",
}

# Platform filter (json_each for multi-tag batches)
# WHERE EXISTS (SELECT 1 FROM json_each(b.platform) je WHERE je.value IN (?,?,...))

# Author filter
# WHERE author = ?

# Pagination
# LIMIT ? OFFSET ?

# Count query runs same WHERE without LIMIT/OFFSET
```

## Frontend changes (`browse.html`)

- Replace the single `loadBatches()` call (which loaded all rows) with `fetchPage(page, filters, sort)`
- On filter/sort change: reset to page 1, call `fetchPage(1, ...)`
- On page navigation: call `fetchPage(newPage, ...)`
- Sync current page, sort, platform filter, author filter to `window.history.pushState` URL params
- On load: read URL params to restore state (supports refresh and browser back/forward)
- Client-side sort and filter logic removed — server is now authoritative

## Pagination bar

No visual change. `total` from response replaces the client-side row count for computing `Math.ceil(total / limit)`.

## Edge cases

| Case | Handling |
|---|---|
| `page` beyond last page | Return empty `items`, `total` unchanged |
| `limit` > 100 | Clamp to 100 server-side |
| Invalid `sort` value | Fall back to `newest` |
| Platform filter with unknown value | No results (not an error) |
| FTS5 search active | Search still uses `GET /search` endpoint unchanged; pagination bar hidden during search (existing behaviour) |

## Migration

No DB changes. Existing data unaffected. The client-side sort/filter state in `browse.html` is replaced by server-driven state — no user-visible transition.
