import json
import re
from typing import Callable

MIN_SCORE = 5
MULTI_LABEL_GAP = 3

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
        _kw("add a comment", 2),
        _kw("explore page", 2),
        _kw("see translation", 3),      # foreign-language posts
        _kw("suggested for you", 3),    # feed card prompt
        _kw("from create mode", 4),     # Instagram text/create-mode posts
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
        _rx(r'r[Il][a-z]\w{3,}', 4),  # OCR misread of r/ where slash → I or l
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
        _kw("connections", 2),
        _kw("open to work", 2),
        _kw("we are hiring", 2),         # job post opener — avoids body-text "hiring managers"
        _kw("endorsement", 2),
        _kw("recruiter", 2),
        _kw("recommendation", 2),
        _kw("set alert", 2),                 # "set alert for similar jobs" (OCR drops the s)
        _kw("about the job", 3),             # job posting section header
        _kw("repost", 3),                    # LinkedIn-only action button
        _kw("likes this", 2),                # activity feed: "X likes this"
        _kw("follow", 2),                    # appears right after connection degree
        _kw("my network", 2),               # LinkedIn bottom nav tab
        _kw("like", 1),                      # reaction button on posts
        _kw("reply", 1),                     # comment reply
        _kw("notifications", 1),             # LinkedIn bottom nav tab
        _rx(r'\b[123](?:st|nd|rd)\+?', 3),  # connection degree — upgraded, matches "3rd+"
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
        _kw("pinned message", 2),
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
}


def classify_platform(text: str) -> str:
    """Score each platform against OCR text and return a JSON array of matches.

    Threshold: MIN_SCORE (5) — platforms below this are ignored.
    Multi-label: top-2 are both returned when their scores differ by less than
    MULTI_LABEL_GAP (3), indicating genuine ambiguity.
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
        _, second_score = ranked[1]
        if top_score - second_score < MULTI_LABEL_GAP:
            return json.dumps([p for p, _ in ranked[:2]])

    return json.dumps([top_platform])
