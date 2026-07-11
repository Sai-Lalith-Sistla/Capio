import asyncio
import io
import json
import os
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from groq import Groq, BadRequestError as GroqBadRequestError
from pydantic import BaseModel
from PIL import Image
import backend.storage as storage
import backend.db as db
from backend.prompts import ocr_cleanup_prompt, retitle_prompt
from backend.classifier import classify_platform
import backend.recommender as recommender
import backend.similarity as similarity

LLM_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"
LLM_MAX_TOKENS = -1  # -1 = no limit; set to a positive int to cap content output length

_groq_client: Groq | None = None


def _repair_groq_json(text: str) -> dict | None:
    """Fix the common model error where the closing `"` is missing before the final `}`."""
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    stripped = text.rstrip()
    # Model often writes `}}` or `}` without closing the last string value first.
    for bad, fix in [("}}",  '"}'), ("}", '"}')]:
        if stripped.endswith(bad):
            try:
                return json.loads(stripped[: -len(bad)] + fix)
            except json.JSONDecodeError:
                pass
    return None


def _backfill_snapshot_date():
    """Populate snapshot_date for batches that predate the column, parsing from image filenames."""
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT batch_id, image_paths FROM bth_image_tbl WHERE snapshot_date IS NULL"
    ).fetchall()
    updated = 0
    for row in rows:
        d = _batch_date(row["image_paths"])
        if d:
            conn.execute(
                "UPDATE bth_image_tbl SET snapshot_date = ? WHERE batch_id = ?",
                (d, row["batch_id"]),
            )
            updated += 1
    if updated:
        conn.commit()
    conn.close()


def _backfill_screenshot_sizes():
    """Populate screenshot_size for img_tbl and bth_image_tbl rows that predate the column."""
    conn = db.get_conn()
    try:
        # 1. Per-image classification
        img_rows = conn.execute(
            "SELECT id, filepath FROM img_tbl WHERE screenshot_size IS NULL"
        ).fetchall()
        for row in img_rows:
            size_cat = _get_size_category(row["filepath"])
            if size_cat:
                conn.execute(
                    "UPDATE img_tbl SET screenshot_size = ? WHERE id = ?",
                    (size_cat, row["id"]),
                )
        if img_rows:
            conn.commit()

        # 2. Batch aggregation from img_tbl
        batch_rows = conn.execute(
            "SELECT batch_id FROM bth_image_tbl WHERE screenshot_size IS NULL"
        ).fetchall()
        for row in batch_rows:
            size_rows = conn.execute(
                "SELECT screenshot_size FROM img_tbl WHERE batch_id = ? AND screenshot_size IS NOT NULL",
                (row["batch_id"],),
            ).fetchall()
            batch_size = _aggregate_size([r["screenshot_size"] for r in size_rows])
            if batch_size:
                conn.execute(
                    "UPDATE bth_image_tbl SET screenshot_size = ? WHERE batch_id = ?",
                    (batch_size, row["batch_id"]),
                )
        if batch_rows:
            conn.commit()
    finally:
        conn.close()


def _backfill_author():
    """Populate author from existing MD files for batches that predate the author column."""
    archive = Path(__file__).parent / "archive"
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT batch_id, md_filename FROM bth_image_tbl WHERE author IS NULL AND md_filename IS NOT NULL"
    ).fetchall()
    updated = 0
    for row in rows:
        md_path = archive / row["md_filename"]
        if not md_path.exists():
            continue
        for line in md_path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\*\*Author:\*\*\s*(.+)", line)
            if m:
                conn.execute(
                    "UPDATE bth_image_tbl SET author = ? WHERE batch_id = ?",
                    (m.group(1).strip(), row["batch_id"]),
                )
                updated += 1
                break
    if updated:
        conn.commit()
    conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _groq_client
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY environment variable is not set — set it before starting the server")
    _groq_client = Groq(api_key=api_key)
    db.init_db()
    db.rebuild_fts()
    storage.init_storage()
    _backfill_snapshot_date()
    _backfill_author()
    _backfill_screenshot_sizes()
    yield


app = FastAPI(lifespan=lifespan)

MIN_TEXT_CHARS = 20

STATIC  = Path(__file__).parent / "static"
INBOX   = Path(__file__).parent / "inbox"
ARCHIVE = Path(__file__).parent / "archive"
INBOX.mkdir(exist_ok=True)
ARCHIVE.mkdir(exist_ok=True)
app.mount("/inbox-files", StaticFiles(directory=str(INBOX)), name="inbox-files")

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


# ── Pages ────────────────────────────────────────────────────────────────────

@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")

@app.get("/upload")
def upload_page():
    return FileResponse(STATIC / "upload.html")

@app.get("/process")
def process_page():
    return FileResponse(STATIC / "process.html")

@app.get("/cleanup")
def cleanup_page():
    return FileResponse(STATIC / "cleanup.html")

@app.get("/browse")
def browse_page():
    return FileResponse(STATIC / "browse.html")

@app.get("/loci")
def loci_page():
    return FileResponse(STATIC / "loci.html")


# ── Health ───────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}


# ── Search ───────────────────────────────────────────────────────────────────

@app.get("/search")
def search(q: str, limit: int = 20):
    if not q or not q.strip():
        raise HTTPException(status_code=422, detail="query parameter 'q' is required")
    results = db.search_batches(q.strip(), limit=min(limit, 100))
    return {"query": q, "count": len(results), "results": results}


# ── Upload endpoints ──────────────────────────────────────────────────────────

@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    data = await file.read()
    file_hash = storage.compute_hash(data)
    if storage.is_duplicate(file_hash):
        return {"status": "duplicate"}
    result = storage.save_file(data, file.filename)
    return {"status": "received", "saved_as": result["saved_as"]}

@app.post("/inbox")
async def inbox_upload(file: UploadFile = File(...)):
    data = await file.read()
    resolved = _resolve_filename(data, file.filename)
    dest = INBOX / resolved
    if dest.exists():
        return {"status": "exists", "filename": resolved}
    dest.write_bytes(data)
    return {"status": "saved", "filename": resolved}


def _resolve_filename(data: bytes, original: str) -> str:
    """Use EXIF DateTimeOriginal to build a Screenshot_YYYYMMDD_HHMMSS name.
    Falls back to the original filename if EXIF is missing or unreadable."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            exif = img._getexif()
            if exif:
                for tag in (36867, 306):  # DateTimeOriginal, DateTime
                    if tag in exif:
                        dt = datetime.strptime(exif[tag], "%Y:%m:%d %H:%M:%S")
                        suffix = Path(original).suffix or ".jpg"
                        return f"Screenshot_{dt.strftime('%Y%m%d_%H%M%S')}{suffix}"
    except Exception:
        pass
    return original


# ── Pipeline step 1: scan inbox → img_tbl ────────────────────────────────────

@app.post("/process/scan-inbox")
def scan_inbox():
    conn = db.get_conn()
    added = 0
    already = 0
    now = datetime.now(timezone.utc).isoformat()
    for f in INBOX.iterdir():
        if f.suffix.lower() in IMAGE_EXTS:
            try:
                size_cat = _get_size_category(f)
                conn.execute(
                    "INSERT INTO img_tbl (filename, filepath, added_at, screenshot_size) VALUES (?, ?, ?, ?)",
                    (f.name, str(f), now, size_cat),
                )
                added += 1
            except sqlite3.IntegrityError:
                already += 1
    conn.commit()
    conn.close()
    return {"added": added, "already_registered": already}


def _get_size_category(path) -> str | None:
    """Return screenshot_size category for an image file, or None on failure."""
    from backend.extractors.image import classify_size
    try:
        with Image.open(path) as img:
            w, h = img.size
        return classify_size(w, h)
    except Exception:
        return None


# ── Pipeline step 2: group continuous shots → batch_id ───────────────────────

def _raise_if_missing(paths: list[str]):
    missing = [p for p in paths if not Path(p).exists()]
    if missing:
        raise HTTPException(status_code=422, detail={
            "error": "file_not_found",
            "missing": missing,
            "message": f"{len(missing)} file(s) not found in inbox — they may have been deleted manually.",
        })


@app.post("/process/batch-classify")
def batch_classify():
    from backend.extractors.image import are_continuous_screenshots

    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT id, filename, filepath, screenshot_size FROM img_tbl WHERE batch_id IS NULL ORDER BY filename"
        ).fetchall()

        if not rows:
            return {"batches_created": 0, "images_grouped": 0}

        paths = [r["filepath"] for r in rows]
        _raise_if_missing(paths)

        batches: list[list[int]] = []
        current = [0]
        for i in range(1, len(paths)):
            if are_continuous_screenshots([paths[current[-1]], paths[i]]):
                current.append(i)
            else:
                batches.append(current)
                current = [i]
        batches.append(current)

        for batch_indices in batches:
            batch_id = str(uuid.uuid4())
            batch_paths = [paths[i] for i in batch_indices]
            snapshot_date = _batch_date(json.dumps(batch_paths))
            sizes = [rows[i]["screenshot_size"] for i in batch_indices if rows[i]["screenshot_size"]]
            batch_size = _aggregate_size(sizes)
            for idx in batch_indices:
                conn.execute(
                    "UPDATE img_tbl SET batch_id = ? WHERE id = ?",
                    (batch_id, rows[idx]["id"]),
                )
            conn.execute(
                "INSERT OR IGNORE INTO bth_image_tbl (batch_id, image_paths, snapshot_date, screenshot_size) VALUES (?, ?, ?, ?)",
                (batch_id, json.dumps(batch_paths), snapshot_date, batch_size),
            )

        conn.commit()
        return {"batches_created": len(batches), "images_grouped": len(rows)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail={"error": "internal", "message": str(e)})
    finally:
        conn.close()


# ── Pipeline step 3: EasyOCR → json_data + toon_data ─────────────────────────

@app.post("/process/ocr")
def run_ocr():
    from backend.extractors.image import extract

    conn = db.get_conn()
    try:
        batches = conn.execute(
            "SELECT batch_id, image_paths FROM bth_image_tbl WHERE json_data IS NULL"
        ).fetchall()

        # Pre-check all paths before starting any OCR
        all_paths = [p for b in batches for p in json.loads(b["image_paths"])]
        _raise_if_missing(all_paths)

        processed = 0
        no_text_count = 0
        summaries = []
        now = datetime.now(timezone.utc).isoformat()

        for batch in batches:
            batch_id = batch["batch_id"]
            paths = json.loads(batch["image_paths"])

            images_data = []
            for path in paths:
                result = extract(path, gpu=True)
                images_data.append({"path": path, **result})

            merged_text = "\n\n".join(d["text"] for d in images_data)
            is_no_text = len(merged_text.strip()) < MIN_TEXT_CHARS
            ocr_json = json.dumps({
                "batch_id": batch_id,
                "images": images_data,
                "merged_text": merged_text,
            })
            toon = _to_toon(batch_id, images_data)

            conn.execute(
                "UPDATE bth_image_tbl SET json_data = ?, toon_data = ?, processed_at = ?, no_text = ? WHERE batch_id = ?",
                (ocr_json, toon, now, int(is_no_text), batch_id),
            )
            conn.execute(
                "UPDATE img_tbl SET ocr_done = 1 WHERE batch_id = ?",
                (batch_id,),
            )
            conn.commit()
            summaries.append({
                "batch_id": batch_id[:8],
                "image_count": len(paths),
                "char_count": len(merged_text),
                "no_text": is_no_text,
            })
            processed += 1
            if is_no_text:
                no_text_count += 1

        return {"batches_processed": processed, "no_text_count": no_text_count, "summary": summaries}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail={"error": "internal", "message": str(e)})
    finally:
        conn.close()


def _to_toon(batch_id: str, images_data: list) -> str:
    lines = [f"batch_id: {batch_id}"]
    lines.append("images:")
    for d in images_data:
        lines.append(f"  path: {d['path']}")
        lines.append("  blocks:")
        for b in d.get("blocks", []):
            lines.append(f"    {b['text']} | {b['confidence']}")
    return "\n".join(lines)


def _run_ocr_for_batch(paths: list[str]) -> list[dict]:
    """Blocking EasyOCR work — called via asyncio.to_thread."""
    from backend.extractors.image import extract
    return [{"path": p, **extract(p, gpu=True)} for p in paths]


def _run_llm_for_batch(client: Groq, batch_id: str, merged_text: str, platform_label: str) -> dict:
    """Blocking Groq call — called via asyncio.to_thread."""
    try:
        kwargs: dict = dict(
            model=LLM_MODEL,
            response_format={"type": "json_object"},
            messages=ocr_cleanup_prompt(platform_label, merged_text),
        )
        if LLM_MAX_TOKENS != -1:
            kwargs["max_tokens"] = LLM_MAX_TOKENS
        response = client.chat.completions.create(**kwargs)
        try:
            return json.loads(response.choices[0].message.content)
        except (json.JSONDecodeError, IndexError):
            return {"title": f"Note {batch_id[:8]}", "gist": "", "content": merged_text}
    except GroqBadRequestError as e:
        body = e.body or {}
        err = body.get("error", {})
        if err.get("code") == "json_validate_failed":
            result = _repair_groq_json(err.get("failed_generation", ""))
            if result is not None:
                return result
        return {"title": f"Note {batch_id[:8]}", "gist": "", "content": merged_text}


_SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


@app.get("/process/ocr/stream")
async def run_ocr_stream(batch_ids: str = ""):
    conn = db.get_conn()
    if batch_ids:
        ids = [bid.strip() for bid in batch_ids.split(",") if bid.strip()]
        if ids:
            placeholders = ",".join("?" * len(ids))
            batches = conn.execute(
                f"SELECT batch_id, image_paths FROM bth_image_tbl WHERE json_data IS NULL AND batch_id IN ({placeholders})",
                ids,
            ).fetchall()
        else:
            batches = []
    else:
        batches = conn.execute(
            "SELECT batch_id, image_paths FROM bth_image_tbl WHERE json_data IS NULL"
        ).fetchall()
    all_paths = [p for b in batches for p in json.loads(b["image_paths"])]
    missing = [p for p in all_paths if not Path(p).exists()]

    async def _gen():
        try:
            if not batches:
                yield f"data: {json.dumps({'type': 'done', 'processed': 0, 'errors': 0, 'no_text': 0})}\n\n"
                return
            if missing:
                yield f"data: {json.dumps({'type': 'error', 'error': 'file_not_found', 'missing': missing, 'message': f'{len(missing)} file(s) not found — run Clean Up first'})}\n\n"
                return

            total = len(batches)
            processed = errors = no_text_count = 0
            now = datetime.now(timezone.utc).isoformat()

            for n, batch in enumerate(batches, 1):
                batch_id = batch["batch_id"]
                paths = json.loads(batch["image_paths"])
                yield f"data: {json.dumps({'type': 'progress', 'n': n, 'total': total, 'batch_id': batch_id[:8]})}\n\n"
                try:
                    images_data = await asyncio.to_thread(_run_ocr_for_batch, paths)
                    merged_text = "\n\n".join(d["text"] for d in images_data)
                    is_no_text = len(merged_text.strip()) < MIN_TEXT_CHARS
                    ocr_json = json.dumps({"batch_id": batch_id, "images": images_data, "merged_text": merged_text})
                    toon = _to_toon(batch_id, images_data)
                    conn.execute(
                        "UPDATE bth_image_tbl SET json_data = ?, toon_data = ?, processed_at = ?, no_text = ? WHERE batch_id = ?",
                        (ocr_json, toon, now, int(is_no_text), batch_id),
                    )
                    conn.execute("UPDATE img_tbl SET ocr_done = 1 WHERE batch_id = ?", (batch_id,))
                    conn.commit()
                    processed += 1
                    if is_no_text:
                        no_text_count += 1
                    yield f"data: {json.dumps({'type': 'batch', 'n': n, 'total': total, 'batch_id': batch_id[:8], 'status': 'done', 'image_count': len(paths), 'char_count': len(merged_text), 'no_text': is_no_text})}\n\n"
                except Exception as e:
                    errors += 1
                    yield f"data: {json.dumps({'type': 'batch', 'n': n, 'total': total, 'batch_id': batch_id[:8], 'status': 'error', 'error': str(e)})}\n\n"

            yield f"data: {json.dumps({'type': 'done', 'processed': processed, 'errors': errors, 'no_text': no_text_count})}\n\n"
        finally:
            conn.close()

    return StreamingResponse(_gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


@app.get("/process/generate-text/stream")
async def generate_text_stream(batch_ids: str = ""):
    client = _groq_client
    conn = db.get_conn()
    if batch_ids:
        ids = [bid.strip() for bid in batch_ids.split(",") if bid.strip()]
        if ids:
            placeholders = ",".join("?" * len(ids))
            batches = conn.execute(
                "SELECT batch_id, json_data, platform FROM bth_image_tbl "
                "WHERE json_data IS NOT NULL AND md_filename IS NULL AND no_text = 0"
                f" AND batch_id IN ({placeholders})",
                ids,
            ).fetchall()
        else:
            batches = []
    else:
        batches = conn.execute(
            "SELECT batch_id, json_data, platform FROM bth_image_tbl "
            "WHERE json_data IS NOT NULL AND md_filename IS NULL AND no_text = 0"
        ).fetchall()

    async def _gen():
        try:
            if not batches:
                yield f"data: {json.dumps({'type': 'done', 'processed': 0, 'errors': 0})}\n\n"
                return

            total = len(batches)
            processed = errors = 0

            for n, batch in enumerate(batches, 1):
                batch_id = batch["batch_id"]
                yield f"data: {json.dumps({'type': 'progress', 'n': n, 'total': total, 'batch_id': batch_id[:8]})}\n\n"
                try:
                    data = json.loads(batch["json_data"])
                    merged_text = data.get("merged_text", "")
                    platform_label = ", ".join(json.loads(batch["platform"] or '["unknown"]'))

                    result = await asyncio.to_thread(_run_llm_for_batch, client, batch_id, merged_text, platform_label)

                    date_suffix = datetime.now(timezone.utc).strftime("%Y%m%d")
                    slug = result.get("slug") or batch_id[:8]
                    md_filename, md_path = _unique_md_path(slug, date_suffix)

                    author = result.get("author")
                    author_line = f"**Author:** {author}  \n" if author else ""
                    md_path.write_text(
                        f"# {result['title']}\n\n"
                        f"**Platform:** {platform_label}  \n"
                        f"{author_line}"
                        f"**Gist:** {result['gist']}\n\n"
                        f"---\n\n"
                        f"{result['content']}\n",
                        encoding="utf-8",
                    )
                    conn.execute(
                        "UPDATE bth_image_tbl SET title = ?, gist = ?, author = ?, md_filename = ?, processed_at = ?, llm_error = NULL WHERE batch_id = ?",
                        (result["title"], result["gist"], result.get("author"), md_filename,
                         datetime.now(timezone.utc).isoformat(), batch_id),
                    )
                    conn.commit()
                    processed += 1
                    yield f"data: {json.dumps({'type': 'batch', 'n': n, 'total': total, 'batch_id': batch_id[:8], 'status': 'done', 'title': result['title'], 'gist': result.get('gist', ''), 'platform': platform_label, 'md_filename': md_filename})}\n\n"
                except Exception as e:
                    error_msg = str(e)
                    errors += 1
                    try:
                        conn.execute("UPDATE bth_image_tbl SET llm_error = ? WHERE batch_id = ?", (error_msg, batch_id))
                        conn.commit()
                    except Exception:
                        pass
                    yield f"data: {json.dumps({'type': 'batch', 'n': n, 'total': total, 'batch_id': batch_id[:8], 'status': 'error', 'error': error_msg})}\n\n"

            yield f"data: {json.dumps({'type': 'done', 'processed': processed, 'errors': errors})}\n\n"
        finally:
            conn.close()

    return StreamingResponse(_gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


# ── Pipeline step 4: classify platform ───────────────────────────────────────

@app.post("/process/identify-platform")
def identify_platform(batch_ids: str = ""):
    conn = db.get_conn()
    if batch_ids:
        ids = [bid.strip() for bid in batch_ids.split(",") if bid.strip()]
        if ids:
            placeholders = ",".join("?" * len(ids))
            batches = conn.execute(
                "SELECT batch_id, json_data, image_paths FROM bth_image_tbl "
                "WHERE json_data IS NOT NULL AND platform IS NULL AND no_text = 0"
                f" AND batch_id IN ({placeholders})",
                ids,
            ).fetchall()
        else:
            batches = []
    else:
        batches = conn.execute(
            "SELECT batch_id, json_data, image_paths FROM bth_image_tbl "
            "WHERE json_data IS NOT NULL AND platform IS NULL AND no_text = 0"
        ).fetchall()

    classified = 0
    results = []
    for batch in batches:
        data = json.loads(batch["json_data"])
        merged = data.get("merged_text", "").lower()
        platform_json = classify_platform(merged)    # JSON array string
        platforms     = json.loads(platform_json)    # list for API response
        image_count   = len(json.loads(batch["image_paths"]))
        conn.execute(
            "UPDATE bth_image_tbl SET platform = ? WHERE batch_id = ?",
            (platform_json, batch["batch_id"]),
        )
        results.append({
            "batch_id": batch["batch_id"][:8],
            "platform": platforms,
            "image_count": image_count,
        })
        classified += 1

    conn.commit()
    conn.close()
    return {"classified": classified, "results": results}


@app.post("/cleanup/missing")
def cleanup_missing(dry_run: bool = False):
    from backend.cleanup_missing import delete_missing
    return delete_missing(dry_run=dry_run)


@app.post("/admin/backfill-screenshot-sizes")
def backfill_screenshot_sizes_endpoint():
    """Backfill screenshot_size for img_tbl and bth_image_tbl rows that predate the column.
    Safe to call multiple times — only touches rows where screenshot_size IS NULL."""
    conn = db.get_conn()
    img_updated = 0
    batch_updated = 0
    try:
        img_rows = conn.execute(
            "SELECT id, filepath FROM img_tbl WHERE screenshot_size IS NULL"
        ).fetchall()
        for row in img_rows:
            size_cat = _get_size_category(row["filepath"])
            if size_cat:
                conn.execute(
                    "UPDATE img_tbl SET screenshot_size = ? WHERE id = ?",
                    (size_cat, row["id"]),
                )
                img_updated += 1
        if img_updated:
            conn.commit()

        batch_rows = conn.execute(
            "SELECT batch_id FROM bth_image_tbl WHERE screenshot_size IS NULL"
        ).fetchall()
        for row in batch_rows:
            size_rows = conn.execute(
                "SELECT screenshot_size FROM img_tbl WHERE batch_id = ? AND screenshot_size IS NOT NULL",
                (row["batch_id"],),
            ).fetchall()
            batch_size = _aggregate_size([r["screenshot_size"] for r in size_rows])
            if batch_size:
                conn.execute(
                    "UPDATE bth_image_tbl SET screenshot_size = ? WHERE batch_id = ?",
                    (batch_size, row["batch_id"]),
                )
                batch_updated += 1
        if batch_updated:
            conn.commit()
    finally:
        conn.close()

    return {
        "img_tbl_updated": img_updated,
        "bth_image_tbl_updated": batch_updated,
    }


@app.get("/api/stats")
def get_stats():
    conn = db.get_conn()
    try:
        total_batches = conn.execute("SELECT COUNT(*) FROM bth_image_tbl").fetchone()[0]
        total_images  = conn.execute("SELECT COUNT(*) FROM img_tbl").fetchone()[0]
        platforms = [
            dict(r) for r in conn.execute(
                "SELECT je.value as platform, COUNT(*) as count "
                "FROM bth_image_tbl, json_each(COALESCE(bth_image_tbl.platform, '[\"unknown\"]')) je "
                "GROUP BY je.value ORDER BY count DESC"
            ).fetchall()
        ]
        by_month = [
            dict(r) for r in conn.execute(
                "SELECT substr(processed_at,1,7) as month, COUNT(*) as count "
                "FROM bth_image_tbl WHERE processed_at IS NOT NULL "
                "GROUP BY month ORDER BY month"
            ).fetchall()
        ]
        top_authors = [
            dict(r) for r in conn.execute(
                "SELECT author, COUNT(*) as count FROM bth_image_tbl "
                "WHERE author IS NOT NULL AND trim(author) != '' "
                "GROUP BY author ORDER BY count DESC LIMIT 10"
            ).fetchall()
        ]
    finally:
        conn.close()
    return {
        "total_batches": total_batches,
        "total_images": total_images,
        "platforms": platforms,
        "by_month": by_month,
        "top_authors": top_authors,
    }


@app.get("/api/batches")
def list_batches():
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT batch_id, image_paths, json_data, toon_data, platform, title, gist, author, md_filename, processed_at, no_text, snapshot_date, screenshot_size "
        "FROM bth_image_tbl ORDER BY processed_at DESC NULLS LAST"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/recommendations")
def get_recommendations():
    conn = db.get_conn()
    try:
        results = recommender.get_recommendations(conn)
    finally:
        conn.close()
    return results


@app.get("/api/topics")
def get_topics(n: int = 5):
    conn = db.get_conn()
    try:
        chips = recommender.get_topic_chips(conn, n=n)
    finally:
        conn.close()
    return {"topics": chips}


@app.get("/api/knowledge-graph")
def get_knowledge_graph(n: int = 60):
    conn = db.get_conn()
    try:
        graph = recommender.get_knowledge_graph(conn, n=n)
    finally:
        conn.close()
    return graph


@app.post("/api/batches/{batch_id}/viewed")
def mark_viewed(batch_id: str):
    conn = db.get_conn()
    try:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        conn.execute(
            "UPDATE bth_image_tbl SET last_viewed_at = ? WHERE batch_id = ?",
            (now, batch_id),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}



@app.post("/api/batches/{batch_id}/unread")
def mark_unread(batch_id: str):
    conn = db.get_conn()
    try:
        conn.execute(
            "UPDATE bth_image_tbl SET last_viewed_at = NULL, deprioritized_at = NULL WHERE batch_id = ?",
            (batch_id,),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@app.post("/api/batches/{batch_id}/deprioritize")
def mark_deprioritized(batch_id: str):
    conn = db.get_conn()
    try:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        conn.execute(
            "UPDATE bth_image_tbl SET deprioritized_at = ? WHERE batch_id = ?",
            (now, batch_id),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@app.get("/api/search-suggestions")
def get_search_suggestions(q: str):
    """
    Return up to 5 search terms guaranteed to return ≥1 FTS5 result.
    Tries individual words from the failed query first, then verified topic chips.
    """
    def _fts_count(conn: sqlite3.Connection, term: str) -> int:
        words = term.split()
        if not words:
            return 0
        fts_q = " ".join(f'"{w.replace(chr(34), chr(34)*2)}"' for w in words)
        try:
            return conn.execute(
                "SELECT COUNT(*) FROM fts_batches WHERE fts_batches MATCH ?",
                (fts_q,),
            ).fetchone()[0]
        except Exception:
            return 0

    conn = db.get_conn()
    try:
        suggestions: list[str] = []
        seen: set[str] = set()

        # 1. Test each word from the failed query individually
        for word in re.findall(r"[a-zA-Z]{3,}", q):
            key = word.lower()
            if key in seen:
                continue
            if _fts_count(conn, word) > 0:
                suggestions.append(word.capitalize())
                seen.add(key)

        # 2. Fill remaining slots with topic chips — each verified against FTS5
        if len(suggestions) < 5:
            for chip in recommender.get_topic_chips(conn, n=20):
                if len(suggestions) >= 5:
                    break
                key = chip.lower()
                if key in seen:
                    continue
                if _fts_count(conn, chip) > 0:
                    suggestions.append(chip)
                    seen.add(key)

        return {"suggestions": suggestions[:5]}
    finally:
        conn.close()


def _update_md_platform(md_path: Path, platform_label: str):
    content = md_path.read_text(encoding="utf-8")
    content = re.sub(
        r'\*\*Platform:\*\*[^\n]*',
        f'**Platform:** {platform_label}  ',
        content,
    )
    md_path.write_text(content, encoding="utf-8")


@app.post("/api/batches/{batch_id}/reclassify")
def reclassify_batch(batch_id: str):
    conn = db.get_conn()
    row = conn.execute(
        "SELECT json_data, md_filename FROM bth_image_tbl WHERE batch_id = ?", (batch_id,)
    ).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="batch not found")

    platform_json = None
    if row["json_data"]:
        data = json.loads(row["json_data"])
        merged = data.get("merged_text", "").lower()
        platform_json = classify_platform(merged)

    if platform_json and row["md_filename"]:
        md_path = ARCHIVE / row["md_filename"]
        if md_path.exists():
            _update_md_platform(md_path, ", ".join(json.loads(platform_json)))

    conn.execute(
        "UPDATE bth_image_tbl SET platform = ? WHERE batch_id = ?",
        (platform_json, batch_id),
    )
    conn.commit()
    conn.close()
    return {"ok": True, "platform": platform_json}


KNOWN_PLATFORMS = {
    "instagram", "twitter", "reddit", "linkedin", "youtube",
    "discord", "telegram", "whatsapp", "substack", "medium",
    "pinterest", "resume", "web", "unknown",
}


class ReclassifyManualRequest(BaseModel):
    platforms: list[str]
    comments: str = ""


@app.post("/api/batches/{batch_id}/reclassify/manual")
def reclassify_manual(batch_id: str, req: ReclassifyManualRequest):
    if not req.platforms:
        raise HTTPException(status_code=422, detail="at least one platform required")

    platform_json = json.dumps(req.platforms)

    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT json_data, platform, md_filename FROM bth_image_tbl WHERE batch_id = ?",
            (batch_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="batch not found")

        ocr_text = ""
        if row["json_data"]:
            ocr_text = json.loads(row["json_data"]).get("merged_text", "")

        conn.execute(
            "INSERT INTO classification_feedback "
            "(batch_id, old_platform, new_platform, ocr_text, comments, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (batch_id, row["platform"], platform_json, ocr_text,
             req.comments, datetime.now(timezone.utc).isoformat()),
        )

        if row["md_filename"]:
            md_path = ARCHIVE / row["md_filename"]
            if md_path.exists():
                _update_md_platform(md_path, ", ".join(req.platforms))

        conn.execute(
            "UPDATE bth_image_tbl SET platform = ? WHERE batch_id = ?",
            (platform_json, batch_id),
        )
        conn.commit()
        return {"ok": True, "platform": platform_json}
    except HTTPException:
        raise
    finally:
        conn.close()


@app.post("/api/batches/{batch_id}/retitle")
def retitle_batch(batch_id: str):
    conn = db.get_conn()
    row = conn.execute(
        "SELECT platform, md_filename FROM bth_image_tbl WHERE batch_id = ?",
        (batch_id,),
    ).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="batch not found")
    if not row["md_filename"]:
        conn.close()
        raise HTTPException(status_code=422, detail="no markdown file yet — run generate-text first")

    md_path = ARCHIVE / row["md_filename"]
    if not md_path.exists():
        conn.close()
        raise HTTPException(status_code=404, detail="markdown file missing from archive")

    md_content     = md_path.read_text(encoding="utf-8")
    platform_label = ", ".join(json.loads(row["platform"] or '["unknown"]'))

    # Strip existing header — regex handles whitespace variants around the --- separator
    parts = re.split(r"\n\s*---\s*\n", md_content, maxsplit=1)
    body  = parts[1].strip() if len(parts) == 2 else md_content.strip()

    response = _groq_client.chat.completions.create(
        model=LLM_MODEL,
        max_tokens=400,  # intentional: retitle only generates title + gist
        response_format={"type": "json_object"},
        messages=retitle_prompt(platform_label, body),
    )

    try:
        result = json.loads(response.choices[0].message.content)
    except (json.JSONDecodeError, IndexError):
        result = {"title": f"Note {batch_id[:8]}", "gist": ""}

    new_content = (
        f"# {result['title']}\n\n"
        f"**Platform:** {platform_label}  \n"
        f"**Gist:** {result['gist']}\n\n"
        f"---\n\n"
        f"{body}\n"
    )

    # Write to temp file, commit DB, then atomic rename — crash-safe
    tmp_path = md_path.with_suffix(".tmp")
    tmp_path.write_text(new_content, encoding="utf-8")
    try:
        conn.execute(
            "UPDATE bth_image_tbl SET title = ?, gist = ?, processed_at = ? WHERE batch_id = ?",
            (result["title"], result["gist"], datetime.now(timezone.utc).isoformat(), batch_id),
        )
        conn.commit()
    except Exception:
        tmp_path.unlink(missing_ok=True)
        conn.close()
        raise
    tmp_path.replace(md_path)
    conn.close()
    return {"title": result["title"], "gist": result["gist"], "md_filename": row["md_filename"]}


@app.post("/api/batches/{batch_id}/regenerate")
def regenerate_batch(batch_id: str):
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT json_data, platform, md_filename FROM bth_image_tbl WHERE batch_id = ?",
            (batch_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="batch not found")
        if not row["json_data"]:
            raise HTTPException(status_code=422, detail="no OCR data yet — run OCR first")

        data           = json.loads(row["json_data"])
        merged_text    = data.get("merged_text", "")
        platform_label = ", ".join(json.loads(row["platform"] or '["unknown"]'))

        try:
            regen_kwargs: dict = dict(
                model=LLM_MODEL,
                response_format={"type": "json_object"},
                messages=ocr_cleanup_prompt(platform_label, merged_text),
            )
            if LLM_MAX_TOKENS != -1:
                regen_kwargs["max_tokens"] = LLM_MAX_TOKENS
            response = _groq_client.chat.completions.create(**regen_kwargs)
            try:
                result = json.loads(response.choices[0].message.content)
            except (json.JSONDecodeError, IndexError):
                result = {"title": f"Note {batch_id[:8]}", "gist": "", "content": merged_text}
        except GroqBadRequestError as e:
            body = e.body or {}
            err = body.get("error", {})
            if err.get("code") == "json_validate_failed":
                result = _repair_groq_json(err.get("failed_generation", ""))
                if result is None:
                    result = {"title": f"Note {batch_id[:8]}", "gist": "", "content": merged_text}
            else:
                raise

        date_suffix = datetime.now(timezone.utc).strftime("%Y%m%d")
        slug = result.get("slug") or batch_id[:8]
        md_filename, md_path = _unique_md_path(slug, date_suffix)

        # Write new file first, update DB and commit, then delete old file.
        # This order ensures DB and archive stay consistent if the server crashes.
        author = result.get("author")
        author_line = f"**Author:** {author}  \n" if author else ""
        md_path.write_text(
            f"# {result['title']}\n\n"
            f"**Platform:** {platform_label}  \n"
            f"{author_line}"
            f"**Gist:** {result['gist']}\n\n"
            f"---\n\n"
            f"{result['content']}\n",
            encoding="utf-8",
        )

        conn.execute(
            "UPDATE bth_image_tbl SET title = ?, gist = ?, author = ?, md_filename = ?, processed_at = ? WHERE batch_id = ?",
            (result["title"], result["gist"], result.get("author"),
             md_filename, datetime.now(timezone.utc).isoformat(), batch_id),
        )
        conn.commit()

        if row["md_filename"] and row["md_filename"] != md_filename:
            old_path = ARCHIVE / row["md_filename"]
            if old_path.exists():
                old_path.unlink()

        return {"title": result["title"], "gist": result["gist"], "author": result.get("author"), "md_filename": md_filename}
    except HTTPException:
        raise
    finally:
        conn.close()


@app.get("/api/batches/{batch_id}/md")
def get_md(batch_id: str):
    conn = db.get_conn()
    row = conn.execute(
        "SELECT md_filename FROM bth_image_tbl WHERE batch_id = ?", (batch_id,)
    ).fetchone()
    conn.close()
    if not row or not row["md_filename"]:
        raise HTTPException(status_code=404, detail="no markdown file for this batch")
    md_path = ARCHIVE / row["md_filename"]
    if not md_path.exists():
        raise HTTPException(status_code=404, detail="markdown file missing from archive")
    return {"filename": row["md_filename"], "content": md_path.read_text(encoding="utf-8")}


def _unique_md_path(slug: str, date_suffix: str) -> tuple[str, Path]:
    """Atomically claim a unique archive slot and return (filename, path).

    Uses O_CREAT|O_EXCL (open 'x') so two concurrent callers with the same
    slug+date cannot both pass a non-atomic exists() check and collide.
    The empty placeholder file is overwritten by the caller's write_text().
    """
    base = f"{slug}_{date_suffix}"
    counter = 0
    while True:
        name = f"{base}.md" if counter == 0 else f"{base}_{counter + 1}.md"
        path = ARCHIVE / name
        try:
            path.open("x").close()  # O_CREAT|O_EXCL — fails if file already exists
            return name, path
        except FileExistsError:
            counter += 1


# Hierarchy for aggregating screenshot_size across a batch's images.
# "biggest" = highest rank wins (most scrolled/longest content).
_SIZE_RANK: dict[str, int] = {"landscape": 0, "regular": 1, "scrolling": 2, "long_scroll": 3}


def _aggregate_size(sizes: list[str]) -> str | None:
    if not sizes:
        return None
    return max(sizes, key=lambda s: _SIZE_RANK.get(s, -1))


def _batch_date(image_paths_json: str) -> str | None:
    """Extract YYYYMMDD from the first Screenshot_ filename in the batch, or None."""
    try:
        first = Path(json.loads(image_paths_json)[0]).name
        m = re.match(r"Screenshot_(\d{8})_", first)
        return m.group(1) if m else None
    except Exception:
        return None


class MergeRequest(BaseModel):
    batch_ids: list[str]
    bypass_date_check: bool = False


class ReclassifyPlatformRequest(BaseModel):
    mode: str                  # "unknown" | "multi" | "specific"
    platforms: list[str] = []  # only used when mode == "specific"


class ReprocessPrepareRequest(BaseModel):
    batch_ids: list[str]


@app.post("/api/batches/reprocess/prepare")
def reprocess_prepare(req: ReprocessPrepareRequest):
    if not req.batch_ids:
        raise HTTPException(status_code=422, detail="at least one batch_id required")
    conn = db.get_conn()
    try:
        placeholders = ",".join("?" * len(req.batch_ids))
        batch_rows = conn.execute(
            f"SELECT batch_id, md_filename FROM bth_image_tbl WHERE batch_id IN ({placeholders})",
            req.batch_ids,
        ).fetchall()
        if not batch_rows:
            raise HTTPException(status_code=404, detail="no batches found")

        md_deleted = 0
        for row in batch_rows:
            if row["md_filename"]:
                md_path = ARCHIVE / row["md_filename"]
                if md_path.exists():
                    md_path.unlink()
                    md_deleted += 1

        conn.execute(
            f"UPDATE bth_image_tbl SET json_data=NULL, toon_data=NULL, platform=NULL, "
            f"title=NULL, gist=NULL, author=NULL, md_filename=NULL, processed_at=NULL, "
            f"no_text=0, llm_error=NULL WHERE batch_id IN ({placeholders})",
            req.batch_ids,
        )
        conn.execute(
            f"UPDATE img_tbl SET ocr_done=0 WHERE batch_id IN ({placeholders})",
            req.batch_ids,
        )
        conn.commit()
        return {"prepared": len(batch_rows), "md_deleted": md_deleted}
    except HTTPException:
        raise
    finally:
        conn.close()


@app.post("/api/batches/reclassify-platform")
def reclassify_platform_batches(req: ReclassifyPlatformRequest):
    if req.mode == "unknown":
        where = "WHERE (platform IS NULL OR platform = '[\"unknown\"]') AND json_data IS NOT NULL AND no_text = 0"
        params: tuple = ()
    elif req.mode == "multi":
        where = "WHERE json_array_length(platform) > 1 AND json_data IS NOT NULL AND no_text = 0"
        params = ()
    elif req.mode == "specific":
        if not req.platforms:
            raise HTTPException(status_code=422, detail="at least one platform is required for mode=specific")
        placeholders = ",".join("?" * len(req.platforms))
        where = (
            f"WHERE EXISTS ("
            f"  SELECT 1 FROM json_each(bth_image_tbl.platform) WHERE value IN ({placeholders})"
            f") AND json_data IS NOT NULL AND no_text = 0"
        )
        params = tuple(req.platforms)
    else:
        raise HTTPException(status_code=422, detail=f"unknown mode: {req.mode!r}")

    conn = db.get_conn()
    batches = conn.execute(
        f"SELECT batch_id, json_data, md_filename FROM bth_image_tbl {where}", params
    ).fetchall()
    matched = len(batches)
    reclassified = 0
    breakdown: dict[str, int] = {}
    for batch in batches:
        data = json.loads(batch["json_data"])
        merged = data.get("merged_text", "").lower()
        platform_json = classify_platform(merged)
        new_tags = json.loads(platform_json)
        for tag in new_tags:
            breakdown[tag] = breakdown.get(tag, 0) + 1
        if batch["md_filename"]:
            md_path = ARCHIVE / batch["md_filename"]
            if md_path.exists():
                _update_md_platform(md_path, ", ".join(new_tags))
        conn.execute(
            "UPDATE bth_image_tbl SET platform = ? WHERE batch_id = ?",
            (platform_json, batch["batch_id"]),
        )
        reclassified += 1
    conn.commit()
    conn.close()
    sorted_breakdown = dict(sorted(breakdown.items(), key=lambda x: -x[1]))
    return {"matched": matched, "reclassified": reclassified, "breakdown": sorted_breakdown}


@app.post("/api/batches/reclassify-all")
def reclassify_all_batches():
    conn = db.get_conn()
    batches = conn.execute(
        "SELECT batch_id, json_data, md_filename FROM bth_image_tbl "
        "WHERE json_data IS NOT NULL AND no_text = 0"
    ).fetchall()
    reclassified = 0
    for batch in batches:
        data = json.loads(batch["json_data"])
        merged = data.get("merged_text", "").lower()
        platform_json = classify_platform(merged)
        if batch["md_filename"]:
            md_path = ARCHIVE / batch["md_filename"]
            if md_path.exists():
                _update_md_platform(md_path, ", ".join(json.loads(platform_json)))
        conn.execute(
            "UPDATE bth_image_tbl SET platform = ? WHERE batch_id = ?",
            (platform_json, batch["batch_id"]),
        )
        reclassified += 1
    conn.commit()
    conn.close()
    return {"reclassified": reclassified}


@app.get("/api/batches/smart-merge-candidates")
def smart_merge_candidates():
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT batch_id, title, gist, author, md_filename, snapshot_date "
            "FROM bth_image_tbl WHERE md_filename IS NOT NULL AND no_text = 0"
        ).fetchall()
    finally:
        conn.close()

    batches = [dict(r) for r in rows]
    pairs = similarity.find_candidates(batches, ARCHIVE)
    series_pairs = similarity.find_series_candidates(batches, ARCHIVE)

    high_confidence = [p for p in pairs if p["score"] >= 0.80]
    review          = [p for p in pairs if 0.65 <= p["score"] < 0.80]

    return {
        "high_confidence":       high_confidence,
        "review":                review,
        "same_series":           series_pairs,
        "total_batches_scanned": len(batches),
    }


@app.post("/api/batches/merge")
def merge_batches(req: MergeRequest):
    if len(req.batch_ids) < 2:
        raise HTTPException(status_code=422, detail="at least 2 batch_ids required")

    conn = db.get_conn()
    try:
        placeholders = ",".join("?" * len(req.batch_ids))
        batches = conn.execute(
            f"SELECT batch_id, image_paths, md_filename FROM bth_image_tbl WHERE batch_id IN ({placeholders})",
            req.batch_ids,
        ).fetchall()

        if len(batches) != len(req.batch_ids):
            raise HTTPException(status_code=404, detail="one or more batch_ids not found")

        known_dates = {_batch_date(b["image_paths"]) for b in batches} - {None}
        if not req.bypass_date_check and len(known_dates) > 1:
            raise HTTPException(
                status_code=422,
                detail=f"cannot merge batches from different dates: {', '.join(sorted(known_dates))}",
            )

        # Combine paths sorted by the first image filename in each batch
        all_paths = []
        for b in sorted(batches, key=lambda b: json.loads(b["image_paths"])[0]):
            all_paths.extend(json.loads(b["image_paths"]))

        new_batch_id = str(uuid.uuid4())

        # All DB mutations in one transaction — commit before touching the filesystem.
        # If we crash after commit but before unlink, orphaned .md files are caught by cleanup.
        conn.execute(
            "INSERT INTO bth_image_tbl (batch_id, image_paths, processed_at) VALUES (?, ?, ?)",
            (new_batch_id, json.dumps(all_paths), datetime.now(timezone.utc).isoformat()),
        )
        conn.execute(
            f"UPDATE img_tbl SET batch_id = ? WHERE batch_id IN ({placeholders})",
            [new_batch_id] + req.batch_ids,
        )
        conn.execute(
            f"DELETE FROM bth_image_tbl WHERE batch_id IN ({placeholders})",
            req.batch_ids,
        )
        conn.commit()

        for b in batches:
            if b["md_filename"]:
                p = ARCHIVE / b["md_filename"]
                if p.exists():
                    p.unlink()

        return {"new_batch_id": new_batch_id, "image_count": len(all_paths)}
    except HTTPException:
        raise
    finally:
        conn.close()


@app.get("/api/batches/{batch_id}")
def get_batch(batch_id: str):
    conn = db.get_conn()
    row = conn.execute(
        "SELECT batch_id, image_paths, platform, title, gist, author, md_filename, processed_at, snapshot_date, no_text "
        "FROM bth_image_tbl WHERE batch_id = ?",
        (batch_id,),
    ).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="batch not found")
    return dict(row)


@app.delete("/api/batches/{batch_id}")
def delete_batch(batch_id: str):
    conn = db.get_conn()
    row = conn.execute(
        "SELECT batch_id, image_paths, md_filename FROM bth_image_tbl WHERE batch_id = ?",
        (batch_id,),
    ).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="batch not found")

    image_paths: list[str] = json.loads(row["image_paths"])

    # Phase 1 — filesystem (idempotent: missing_ok means safe to retry)
    images_deleted = 0
    for p in image_paths:
        path = Path(p)
        if path.exists():
            path.unlink()
            images_deleted += 1

    md_deleted = False
    if row["md_filename"]:
        md_path = ARCHIVE / row["md_filename"]
        if md_path.exists():
            md_path.unlink()
            md_deleted = True

    # Phase 2 — database (single transaction; commit last so a crash before
    # commit leaves the batch row intact and the next retry can re-run phase 1
    # as no-ops and then re-attempt this transaction)
    filenames = [Path(p).name for p in image_paths]
    conn = db.get_conn()
    try:
        img_rows = conn.execute(
            "DELETE FROM img_tbl WHERE batch_id = ?", (batch_id,)
        ).rowcount
        conn.execute(
            "DELETE FROM classification_feedback WHERE batch_id = ?", (batch_id,)
        )
        if filenames:
            placeholders = ",".join("?" * len(filenames))
            conn.execute(
                f"DELETE FROM received_files WHERE filename IN ({placeholders})",
                filenames,
            )
        conn.execute(
            "DELETE FROM bth_image_tbl WHERE batch_id = ?", (batch_id,)
        )  # fts_ad trigger fires automatically
        conn.commit()
    finally:
        conn.close()

    return {
        "deleted": True,
        "batch_id": batch_id,
        "images_deleted": images_deleted,
        "md_deleted": md_deleted,
        "img_rows_deleted": img_rows,
    }


# ── Pipeline step 5: LLM cleanup → Markdown notes ────────────────────────────

@app.post("/process/generate-text")
def generate_text():
    conn = db.get_conn()
    try:
        batches = conn.execute(
            "SELECT batch_id, json_data, platform FROM bth_image_tbl "
            "WHERE json_data IS NOT NULL AND md_filename IS NULL AND no_text = 0"
        ).fetchall()

        if not batches:
            return {"processed": 0}

        processed = 0
        notes = []
        errors = []

        for batch in batches:
            batch_id = batch["batch_id"]
            try:
                data           = json.loads(batch["json_data"])
                merged_text    = data.get("merged_text", "")
                platform_label = ", ".join(json.loads(batch["platform"] or '["unknown"]'))

                try:
                    gen_kwargs: dict = dict(
                        model=LLM_MODEL,
                        response_format={"type": "json_object"},
                        messages=ocr_cleanup_prompt(platform_label, merged_text),
                    )
                    if LLM_MAX_TOKENS != -1:
                        gen_kwargs["max_tokens"] = LLM_MAX_TOKENS
                    response = _groq_client.chat.completions.create(**gen_kwargs)
                    try:
                        result = json.loads(response.choices[0].message.content)
                    except (json.JSONDecodeError, IndexError):
                        result = {"title": f"Note {batch_id[:8]}", "gist": "", "content": merged_text}
                except GroqBadRequestError as e:
                    body = e.body or {}
                    err = body.get("error", {})
                    if err.get("code") == "json_validate_failed":
                        result = _repair_groq_json(err.get("failed_generation", ""))
                        if result is None:
                            result = {"title": f"Note {batch_id[:8]}", "gist": "", "content": merged_text}
                    else:
                        raise

                date_suffix = datetime.now(timezone.utc).strftime("%Y%m%d")
                slug = result.get("slug") or batch_id[:8]
                md_filename, md_path = _unique_md_path(slug, date_suffix)

                author = result.get("author")
                author_line = f"**Author:** {author}  \n" if author else ""
                md_path.write_text(
                    f"# {result['title']}\n\n"
                    f"**Platform:** {platform_label}  \n"
                    f"{author_line}"
                    f"**Gist:** {result['gist']}\n\n"
                    f"---\n\n"
                    f"{result['content']}\n",
                    encoding="utf-8",
                )

                conn.execute(
                    "UPDATE bth_image_tbl "
                    "SET title = ?, gist = ?, author = ?, md_filename = ?, processed_at = ?, llm_error = NULL "
                    "WHERE batch_id = ?",
                    (result["title"], result["gist"], result.get("author"),
                     md_filename, datetime.now(timezone.utc).isoformat(), batch_id),
                )
                conn.commit()
                notes.append({
                    "batch_id": batch_id[:8],
                    "title": result["title"],
                    "gist": result["gist"],
                    "platform": platform_label,
                    "md_filename": md_filename,
                })
                processed += 1
            except Exception as e:
                error_msg = str(e)
                errors.append({"batch_id": batch_id[:8], "error": error_msg})
                conn.execute(
                    "UPDATE bth_image_tbl SET llm_error = ? WHERE batch_id = ?",
                    (error_msg, batch_id),
                )
                conn.commit()

        return {"processed": processed, "notes": notes, "errors": errors}
    finally:
        conn.close()
