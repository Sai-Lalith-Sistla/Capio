---
name: LLM Step 5 — Join and Clean Instead of Summarise
type: PRD
status: Draft — investigation required before Approved
author: product-mgr
date: 2026-06-10
sad: N/A — SAD to follow after investigation completes
---

# PRD — LLM Step 5: Join-and-Clean Behaviour

## Problem Statement

Step 5 (`generate-text`) sends the merged OCR text to Groq and receives back a `title`, `gist`, and archive body. The body currently reads as a condensed summary written by the LLM — it rephrases, compresses, and adds transitions. The desired behaviour is to preserve the original content: join the raw text from all pages, remove OCR noise (stray characters, artefacts, repeated OCR typos), but output the author's own words, not the LLM's.

## Goals

- Archive body reflects what the original author wrote, not what the LLM thought about it
- OCR noise removed (artefacts, duplicate lines, stray characters from image edges)
- `title` and `gist` fields unchanged — summarisation is appropriate there
- No data loss: every meaningful sentence in the source should survive into the archive

## Non-Goals

- Translation or language normalisation
- Grammar correction beyond removing obvious OCR garble
- Changing the archive Markdown structure

## Investigation Required Before Implementation

**Do not change any code until this investigation is complete.** Evaluate the following approaches and document findings in `project-context/3.deliver/llm-join-clean-investigation.md`:

1. **Instruction variant** — Add explicit directive to the body prompt: "Do not summarise, rephrase, or add any of your own sentences. Output only the author's original words, cleaned of OCR noise."
2. **Separated body field** — Split the current prompt into two calls: (a) title + gist as today, (b) a second prompt with only the join-and-clean directive for the body, using a different system prompt that frames the task as a copyeditor not a summariser.
3. **Few-shot examples** — Add 1–2 examples to the prompt showing raw OCR input → clean joined output (not a summary).
4. **Model comparison** — Test whether a different Groq model (e.g. `llama-3.1-8b-instant` vs `llama-3.3-70b-versatile`) responds better to preservation instructions.

## Acceptance Criteria (post-investigation)

- [ ] Archive body for a 3-page scrolled LinkedIn post contains all meaningful paragraphs from all 3 pages
- [ ] No LLM-authored sentences in the body (verifiable by comparing against OCR source text)
- [ ] OCR noise removed: stray single characters, repeated header/footer lines, navigation chrome text
- [ ] `title` and `gist` continue to work as before
- [ ] No increase in Groq API calls per batch (combined prompt preferred over two separate calls)

## Open Questions

- Which investigation approach wins? To be answered by the investigation doc before SAD is written.
