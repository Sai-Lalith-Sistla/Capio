---
name: Loci — Topic Knowledge Graph
type: PRD
status: Draft
author: product-mgr
date: 2026-06-29
sad: loci-knowledge-graph-SAD.md
---

# PRD — Loci: Topic Knowledge Graph

## Problem Statement

The Loci page surfaces reading recommendations and topic chips, but each topic chip is an isolated label — the user cannot see *how topics relate to each other*. The recommender treats every batch independently; there is no concept of topic neighborhoods. A user interested in "machine learning" has no way to discover that their archive also contains related material on "neural networks" or "model training" without already knowing to search for it.

The chips row answers "what topics do I have?" — it does not answer "how are my topics connected?" That second question is currently unanswerable.

## Goals

- Make topic co-occurrence relationships visible as an interactive graph
- Give users an alternative exploration path beyond keyword search and chip taps
- Let a single click on a graph node trigger the existing FTS5 search for that topic
- Require no new pipeline steps and no changes to the DB schema

## Non-Goals

- No ML-based graph embeddings or collaborative filtering
- No graph persistence — recomputed on demand from existing title/gist data
- No editing of the graph (adding/removing nodes or edges manually)
- No cross-user graph sharing
- The graph does not *replace* the existing chip or recommendation system

## User Stories

- As a user browsing Loci, I want to see how my topics cluster so I can discover related content I forgot I saved
- As a user looking at the graph, I want to click a node and immediately see search results for that topic
- As a user, I want to zoom in on dense clusters and drag nodes to explore the layout

## Acceptance Criteria

- [ ] A clearly labelled button ("Explore topic graph") appears in the Loci hero zone below the search input
- [ ] Clicking the button opens a full-screen overlay (same slide-up pattern as the reading panel)
- [ ] The overlay shows a force-directed graph of topic phrases as nodes and co-occurrence relationships as edges
- [ ] Node size reflects how many batches contain that topic (larger = more frequent)
- [ ] Edge thickness/opacity reflects co-occurrence strength (heavier = more batches share both topics)
- [ ] Hovering a node highlights it and its direct neighbours; non-neighbours dim
- [ ] A tooltip on hover shows the topic label and batch count
- [ ] Clicking a node closes the graph and runs a search for that topic (same behaviour as a chip tap)
- [ ] The graph supports zoom (scroll wheel) and pan (drag on background)
- [ ] Individual nodes can be dragged to rearrange the layout
- [ ] ESC closes the overlay (consistent with reading panel and image modal)
- [ ] A loading state is shown while the graph data is fetching
- [ ] If fewer than 2 topics have enough data to form any edge, a "not enough data" message is shown instead of an empty graph
- [ ] On mobile (< 640 px) the overlay and graph are still accessible and usable (touch drag and pinch-zoom)

## UX / Flow Notes

**Entry point:** below the search input in the hero zone
```
[chips row]
[search input                                    ]
[  🔗 Explore topic graph          ← small button]
```

**Overlay header:**
```
🔗 Topic Knowledge Graph
Click a node to search · Scroll to zoom · Drag to rearrange    [×]
```

**Graph behaviour:**
- The graph is rendered once per page load and cached (no re-fetch on close and reopen)
- Nodes are coloured in indigo; saturation scales with frequency
- Clicking a node: graph overlay closes, search input fills with the topic label, search runs
- The graph is not aware of the current search/chip state — it always shows the full archive graph

**Empty / insufficient-data state:**
```
Not enough data yet — process more screenshots to see topic connections.
```

## Open Questions

- *(none — all resolved in definition session)*
