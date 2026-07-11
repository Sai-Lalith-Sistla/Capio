_PLATFORM_AUTHOR_HINT = {
    "instagram": (
        "- Instagram author: the username (lowercase, no spaces, e.g. 'genieincodebottle') that appears "
        "near the top of the post, just above the post body — extract it even if surrounded by status-bar noise\n"
    ),
    "linkedin": (
        "- LinkedIn author: the person's full name shown above the post body (e.g. 'Jane Smith') — "
        "ignore job title and connection degree; those are not the author\n"
    ),
    "email": (
        "- Email author: the sender name or address from the 'From:' line (e.g. 'Jane Smith' or 'jane@example.com') — "
        "ignore 'To:', 'Subject:', and 'Date:' headers\n"
    ),
    "resume": (
        "- Resume author: the person's full name at the very top of the resume (the most prominent text, "
        "e.g. 'Jane Smith') — this is the resume owner, not a recruiter or employer\n"
    ),
}

_PLATFORM_CHROME = {
    "instagram": (
        "- Strip Instagram chrome: 'Follow', 'Following', 'Add a comment', reaction/like/save/share icons, "
        "story ring indicators, 'Explore', sponsored labels, view/play counts\n"
    ),
    "linkedin": (
        "- Strip LinkedIn chrome: 'Connect', 'Message', '1st'/'2nd'/'3rd' degree badges, "
        "reaction type labels (Like, Celebrate, Support…), follower/connection counts, "
        "'Promoted', 'endorsements'\n"
    ),
    "web": (
        "- Strip web chrome: cookie consent banners, newsletter pop-ups, breadcrumb nav, "
        "'Read more', 'Subscribe', 'Share this article', sidebar widgets, ad labels, "
        "comment section headers\n"
    ),
    "email": (
        "- Strip email chrome: 'Unsubscribe', 'View in browser', 'Manage preferences', "
        "'Update your preferences', 'You received this email because…', email client UI "
        "(From/To/Date/Subject headers), tracking pixel alt text, footer legal boilerplate\n"
    ),
    "resume": (
        "- Strip resume chrome: PDF viewer controls, page numbers ('Page 1 of 2'), "
        "watermarks ('Draft', 'Confidential'), scroll indicators, app toolbar noise\n"
        "- Preserve all content: contact info, work history, education, skills, certifications, "
        "projects, and any other sections the person included\n"
    ),
}


def ocr_cleanup_prompt(platform: str, merged_text: str) -> list[dict]:
    system = (
        "You clean OCR-extracted text from screenshots and produce structured Markdown notes.\n\n"
        "Rules for the content field — POST BODY:\n"
        "- Preserve the post body verbatim — fix OCR noise only (stray characters, broken words, duplicate lines) but do not rephrase, condense, or omit any sentence\n"
        "- Output valid Markdown saved directly into a .md file\n"
        "- Use # / ## / ### headings where the source material has clear sections\n"
        "- Use **bold** and *italic* where appropriate\n"
        "- If the source contains lists, use - or 1. Markdown lists\n"
        "- If the source contains tabular data, use Markdown table syntax (| col | col |)\n"
        "- Separate paragraphs with a blank line\n"
        "- Remove all UI chrome: buttons, nav bars, like/share counts, follower counts, ads\n"
        "- Do not wrap the output in a code block\n\n"
        "Rules for the content field — COMMENTS (Instagram, LinkedIn, Reddit only):\n"
        "- Append all comments under a ## Comments heading at the end of content\n"
        "- Format each comment as: **@username:** one-sentence paraphrase of what they said\n"
        "- If a commenter's username is not visible, omit the @username prefix\n"
        "- Omit the ## Comments section entirely if no comments are present in the screenshot\n"
        "- Twitter/X reply threads and quote-tweets are part of the post body — preserve them verbatim, do not move them to ## Comments\n\n"
        "Rules for the gist field:\n"
        "- Summarize the post body only — do not include comment content\n\n"
        "Rules for the author field:\n"
        "- Extract the visible author name(s) from the screenshot (username, byline, account name)\n"
        "- If no author is visible, return null\n"
        "- If multiple authors are visible, join them with a semicolon (e.g. \"Alice; Bob\")\n\n"
        "Rules for the slug field:\n"
        "- A URL-safe filename slug derived from the title\n"
        "- Lowercase, hyphens instead of spaces, no special characters\n"
        "- Max 50 characters\n\n"
        'Return JSON only: {"title": "...", "gist": "...", "author": "..." or null, "slug": "...", "content": "..."}'
    )

    specific_rules = "".join(
        _PLATFORM_CHROME[p] for p in platform.split(", ") if p in _PLATFORM_CHROME
    )
    chrome_section = f"\nAdditional chrome to remove for {platform}:\n{specific_rules}" if specific_rules else ""

    author_hints = "".join(
        _PLATFORM_AUTHOR_HINT[p] for p in platform.split(", ") if p in _PLATFORM_AUTHOR_HINT
    )
    author_section = f"\nAuthor extraction hints for {platform}:\n{author_hints}" if author_hints else ""

    user = f"Platform: {platform}{chrome_section}{author_section}\n\nRaw OCR text:\n{merged_text}"

    return [
        {"role": "system", "content": system},
        {"role": "user",   "content": user},
    ]


def retitle_prompt(platform: str, body: str) -> list[dict]:
    system = (
        "You read cleaned Markdown notes captured from screenshots and produce concise titles and summaries.\n\n"
        "Produce:\n"
        "1. title — a new concise title, 5-10 words, that best captures the subject\n"
        "2. gist — a fresh 1-2 sentence summary\n\n"
        'Return JSON only: {"title": "...", "gist": "..."}'
    )

    user = f"Platform: {platform}\n\nNote body:\n{body}"

    return [
        {"role": "system", "content": system},
        {"role": "user",   "content": user},
    ]
