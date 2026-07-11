import re
from pathlib import Path


def _word_tokens(text: str) -> set[str]:
    text = (text or "").lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return {w for w in text.split() if w}


def _shingles(text: str, n: int = 3) -> set[tuple]:
    words = list(_word_tokens(text))
    if len(words) < n:
        return set()
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def stage1_score(b1: dict, b2: dict) -> float:
    def combined(b):
        parts = [b.get("title") or "", b.get("gist") or "", b.get("author") or ""]
        return " ".join(p for p in parts if p)

    tokens1 = _word_tokens(combined(b1))
    tokens2 = _word_tokens(combined(b2))
    score = jaccard(tokens1, tokens2)

    a1 = (b1.get("author") or "").strip().lower()
    a2 = (b2.get("author") or "").strip().lower()
    if a1 and a2 and a1 == a2:
        score = min(1.0, score + 0.15)

    return score


def _md_body(path: Path) -> str:
    """Return the body of an MD file — strips the front-matter header above the first --- separator."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    parts = text.split("---", maxsplit=1)
    return parts[1].strip() if len(parts) == 2 else text.strip()


def stage2_score(md_path_a: Path, md_path_b: Path) -> float | None:
    body_a = _md_body(md_path_a)
    body_b = _md_body(md_path_b)
    if not body_a or not body_b:
        return None
    return jaccard(_shingles(body_a), _shingles(body_b))


def title_score(b1: dict, b2: dict) -> float:
    t1 = _word_tokens(b1.get("title") or "")
    t2 = _word_tokens(b2.get("title") or "")
    return jaccard(t1, t2)


def find_candidates(
    batches: list[dict],
    archive_dir: Path,
    s1_thresh: float = 0.30,
    s2_thresh: float = 0.65,
) -> list[dict]:
    results = []
    n = len(batches)
    for i in range(n):
        for j in range(i + 1, n):
            b1, b2 = batches[i], batches[j]
            if stage1_score(b1, b2) < s1_thresh:
                continue
            md1 = archive_dir / b1["md_filename"] if b1.get("md_filename") else None
            md2 = archive_dir / b2["md_filename"] if b2.get("md_filename") else None
            if not md1 or not md2:
                continue
            s2 = stage2_score(md1, md2)
            if s2 is None or s2 < s2_thresh:
                continue
            results.append({
                "batch_id_a":      b1["batch_id"],
                "title_a":         b1.get("title") or "",
                "snapshot_date_a": b1.get("snapshot_date") or "",
                "batch_id_b":      b2["batch_id"],
                "title_b":         b2.get("title") or "",
                "snapshot_date_b": b2.get("snapshot_date") or "",
                "score":           round(s2, 4),
            })
    results.sort(key=lambda r: r["score"], reverse=True)
    return results


def find_series_candidates(
    batches: list[dict],
    archive_dir: Path,
    s1_thresh: float = 0.30,
    s2_thresh: float = 0.65,
    title_thresh: float = 0.80,
) -> list[dict]:
    """Pairs that share a near-identical title and author but have divergent content —
    different parts of the same series rather than duplicate captures of the same post."""
    results = []
    n = len(batches)
    for i in range(n):
        for j in range(i + 1, n):
            b1, b2 = batches[i], batches[j]
            if stage1_score(b1, b2) < s1_thresh:
                continue
            a1 = (b1.get("author") or "").strip().lower()
            a2 = (b2.get("author") or "").strip().lower()
            if not a1 or a1 != a2:
                continue
            if title_score(b1, b2) < title_thresh:
                continue
            md1 = archive_dir / b1["md_filename"] if b1.get("md_filename") else None
            md2 = archive_dir / b2["md_filename"] if b2.get("md_filename") else None
            if not md1 or not md2:
                continue
            s2 = stage2_score(md1, md2)
            if s2 is None or s2 >= s2_thresh:
                continue
            results.append({
                "batch_id_a":      b1["batch_id"],
                "title_a":         b1.get("title") or "",
                "snapshot_date_a": b1.get("snapshot_date") or "",
                "batch_id_b":      b2["batch_id"],
                "title_b":         b2.get("title") or "",
                "snapshot_date_b": b2.get("snapshot_date") or "",
                "title_score":     round(title_score(b1, b2), 4),
                "content_score":   round(s2, 4),
            })
    results.sort(key=lambda r: r["title_score"], reverse=True)
    return results
