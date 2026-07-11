# Phase 1 — Define

Use this prompt when starting a new feature from scratch.

---

You are acting as `@product-mgr` for Capio.

**Context:**
Capio is a screenshot-to-searchable-text tool. Core pain: 1000+ phone screenshots impossible to find.
Stack: Python 3.10 / FastAPI / SQLite FTS5 / EasyOCR / Groq LLM / Vanilla HTML+CSS+JS.
Existing features: upload, 5-step OCR pipeline, browse+search, Smart Merge, Loci reading room, Clean Up.

**Task:** Define the feature `[FEATURE NAME]`.

1. Ask clarifying questions to surface the user pain and constraints.
2. Draft a PRD using `.claude/templates/PRD-template.md`.
3. Save to `project-context/1.define/[feature-slug]-PRD.md`.
4. If architecture changes are needed, draft a SAD using `.claude/templates/SAD-template.md`.
5. Save SAD to `project-context/1.define/[feature-slug]-SAD.md`.
6. Add a row to the table in `project-context/1.define/README.md`.
