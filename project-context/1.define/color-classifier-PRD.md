---
name: Color Palette Platform Classifier
type: PRD
status: Approved
author: product-mgr
date: 2026-06-10
sad: color-classifier-SAD.md
---

# PRD — Color Palette Platform Classifier

## Problem Statement

The keyword-based classifier fails on batches with minimal text: memes, photo posts, blank screenshots, and `no_text` batches all land as `unknown`. Adding image-level color palette detection as a secondary signal lets the classifier make a call even when OCR produces nothing useful.

## Goals

- Reduce `unknown` classifications on low-text batches
- Augment (not replace) the existing keyword scorer — keyword evidence still dominates
- Keep classifier output shape identical; callers see no API change

## Non-Goals

- Full ML-based visual classifier
- Per-image classification (batch-level only — first image used for chrome detection)
- Dark/light mode auto-switching beyond a simple luminance threshold

## Acceptance Criteria

- [ ] New `backend/color_classifier.py` with `score_image_paths(paths) -> dict[str, float]` and `detect_dark_mode(img) -> bool`
- [ ] Score fusion: `combined = keyword_weight * keyword_score + color_weight * color_score` where `keyword_weight = 0.85`, `color_weight = 0.15`
- [ ] Platform assigned only if `combined_score > 0.25`; otherwise `"unknown"`
- [ ] `classify_platform(merged_text, image_paths=None)` — `image_paths` optional so all existing call sites still work without change
- [ ] Color score uses first image in the batch only
- [ ] Three sampling regions: top 6% strip (weight 0.50), top 20% block (weight 0.35), left 8% strip (weight 0.15); content region excluded
- [ ] Dark mode detected via Region A mean luminance < 40; dark palette variant used when triggered
- [ ] `FileNotFoundError` on a missing image path returns empty color dict (keyword score carries the decision)
- [ ] Unit tests in `tests/test_color_classifier.py` with synthetic solid-color PIL images per platform

## Platform Chrome Color Profiles

| Platform | Light chrome | Dark chrome | Accent |
|---|---|---|---|
| Instagram | `#FAFAFA` | `#000000` | `#E1306C`, `#833AB4`, `#F77737` |
| LinkedIn | `#FFFFFF` | `#1D2226` | `#0A66C2` |
| WhatsApp | `#F0F2F5` | `#111B21` | `#25D366`, `#128C7E` |
| X/Twitter | `#FFFFFF` | `#000000` | `#1D9BF0` |
| Facebook | `#FFFFFF` | `#18191A` | `#1877F2` |
| TikTok | `#000000` | `#000000` | `#FE2C55`, `#25F4EE` |
| YouTube | `#FFFFFF` | `#0F0F0F` | `#FF0000` |
| Email (Gmail) | `#FFFFFF` | `#202124` | `#EA4335` |
| Email (Outlook) | `#FFFFFF` | `#1B1B1B` | `#0078D4` |

## Edge Cases

| Case | Handling |
|---|---|
| Cropped screenshot (no status bar) | Region A uniform → low confidence → keyword carries |
| Browser screenshot of app | Browser chrome, not app chrome → color score low |
| Continuous batch | First image only |
| Missing image file | `FileNotFoundError` → return empty color dict |
| Solid white/black | All platforms score equally → falls back to keyword or `unknown` |

## Open Questions

- *(none — all resolved)*
