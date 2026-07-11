# Phase 3 — Deliver

Use this prompt when preparing to ship a feature or release.

---

**Task:** Prepare `[FEATURE NAME / version]` for delivery.

1. Run through `CHECKLIST.md` — confirm all Phase 2 items for this feature are checked
2. Verify no open P0 or P1 tasks remain in `project-context/2.build/TASKS.md`
3. Run any tests in `tests/` that cover changed code
4. Document QA findings in `project-context/3.deliver/qa-log-[feature-slug].md`
5. Update `VERSION` file (semver bump)
6. Update `CHANGELOG.md` with a summary of changes
7. Tag the release: `git tag v[version]`
8. Check `CHECKLIST.md` Phase 3 items for this release
