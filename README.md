# Capio

> *Capio* — Latin: "I seize, I capture."

Turn your phone's screenshot pile into a searchable archive. Upload screenshots of Instagram posts, LinkedIn articles, or any web page — Capio reads the text, groups related shots, labels the source, and saves a clean note you can actually find later.

**The problem it solves:** You screenshot something interesting, it gets buried in a camera roll of 1,000+ images, and you never find it again. Capio fixes that.

> 📱 Works on your phone too — open the app in your mobile browser over Wi-Fi. No app install needed.

If Capio solves a problem you recognise, a ⭐ on this repo goes a long way — thank you!

![Python](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-web_framework-009688?logo=fastapi&logoColor=white)
![EasyOCR](https://img.shields.io/badge/EasyOCR-GPU_accelerated-FF6F00)
![CUDA](https://img.shields.io/badge/CUDA-12.5-76B900?logo=nvidia&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-Llama_4-F55036)
![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)
[![License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

---

## How it works

```
Phone / desktop browser
        │  (same Wi-Fi)
        ▼
Capio web app  →  reads the text (OCR)  →  cleans it up (AI)  →  saves a searchable note
```

Five steps, one click each:

| Step | What happens |
|---|---|
| 1. Upload | Drag screenshots from your phone or desktop into the inbox |
| 2. Scan | Capio finds new images and registers them |
| 3. Read | EasyOCR extracts every word from every image |
| 4. Classify | Detects whether it came from Instagram, LinkedIn, a website, etc. |
| 5. Clean up | An AI (Groq / Llama 4) removes UI clutter and writes a title + summary |

---

## Example: input → output

These 3 screenshots were taken 7 seconds apart while scrolling an Instagram post. Capio detects they belong together, reads the text across all three, then produces a single clean note.

**Input — 3 raw phone screenshots**

| Shot 1 | Shot 2 | Shot 3 |
|:---:|:---:|:---:|
| <img src="docs/screenshots/example/shot-1.jpg" width="223"> | <img src="docs/screenshots/example/shot-2.jpg" width="223"> | <img src="docs/screenshots/example/shot-3.jpg" width="223"> |

> Screenshots from [@ai.priyanshi](https://www.instagram.com/ai.priyanshi/) on Instagram. Used here for educational and demonstration purposes only. All rights belong to the original creator.

**Output — one clean Markdown note**

```markdown
# The 5 Evaluation Frameworks That Will Get Your AI Project Taken Seriously

**Platform:** instagram
**Author:** ai priyanshi
**Gist:** The five evaluation frameworks hiring managers expect you to know in 2026.

---

## Top 5 Evaluation Frameworks

- **RAGAS**: Reference-free RAG evaluation trusted by AWS, Microsoft, and Databricks.
- **DeepEval**: 50 plus research-backed metrics with pytest-style testing for LLMs.
- **LangSmith**: Experiment tracking and LLM-as-a-judge that scales to production.
- **LlamaIndex Evals**: Built-in faithfulness, relevancy, and retrieval metrics every RAG builder needs.
- **Weights & Biases Weave**: Collaborative eval tracking that top AI teams actually use.

## Other Evaluation Frameworks Worth Exploring

### Agent-focused
- Inspect AI · AgentBench · LangGraph Eval

### Observability plus eval
- Langfuse · Arize Phoenix · Helicone

### Enterprise and managed
- Braintrust · Confident AI · Maxim AI · AWS Bedrock Evaluations · Vertex AI Eval

### Research and benchmarks
- OpenAI Evals · HELM · lm-evaluation-harness · MMLU · GLUE · BIG-bench

### Specialized
- RAGChecker · TruLens · Promptfoo · Giskard

If you can't measure your AI system, you can't ship it.
```

The Instagram chrome (follow button, comment bar, profile ring) is stripped. The content is structured, titled, and searchable.

---

## Screenshots

### Home

![Home page](docs/screenshots/home.png)

### Upload — drag and drop from your phone or desktop

![Upload page](docs/screenshots/upload.png)

### Process — run the 5-step pipeline

![Process page](docs/screenshots/process.png)

### Browse — read, filter, and manage your notes

![Browse page](docs/screenshots/browse.png)

### Clean Up — remove records for deleted images

![Clean Up page](docs/screenshots/cleanup.png)

### Mobile view (390px — iPhone-sized browser)

| Home | Upload | Process |
|:---:|:---:|:---:|
| <img src="docs/screenshots/mobile-home.png" width="234"> | <img src="docs/screenshots/mobile-upload.png" width="234"> | <img src="docs/screenshots/mobile-process.png" width="234"> |

| Browse | Clean Up | |
|:---:|:---:|:---:|
| <img src="docs/screenshots/mobile-browse.png" width="234"> | <img src="docs/screenshots/mobile-cleanup.png" width="234"> | |

---

## Requirements

| What | Details |
|---|---|
| Python | 3.10 |
| Groq API key | Free at [console.groq.com](https://console.groq.com) — used for AI text cleanup |
| NVIDIA GPU | Optional, but speeds up OCR significantly (developed on RTX 3060) |
| CUDA | Optional — 12.5 if using the GPU |

---

## Installation

**1. Clone the repo and install dependencies**

```bash
git clone https://github.com/your-username/capio.git
cd capio
pip install -r backend/requirements.txt
```

GPU-accelerated OCR — skip this if you don't have an NVIDIA GPU:

```bash
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu124
```

**2. Set your Groq API key**

Get a free key at [console.groq.com](https://console.groq.com), then set it in your terminal:

```bash
# Windows (PowerShell)
$env:GROQ_API_KEY = "your_key_here"

# macOS / Linux
export GROQ_API_KEY="your_key_here"
```

**3. Start the server**

```bash
uvicorn backend.api:app --host 0.0.0.0 --port 8008 --reload
```

**4. Open the app**

- On this computer: [http://localhost:8008](http://localhost:8008)
- On your phone (same Wi-Fi): `http://<your-laptop-IP>:8008`
  - Find your IP on Windows: run `ipconfig` → look for IPv4 Address under Wi-Fi

---

## Usage

1. Go to **Upload** and drag your screenshots in
2. Go to **Process** and click **Run** for each step in order (1 → 5)
3. Go to **Browse** to read, search, and manage your notes
4. Go to **Clean Up** anytime to remove database records for images you've deleted

---

## Skills & Technologies

### Stack

| Layer | Technology |
|---|---|
| Text extraction | [EasyOCR](https://github.com/JaidedAI/EasyOCR) — GPU-accelerated OCR (NVIDIA RTX 3060, CUDA 12.5) |
| AI text cleanup | [Groq](https://console.groq.com) — Llama 4 Scout 17B |
| Web server | [FastAPI](https://fastapi.tiangolo.com) with async file handling (aiofiles, python-multipart) |
| Database | SQLite |
| Frontend | Plain HTML / CSS / JavaScript |

### Concepts demonstrated

| Concept | Detail |
|---|---|
| GPU-accelerated OCR pipeline | EasyOCR on CUDA 12.5 — GPU flag toggled at runtime, falls back to CPU |
| Continuous screenshot detection | `are_continuous_screenshots()` — 2-of-3 signal voting: sequential filenames, identical pixel dimensions, EXIF timestamps within 10 min |
| TOON serialisation | Custom compact text format fed to the LLM instead of JSON — ~40% fewer tokens |
| Multi-label platform classification | Keyword scoring across platforms; result stored as JSON array in DB |
| Platform-aware prompt engineering | Per-platform UI chrome removal rules injected into every LLM call — `backend/prompts.py` |
| Atomic SQLite transactions | Write-then-rename on archive files; DB commit before filesystem mutations; crash-safe batch merge |
| Local-first architecture | Phone + laptop on the same Wi-Fi — no cloud dependency, no account needed |
| SHA-256 deduplication | Every upload checked by hash before write — `backend/storage.py` |

---

## Project structure

```
backend/
  api.py          — FastAPI app and all endpoints
  db.py           — SQLite schema
  extractors/     — EasyOCR wrapper
  prompts.py      — AI prompt templates
  static/         — Web frontend
  inbox/          — Drop screenshots here
  archive/        — Processed Markdown notes (one per batch)
  db.sqlite       — All metadata and OCR results
docs/             — Setup, API, pipeline, and schema reference
```

---

## Roadmap

- [ ] Full-text search across all notes
- [ ] "Run All" button — run all 5 steps in one click
- [ ] Bulk import from a local folder (CLI)
- [ ] Pagination for large archives (10 k+ batches)

---

## License

MIT — see [LICENSE](LICENSE).
