import json
import math
import re
import sqlite3
from datetime import datetime, timezone

# Known tech/domain acronyms — displayed fully uppercase in chips
_ACRONYMS = {
    "ai", "ml", "llm", "rag", "dsa", "api", "sql", "aws", "gcp", "nlp",
    "sdk", "ui", "ux", "cv", "ios", "rnn", "cnn", "gpt", "swe", "sde",
}

# Words excluded from topic chip extraction
_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "is", "was", "are", "were", "be", "been",
    "has", "have", "had", "do", "does", "did", "will", "would", "can",
    "could", "should", "may", "might", "that", "this", "it", "its",
    "i", "you", "he", "she", "we", "they", "my", "your", "our", "their",
    "not", "no", "so", "as", "if", "up", "out", "about", "than", "more",
    "just", "like", "also", "all", "new", "one", "get", "use", "make",
    "here", "there", "when", "how", "what", "who", "which", "then", "than",
    "into", "over", "after", "before", "some", "any", "each", "most",
    "other", "such", "even", "still", "only", "very", "well", "now",
}


def _days_ago(dt_str: str | None) -> float:
    """Return number of days since a datetime string (ISO 8601). Returns 999 if unparseable."""
    if not dt_str:
        return 999.0
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(dt_str[:19], fmt).replace(tzinfo=timezone.utc)
            delta = datetime.now(timezone.utc) - dt
            return max(0.0, delta.total_seconds() / 86400)
        except ValueError:
            continue
    return 999.0


def _recency_score(days: float) -> float:
    """Decay curve: 1.0 at 0 days → ~0.5 at 30 days → ~0.1 at 90 days."""
    return math.exp(-days / 43.0)


_BOUNDARY = "\x00"  # sentinel inserted at sentence breaks


def _tokenize(text: str) -> list[str]:
    """
    Lowercase alpha tokens, not stopwords.
    Tokens must be 3+ chars OR a known acronym (e.g. "ai", "ml", "ux") so that
    short but meaningful acronyms survive and can form bigrams like "ai agents".
    Sentence boundaries (. ! ? newlines) are marked with a sentinel so
    n-gram extraction can skip cross-sentence pairs.
    """
    tokens: list[str] = []
    for sentence in re.split(r"[.!?\n]+", text):
        words = [
            w for w in re.findall(r"[a-z]{2,}", sentence.lower())
            if w not in _STOPWORDS and (len(w) >= 3 or w in _ACRONYMS)
        ]
        tokens.extend(words)
        tokens.append(_BOUNDARY)
    return tokens


def _word_freq(conn: sqlite3.Connection) -> dict[str, int]:
    """Count unigram frequency across gist + title fields (used by RFM scorer)."""
    rows = conn.execute(
        "SELECT title, gist FROM bth_image_tbl WHERE title IS NOT NULL OR gist IS NOT NULL"
    ).fetchall()
    freq: dict[str, int] = {}
    for row in rows:
        for word in _tokenize(f"{row['title'] or ''} {row['gist'] or ''}"):
            if word != _BOUNDARY:
                freq[word] = freq.get(word, 0) + 1
    return freq


def _ngram_freq(conn: sqlite3.Connection) -> dict[str, int]:
    """Count bigram and trigram frequency across gist + title fields."""
    rows = conn.execute(
        "SELECT title, gist FROM bth_image_tbl WHERE title IS NOT NULL OR gist IS NOT NULL"
    ).fetchall()
    freq: dict[str, int] = {}
    for row in rows:
        tokens = _tokenize(f"{row['title'] or ''} {row['gist'] or ''}")
        for a, b in zip(tokens, tokens[1:]):
            if _BOUNDARY in (a, b):
                continue
            phrase = f"{a} {b}"
            freq[phrase] = freq.get(phrase, 0) + 1
        for a, b, c in zip(tokens, tokens[1:], tokens[2:]):
            if _BOUNDARY in (a, b, c):
                continue
            phrase = f"{a} {b} {c}"
            freq[phrase] = freq.get(phrase, 0) + 1
    return freq


def _fmt_word(w: str) -> str:
    return w.upper() if w in _ACRONYMS else w.capitalize()


def _fmt_phrase(phrase: str) -> str:
    return " ".join(_fmt_word(w) for w in phrase.split())


def _is_subphrase(shorter: str, longer: str) -> bool:
    """Return True if shorter is a contiguous word-sequence inside longer."""
    sw = shorter.split()
    lw = longer.split()
    n = len(sw)
    return any(lw[i:i + n] == sw for i in range(len(lw) - n + 1))


def _eliminate_subphrases(phrases: set[str]) -> set[str]:
    """Remove any phrase that is fully contained in a longer phrase in the same pool."""
    by_length = sorted(phrases, key=lambda p: len(p.split()), reverse=True)
    kept: list[str] = []
    for phrase in by_length:
        if not any(_is_subphrase(phrase, longer) for longer in kept):
            kept.append(phrase)
    return set(kept)


def _top_keywords(freq: dict[str, int], n: int = 30) -> list[str]:
    return [w for w, _ in sorted(freq.items(), key=lambda x: -x[1])[:n]]


def _keyword_overlap(text: str, keywords: list[str]) -> float:
    """Fraction of top keywords present in text (0–1)."""
    if not keywords or not text:
        return 0.0
    low = text.lower()
    hits = sum(1 for kw in keywords if kw in low)
    return hits / len(keywords)


def get_topic_chips(conn: sqlite3.Connection, n: int = 10) -> list[str]:
    """
    Return the top N two-word phrase chips, scored by RFM:
      F (0.45) — how many batches contain the phrase
      R (0.35) — average recency of those batches (recently captured = still relevant)
      M (0.20) — average content density (toon_data length) of those batches

    Deduplicates by root word so near-duplicate clusters don't fill the list.
    Falls back to unigrams if the archive is too small for bigrams.
    """
    rows = conn.execute("""
        SELECT title, gist, snapshot_date, processed_at, toon_data
        FROM bth_image_tbl
        WHERE title IS NOT NULL OR gist IS NOT NULL
    """).fetchall()

    if not rows:
        return []

    # Collect per-phrase signals from every batch that mentions it (bigrams + trigrams)
    phrase_signals: dict[str, list[tuple[float, float]]] = {}  # phrase -> [(r, m), ...]

    for row in rows:
        r = dict(row)
        tokens = _tokenize(f"{r['title'] or ''} {r['gist'] or ''}")

        batch_phrases: set[str] = set()
        for a, b in zip(tokens, tokens[1:]):
            if _BOUNDARY not in (a, b):
                batch_phrases.add(f"{a} {b}")
        for a, b, c in zip(tokens, tokens[1:], tokens[2:]):
            if _BOUNDARY not in (a, b, c):
                batch_phrases.add(f"{a} {b} {c}")

        capture_days = _days_ago(r.get("snapshot_date") or r.get("processed_at"))
        r_score = _recency_score(capture_days)

        toon_len = len(r.get("toon_data") or "")
        m_score = min(toon_len / 2000, 1.0)

        for phrase in batch_phrases:
            phrase_signals.setdefault(phrase, []).append((r_score, m_score))

    # Require at least 2 occurrences
    phrase_signals = {p: sigs for p, sigs in phrase_signals.items() if len(sigs) >= 2}
    if not phrase_signals:
        return _unigram_chips_fallback(conn, n)

    # Drop any phrase that is a contiguous sub-sequence of a longer phrase in the pool
    phrase_signals = {p: sigs for p, sigs in phrase_signals.items()
                      if p in _eliminate_subphrases(set(phrase_signals.keys()))}

    bigram_signals = phrase_signals  # rename for rest of function

    max_f = max(len(sigs) for sigs in bigram_signals.values())

    final_scores: dict[str, float] = {}
    for phrase, sigs in bigram_signals.items():
        norm_f = len(sigs) / max_f
        avg_r  = sum(s[0] for s in sigs) / len(sigs)
        avg_m  = sum(s[1] for s in sigs) / len(sigs)
        final_scores[phrase] = 0.45 * norm_f + 0.35 * avg_r + 0.20 * avg_m

    ranked = sorted(final_scores.items(), key=lambda x: -x[1])

    picked: list[str] = []
    used_words: set[str] = set()
    for phrase, _ in ranked:
        if len(picked) >= n:
            break
        words = set(phrase.split())
        if words & used_words:
            continue
        picked.append(phrase)
        used_words |= words

    if len(picked) < n:
        picked = _fill_with_unigrams(conn, picked, used_words, n)

    return [_fmt_phrase(p) for p in picked]


def _unigram_chips_fallback(conn: sqlite3.Connection, n: int) -> list[str]:
    freq = _word_freq(conn)
    freq = {w: c for w, c in freq.items() if c >= 2}
    picked: list[str] = []
    used_words: set[str] = set()
    for word, _ in sorted(freq.items(), key=lambda x: -x[1]):
        if len(picked) >= n:
            break
        if word not in used_words:
            picked.append(word)
            used_words.add(word)
    return [_fmt_word(w) for w in picked]


def _fill_with_unigrams(
    conn: sqlite3.Connection, picked: list[str], used_words: set[str], n: int
) -> list[str]:
    freq = _word_freq(conn)
    for word, _ in sorted(freq.items(), key=lambda x: -x[1]):
        if len(picked) >= n:
            break
        if word not in used_words:
            picked.append(word)
            used_words.add(word)
    return picked


def get_knowledge_graph(conn: sqlite3.Connection, n: int = 60) -> dict:
    """
    Build a topic co-occurrence graph from titles + gists.

    Nodes  = top N bigrams/trigrams by frequency (min 2 occurrences).
    Edges  = two phrases co-occur in the same batch; weight = batch count.
    Returns at most 150 edges (top by weight). Isolated nodes are kept.
    """
    rows = conn.execute(
        "SELECT title, gist, snapshot_date, processed_at "
        "FROM bth_image_tbl WHERE title IS NOT NULL OR gist IS NOT NULL"
    ).fetchall()

    if not rows:
        return {"nodes": [], "edges": []}

    phrase_freq: dict[str, int] = {}
    phrase_recency: dict[str, list[float]] = {}
    batch_phrase_sets: list[set[str]] = []

    for row in rows:
        tokens = _tokenize(f"{row['title'] or ''} {row['gist'] or ''}")
        phrases: set[str] = set()
        for a, b in zip(tokens, tokens[1:]):
            if _BOUNDARY not in (a, b):
                phrases.add(f"{a} {b}")
        for a, b, c in zip(tokens, tokens[1:], tokens[2:]):
            if _BOUNDARY not in (a, b, c):
                phrases.add(f"{a} {b} {c}")
        batch_phrase_sets.append(phrases)
        r_score = _recency_score(_days_ago(row["snapshot_date"] or row["processed_at"]))
        for p in phrases:
            phrase_freq[p] = phrase_freq.get(p, 0) + 1
            phrase_recency.setdefault(p, []).append(r_score)

    eligible = {p: c for p, c in phrase_freq.items() if c >= 2}
    canonical_set = _eliminate_subphrases(set(eligible.keys()))

    # For every eliminated subphrase, find its shortest canonical container so
    # edges can be re-routed rather than dropped.
    sub_to_canon: dict[str, str] = {}
    for p in eligible:
        if p not in canonical_set:
            containers = [c for c in canonical_set if _is_subphrase(p, c)]
            if containers:
                sub_to_canon[p] = min(containers, key=lambda c: len(c.split()))

    top_phrases = set(
        p for p, _ in sorted(
            {p: c for p, c in eligible.items() if p in canonical_set}.items(),
            key=lambda x: -x[1],
        )[:n]
    )

    edge_weights: dict[tuple[str, str], int] = {}
    for phrases in batch_phrase_sets:
        # Substitute subphrases with their canonical form before building edges
        normalized: set[str] = set()
        for p in phrases:
            if p in top_phrases:
                normalized.add(p)
            elif p in sub_to_canon and sub_to_canon[p] in top_phrases:
                normalized.add(sub_to_canon[p])
        relevant = sorted(normalized)
        for i, a in enumerate(relevant):
            for b in relevant[i + 1:]:
                key = (a, b)
                edge_weights[key] = edge_weights.get(key, 0) + 1

    all_edges = sorted(
        ((a, b, w) for (a, b), w in edge_weights.items() if w >= 2),
        key=lambda x: -x[2],
    )[:150]

    nodes = [
        {
            "id": p,
            "label": _fmt_phrase(p),
            "count": phrase_freq[p],
            "avg_recency": round(
                sum(phrase_recency.get(p, [0.5])) / len(phrase_recency.get(p, [1])), 3
            ),
        }
        for p in top_phrases
    ]
    edges = [{"source": a, "target": b, "weight": w} for a, b, w in all_edges]

    return {"nodes": nodes, "edges": edges}


def get_recommendations(conn: sqlite3.Connection, limit: int = 5) -> list[dict]:
    """
    Score all processed batches with RFM signals and return top `limit` results
    after a diversity pass to avoid clustering on one topic.

    Weights:
        R capture recency   0.20
        R unread bonus      0.35  (never viewed = big flat boost)
        R viewed penalty   -0.20  (viewed < 48 h ago)
        F keyword frequency 0.25
        M magnitude         0.20
    """
    rows = conn.execute("""
        SELECT batch_id, title, gist, author, platform, image_paths,
               md_filename, processed_at, snapshot_date, last_viewed_at,
               toon_data, json_data, no_text, deprioritized_at
        FROM bth_image_tbl
        WHERE title IS NOT NULL AND gist IS NOT NULL
    """).fetchall()

    if not rows:
        return []

    freq = _word_freq(conn)
    top_kw = _top_keywords(freq, n=30)

    scored: list[tuple[float, dict, str]] = []        # (score, row_dict, top_word)
    deprioritized: list[tuple[float, dict, str]] = [] # sorted to end regardless of score

    for row in rows:
        r = dict(row)
        r["deprioritized"] = bool(r.get("deprioritized_at"))

        # ── R: capture recency ───────────────────────────────────────────────
        capture_days = _days_ago(r.get("snapshot_date") or r.get("processed_at"))
        r_capture = _recency_score(capture_days) * 0.20

        # ── R: unread bonus / viewed penalty ─────────────────────────────────
        viewed_days = _days_ago(r.get("last_viewed_at"))
        if r.get("last_viewed_at") is None:
            r_unread = 0.35          # never read — highest priority
        elif viewed_days < 2:
            r_unread = -0.20         # read very recently — deprioritise
        else:
            r_unread = 0.10          # read before but not recently — slight bump

        # ── F: frequency (topic relevance) ───────────────────────────────────
        combined_text = f"{r.get('title') or ''} {r.get('gist') or ''}"
        f_score = _keyword_overlap(combined_text, top_kw) * 0.25

        # ── M: magnitude (content density + completeness) ────────────────────
        toon_len = len(r.get("toon_data") or "")
        density = min(toon_len / 2000, 1.0)  # normalise; cap at 2 k chars
        complete = all([r.get("title"), r.get("gist"), r.get("author")])
        has_text = not r.get("no_text", 0)
        m_score = (density * 0.12 + (0.05 if complete else 0) + (0.03 if has_text else 0))

        total = r_capture + r_unread + f_score + m_score

        # Dominant keyword for diversity pass
        low = combined_text.lower()
        top_word = next((kw for kw in top_kw if kw in low), "__none__")

        if r.get("deprioritized_at"):
            deprioritized.append((total, r, top_word))
        else:
            scored.append((total, r, top_word))

    scored.sort(key=lambda x: -x[0])
    deprioritized.sort(key=lambda x: -x[0])

    # Diversity pass on non-deprioritised items only
    seen_clusters: set[str] = set()
    picks: list[dict] = []
    remainder: list[dict] = []

    for score, row, cluster in scored:
        if cluster not in seen_clusters:
            seen_clusters.add(cluster)
            picks.append(row)
        else:
            remainder.append(row)
        if len(picks) >= limit:
            break

    for row in remainder:
        if len(picks) >= limit:
            break
        picks.append(row)

    # Append deprioritised items after all normal results
    for _, row, _ in deprioritized:
        picks.append(row)

    return picks
