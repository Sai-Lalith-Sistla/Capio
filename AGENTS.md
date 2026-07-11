# Agents

Available personas for this project. Invoke by mentioning the name in your request.
Full definitions are in `.claude/agents/`.

| Persona | File | Owns |
|---|---|---|
| `@backend-eng` | `.claude/agents/backend-eng.md` | FastAPI, SQLite, pipeline, OCR, LLM calls, similarity, recommender |
| `@frontend-eng` | `.claude/agents/frontend-eng.md` | HTML/CSS/JS pages (process, browse, loci, cleanup) |
| `@product-mgr` | `.claude/agents/product-mgr.md` | Features, PRD/SAD authoring, backlog priorities, UX tradeoffs |
| `@qa-eng` | `.claude/agents/qa-eng.md` | Test coverage, security review, edge cases |

## Phase prompts
Structured workflows for each development phase are in `.claude/prompts/`:

| Prompt | When to use |
|---|---|
| `prompt-phase-1-define.md` | Starting a new feature from scratch |
| `prompt-phase-2-build.md` | Implementing a defined feature |
| `prompt-phase-3-deliver.md` | Preparing a release |
