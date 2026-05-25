import re
from datetime import datetime, timedelta
from pathlib import Path

import easyocr
from PIL import Image

_reader = None
_reader_gpu: bool | None = None


def _get_reader(gpu: bool = False) -> easyocr.Reader:
    global _reader, _reader_gpu
    if _reader is None or _reader_gpu != gpu:
        _reader = easyocr.Reader(["en"], gpu=gpu)
        _reader_gpu = gpu
    return _reader


def extract(file_path: str, gpu: bool = False, spatial: bool = False) -> dict:
    """
    Extract text from a single image.
    Returns { text, blocks: [{ text, confidence, bbox? }] }
    """
    results = _get_reader(gpu).readtext(file_path, detail=1, paragraph=False)
    blocks = []
    for bbox, text, conf in results:
        block = {"text": text, "confidence": round(float(conf), 4)}
        if spatial:
            block["bbox"] = [[int(x), int(y)] for x, y in bbox]
        blocks.append(block)
    return {
        "text": "\n".join(b["text"] for b in blocks),
        "blocks": blocks,
    }


def _get_dimensions(path: str) -> tuple:
    with Image.open(path) as img:
        return img.size


def _get_exif_timestamp(path: str) -> datetime | None:
    try:
        with Image.open(path) as img:
            exif = img._getexif()
            if exif:
                for tag in (36867, 306):
                    if tag in exif:
                        return datetime.strptime(exif[tag], "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass
    return None


def _has_sequential_names(paths: list) -> bool:
    nums = []
    for p in paths:
        m = re.search(r"(\d+)\s*$", Path(p).stem)
        if not m:
            return False
        nums.append(int(m.group(1)))
    return all(nums[i + 1] - nums[i] == 1 for i in range(len(nums) - 1))


def _has_same_dimensions(paths: list) -> bool:
    dims = [_get_dimensions(p) for p in paths]
    return len(set(dims)) == 1


def _has_close_timestamps(paths: list, max_gap_minutes: int = 10) -> bool:
    timestamps = [_get_exif_timestamp(p) for p in paths]
    if any(t is None for t in timestamps):
        return False
    return all(
        (timestamps[i + 1] - timestamps[i]) <= timedelta(minutes=max_gap_minutes)
        for i in range(len(timestamps) - 1)
    )


def are_continuous_screenshots(paths: list) -> bool:
    """True when ≥ 2 of 3 signals fire: sequential names, same dimensions, close timestamps."""
    if len(paths) < 2:
        return False
    score = sum([
        _has_sequential_names(paths),
        _has_same_dimensions(paths),
        _has_close_timestamps(paths),
    ])
    return score >= 2
