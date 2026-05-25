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
from groq import Groq
from pydantic import BaseModel
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
import backend.storage as storage
import backend.db as db
from backend.prompts import ocr_cleanup_prompt, retitle_prompt
from backend.classifier import classify_platform

_groq_client: Groq | None = None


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
    storage.init_storage()
    _backfill_author()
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


# ── Health ───────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}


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
                conn.execute(
                    "INSERT INTO img_tbl (filename, filepath, added_at) VALUES (?, ?, ?)",
                    (f.name, str(f), now),
                )
                added += 1
            except sqlite3.IntegrityError:
                already += 1
    conn.commit()
    conn.close()
    return {"added": added, "already_registered": already}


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
            "SELECT id, filename, filepath FROM img_tbl WHERE batch_id IS NULL ORDER BY filename"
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
            for idx in batch_indices:
                conn.execute(
                    "UPDATE img_tbl SET batch_id = ? WHERE id = ?",
                    (batch_id, rows[idx]["id"]),
                )
            conn.execute(
                "INSERT OR IGNORE INTO bth_image_tbl (batch_id, image_paths) VALUES (?, ?)",
                (batch_id, json.dumps(batch_paths)),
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
            summaries.append({
                "batch_id": batch_id[:8],
                "image_count": len(paths),
                "char_count": len(merged_text),
                "no_text": is_no_text,
            })
            processed += 1
            if is_no_text:
                no_text_count += 1

        conn.commit()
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


# ── Pipeline step 4: classify platform ───────────────────────────────────────

@app.post("/process/identify-platform")
def identify_platform():
    conn = db.get_conn()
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


@app.get("/api/batches")
def list_batches():
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT batch_id, image_paths, json_data, toon_data, platform, title, gist, author, md_filename, processed_at, no_text "
        "FROM bth_image_tbl ORDER BY processed_at DESC NULLS LAST"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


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
    "pinterest", "web", "unknown",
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

    # Strip the header before sending to LLM — avoids anchoring on the old title/gist
    parts = md_content.split("\n---\n", 1)
    body  = parts[1].strip() if len(parts) == 2 else md_content

    response = _groq_client.chat.completions.create(
        model="meta-llama/llama-4-scout-17b-16e-instruct",
        max_tokens=400,
        response_format={"type": "json_object"},
        messages=retitle_prompt(platform_label, body),
    )

    try:
        result = json.loads(response.choices[0].message.content)
    except (json.JSONDecodeError, IndexError):
        result = {"title": f"Note {batch_id[:8]}", "gist": ""}

    md_path.write_text(
        f"# {result['title']}\n\n"
        f"**Platform:** {platform_label}  \n"
        f"**Gist:** {result['gist']}\n\n"
        f"---\n\n"
        f"{body}\n",
        encoding="utf-8",
    )

    existing_filename = row["md_filename"]
    conn.execute(
        "UPDATE bth_image_tbl SET title = ?, gist = ?, processed_at = ? WHERE batch_id = ?",
        (result["title"], result["gist"], datetime.now(timezone.utc).isoformat(), batch_id),
    )
    conn.commit()
    conn.close()
    return {"title": result["title"], "gist": result["gist"], "md_filename": existing_filename}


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

        response = _groq_client.chat.completions.create(
            model="meta-llama/llama-4-scout-17b-16e-instruct",
            max_tokens=2000,
            response_format={"type": "json_object"},
            messages=ocr_cleanup_prompt(platform_label, merged_text),
        )

        try:
            result = json.loads(response.choices[0].message.content)
        except (json.JSONDecodeError, IndexError):
            result = {"title": f"Note {batch_id[:8]}", "gist": "", "content": merged_text}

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
    """Return (filename, path) guaranteed not to already exist in ARCHIVE."""
    base = f"{slug}_{date_suffix}"
    candidate = f"{base}.md"
    if not (ARCHIVE / candidate).exists():
        return candidate, ARCHIVE / candidate
    counter = 2
    while True:
        candidate = f"{base}_{counter}.md"
        if not (ARCHIVE / candidate).exists():
            return candidate, ARCHIVE / candidate
        counter += 1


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
        if len(known_dates) > 1:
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

                response = _groq_client.chat.completions.create(
                    model="meta-llama/llama-4-scout-17b-16e-instruct",
                    max_tokens=2000,
                    response_format={"type": "json_object"},
                    messages=ocr_cleanup_prompt(platform_label, merged_text),
                )

                try:
                    result = json.loads(response.choices[0].message.content)
                except (json.JSONDecodeError, IndexError):
                    result = {"title": f"Note {batch_id[:8]}", "gist": "", "content": merged_text}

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
