import json
import re
from typing import Callable

MIN_SCORE = 5
MULTI_LABEL_GAP = 3

# Native-app platforms that cannot share a screen with each other.
# Multi-label is suppressed when both candidates are in this set.
# Non-exclusive platforms (email, web, resume) can co-occur with anything.
EXCLUSIVE_APPS = {
    "instagram", "twitter", "reddit", "youtube",
    "discord", "telegram", "whatsapp",
    "substack", "medium", "pinterest",
}

Signal = Callable[[str], int]


def _kw(keyword: str, weight: int) -> Signal:
    def check(text: str) -> int:
        return weight if keyword in text else 0
    return check


def _rx(pattern: str, weight: int) -> Signal:
    compiled = re.compile(pattern)
    def check(text: str) -> int:
        return weight if compiled.search(text) else 0
    return check


def _rx_count(pattern: str, min_count: int, weight: int) -> Signal:
    """Fires only when pattern matches at least min_count times."""
    compiled = re.compile(pattern)
    def check(text: str) -> int:
        return weight if len(compiled.findall(text)) >= min_count else 0
    return check


PLATFORM_SIGNALS: dict[str, list[Signal]] = {
    "instagram": [
        _kw("instagram", 4),
        _kw("instagram.com", 4),
        _kw("reel", 2),
        _kw("reels", 2),
        _kw("stories", 2),
        _kw("highlights", 2),
        _kw("close friends", 2),
        _kw("explore page", 2),
        _kw("see translation", 3),      # foreign-language posts
        _kw("suggested for you", 3),    # feed card prompt
        _kw("from create mode", 5),     # Instagram text/create-mode posts — exclusive UI
        _kw("followed by", 2),          # "Followed by X and 87.5K others" — profile chrome
        _kw("instagam", 5),             # OCR typo of "Instagram" — exclusive enough for full threshold
        _kw("add a comment", 1),        # weak tiebreaker — appears on other platforms too
        _kw("send message", 1),         # DM button on profiles
        _kw("follow", 1),
        _kw("like", 1),
        _kw("save", 1),
    ],
    "twitter": [
        _kw("twitter", 4),
        _kw("x.com", 4),
        _kw("twitter.com", 4),
        _kw("retweet", 2),
        _kw("quote tweet", 2),
        _kw("twitter spaces", 2),
        _kw("trending", 2),
        _kw("bookmarks", 2),
        _kw("pinned tweet", 2),
        _rx(r'@\w+', 1),
        _kw("thread", 1),
    ],
    "reddit": [
        _rx(r'r/\w+', 5),              # subreddit name — very strong
        _rx(r'r[Il][a-z]\w{3,}', 3),  # OCR misread of r/ where slash → I or l (weight 3 to reduce FP on common words)
        _rx(r'u/\w+', 5),             # username prefix — very strong
        _kw("reddit", 4),
        _kw("reddit.com", 4),
        _kw("upvote", 2),
        _kw("downvote", 2),
        _kw("karma", 2),
        _kw("subreddit", 2),
        _kw("crosspost", 2),
        _kw("redditor", 2),
        _kw("join the conversation", 2),   # Reddit community CTA
        _kw("people are here", 2),         # live user count in community header
        _kw("sending this post to someone", 5),  # Reddit share CTA — very distinctive
        _rx(r'\bama\b', 2),
        _rx(r'\btil\b', 2),
        _kw("award", 1),
        _kw("gilded", 1),
        _kw("flair", 1),
        _kw("mod", 1),
    ],
    "linkedin": [
        _kw("linkedin", 4),
        _kw("linkedin.com", 4),
        _kw("connections", 1),
        _kw("open to work", 2),
        _kw("we are hiring", 2),         # job post opener — avoids body-text "hiring managers"
        _kw("endorsement", 2),
        _kw("recruiter", 2),
        _kw("recommendation", 2),
        _kw("set alert", 2),                 # "set alert for similar jobs" (OCR drops the s)
        _kw("about the job", 3),             # job posting section header
        _kw("repost", 3),                    # LinkedIn-only action button
        _kw("likes this", 2),                # activity feed: "X likes this"
        _rx(r'\bfollow(?:ing)?\b(?!-)', 2),  # excludes "follow-up"
        _kw("my network", 2),               # LinkedIn bottom nav tab
        _kw("like", 1),                      # reaction button on posts
        _kw("reply", 1),                     # comment reply
        _kw("notifications", 1),             # LinkedIn bottom nav tab
        _rx(r'\b[123](?:st|nd|rd)\+?', 3),  # connection degree — upgraded, matches "3rd+"
        _kw("like\ncomment\nshare\nsend", 5),  # LinkedIn action bar — exact multi-line sequence
        _kw("applicants", 2),                  # job listings: "N applicants"
        _kw("talent acquisition", 3),          # LinkedIn-specific role title
        _rx(r'\b[1li]st\b', 2),               # OCR-robust "1st" connection degree (misread as Ist/lst)
        _kw("hiring", 1),                      # job posts: "Hiring X Engineers"
        _kw("connect", 1),
        _kw("network", 1),
        _kw("message", 1),
    ],
    "youtube": [
        _rx(r'[\d,.]+\s*[km]\s*views', 5),  # "1.2M views" / "500K views"
        _kw("youtube", 4),
        _kw("youtube.com", 4),
        _kw("youtu.be", 4),
        _kw("subscribed", 2),
        _kw("subscribers", 2),
        _kw("watch later", 2),
        _kw("liked videos", 2),
        _kw("playlist", 2),
        _kw("premieres", 2),
        _kw("youtube shorts", 2),
        _kw("subscribe", 1),
        _kw("notification", 1),
        _kw("recommended", 1),
        _kw("shorts", 1),
    ],
    "discord": [
        _rx(r'today at \d{1,2}:\d{2}', 5),  # Discord message timestamp format
        _kw("discord", 4),
        _kw("discord.gg", 4),
        _kw("nitro", 2),
        _kw("server boost", 2),
        _kw("voice channel", 2),
        _kw("@everyone", 2),
        _kw("@here", 2),
        _kw("server", 1),
        _kw("role", 1),
        _kw("bot", 1),
        _kw("dm", 1),
    ],
    "telegram": [
        _rx(r't\.me/\w+', 5),   # t.me/channel_name link
        _kw("telegram", 4),
        _kw("pinned message", 4),  # Telegram-exclusive, was underweighted
        _kw("forwarded from", 2),
        _kw("channel members", 2),
        _kw("channel", 1),
        _kw("bot", 1),
        _kw("group", 1),
    ],
    "whatsapp": [
        _kw("messages and calls are end-to-end encrypted", 5),
        _kw("whatsapp", 4),
        _kw("wa.me", 4),
        _kw("end-to-end encrypted", 2),
        _kw("read receipts", 2),
        _kw("disappearing messages", 2),
        _kw("broadcast list", 2),
        _kw("group info", 1),
        _kw("mute", 1),
    ],
    "substack": [
        _rx(r'\w+\.substack\.com', 5),
        _kw("substack", 4),
        _kw("restacked", 2),
        _kw("paid subscriber", 2),
        _kw("free subscriber", 2),
        _kw("newsletter", 1),
        _kw("subscribe", 1),
    ],
    "medium": [
        _rx(r'\d+\s*min\s*read', 5),   # "5 min read" — Medium-specific UI
        _kw("medium.com", 4),
        _kw("member-only", 2),
        _kw("claps", 2),
        _kw("medium", 1),              # too generic to weight higher
        _kw("publication", 1),
        _kw("written by", 1),
        _kw("responses", 1),
    ],
    "pinterest": [
        _rx(r'[\d,.]+\s*[km]?\s*saves', 5),  # "1.2K saves" / "34 saves"
        _kw("pinterest", 4),
        _kw("pinterest.com", 4),
        _kw("try it", 2),
        _kw("shop the look", 2),
        _kw("saved from", 2),
        _kw("more ideas", 2),
        _kw("pin", 1),
        _kw("board", 1),
        _kw("ideas", 1),
    ],
    "resume": [
        _kw("curriculum vitae", 5),                    # definitive CV label — alone meets threshold
        _rx(r'references available upon request', 5),  # classic resume closer
        _kw("work experience", 4),                     # standard section header
        _kw("professional experience", 4),             # alternate section header
        _kw("career objective", 3),
        _kw("professional summary", 3),
        _kw("core competencies", 3),
        _kw("gpa", 3),
        _kw("resume", 2),
        _kw("certifications", 2),
        _kw("references", 1),
    ],
    "email": [
        # ── email headers ─────────────────────────────────────────────
        _rx(r'from:\s*\S+@\S+', 5),           # "From: user@domain"
        _rx(r'to:\s*\S+@\S+', 4),             # "To: user@domain"
        _rx(r'subject:\s*\S', 3),             # "Subject: ..." line
        _rx(r'\b[\w.]+@[\w.-]+\.[a-z]{2,}', 2),  # any visible email address
        # ── footer boilerplate ────────────────────────────────────────
        _kw("click here to unsubscribe", 5),  # very strong footer signal
        _kw("you received this email", 4),
        _kw("this email was sent", 4),
        _kw("view in browser", 4),            # newsletter chrome
        _kw("unsubscribe", 3),
        _kw("manage preferences", 3),
        _kw("update your preferences", 3),
        _kw("confidentiality notice", 3),     # corporate disclaimer
        _kw("privacy policy", 2),
        # ── mobile signatures ─────────────────────────────────────────
        _kw("sent from my iphone", 4),
        _kw("sent from my android", 4),
        _kw("get outlook for", 4),            # Outlook mobile footer
        # ── email conventions ─────────────────────────────────────────
        _kw("best regards", 3),
        _kw("kind regards", 3),
        _kw("dear ", 2),                      # formal opener — trailing space avoids "dearest"
        _kw("inbox", 2),
        _kw("compose", 2),
        # ── client names ──────────────────────────────────────────────
        _kw("gmail", 2),
        _kw("outlook", 2),
        _kw("apple mail", 3),
        _kw("yahoo mail", 3),
        _kw("protonmail", 3),
        # ── generic actions ───────────────────────────────────────────
        _kw("reply", 1),
        _kw("forward", 1),
    ],
}


def classify_platform(text: str) -> str:
    """Score each platform against OCR text and return a JSON array of matches.

    Threshold: MIN_SCORE (5) — platforms below this are ignored.
    Multi-label: top-2 are both returned when their scores differ by less than
    MULTI_LABEL_GAP (3) AND at least one is not a native-app platform — two
    exclusive apps (e.g. instagram + medium) can never share a screen, so the
    higher scorer wins outright. Non-exclusive platforms (email, web, resume)
    can co-occur with anything.
    Falls back to ["unknown"] when nothing clears the threshold.
    """
    lower = text.lower()
    scores: dict[str, int] = {}
    for platform, signals in PLATFORM_SIGNALS.items():
        total = sum(sig(lower) for sig in signals)
        if total >= MIN_SCORE:
            scores[platform] = total

    if not scores:
        return json.dumps(["unknown"])

    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    top_platform, top_score = ranked[0]

    if len(ranked) >= 2:
        second_platform, second_score = ranked[1]
        if top_score - second_score < MULTI_LABEL_GAP:
            both_exclusive = top_platform in EXCLUSIVE_APPS and second_platform in EXCLUSIVE_APPS
            if not both_exclusive:
                return json.dumps([top_platform, second_platform])

    return json.dumps([top_platform])
