import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "db.sqlite"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS img_tbl (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            filename        TEXT NOT NULL UNIQUE,
            filepath        TEXT NOT NULL,
            batch_id        TEXT,
            ocr_done        INTEGER NOT NULL DEFAULT 0,
            added_at        TEXT NOT NULL,
            screenshot_size TEXT
        );

        CREATE TABLE IF NOT EXISTS bth_image_tbl (
            batch_id        TEXT PRIMARY KEY,
            image_paths     TEXT NOT NULL,
            json_data       TEXT,
            toon_data       TEXT,
            platform        TEXT,
            title           TEXT,
            gist            TEXT,
            md_filename     TEXT,
            processed_at    TEXT,
            llm_error       TEXT,
            no_text         INTEGER NOT NULL DEFAULT 0,
            author          TEXT,
            screenshot_size TEXT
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

    # Safe migration for existing databases that predate the snapshot_date column
    try:
        conn.execute("ALTER TABLE bth_image_tbl ADD COLUMN snapshot_date TEXT")
        conn.commit()
    except Exception:
        pass  # column already exists

    # Safe migration for existing databases that predate the last_viewed_at column
    try:
        conn.execute("ALTER TABLE bth_image_tbl ADD COLUMN last_viewed_at TEXT")
        conn.commit()
    except Exception:
        pass  # column already exists

    # Safe migration for existing databases that predate the deprioritized_at column
    try:
        conn.execute("ALTER TABLE bth_image_tbl ADD COLUMN deprioritized_at TEXT")
        conn.commit()
    except Exception:
        pass  # column already exists

    # Safe migration for existing databases that predate the screenshot_size column
    try:
        conn.execute("ALTER TABLE img_tbl ADD COLUMN screenshot_size TEXT")
        conn.commit()
    except Exception:
        pass  # column already exists

    try:
        conn.execute("ALTER TABLE bth_image_tbl ADD COLUMN screenshot_size TEXT")
        conn.commit()
    except Exception:
        pass  # column already exists

    _init_fts(conn)
    conn.close()


def _init_fts(conn: sqlite3.Connection):
    """Create FTS5 virtual table and sync triggers. Safe to call on existing DBs."""
    conn.executescript("""
        CREATE VIRTUAL TABLE IF NOT EXISTS fts_batches USING fts5(
            batch_id UNINDEXED,
            title,
            gist,
            author,
            merged_text
        );

        CREATE TRIGGER IF NOT EXISTS fts_ai AFTER INSERT ON bth_image_tbl BEGIN
            INSERT INTO fts_batches(rowid, batch_id, title, gist, author, merged_text)
            VALUES (new.rowid, new.batch_id, new.title, new.gist, new.author,
                    json_extract(new.json_data, '$.merged_text'));
        END;

        CREATE TRIGGER IF NOT EXISTS fts_au AFTER UPDATE ON bth_image_tbl BEGIN
            DELETE FROM fts_batches WHERE rowid = old.rowid;
            INSERT INTO fts_batches(rowid, batch_id, title, gist, author, merged_text)
            VALUES (new.rowid, new.batch_id, new.title, new.gist, new.author,
                    json_extract(new.json_data, '$.merged_text'));
        END;

        CREATE TRIGGER IF NOT EXISTS fts_ad AFTER DELETE ON bth_image_tbl BEGIN
            DELETE FROM fts_batches WHERE rowid = old.rowid;
        END;
    """)
    conn.commit()


def rebuild_fts():
    """Full FTS index rebuild from bth_image_tbl. Called at FastAPI startup to sync pre-trigger rows."""
    conn = get_conn()
    conn.execute("DELETE FROM fts_batches")
    conn.execute("""
        INSERT INTO fts_batches(rowid, batch_id, title, gist, author, merged_text)
        SELECT rowid, batch_id, title, gist, author,
               json_extract(json_data, '$.merged_text')
        FROM bth_image_tbl
    """)
    conn.commit()
    conn.close()


_SEARCH_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "is", "was", "are", "were", "be", "been", "has", "have",
    "had", "do", "does", "did", "will", "would", "can", "could", "should", "may",
    "might", "that", "this", "it", "its", "i", "you", "he", "she", "we", "they",
    "my", "your", "our", "their", "not", "no", "so", "as", "if", "up", "out",
    "about", "into", "over", "after", "before", "then", "than", "some", "any",
    "just", "like", "also", "all", "new", "one", "get", "use", "here", "there",
    "when", "how", "what", "who", "which",
}


def search_batches(query: str, limit: int = 20) -> list[dict]:
    """FTS5 full-text search across title, gist, author, and OCR text; also matches batch_id substring."""
    words = [w for w in query.split() if w.lower() not in _SEARCH_STOPWORDS]
    if not words:
        words = query.split()   # all stopwords — search as-is rather than returning nothing
    fts_query = " ".join(f'"{w.replace(chr(34), chr(34)*2)}"' for w in words)
    conn = get_conn()
    try:
        fts_rows = conn.execute("""
            SELECT b.batch_id, b.title, b.gist, b.author, b.platform,
                   b.image_paths, b.md_filename, b.processed_at, b.no_text, b.snapshot_date
            FROM fts_batches f
            JOIN bth_image_tbl b ON b.rowid = f.rowid
            WHERE fts_batches MATCH ?
            ORDER BY rank
            LIMIT ?
        """, (fts_query, limit)).fetchall()
        bid_rows = conn.execute("""
            SELECT batch_id, title, gist, author, platform,
                   image_paths, md_filename, processed_at, no_text, snapshot_date
            FROM bth_image_tbl
            WHERE batch_id LIKE ?
            LIMIT ?
        """, (f"%{query}%", limit)).fetchall()
        seen = set()
        results = []
        for r in (*fts_rows, *bid_rows):
            d = dict(r)
            if d["batch_id"] not in seen:
                seen.add(d["batch_id"])
                results.append(d)
        return results[:limit]
    except Exception:
        return []
    finally:
        conn.close()
