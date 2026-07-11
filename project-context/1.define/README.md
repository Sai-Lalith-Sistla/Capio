# Define Phase

PRDs and SADs live here. Use `.claude/prompts/prompt-phase-1-define.md` to create new ones.

## Defined — ready for Phase 2

| PRD | SAD | Feature | Priority |
|---|---|---|---|
| [loci-usefulness-feedback-PRD.md](loci-usefulness-feedback-PRD.md) | [SAD](loci-usefulness-feedback-SAD.md) | Loci reading panel — tick/cross usefulness feedback | Feature — **implemented** |
| [loci-knowledge-graph-PRD.md](loci-knowledge-graph-PRD.md) | [SAD](loci-knowledge-graph-SAD.md) | Loci — Topic Knowledge Graph (visible co-occurrence graph) | Feature |
| [color-classifier-PRD.md](color-classifier-PRD.md) | [SAD](color-classifier-SAD.md) | Color palette platform classifier | Feature |
| [bulk-import-PRD.md](bulk-import-PRD.md) | [SAD](bulk-import-SAD.md) | `backend/ingest.py` — bulk folder import | P2 |
| [server-pagination-PRD.md](server-pagination-PRD.md) | [SAD](server-pagination-SAD.md) | Server-side pagination on `GET /api/batches` | P2 |
| [llm-join-clean-PRD.md](llm-join-clean-PRD.md) | — (investigation first) | LLM Step 5 — join-and-clean vs summarise | Backlog |

---

## Phase 2 ready — no PRD needed

These items are fully scoped in `project-context/2.build/TASKS.md`. Go straight to Phase 2.

| Feature | Priority | TASKS.md section |
|---|---|---|
| Browse top-row buttons reflow on mobile | P2 | P2 |
| Cross-date merge: hard block → confirmation dialog | P2 | P2 |
| Loci — "Show read items" toggle | P2 | P2 |
| Merge markdown preservation (warn before delete) | P2 | P2 |
| Cleanup: detect orphaned archive `.md` files | P2 | P2 |
| Delete confirmation modal in Cleanup | P2 | P2 |
| LLM retitle header accumulation fix | P1 | P1 |
| XSS via unsanitized markdown in `browse.html` | P3 | P3 |
| No file size limit on upload | P3 | P3 |
| Upload filename collision race condition | P3 | P3 |
| LLM prompt injection via raw OCR text | P3 | P3 |
