# SmartResume Engine

**Local AI resume tailor — runs 100% on your laptop, no API keys, no data uploaded anywhere.**

Upload your resume + paste a job description. The AI rewrites your bullets using JD keywords, scores your match honestly, and lets you build the final PDF in a drag-and-drop canvas.

![SmartResume Engine](https://img.shields.io/badge/AI-Local%20%7C%20Ollama-blue) ![Python](https://img.shields.io/badge/Python-3.11%2B-green) ![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-teal) ![License](https://img.shields.io/badge/license-MIT-orange)

---

## Features

- **Honest match scoring** — before/after comparison showing your original CV score vs. projected score after tailoring
- **Gap analysis** — matched skills, missing skills, transferable skills, and specific boost recommendations to reach 90%+
- **AI content generation** — bullets rewritten using JD keywords, grounded only in facts from your resume
- **Hallucination checker** — flags any bullet containing terms not found in your source resume before you export
- **Drag-and-drop resume builder** — arrange sections on an A4 canvas, edit inline, pick a theme
- **Three PDF themes** — Classic (ATS-safe), Modern (navy header), Minimal (serif)
- **Page break indicator** — live dashed line showing where page 2 starts as you rearrange sections
- **DOCX export** — download a fully formatted Word document
- **Privacy first** — everything runs locally via Ollama; your resume never leaves your machine

---

## How It Works

```
Resume (PDF/DOCX/TXT) + Job Description
           │
  Stage 1 — Parse        → Structured resume data (Pydantic)
  Stage 2 — Gap Analyse  → Match score, missing/transferable skills, boost actions
  Stage 3 — Build        → AI-tailored bullets, reframed with JD keywords
  Stage 4 — Review       → Hallucination flags surfaced for your review
  Stage 5 — Export       → PDF (browser print) or DOCX (python-docx)
```

All stages use a single `qwen2.5:7b` model via Ollama. Results stream in real time.

---

## Requirements

- Python 3.11+
- [Ollama](https://ollama.com) installed and running
- `qwen2.5:7b` pulled: `ollama pull qwen2.5:7b`

---

## Setup

```bash
# Clone
git clone https://github.com/ahkarminoo/smartresume-engine.git
cd smartresume-engine

# Install dependencies
pip install -e ".[dev]"

# Pull the model
ollama pull qwen2.5:7b

# Start Ollama (if not already running)
ollama serve

# Run the server
python server.py
```

Open **http://localhost:8000** in your browser.

---

## Usage

1. **Upload** your resume (PDF, DOCX, or TXT)
2. **Paste** the full job description
3. Click **Generate Tailored Resume** and watch the pipeline run in real time
4. **Review** the before/after match scores, gap analysis, and boost recommendations
5. **Edit** any bullet inline — flagged hallucinations are highlighted for review
6. Click **Open Resume Builder** to arrange sections on the canvas
7. **Print to PDF** or **Download DOCX**

---

## Tech Stack

| Layer | Tech |
|---|---|
| Backend | FastAPI, Python 3.11 |
| AI | Ollama, qwen2.5:7b |
| Streaming | Server-Sent Events (SSE) |
| PDF export | Browser `window.print()` |
| DOCX export | python-docx |
| PDF parsing | PyMuPDF |
| Frontend | Vanilla JS, CSS (no framework) |
| Validation | Pydantic v2 |

---

## Project Structure

```
smartresume/
  stages/
    stage1_parse.py      # PDF/DOCX/TXT → ResumeJSON
    stage2_analyse.py    # Gap analysis, scoring, boost actions
    stage5_export.py     # DOCX export + HTML templates
  schemas/
    resume.py            # ResumeJSON, Experience, Education, Project
    pipeline.py          # GapReport, BoostAction, ApprovedContent
    validators.py        # FaithfulnessChecker
  providers/
    ollama.py            # Ollama API wrapper
prompts/
  gap_analysis.txt       # 6-step scoring methodology prompt
  content_build.txt      # Bullet generation prompt
frontend/
  index.html
  app.js
  style.css
server.py                # FastAPI app, streaming pipeline
```

---

## GPU Acceleration

Ollama uses CPU by default. For faster generation, ensure your GPU drivers are installed — Ollama will auto-detect and use the GPU. On Windows, make sure your laptop is plugged in (power-save mode throttles GPU offload).

---

## License

MIT
