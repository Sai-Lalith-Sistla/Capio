# Phase 2 — Build

Use this prompt when implementing a defined feature.

---

Before writing any code:
1. Read `project-context/1.define/[feature-slug]-PRD.md`
2. Read `project-context/1.define/[feature-slug]-SAD.md` (if it exists)
3. Read the relevant always-on rules in `.claude/rules/`

**Task:** Implement `[FEATURE NAME]` for Capio.

**Steps:**
1. Review current state of all affected files
2. Implement backend changes (follow `coding-standards.mdc`, `pipeline.mdc`)
3. Implement frontend changes (follow `frontend-chrome.mdc`)
4. All API responses use TOON format (`output-format.mdc`)
5. Update `project-context/2.build/api.md` if new endpoints were added or modified
6. Update `project-context/2.build/schema.md` if DB schema changed
7. Update `project-context/2.build/pipeline.md` if a pipeline step changed
8. Mark completed tasks in `project-context/2.build/TASKS.md`
9. Add a row to `CHECKLIST.md` under Phase 2

---

## Definition of Done

Do not report the implementation as complete until every applicable box is checked:

- [ ] All new or modified endpoints documented in `project-context/2.build/api.md`
- [ ] All DB column additions or changes documented in `project-context/2.build/schema.md` — column table, status flow diagram, and useful queries
- [ ] Pipeline step changes documented in `project-context/2.build/pipeline.md`
- [ ] `project-context/2.build/TASKS.md` item marked complete
- [ ] `CHECKLIST.md` updated
- [ ] No raw JSON returned anywhere in new code (TOON only)
- [ ] No string-interpolated SQL in new code
