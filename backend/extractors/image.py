import re
from datetime import datetime, timedelta
from pathlib import Path

import easyocr
import numpy as np
from PIL import Image

_reader = None
_reader_gpu: bool | None = None

# Images taller than this are sliced into strips before OCR.
# EasyOCR's CRAFT detector resizes to canvas_size (2560px max), so a 1080×5000
# image gets its text scaled down to ~554px wide — unreadable. Tiling fixes this.
_SLICE_THRESHOLD = 2000  # px
_SLICE_HEIGHT = 1500     # px per strip
_SLICE_OVERLAP = 200     # px overlap so text at strip boundaries isn't missed

# Screenshot size category thresholds (portrait axis = height/width ratio).
# Landscape is detected by width > height, independent of ratio.
_RATIO_REGULAR    = 2.5   # ≤ this → regular
_RATIO_SCROLLING  = 5.0   # ≤ this → scrolling, else long_scroll


def classify_size(width: int, height: int) -> str:
    """
    Categorise a screenshot by its dimensions.
    Returns one of: "landscape" | "regular" | "scrolling" | "long_scroll"
    """
    if width > height:
        return "landscape"
    ratio = height / width
    if ratio <= _RATIO_REGULAR:
        return "regular"
    if ratio <= _RATIO_SCROLLING:
        return "scrolling"
    return "long_scroll"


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
    Long images (height > _SLICE_THRESHOLD) are tiled into overlapping strips.
    """
    img = Image.open(file_path).convert("RGB")
    width, height = img.size
    reader = _get_reader(gpu)
    if height > _SLICE_THRESHOLD:
        result = _extract_tiled(img, reader, spatial=spatial)
    else:
        results = reader.readtext(np.array(img), detail=1, paragraph=False)
        result = _build_result(results, y_offset=0, cutoff_y=None, spatial=spatial)
    img.close()
    return result


def _extract_tiled(img: Image.Image, reader: easyocr.Reader, spatial: bool) -> dict:
    """Slice a tall image into overlapping strips, OCR each, merge results."""
    height = img.size[1]
    all_blocks = []
    y = 0
    while y < height:
        y_end = min(y + _SLICE_HEIGHT, height)
        is_last = (y_end == height)
        strip = np.array(img.crop((0, y, img.width, y_end)))
        # For non-last strips, only keep blocks whose centre sits in the
        # non-overlap zone — the next strip will cover the overlap region.
        cutoff_y = None if is_last else (y + _SLICE_HEIGHT - _SLICE_OVERLAP)
        results = reader.readtext(strip, detail=1, paragraph=False)
        all_blocks.extend(
            _build_result(results, y_offset=y, cutoff_y=cutoff_y, spatial=spatial)["blocks"]
        )
        if is_last:
            break
        y += _SLICE_HEIGHT - _SLICE_OVERLAP
    return {"text": "\n".join(b["text"] for b in all_blocks), "blocks": all_blocks}


def _build_result(
    results: list,
    y_offset: int,
    cutoff_y: int | None,
    spatial: bool,
) -> dict:
    blocks = []
    for bbox, text, conf in results:
        if cutoff_y is not None:
            center_y = y_offset + sum(pt[1] for pt in bbox) / len(bbox)
            if center_y > cutoff_y:
                continue
        block = {"text": text, "confidence": round(float(conf), 4)}
        if spatial:
            block["bbox"] = [[int(pt[0]), int(pt[1]) + y_offset] for pt in bbox]
        blocks.append(block)
    return {"text": "\n".join(b["text"] for b in blocks), "blocks": blocks}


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
