---
name: Server-Side Pagination on GET /api/batches
type: PRD
status: Approved
author: product-mgr
date: 2026-06-10
sad: server-pagination-SAD.md
---

# PRD — Server-Side Pagination on `GET /api/batches`

## Problem Statement

`GET /api/batches` currently returns every row to the browser. At 10k+ batches this loads the full dataset into memory server-side, serialises it all to JSON, and hands it to JavaScript to re-sort client-side. The Browse page becomes unusably slow as the archive grows.

## Goals

- Move sorting and pagination to the server
- Keep the Browse page fully functional: filters, sort, search, and all existing actions must continue to work
- No visible UX regression for small archives (< 200 batches)

## Non-Goals

- Infinite scroll (explicit page navigation is fine and already exists client-side)
- Search pagination — `GET /search` already limits results and is separate

## Acceptance Criteria

- [ ] `GET /api/batches?page=1&limit=25&sort=newest&platform=instagram&author=...` — all filter/sort params accepted server-side
- [ ] Response includes `total` count alongside `items` array so the Browse page can compute total pages
- [ ] Default `limit=25`, max `limit=100`
- [ ] Sort options mirror the existing client-side options: `newest`, `oldest`, `snapshot_newest`, `snapshot_oldest`, `title_asc`, `title_desc`, `author_asc`, `author_desc`
- [ ] Platform filter: comma-separated values, matches any batch containing any of the listed tags (via `json_each`)
- [ ] Author filter: exact match on `author` field
- [ ] Browse page re-fetches from server on page change, sort change, and filter change
- [ ] Page state (current page, sort, filters) survives a browser refresh via URL query params
- [ ] Pagination bar behaviour unchanged for the user (‹ Prev · Page N of M · Next ›)

## Open Questions

- *(none)*
