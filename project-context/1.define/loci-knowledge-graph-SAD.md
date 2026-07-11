---
name: Loci — Topic Knowledge Graph
type: SAD
status: Draft
prd: loci-knowledge-graph-PRD.md
date: 2026-06-29
---

# SAD — Loci: Topic Knowledge Graph

## Overview

A co-occurrence graph is computed on demand from existing `title` and `gist` fields. Nodes are the top 60 bigrams/trigrams (same phrases used for topic chips); edges connect phrases that appear together in at least 2 batches. The graph is returned as JSON from a new endpoint and rendered client-side with D3 v7 force simulation. No DB schema changes are needed.

## Components affected

| Component | Change |
|---|---|
| `backend/recommender.py` | Add `get_knowledge_graph(conn, n=60) -> dict` |
| `backend/api.py` | Add `GET /api/knowledge-graph` endpoint |
| `backend/static/loci.html` | Add graph button, overlay HTML/CSS, D3 rendering JS |

## New API endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/knowledge-graph?n=60` | Returns `{nodes, edges}` for the topic graph |

### Response shape
```json
{
  "nodes": [
    { "id": "machine learning", "label": "Machine Learning", "count": 45 }
  ],
  "edges": [
    { "source": "machine learning", "target": "neural network", "weight": 12 }
  ]
}
```

- `id` — lowercase phrase (used as search query)
- `label` — formatted for display (acronyms uppercased, words capitalised)
- `count` — number of batches containing this phrase
- `weight` — number of batches where both phrases co-occur

## DB schema changes

None. The graph is derived entirely from existing `title` and `gist` columns in `bth_image_tbl`.

## Algorithm / logic notes

### Node selection (`recommender.get_knowledge_graph`)

Reuses the existing `_tokenize`, `_BOUNDARY`, `_fmt_phrase` infrastructure from `recommender.py`.

1. For each batch: tokenize `title + " " + gist`, extract all bigrams and trigrams (skipping sentence-boundary crossings via `_BOUNDARY` sentinel)
2. Count phrase frequency across all batches
3. Keep phrases with frequency ≥ 2; take the top `n` by frequency → **nodes**

### Edge construction

For each batch, find the subset of its phrases that are in the top-N set. For every pair in that subset, increment the edge weight. After all batches:
- Keep edges with weight ≥ 2
- Cap at 150 edges (top by weight) to keep the graph readable at 1000+ records

### D3 force simulation (client-side)

- **`d3.forceLink`** — distance inversely proportional to edge weight (strong co-occurrence → nodes pulled closer)
- **`d3.forceManyBody`** — charge strength –250 (repulsion between all nodes)
- **`d3.forceCenter`** — anchors graph to SVG centre
- **`d3.forceCollide`** — prevents node overlap, radius = nodeR + 12

Node radius: `√(count / maxCount) × 28 + 8` — sqrt normalisation avoids extremely large nodes for very frequent phrases.

Edge stroke-opacity: `0.2 + (weight / maxWeight) × 0.5` — heavier edges are more visible.

### Hover highlighting

On `mouseenter` of a node:
- Collect the set of directly connected node IDs
- Raise connected edges opacity to 0.9, stroke to indigo; dim unconnected edges to 0.05
- Raise connected nodes fill-opacity to 0.95; dim others to 0.1
- Show tooltip with label + count

On `mouseleave`: restore all to original computed values.

### Click-to-search

Node click:
1. Close graph overlay
2. Set search input value to `d.label`
3. Call `runSearch(d.label)` — same function used by chip taps and manual search

### Caching

The graph SVG is rendered once after the first fetch. Subsequent opens of the overlay re-use the already-rendered SVG (simulation is paused after initial cool-down by D3's built-in alpha decay). A boolean flag `_graphRendered` gates re-rendering.

## Edge cases and failure modes

| Case | Handling |
|---|---|
| Archive has < 2 batches with overlapping phrases | `edges` array is empty; show "not enough data" message instead of graph |
| Endpoint returns error / network failure | Show error message inside overlay; button remains accessible for retry |
| Very dense graph (many edges between few nodes) | 150-edge cap keeps render time acceptable; force distance pulls strongly-connected nodes close |
| Isolated nodes (no edges after cap) | Kept in node list; force center pulls them to the edge of the cluster; hover/click still works |
| Mobile / touch | D3 drag works on touch events; zoom via `d3.zoom` responds to pinch; overlay is `position:fixed inset:0` so it fills the viewport |
| Graph opened while reading panel is open | Graph overlay z-index (202) sits above reading panel (201); reading panel remains open beneath |

## Migration / rollout plan

No DB migration required. The endpoint reads only from existing columns. Safe to deploy alongside current code — the graph button simply won't appear to do anything useful until there are processed batches with titles and gists.

## Open questions

- *(none)*
