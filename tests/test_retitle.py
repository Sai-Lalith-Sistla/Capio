"""
Tests for the retitle header strip logic.
Validates that repeated retitle calls never accumulate headers.
"""
import re


def _strip_header(md_content: str) -> str:
    """Mirrors the logic in api.py retitle_batch."""
    parts = re.split(r"\n\s*---\s*\n", md_content, maxsplit=1)
    return parts[1].strip() if len(parts) == 2 else md_content.strip()


def _build_md(title: str, platform: str, gist: str, body: str) -> str:
    """Mirrors the write format in api.py retitle_batch."""
    return (
        f"# {title}\n\n"
        f"**Platform:** {platform}  \n"
        f"**Gist:** {gist}\n\n"
        f"---\n\n"
        f"{body}\n"
    )


BODY = "This is the original note body.\nIt has multiple lines.\nAll should survive."


def test_strip_standard_header():
    md = _build_md("Old Title", "linkedin", "Old gist.", BODY)
    assert _strip_header(md) == BODY


def test_two_consecutive_retitles_do_not_accumulate():
    """Core regression test: retitle twice, body must appear exactly once."""
    md = _build_md("Title 1", "linkedin", "Gist 1.", BODY)
    body_after_first = _strip_header(md)
    md2 = _build_md("Title 2", "linkedin", "Gist 2.", body_after_first)
    body_after_second = _strip_header(md2)

    assert body_after_second == BODY, (
        "Body changed after second retitle — header accumulation detected"
    )
    assert body_after_second.count("# Title") == 0, "Old title leaked into body"
    assert body_after_second.count("**Platform:**") == 0, "Old platform line leaked into body"
    assert body_after_second.count("**Gist:**") == 0, "Old gist line leaked into body"


def test_five_consecutive_retitles_stable():
    """Body must be identical after N retitles."""
    md = _build_md("Title 0", "instagram", "Gist 0.", BODY)
    for i in range(1, 6):
        body = _strip_header(md)
        md = _build_md(f"Title {i}", "instagram", f"Gist {i}.", body)

    assert _strip_header(md) == BODY


def test_strip_handles_extra_whitespace_around_separator():
    """Separator with extra spaces/newlines must still be stripped correctly."""
    md = f"# Title\n\n**Platform:** web  \n**Gist:** gist\n\n---  \n\n{BODY}\n"
    assert _strip_header(md) == BODY


def test_strip_no_separator_returns_full_content():
    """Content with no --- separator is returned as-is (no crash)."""
    plain = "Just some text with no header at all."
    assert _strip_header(plain) == plain


def test_strip_preserves_separator_inside_body():
    """A --- line inside the body must not be mistaken for the header separator."""
    body_with_sep = "Paragraph one.\n\n---\n\nParagraph two."
    md = _build_md("Title", "web", "Gist.", body_with_sep)
    # maxsplit=1 means only the first --- is treated as the header boundary
    result = _strip_header(md)
    assert "Paragraph one." in result
    assert "Paragraph two." in result
