---
name: Loci — Intent Input + Knowledge Graph
type: PRD
status: Draft
author: product-mgr
date: 2026-06-20
sad:
---

# PRD — Loci: Intent Input + Concept-Aware Recommendations

## Problem Statement

Loci is passive — it decides what to read based on an RFM score that has no awareness of what the user is currently thinking about. The result is a list that feels arbitrary: good items get buried, low-quality captures surface alongside rich notes, and the recommendations don't respond to the user's current interests or context.

Three specific failure modes identified:

1. **Good stuff buried.** High-quality, relevant items don't surface because the flat unread bonus (0.35) equalises everything in a large backlog.
2. **Too many low-quality items.** Thin OCR captures and `no_text` batches score nearly the same as rich, processed notes — the magnitude weight is too small to filter them out.
3. **No sense of intent.** The system has no signal for what the user is currently thinking about. Topic chips filter but don't re-rank.

An additional upstream issue (separate from this feature): when the OCR+LLM pipeline paraphrases rather than preserves, the title and gist no longer describe the specific thing that made the screenshot worth saving. This limits how well any recommendation system can work on the current archive.

## Goals

- Let the user express current intent as a free-text input that seeds recommendation ranking
- Match on *concepts*, not just keywords — so "dealing with difficult people" surfaces a batch titled "Managing Up" even without exact word overlap
- Surface items relevant to what the user is thinking about, not just what is unread
- Apply a quality floor so thin or unprocessed captures don't compete with rich notes
- Persist the intent across sessions so Loci opens in context

## Non-Goals

- Not a replacement for Browse search (Browse finds specific items; this surfaces what to read next)
- No semantic embeddings or vector similarity — concept expansion via LLM, keyword matching, and FTS5 only
- No server-side storage of the intent query — client-side persistence only
- Does not address the OCR+LLM pipeline quality problem (tracked separately)
- No external knowledge graph dependencies (ConceptNet, Wikidata, etc.) — overkill at this scale

## User Stories

- As a user thinking about a topic, I want to type a question or phrase so Loci surfaces what I've already captured that's relevant — including things I wouldn't have thought to search for directly
- As a returning user, I want my last intent to be pre-filled so I don't have to retype it each visit
- As a user who clears the input, I want Loci to fall back to the standard recommendation list
- As a user with a large backlog, I want thin or empty captures filtered out so recommendations feel curated

## Acceptance Criteria

- [ ] A text input appears at the top of the Loci page, above the topic chips, with placeholder "What's on your mind?"
- [ ] Input accepts a question, short phrase, or topic label
- [ ] Before searching the archive, the query is expanded via Groq into a set of related concepts (e.g. "career growth" → ["salary negotiation", "skill development", "networking", "promotion", "leadership"])
- [ ] The archive is searched using both the original query terms and the expanded concepts
- [ ] Relevance is scored across three fields with different weights: title (highest), gist (medium), raw OCR text (lowest — catches cases where LLM paraphrased away key detail)
- [ ] A batch scores higher when it covers more of the expanded concept set, not just the literal query words
- [ ] Results are blended with a quality signal and light recency — relevance dominates but quality and recency contribute
- [ ] A quality floor is applied: items with `no_text=1`, very short OCR content, or missing title/gist are excluded from results regardless of query
- [ ] Query is saved to `localStorage` and pre-filled on next visit; Loci calls the API with it automatically on load
- [ ] Clearing the input falls back to the current RFM-based recommendation list
- [ ] Deprioritised items still appear last regardless of relevance score
- [ ] Works on mobile (< 640px) — input does not break the chip row layout

## Recommendation approach

### Two implementation paths (decision pending)

**Option A — LLM-as-graph (query time expansion)**
When the user submits a query, call Groq to expand it into related concepts. Search the archive for the original terms plus all expanded concepts. Rank by concept coverage. No new infrastructure — Groq is already in the stack. Tradeoff: adds a network call on each recommendation load.

**Option B — Internal concept graph (built from the archive)**
During Step 5 (LLM processing), extract 3–5 concept tags per batch alongside title/gist and store them in the DB. Build a co-occurrence graph over time: two concepts are related if they appear in the same batch or if the user engaged with batches containing both. At recommendation time, traverse the graph outward from the user's intent and engagement history to find related concepts, then rank by coverage. Tradeoff: requires a schema change, tag extraction added to the pipeline, and the graph only becomes useful after a critical mass of tagged batches.

Option A ships faster. Option B becomes more accurate over time and reflects the user's specific knowledge domain rather than general LLM associations. The two are composable — Option A can run immediately while Option B is built in parallel.

### Scoring blend (both options)

| Signal | Weight |
|---|---|
| Concept relevance (original query + expanded concepts) | 0.65 |
| Quality (content density + completeness) | 0.20 |
| Recency (capture date) | 0.15 |

Quality floor applied before scoring — items below threshold are excluded entirely.

## UX / Flow Notes

**Input placement:** thin search bar above topic chips. Single row. Clear (×) button on the right when non-empty.

**On load with saved query:** input pre-filled, recommendations already ranked by intent — no extra action needed.

**On submit / change:** cards re-render ranked by relevance. No page reload.

**On clear:** input empties, cards fall back to standard RFM list.

**Card appearance:** same Loci card layout — no visual distinction between intent-ranked and RFM-ranked results.

**Chips:** still work as before. Whether chip selection interacts with the intent query (e.g. narrows within results, or is ignored) is an open question.

## Open Questions

- [ ] **Implementation decision pending.** Feature discussed and designed but not yet approved for build.
- [ ] Option A vs Option B vs both — which implementation path to start with?
- [ ] If Option B: where in the DB do concept tags live, and does Step 5 always extract them or only on demand?
- [ ] How should topic chip selection interact with an active intent query — narrow within it, replace it, or be ignored?
- [ ] Should the quality floor (excluding thin/no_text items) be shipped as a standalone improvement independent of this feature?
- [ ] If a query returns zero relevant results (even after concept expansion), what should Loci show — empty state with message, or silent fallback to RFM?
- [ ] For Option A: should the expanded concept list be shown to the user (transparency) or kept internal?
