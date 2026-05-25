import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "db.sqlite"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS img_tbl (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            filename   TEXT NOT NULL UNIQUE,
            filepath   TEXT NOT NULL,
            batch_id   TEXT,
            ocr_done   INTEGER NOT NULL DEFAULT 0,
            added_at   TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS bth_image_tbl (
            batch_id     TEXT PRIMARY KEY,
            image_paths  TEXT NOT NULL,
            json_data    TEXT,
            toon_data    TEXT,
            platform     TEXT,
            title        TEXT,
            gist         TEXT,
            md_filename  TEXT,
            processed_at TEXT,
            llm_error    TEXT,
            no_text      INTEGER NOT NULL DEFAULT 0,
            author       TEXT
        );

        CREATE TABLE IF NOT EXISTS classification_feedback (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id      TEXT NOT NULL,
            old_platform  TEXT,
            new_platform  TEXT NOT NULL,
            ocr_text      TEXT,
            comments      TEXT,
            created_at    TEXT NOT NULL
        );
    """)
    conn.commit()

    # Safe migration for existing databases that predate the llm_error column
    try:
        conn.execute("ALTER TABLE bth_image_tbl ADD COLUMN llm_error TEXT")
        conn.commit()
    except Exception:
        pass  # column already exists

    # Safe migration for existing databases that predate the no_text column
    try:
        conn.execute("ALTER TABLE bth_image_tbl ADD COLUMN no_text INTEGER NOT NULL DEFAULT 0")
        conn.commit()
    except Exception:
        pass  # column already exists

    # Safe migration for existing databases that predate the author column
    try:
        conn.execute("ALTER TABLE bth_image_tbl ADD COLUMN author TEXT")
        conn.commit()
    except Exception:
        pass  # column already exists

    conn.close()
