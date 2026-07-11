---
name: Color Palette Platform Classifier
type: SAD
status: Approved
prd: color-classifier-PRD.md
date: 2026-06-10
---

# SAD — Color Palette Platform Classifier

## Overview

New `backend/color_classifier.py` provides a color-based platform score. `backend/classifier.py` fuses it with the existing keyword score at 85/15 weighting. Two call sites in `api.py` pass image paths through.

## Components affected

| Component | Change |
|---|---|
| `backend/color_classifier.py` | NEW — color scoring, dark mode detection |
| `backend/classifier.py` | EDIT — fuse keyword + color scores |
| `backend/api.py` | EDIT — pass `image_paths` at two call sites |
| `tests/test_color_classifier.py` | NEW — unit tests |

## Algorithm (`color_classifier.py`)

```python
def score_image_paths(paths: list[str]) -> dict[str, float]:
    # Uses first image only
    # Returns {platform: raw_color_score} normalised to [0, 1]

def detect_dark_mode(img: PIL.Image) -> bool:
    # Crop Region A (top 6%), compute mean luminance
    # Return True if mean luminance < 40
```

**Per-region sampling:**
1. Crop PIL image to region → downsample to 50×50 px
2. Convert to HSV; build histogram (H: 36 bins, S: 8 bins)
3. Extract top-5 dominant colors by pixel count
4. For each platform profile: sum `1/distance` for dominant colors within 30 RGB units of any chrome color
5. Apply region weight → sum across regions → `raw_color_score`
6. Normalise to [0, 1] across all platforms

**Regions:**
- Region A: top 6% strip — weight 0.50
- Region B: top 20% block — weight 0.35
- Region C: left 8% strip — weight 0.15

## Score fusion (`classifier.py`)

```python
def classify_platform(merged_text: str, image_paths: list[str] | None = None):
    keyword_scores = _keyword_score(merged_text)       # existing logic
    if image_paths:
        color_scores = color_classifier.score_image_paths(image_paths)
    else:
        color_scores = {}
    combined = {
        p: 0.85 * keyword_scores.get(p, 0) + 0.15 * color_scores.get(p, 0)
        for p in set(keyword_scores) | set(color_scores)
    }
    # Assign only if combined_score > 0.25
```

## API changes (`api.py`)

No new endpoints. Two existing call sites gain `image_paths` argument:

| Endpoint | Change |
|---|---|
| `POST /process/identify-platform` | Pass `image_paths` from `bth_image_tbl.image_paths` |
| `POST /api/batches/{id}/reclassify` | Pass `image_paths` from batch row |

## Test plan (`tests/test_color_classifier.py`)

- Synthetic solid-color PIL images per platform (e.g. all-`#E1306C` → Instagram score highest)
- Dark mode detection: Region A all-black → `detect_dark_mode` returns True
- Score fusion weighting: verify 85/15 split in combined output
- Missing file: `FileNotFoundError` → returns empty dict, no exception raised
- `image_paths=None` call → keyword score used unchanged

## Edge cases

| Case | Handling |
|---|---|
| Missing image | `try/except FileNotFoundError` → return `{}` |
| Solid white/black | All platforms tie → color adds no signal |
| No image paths passed | `color_scores = {}` → fused score = 0.85 × keyword only |
