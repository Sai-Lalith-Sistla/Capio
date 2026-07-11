---
name: Bulk Folder Import (ingest.py)
type: SAD
status: Approved
prd: bulk-import-PRD.md
date: 2026-06-10
---

# SAD — Bulk Folder Import (`backend/ingest.py`)

## Overview

`backend/ingest.py` is a standalone CLI script that copies images from a source folder into `backend/inbox/`, then calls each pipeline step in sequence by importing and calling the same functions used by `api.py`. No HTTP requests — direct function calls and DB access.

## Components affected

| Component | Change |
|---|---|
| `backend/ingest.py` | NEW — CLI entry point |

No changes to `api.py`, `db.py`, or any pipeline module. `ingest.py` imports and calls existing functions directly.

## Entry point

```bash
python -m backend.ingest <folder_path> [--dry-run]
```

## Implementation outline

```python
# backend/ingest.py

def copy_to_inbox(folder: Path, dry_run: bool) -> list[Path]:
    """Copy supported images from folder to backend/inbox/, skip existing."""

def run_pipeline(dry_run: bool) -> bool:
    """Run steps 1–5 in order. Return False on first failure."""
    steps = [
        ("Scan inbox",        scan_inbox),
        ("Batch classify",    batch_classify),
        ("OCR",               run_ocr),          # blocking version
        ("Identify platform", identify_platform),
        ("Generate text",     generate_text),     # blocking version
    ]
    for name, fn in steps:
        result = fn()
        print(f"  {name}: {result['status']} — {result.get('count', '')} records")
        if result["status"] == "error":
            print(f"  ✗ Stopped at: {name} — {result.get('detail', '')}")
            return False
    return True

if __name__ == "__main__":
    # argparse: positional folder_path, optional --dry-run
    # copy_to_inbox → run_pipeline → exit 0/1
```

## Pipeline function imports

Each step function already exists in `api.py` as a FastAPI endpoint handler. Extract the core logic into importable functions, or call them via the existing `db.get_conn()` pattern directly from `ingest.py`. Prefer extracting shared helpers over duplicating logic.

## Dry-run output (example)

```
Dry run — no files will be copied or processed.
Found 47 images in /Users/x/screenshots/
  3 already exist in inbox (will skip)
  44 will be copied
```

## Edge cases

| Case | Handling |
|---|---|
| Folder not found | `sys.exit(1)` with clear message |
| No supported images in folder | Print warning, exit 0 (not an error) |
| File already in inbox (same name) | Skip silently (logged in summary count) |
| Pipeline step fails mid-run | Print which step failed and why, exit 1; already-processed batches remain intact (per-batch commits) |
| Server running simultaneously | SQLite WAL mode handles concurrent access; no conflict |
