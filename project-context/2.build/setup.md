# Setup Guide

← [Project overview](../../CLAUDE.md)

## Prerequisites

| Requirement | Version |
|---|---|
| Python | 3.10 |
| CUDA (optional, for GPU OCR) | 12.5 |
| NVIDIA GPU (optional) | RTX 3060 or similar |

## 1. Install dependencies

```bash
pip install -r backend/requirements.txt
```

GPU-accelerated PyTorch (skip if running CPU-only):
```bash
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu124
```

## 2. Set environment variables

```bash
# Required — server will not start without this
$env:GROQ_API_KEY = "your_groq_api_key_here"
```

Get a free Groq API key at [console.groq.com](https://console.groq.com).

> The server validates `GROQ_API_KEY` at boot and raises a `RuntimeError` immediately if it is missing. Set it before running `uvicorn`.

## 3. Start the server

```bash
uvicorn backend.api:app --host 0.0.0.0 --port 8008 --reload
```

## 4. Open the web app

- **From this laptop:** http://localhost:8008
- **From phone (same WiFi):** http://\<laptop-LAN-IP\>:8008
  - Find your LAN IP: run `ipconfig` → look for IPv4 under your WiFi adapter

## Folder structure after first run

```
backend/
  inbox/       ← drop screenshots here (or upload via web app)
  uploads/     ← deduped originals from /upload endpoint
  archive/     ← processed Markdown notes (one per batch)
  db.sqlite    ← all metadata, OCR results, batch info
  static/      ← web frontend
```

## Resetting the database

Delete `backend/db.sqlite` and restart the server — it will recreate the schema automatically.
To also clear the inbox: delete everything in `backend/inbox/`.
