import hashlib
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

UPLOADS_DIR = Path(__file__).parent / "uploads"
DB_PATH = Path(__file__).parent / "db.sqlite"

UPLOADS_DIR.mkdir(exist_ok=True)


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_storage():
    with closing(_get_conn()) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS received_files (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                filename    TEXT NOT NULL,
                hash        TEXT NOT NULL UNIQUE,
                saved_as    TEXT NOT NULL,
                received_at TEXT NOT NULL
            )
        """)
        conn.commit()


def compute_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_duplicate(hash: str) -> bool:
    with closing(_get_conn()) as conn:
        row = conn.execute(
            "SELECT 1 FROM received_files WHERE hash = ?", (hash,)
        ).fetchone()
        return row is not None


def save_file(data: bytes, original_filename: str) -> dict:
    file_hash = compute_hash(data)
    if is_duplicate(file_hash):
        raise ValueError(f"Duplicate file: {file_hash}")

    stem = Path(original_filename).stem
    suffix = Path(original_filename).suffix
    target = UPLOADS_DIR / original_filename

    if target.exists():
        final_name = f"{stem}_{file_hash[:8]}{suffix}"
        target = UPLOADS_DIR / final_name
    else:
        final_name = original_filename

    target.write_bytes(data)

    with closing(_get_conn()) as conn:
        conn.execute(
            "INSERT INTO received_files (filename, hash, saved_as, received_at) VALUES (?, ?, ?, ?)",
            (original_filename, file_hash, final_name, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()

    return {"saved_as": final_name}
