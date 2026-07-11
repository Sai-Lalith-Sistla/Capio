import json
import sys
from pathlib import Path

# Make `backend` importable regardless of the working directory
sys.path.insert(0, str(Path(__file__).parent.parent))

import backend.db as db
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Capio")

db.init_db()  # ensure FTS table + triggers exist (does not rebuild index)


def _row_to_toon(row: dict) -> str:
    lines = [
        f"batch_id: {row['batch_id']}",
        f"title: {row.get('title') or '—'}",
        f"gist: {row.get('gist') or '—'}",
        f"author: {row.get('author') or '—'}",
    ]
    if row.get("platform"):
        platforms = json.loads(row["platform"]) if isinstance(row["platform"], str) else row["platform"]
        lines.append(f"platform: {', '.join(platforms)}")
    if row.get("processed_at"):
        lines.append(f"date: {row['processed_at'][:10]}")
    if row.get("image_paths"):
        paths = json.loads(row["image_paths"]) if isinstance(row["image_paths"], str) else row["image_paths"]
        lines.append(f"images: {len(paths)}")
    if row.get("md_filename"):
        lines.append(f"md_file: {row['md_filename']}")
    return "\n".join(lines)


@mcp.tool()
def search(query: str, limit: int = 10) -> str:
    """Search Capio's captured screenshots using full-text search.

    Searches across LLM-generated titles, summaries (gist), author names, and raw OCR
    text extracted from screenshots. Returns matching batches ranked by relevance.

    Use this to answer questions about content the user has captured — job postings,
    articles, social media posts, etc.

    FTS5 syntax is supported: AND, OR, NOT, phrase "like this", prefix match word*.

    Args:
        query: Search terms, e.g. "AI engineering hiring" or '"machine learning" jobs'
        limit: Max results to return (default 10, max 50)
    """
    results = db.search_batches(query, limit=min(limit, 50))
    if not results:
        return f"No results found for: {query}"

    lines = [f"results: {len(results)} match(es) for '{query}'"]
    for r in results:
        lines.append("---")
        lines.append(_row_to_toon(r))
    return "\n".join(lines)


@mcp.tool()
def get_batch(batch_id: str) -> str:
    """Get full details for a specific Capio batch including the raw OCR text.

    Use this after a search() to drill into a specific result and read the
    full extracted content of the screenshots.

    Args:
        batch_id: The batch UUID returned by search() or list_batches()
    """
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM bth_image_tbl WHERE batch_id = ?", (batch_id,)
        ).fetchone()
    finally:
        conn.close()

    if not row:
        return f"Batch {batch_id!r} not found."

    row = dict(row)
    lines = [_row_to_toon(row)]

    if row.get("toon_data"):
        lines.append("")
        lines.append("ocr_toon:")
        lines.append(row["toon_data"])
    elif row.get("json_data"):
        data = json.loads(row["json_data"])
        merged = data.get("merged_text", "")
        if merged:
            lines.append("")
            lines.append(f"merged_text:\n{merged}")

    return "\n".join(lines)


@mcp.tool()
def list_batches(platform: str = "", limit: int = 20) -> str:
    """List Capio batches, optionally filtered by platform.

    Returns the most recently processed batches. Use platform= to narrow by source.

    Args:
        platform: Filter by platform name, e.g. 'linkedin', 'instagram', 'web', 'twitter'.
                  Empty string returns all platforms.
        limit: Max results (default 20, max 100)
    """
    conn = db.get_conn()
    try:
        if platform:
            rows = conn.execute(
                "SELECT batch_id, title, gist, author, platform, image_paths, md_filename, processed_at "
                "FROM bth_image_tbl WHERE platform LIKE ? ORDER BY processed_at DESC LIMIT ?",
                (f"%{platform}%", min(limit, 100)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT batch_id, title, gist, author, platform, image_paths, md_filename, processed_at "
                "FROM bth_image_tbl ORDER BY processed_at DESC LIMIT ?",
                (min(limit, 100),),
            ).fetchall()
    finally:
        conn.close()

    if not rows:
        suffix = f" for platform '{platform}'" if platform else ""
        return f"No batches found{suffix}."

    header = f"batches: {len(rows)}"
    if platform:
        header += f" (platform={platform})"
    lines = [header]
    for r in rows:
        lines.append("---")
        lines.append(_row_to_toon(dict(r)))
    return "\n".join(lines)


if __name__ == "__main__":
    mcp.run()
