"""
Delete orphaned DB records whose source image is no longer in inbox.

Deletion order:
  1. bth_image_tbl rows where any image_path in the batch is missing on disk
  2. img_tbl rows whose filepath is missing on disk

Run as CLI:
    python -m backend.cleanup_missing           # dry run
    python -m backend.cleanup_missing --delete  # actually delete
"""

import json
import sys
from pathlib import Path

from backend.db import get_conn


def delete_missing(dry_run: bool = False) -> dict:
    """
    Returns detailed info about orphaned records.
    When dry_run=True no rows are deleted.
    """
    conn = get_conn()

    all_imgs = conn.execute(
        "SELECT id, filename, filepath, batch_id FROM img_tbl"
    ).fetchall()

    missing_imgs: list[dict] = []
    missing_img_ids: list[int] = []
    missing_batch_ids: set[str] = set()

    for row in all_imgs:
        if not Path(row["filepath"]).exists():
            missing_imgs.append({
                "id": row["id"],
                "filename": row["filename"],
                "filepath": row["filepath"],
                "batch_id": row["batch_id"],
            })
            missing_img_ids.append(row["id"])
            if row["batch_id"]:
                missing_batch_ids.add(row["batch_id"])

    # Also check bth_image_tbl directly — catches batches where img_tbl row
    # may have already been cleaned but the batch record remains.
    orphan_batches: list[dict] = []
    for batch in conn.execute("SELECT batch_id, image_paths FROM bth_image_tbl").fetchall():
        paths = json.loads(batch["image_paths"])
        missing_paths = [p for p in paths if not Path(p).exists()]
        if missing_paths:
            missing_batch_ids.add(batch["batch_id"])
            orphan_batches.append({
                "batch_id": batch["batch_id"],
                "missing_paths": missing_paths,
                "total_paths": len(paths),
            })

    if not dry_run and (missing_img_ids or missing_batch_ids):
        if missing_batch_ids:
            placeholders = ",".join("?" * len(missing_batch_ids))
            conn.execute(
                f"DELETE FROM bth_image_tbl WHERE batch_id IN ({placeholders})",
                list(missing_batch_ids),
            )
        if missing_img_ids:
            placeholders = ",".join("?" * len(missing_img_ids))
            conn.execute(
                f"DELETE FROM img_tbl WHERE id IN ({placeholders})",
                missing_img_ids,
            )
        conn.commit()

    conn.close()
    return {
        "img_rows": len(missing_img_ids),
        "batch_rows": len(missing_batch_ids),
        "missing_images": missing_imgs,
        "orphan_batches": orphan_batches,
        "dry_run": dry_run,
    }


def main():
    dry_run = "--delete" not in sys.argv
    result = delete_missing(dry_run=dry_run)

    if result["img_rows"] == 0 and result["batch_rows"] == 0:
        print("Nothing to clean up — all inbox files are present.")
        return

    prefix = "[DRY RUN] " if dry_run else ""
    print(f"{prefix}img_tbl rows deleted   : {result['img_rows']}")
    print(f"{prefix}bth_image_tbl rows deleted: {result['batch_rows']}")
    if dry_run:
        print("\nRe-run with --delete to apply.")


if __name__ == "__main__":
    main()
