---
name: Loci — Content Usefulness Feedback
type: PRD
status: Approved
author: product-mgr
date: 2026-06-10
sad: loci-usefulness-feedback-SAD.md
---

# PRD — Loci: Content Usefulness Feedback

## Problem Statement

After reading a note in the Loci panel, the user has no way to tell the system whether it was worth reading. The only available action — "Mark as unread" — is a blunt instrument: it resurfaces everything equally with no quality signal. The recommender has no negative feedback path, so low-value notes keep cycling back.

## Goals

- Replace the "Mark as unread" button with a more meaningful two-way feedback action
- Give the recommender a negative signal (deprioritise) alongside the existing positive one (resurface)
- Keep the interaction lightweight — one tap, no modal

## Non-Goals

- No ML-based learning or collaborative filtering
- Feedback is per-user, local only — not shared externally
- No bulk deprioritisation (per-note action only)

## User Stories

- As a user finishing a note, I want to mark it useful so it comes back into my reading list
- As a user finishing a note, I want to dismiss it to the bottom so I stop seeing it without deleting it
- As a user who wrongly dismissed a note, I want to reverse that by marking it useful

## Acceptance Criteria

- [ ] The "Mark as unread" button is removed from the reading panel toolbar
- [ ] In its place: the label **"Is this markdown useful?"** followed by a ✓ button and a ✗ button (desktop / laptop)
- [ ] On mobile (< 640px): label reads **"Useful?"** — same two buttons
- [ ] **✓ (Useful):** resets `last_viewed_at` to NULL; if the note was deprioritised, also clears `deprioritized_at`. Panel closes.
- [ ] **✗ (Not useful):** sets `deprioritized_at` to current UTC timestamp. Panel closes.
- [ ] Deprioritised notes appear at the **bottom** of the Loci recommendations list, visually muted
- [ ] A deprioritised note that is later ticked (✓) is fully restored — `deprioritized_at` cleared, `last_viewed_at` reset to NULL
- [ ] Behaviour is consistent whether the note has an archive `.md` file or is showing raw OCR fallback text

## UX / Flow Notes

**Reading panel toolbar (current):**
`Save as PDF` · `Mark as unread` · `✕ Close`

**Reading panel toolbar (after):**
`Save as PDF` · `Is this markdown useful? ✓ ✗` · `✕ Close`

**Mobile toolbar:**
`Save as PDF` · `Useful? ✓ ✗` · `✕ Close`

Both buttons close the panel on tap (same behaviour as the current "Mark as unread").

Deprioritised cards in the recommendations list: same card layout, opacity reduced (e.g. `opacity: 0.45`), no teal unread badge, sorted after all non-deprioritised cards regardless of RFM score.

## Open Questions

- *(none — all resolved in definition session)*
