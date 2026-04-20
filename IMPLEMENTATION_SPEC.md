# SmartResume Engine — Full Implementation Spec
> Hand this document to OpenCode (or any AI coding agent). Every file, every class, every method is defined. Build in order.

---

## Project Structure

```
smartresume/
├── smartresume/
│   ├── __init__.py
│   ├── config.py              # PipelineConfig + settings loader
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── resume.py          # ResumeJSON, Experience, Education, Project, PersonalInfo
│   │   ├── pipeline.py        # GapReport, ResumeContent, ApprovedContent, RankedExp
│   │   └── validators.py      # FaithfulnessChecker
│   ├── providers/
│   │   ├── __init__.py
│   │   ├── base.py            # ModelProvider abstract base class
│   │   ├── ollama.py          # OllamaProvider
│   │   ├── openai.py          # OpenAIProvider
│   │   ├── anthropic.py       # AnthropicProvider
│   │   └── llamacpp.py        # LlamaCppProvider
│   ├── stages/
│   │   ├── __init__.py
│   │   ├── stage1_parse.py    # DocumentParser
│   │   ├── stage2_analyse.py  # GapAnalyser
│   │   ├── stage3_build.py    # ContentBuilder
│   │   ├── stage4_review.py   # ReviewGate (CLI)
│   │   └── stage5_export.py   # TemplateEngine
│   ├── pipeline.py            # PipelineRunner — orchestrates all stages
│   └── cli.py                 # Entry point — `smartresume` command
├── prompts/
│   ├── gap_analysis.txt       # System prompt for Stage 2
│   └── content_build.txt      # System prompt for Stage 3
├── templates/
│   └── ats_resume.html        # HTML template for PDF export
├── tests/
│   ├── fixtures/
│   │   ├── sample_resume.json # A fake ResumeJSON for testing
│   │   └── sample_jd.txt      # A fake job description for testing
│   ├── test_schemas.py
│   ├── test_providers.py
│   └── test_pipeline.py
├── pyproject.toml
├── README.md
└── LICENSES.md
```

---

## Step 1 — pyproject.toml

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "smartresume"
version = "0.1.0"
description = "Model-agnostic AI pipeline for tailored resume generation"
readme = "README.md"
requires-python = ">=3.10"
dependencies = [
    "pydantic>=2.0",
    "pymupdf>=1.23",        # PDF text extraction
    "pytesseract>=0.3",     # OCR fallback for scanned PDFs
    "Pillow>=10.0",         # Image handling for Tesseract
    "httpx>=0.25",          # HTTP client for API providers
    "jinja2>=3.1",          # HTML template rendering
    "weasyprint>=60.0",     # HTML -> PDF export
    "python-docx>=1.1",     # DOCX export
    "rich>=13.0",           # CLI output formatting
    "typer>=0.9",           # CLI framework
    "tomli>=2.0; python_version < '3.11'",
]

[project.optional-dependencies]
openai = ["openai>=1.0"]
anthropic = ["anthropic>=0.20"]
llamacpp = ["llama-cpp-python>=0.2"]
dev = ["pytest>=7.0", "pytest-asyncio", "ruff", "mypy"]

[project.scripts]
smartresume = "smartresume.cli:app"
```

---

## Step 2 — schemas/resume.py

Build this file first. Everything depends on it.

```python
# smartresume/schemas/resume.py
from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional
import uuid


class PersonalInfo(BaseModel):
    full_name: str
    email: str
    phone: Optional[str] = None
    location: Optional[str] = None
    linkedin: Optional[str] = None
    github: Optional[str] = None
    website: Optional[str] = None


class Experience(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    title: str                        # "Software Engineer"
    company: str                      # "Acme Corp"
    start_date: str                   # "2022-01" (YYYY-MM)
    end_date: Optional[str] = None    # None = present
    location: Optional[str] = None
    bullets: list[str] = []           # Original bullets from resume
    technologies: list[str] = []      # Extracted tech stack


class Education(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    degree: str                       # "B.Sc. Computer Science"
    institution: str
    graduation_year: Optional[str] = None
    gpa: Optional[str] = None
    relevant_courses: list[str] = []


class Project(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    name: str
    description: str
    technologies: list[str] = []
    url: Optional[str] = None
    bullets: list[str] = []


class ResumeJSON(BaseModel):
    """
    CONTRACT: Output of Stage 1. Input to Stage 2 and Stage 3.
    Every field here is sourced directly from the user's original resume.
    Nothing is invented. This is the ground truth the faithfulness checker uses.
    """
    personal: PersonalInfo
    experiences: list[Experience] = []
    education: list[Education] = []
    skills: list[str] = []
    projects: list[Project] = []
    raw_text: str = ""               # Full extracted text, for fuzzy matching

    def all_keywords(self) -> set[str]:
        """Returns every meaningful word in the resume for faithfulness checking."""
        words = set()
        words.update(self.skills)
        for exp in self.experiences:
            words.update(exp.technologies)
            words.add(exp.title.lower())
            words.add(exp.company.lower())
        for proj in self.projects:
            words.update(proj.technologies)
        words.update(self.raw_text.lower().split())
        return words
```

---

## Step 3 — schemas/pipeline.py

```python
# smartresume/schemas/pipeline.py
from __future__ import annotations
from pydantic import BaseModel
from typing import Optional


class RankedExperience(BaseModel):
    experience_id: str              # References Experience.id
    relevance_score: float          # 0.0 – 1.0
    matched_skills: list[str]       # Skills in this experience that match JD
    emphasis_suggestion: str        # One sentence: "Emphasise the Kubernetes work"


class GapReport(BaseModel):
    """
    CONTRACT: Output of Stage 2. Input to Stage 3.
    The model-generated analysis of fit between resume and job description.
    """
    matched_skills: list[str]           # Skills candidate has that JD wants
    missing_skills: list[str]           # Skills JD wants that candidate lacks
    jd_keywords: list[str]              # All important keywords from the JD
    ranked_experiences: list[RankedExperience]
    overall_match_pct: float            # 0–100
    role_level: str                     # "junior" | "mid" | "senior"
    summary_guidance: str               # One sentence for the summary section


class GeneratedSection(BaseModel):
    source_id: str                      # Experience.id or Project.id this came from
    bullets: list[str]                  # Generated bullet points
    # Each bullet must be traceable to source resume data


class ResumeContent(BaseModel):
    """
    CONTRACT: Output of Stage 3. Input to Stage 4 (review) and Stage 5 (export).
    All generated text lives here. Nothing else is passed to the template.
    """
    summary: str
    experience_sections: list[GeneratedSection]
    project_sections: list[GeneratedSection]
    skills_reordered: list[str]         # Skills reordered by JD relevance
    flagged_bullets: list[str] = []     # Bullets that failed faithfulness check


class ApprovedContent(BaseModel):
    """
    CONTRACT: Output of Stage 4. Same shape as ResumeContent but user-approved.
    If review_mode=False, Stage 3 output is passed through unchanged.
    """
    summary: str
    experience_sections: list[GeneratedSection]
    project_sections: list[GeneratedSection]
    skills_reordered: list[str]
```

---

## Step 4 — schemas/validators.py

```python
# smartresume/schemas/validators.py
from __future__ import annotations
from .resume import ResumeJSON


class FaithfulnessChecker:
    """
    Checks that every generated bullet point contains only information
    that can be traced back to the source ResumeJSON.

    Strategy: for each bullet, check that no proper noun, technology name,
    or numeric claim appears that wasn't in the original resume text.
    This is a heuristic, not perfect — flag suspicious bullets for review.
    """

    def __init__(self, source: ResumeJSON):
        self.source_keywords = source.all_keywords()
        self.source_text = source.raw_text.lower()

    def check_bullet(self, bullet: str) -> tuple[bool, str]:
        """
        Returns (passed: bool, reason: str).
        A bullet passes if it doesn't introduce new proper nouns or numbers
        not found in the source resume.
        """
        # Extract capitalized words (likely proper nouns / tech names)
        words = bullet.split()
        suspicious = []

        for word in words:
            clean = word.strip(".,;:()[]").lower()
            # Skip short words and common verbs
            if len(clean) <= 3:
                continue
            if clean in {"with", "using", "through", "across", "within",
                         "developed", "built", "created", "managed", "led",
                         "improved", "reduced", "increased", "designed"}:
                continue
            # Check if this word appears anywhere in source
            if clean not in self.source_keywords and clean not in self.source_text:
                suspicious.append(word)

        if suspicious:
            return False, f"Potentially invented terms: {suspicious}"
        return True, "ok"

    def check_section(self, bullets: list[str]) -> list[str]:
        """Returns only the bullets that failed the check."""
        flagged = []
        for bullet in bullets:
            passed, reason = self.check_bullet(bullet)
            if not passed:
                flagged.append(f"{bullet} [{reason}]")
        return flagged
```

---

## Step 5 — providers/base.py

```python
# smartresume/providers/base.py
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Optional
import json


class ModelProvider(ABC):
    """
    Abstract base class. Every model backend implements exactly this interface.
    Pipeline stages import ModelProvider and call provider.complete().
    They never import provider-specific libraries directly.

    complete() contract:
    - system: the system prompt (role instructions)
    - user: the user message (data + task)
    - schema: if provided, the model MUST return valid JSON matching this dict structure.
              If the model does not support structured output natively,
              the provider appends "Respond ONLY with valid JSON. No markdown." to the system prompt.
    - Returns: a string. If schema was provided, caller parses it as JSON.
    """

    @abstractmethod
    def complete(
        self,
        system: str,
        user: str,
        schema: Optional[dict] = None,
        max_tokens: int = 2048,
        temperature: float = 0.3,
    ) -> str:
        pass

    def _json_instruction(self, schema: dict) -> str:
        """Appends JSON instruction to system prompt if provider needs it."""
        return (
            f"\n\nYou MUST respond with ONLY a valid JSON object. "
            f"No markdown, no explanation, no code blocks. "
            f"The JSON must have exactly these top-level keys: {list(schema.keys())}"
        )

    def parse_json_response(self, raw: str) -> dict:
        """
        Strips markdown fences and parses JSON.
        Raises ValueError with clear message if parsing fails.
        """
        text = raw.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1])
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(
                f"Model returned invalid JSON.\n"
                f"Error: {e}\n"
                f"Raw output (first 500 chars):\n{raw[:500]}"
            )
```

---

## Step 6 — providers/ollama.py

```python
# smartresume/providers/ollama.py
from __future__ import annotations
from typing import Optional
import httpx
import json
from .base import ModelProvider


class OllamaProvider(ModelProvider):
    """
    Calls a locally running Ollama instance.
    Install Ollama: https://ollama.ai
    Pull a model: ollama pull qwen2.5:1.5b

    base_url: default "http://localhost:11434"
    model: any model name available in your Ollama instance
    """

    def __init__(self, model: str = "qwen2.5:1.5b", base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url.rstrip("/")

    def complete(
        self,
        system: str,
        user: str,
        schema: Optional[dict] = None,
        max_tokens: int = 2048,
        temperature: float = 0.3,
    ) -> str:
        sys_prompt = system
        if schema:
            sys_prompt += self._json_instruction(schema)

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }

        # If Ollama supports format=json (all recent versions do), use it
        if schema:
            payload["format"] = "json"

        with httpx.Client(timeout=120.0) as client:
            resp = client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["message"]["content"]
```

---

## Step 7 — providers/openai.py

```python
# smartresume/providers/openai.py
from __future__ import annotations
from typing import Optional
import httpx
import json
import os
from .base import ModelProvider


class OpenAIProvider(ModelProvider):
    """
    Calls the OpenAI API (or any OpenAI-compatible API like Together, Groq, etc.)
    Set OPENAI_API_KEY in environment.
    For compatible APIs, set base_url to their endpoint.

    model: "gpt-4o-mini", "gpt-4o", "gpt-3.5-turbo", etc.
    """

    def __init__(
        self,
        model: str = "gpt-4o-mini",
        api_key: Optional[str] = None,
        base_url: str = "https://api.openai.com/v1",
    ):
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.base_url = base_url.rstrip("/")

    def complete(
        self,
        system: str,
        user: str,
        schema: Optional[dict] = None,
        max_tokens: int = 2048,
        temperature: float = 0.3,
    ) -> str:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

        if schema:
            payload["response_format"] = {"type": "json_object"}
            payload["messages"][0]["content"] += self._json_instruction(schema)

        with httpx.Client(timeout=60.0) as client:
            resp = client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
```

---

## Step 8 — providers/anthropic.py

```python
# smartresume/providers/anthropic.py
from __future__ import annotations
from typing import Optional
import httpx
import os
from .base import ModelProvider


class AnthropicProvider(ModelProvider):
    """
    Calls the Anthropic API.
    Set ANTHROPIC_API_KEY in environment.
    model: "claude-haiku-4-5-20251001" (fast/cheap), "claude-sonnet-4-6" (best)
    """

    def __init__(
        self,
        model: str = "claude-haiku-4-5-20251001",
        api_key: Optional[str] = None,
    ):
        self.model = model
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")

    def complete(
        self,
        system: str,
        user: str,
        schema: Optional[dict] = None,
        max_tokens: int = 2048,
        temperature: float = 0.3,
    ) -> str:
        sys_prompt = system
        if schema:
            sys_prompt += self._json_instruction(schema)

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": sys_prompt,
            "messages": [{"role": "user", "content": user}],
        }

        with httpx.Client(timeout=60.0) as client:
            resp = client.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["content"][0]["text"]
```

---

## Step 9 — stages/stage1_parse.py

```python
# smartresume/stages/stage1_parse.py
from __future__ import annotations
from pathlib import Path
from typing import Optional
import json
import re
from ..schemas.resume import ResumeJSON, PersonalInfo, Experience, Education, Project
from ..providers.base import ModelProvider


class DocumentParser:
    """
    Stage 1: Converts a resume file (PDF, DOCX, or TXT) into a ResumeJSON object.

    Strategy:
    1. Extract raw text using PyMuPDF (for digital PDFs) or Tesseract (for scanned images).
    2. Send the raw text to the model with a structured extraction prompt.
    3. Parse and validate the model's JSON output using Pydantic.
    4. If validation fails, raise ParseError with the raw text attached (for debugging).

    The model is given the schema shape explicitly in the prompt so it knows what to return.
    """

    SYSTEM_PROMPT = """You are a resume parser. Your only job is to extract structured data from resume text.
Extract every piece of information accurately. Do not add, infer, or embellish anything.
If a field is not present in the resume text, omit it or use null.
Preserve exact dates, titles, and technology names as written.
Return ONLY a valid JSON object with no explanation."""

    USER_PROMPT_TEMPLATE = """Parse the following resume text into this exact JSON structure:

{{
  "personal": {{
    "full_name": "string",
    "email": "string",
    "phone": "string or null",
    "location": "string or null",
    "linkedin": "string or null",
    "github": "string or null",
    "website": "string or null"
  }},
  "experiences": [
    {{
      "title": "string",
      "company": "string",
      "start_date": "YYYY-MM",
      "end_date": "YYYY-MM or null",
      "location": "string or null",
      "bullets": ["original bullet text"],
      "technologies": ["tech names mentioned"]
    }}
  ],
  "education": [
    {{
      "degree": "string",
      "institution": "string",
      "graduation_year": "YYYY or null",
      "gpa": "string or null",
      "relevant_courses": []
    }}
  ],
  "skills": ["list of all skills"],
  "projects": [
    {{
      "name": "string",
      "description": "string",
      "technologies": [],
      "url": "string or null",
      "bullets": []
    }}
  ]
}}

Resume text:
---
{resume_text}
---"""

    def __init__(self, provider: ModelProvider):
        self.provider = provider

    def parse(self, file_path: str | Path) -> ResumeJSON:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Resume file not found: {path}")

        raw_text = self._extract_text(path)
        if len(raw_text.strip()) < 100:
            raise ValueError(
                f"Extracted text is too short ({len(raw_text)} chars). "
                "The file may be a scanned image. Try a different OCR backend."
            )

        user_msg = self.USER_PROMPT_TEMPLATE.format(resume_text=raw_text[:6000])
        raw_json = self.provider.complete(
            system=self.SYSTEM_PROMPT,
            user=user_msg,
            schema={"personal": {}, "experiences": [], "education": [], "skills": [], "projects": []},
            max_tokens=3000,
            temperature=0.1,  # Low temp for extraction — we want accuracy not creativity
        )

        data = self.provider.parse_json_response(raw_json)
        try:
            resume = ResumeJSON(**data, raw_text=raw_text)
        except Exception as e:
            raise ValueError(f"Parsed JSON does not match ResumeJSON schema: {e}\nJSON: {data}")

        return resume

    def _extract_text(self, path: Path) -> str:
        suffix = path.suffix.lower()

        if suffix == ".pdf":
            return self._extract_pdf(path)
        elif suffix in (".docx", ".doc"):
            return self._extract_docx(path)
        elif suffix == ".txt":
            return path.read_text(encoding="utf-8")
        else:
            raise ValueError(f"Unsupported file type: {suffix}. Supported: .pdf, .docx, .txt")

    def _extract_pdf(self, path: Path) -> str:
        """Try PyMuPDF first (digital PDF), fall back to Tesseract (scanned)."""
        try:
            import fitz  # PyMuPDF
            doc = fitz.open(str(path))
            text = "\n".join(page.get_text() for page in doc)
            doc.close()
            if len(text.strip()) > 100:
                return text
        except ImportError:
            pass

        # Fallback: Tesseract OCR
        return self._extract_with_tesseract(path)

    def _extract_with_tesseract(self, path: Path) -> str:
        try:
            import pytesseract
            from PIL import Image
            import fitz
            doc = fitz.open(str(path))
            texts = []
            for page in doc:
                pix = page.get_pixmap(dpi=200)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                texts.append(pytesseract.image_to_string(img))
            doc.close()
            return "\n".join(texts)
        except Exception as e:
            raise RuntimeError(f"Both PyMuPDF and Tesseract failed: {e}")

    def _extract_docx(self, path: Path) -> str:
        from docx import Document
        doc = Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs)
```

---

## Step 10 — prompts/gap_analysis.txt

Save this as a plain text file. Stage 2 loads it at runtime.

```
You are an expert technical recruiter and career coach.
Your task is to perform a structured gap analysis between a candidate's resume and a job description.

Rules:
1. Only identify skills that are explicitly mentioned in either document. Do not infer.
2. Rank experiences by how directly they map to the job requirements.
3. overall_match_pct: be honest. 40% is a weak match. 80% is strong. Do not inflate.
4. role_level: infer from the JD whether this is junior/mid/senior.
5. summary_guidance: one sentence telling the builder what angle the summary should take.
6. jd_keywords: extract the 10-15 most important keywords from the job description.
   These will be used for ATS optimization.

Return ONLY a valid JSON object. No explanation.
```

---

## Step 11 — stages/stage2_analyse.py

```python
# smartresume/stages/stage2_analyse.py
from __future__ import annotations
from pathlib import Path
from ..schemas.resume import ResumeJSON
from ..schemas.pipeline import GapReport, RankedExperience
from ..providers.base import ModelProvider

PROMPT_PATH = Path(__file__).parent.parent.parent / "prompts" / "gap_analysis.txt"


class GapAnalyser:
    """
    Stage 2: Compares ResumeJSON against the job description.
    Returns a GapReport with matched/missing skills, ranked experiences,
    and guidance for the content builder.

    Key design decision: processes the ENTIRE resume at once here (not per-section)
    because gap analysis requires seeing the whole picture to rank experiences.
    Content building (Stage 3) processes per-section to avoid context limits.
    """

    SCHEMA = {
        "matched_skills": [],
        "missing_skills": [],
        "jd_keywords": [],
        "ranked_experiences": [],
        "overall_match_pct": 0.0,
        "role_level": "mid",
        "summary_guidance": "",
    }

    def __init__(self, provider: ModelProvider):
        self.provider = provider
        self.system_prompt = PROMPT_PATH.read_text() if PROMPT_PATH.exists() else self._default_prompt()

    def analyse(self, resume: ResumeJSON, job_description: str) -> GapReport:
        user_msg = self._build_user_message(resume, job_description)

        raw = self.provider.complete(
            system=self.system_prompt,
            user=user_msg,
            schema=self.SCHEMA,
            max_tokens=1500,
            temperature=0.2,
        )

        data = self.provider.parse_json_response(raw)

        # Build typed RankedExperience objects
        ranked = []
        for item in data.get("ranked_experiences", []):
            # Map back to actual experience IDs
            exp_id = self._match_experience_id(resume, item.get("experience_title", ""))
            if exp_id:
                ranked.append(RankedExperience(
                    experience_id=exp_id,
                    relevance_score=float(item.get("relevance_score", 0.5)),
                    matched_skills=item.get("matched_skills", []),
                    emphasis_suggestion=item.get("emphasis_suggestion", ""),
                ))

        return GapReport(
            matched_skills=data.get("matched_skills", []),
            missing_skills=data.get("missing_skills", []),
            jd_keywords=data.get("jd_keywords", []),
            ranked_experiences=ranked,
            overall_match_pct=float(data.get("overall_match_pct", 0)),
            role_level=data.get("role_level", "mid"),
            summary_guidance=data.get("summary_guidance", ""),
        )

    def _build_user_message(self, resume: ResumeJSON, jd: str) -> str:
        # Condense resume for the model — only what's needed for gap analysis
        resume_summary = {
            "skills": resume.skills,
            "experiences": [
                {
                    "title": exp.title,
                    "company": exp.company,
                    "technologies": exp.technologies,
                    "duration": f"{exp.start_date} to {exp.end_date or 'present'}",
                }
                for exp in resume.experiences
            ],
            "projects": [
                {"name": p.name, "technologies": p.technologies}
                for p in resume.projects
            ],
        }

        return (
            f"CANDIDATE RESUME SUMMARY:\n{resume_summary}\n\n"
            f"JOB DESCRIPTION:\n{jd[:3000]}\n\n"
            f"For ranked_experiences, use the experience title as 'experience_title' field "
            f"so I can match it back. Include relevance_score (0-1), matched_skills list, "
            f"and emphasis_suggestion string."
        )

    def _match_experience_id(self, resume: ResumeJSON, title: str) -> str | None:
        for exp in resume.experiences:
            if title.lower() in exp.title.lower() or exp.title.lower() in title.lower():
                return exp.id
        return resume.experiences[0].id if resume.experiences else None

    def _default_prompt(self) -> str:
        return (
            "You are an expert technical recruiter. Perform a structured gap analysis "
            "between the candidate resume and job description. Return ONLY valid JSON."
        )
```

---

## Step 12 — prompts/content_build.txt

```
You are an expert resume writer specialising in ATS-optimised, achievement-focused resumes.

Your task: Given one specific work experience and the gap analysis for a job, write 3-4 
strong bullet points that:
1. Use STRONG action verbs (Led, Built, Reduced, Increased, Shipped, Designed, etc.)
2. Include quantifiable impact where the original resume mentions numbers
3. Naturally incorporate the provided JD keywords where truthful and relevant
4. Stay 100% faithful to the source experience — never invent facts, numbers, or technologies
5. Follow the format: [Action verb] [what you did] [with what/how] [impact/result]

Rules:
- Only use technologies and facts present in the source experience
- Do not add tools, frameworks, or achievements not mentioned in the source
- Keep bullets under 20 words each
- Do not use first person (no "I")
- Return ONLY a valid JSON object
```

---

## Step 13 — stages/stage3_build.py

```python
# smartresume/stages/stage3_build.py
from __future__ import annotations
from pathlib import Path
from ..schemas.resume import ResumeJSON, Experience, Project
from ..schemas.pipeline import GapReport, ResumeContent, GeneratedSection
from ..schemas.validators import FaithfulnessChecker
from ..providers.base import ModelProvider

PROMPT_PATH = Path(__file__).parent.parent.parent / "prompts" / "content_build.txt"


class ContentBuilder:
    """
    Stage 3: Generates tailored resume content per section.

    CRITICAL DESIGN: Processes ONE experience at a time.
    This solves the context window problem — each call is small and focused.
    It also means failures are isolated: one bad call doesn't destroy everything.

    After generation, every bullet goes through FaithfulnessChecker.
    Flagged bullets are included in output but marked — the review gate handles them.
    """

    SCHEMA = {
        "summary": "",
        "bullets": [],
    }

    def __init__(self, provider: ModelProvider):
        self.provider = provider
        self.system_prompt = PROMPT_PATH.read_text() if PROMPT_PATH.exists() else self._default_prompt()

    def build(self, resume: ResumeJSON, gap: GapReport) -> ResumeContent:
        checker = FaithfulnessChecker(resume)
        all_flagged = []

        # Build summary
        summary = self._build_summary(resume, gap)

        # Build experience sections (sorted by relevance)
        ranked_ids = [r.experience_id for r in gap.ranked_experiences]
        sorted_experiences = sorted(
            resume.experiences,
            key=lambda e: ranked_ids.index(e.id) if e.id in ranked_ids else 999
        )

        exp_sections = []
        for exp in sorted_experiences:
            section = self._build_experience_section(exp, gap, checker)
            all_flagged.extend(section.bullets)  # flagged are returned mixed in for now
            exp_sections.append(section)

        # Build project sections
        proj_sections = []
        for proj in resume.projects:
            section = self._build_project_section(proj, gap, checker)
            proj_sections.append(section)

        # Reorder skills by JD keyword match
        skills_reordered = self._reorder_skills(resume.skills, gap.jd_keywords)

        return ResumeContent(
            summary=summary,
            experience_sections=exp_sections,
            project_sections=proj_sections,
            skills_reordered=skills_reordered,
            flagged_bullets=checker.check_section(
                [b for s in exp_sections + proj_sections for b in s.bullets]
            ),
        )

    def _build_summary(self, resume: ResumeJSON, gap: GapReport) -> str:
        user_msg = (
            f"Write a 2-3 sentence professional summary for this candidate.\n"
            f"Guidance: {gap.summary_guidance}\n"
            f"Candidate name: {resume.personal.full_name}\n"
            f"Top skills: {', '.join(resume.skills[:10])}\n"
            f"Most relevant experience: {resume.experiences[0].title if resume.experiences else 'N/A'} "
            f"at {resume.experiences[0].company if resume.experiences else 'N/A'}\n"
            f"Target role level: {gap.role_level}\n"
            f"Key JD keywords to include naturally: {', '.join(gap.jd_keywords[:8])}\n\n"
            f"Return JSON: {{\"summary\": \"your summary here\"}}"
        )
        raw = self.provider.complete(
            system=self.system_prompt,
            user=user_msg,
            schema={"summary": ""},
            max_tokens=300,
            temperature=0.4,
        )
        data = self.provider.parse_json_response(raw)
        return data.get("summary", "")

    def _build_experience_section(
        self, exp: Experience, gap: GapReport, checker: FaithfulnessChecker
    ) -> GeneratedSection:
        # Find this experience's rank data
        rank_data = next(
            (r for r in gap.ranked_experiences if r.experience_id == exp.id), None
        )

        user_msg = (
            f"Write 3-4 resume bullets for this experience.\n\n"
            f"EXPERIENCE (source of truth — only use facts from here):\n"
            f"Title: {exp.title}\n"
            f"Company: {exp.company}\n"
            f"Duration: {exp.start_date} to {exp.end_date or 'present'}\n"
            f"Technologies: {', '.join(exp.technologies)}\n"
            f"Original bullets: {exp.bullets}\n\n"
            f"JD KEYWORDS TO WEAVE IN (only if truthful): {', '.join(gap.jd_keywords[:10])}\n"
            + (f"EMPHASIS: {rank_data.emphasis_suggestion}\n" if rank_data else "")
            + f"\nReturn JSON: {{\"bullets\": [\"bullet 1\", \"bullet 2\", ...]}}"
        )

        raw = self.provider.complete(
            system=self.system_prompt,
            user=user_msg,
            schema={"bullets": []},
            max_tokens=500,
            temperature=0.3,
        )
        data = self.provider.parse_json_response(raw)
        bullets = data.get("bullets", [])

        return GeneratedSection(source_id=exp.id, bullets=bullets)

    def _build_project_section(
        self, proj: Project, gap: GapReport, checker: FaithfulnessChecker
    ) -> GeneratedSection:
        user_msg = (
            f"Write 2-3 resume bullets for this project.\n\n"
            f"PROJECT:\nName: {proj.name}\n"
            f"Description: {proj.description}\n"
            f"Technologies: {', '.join(proj.technologies)}\n"
            f"Original bullets: {proj.bullets}\n\n"
            f"JD KEYWORDS: {', '.join(gap.jd_keywords[:8])}\n"
            f"Return JSON: {{\"bullets\": [\"bullet 1\", ...]}}"
        )

        raw = self.provider.complete(
            system=self.system_prompt,
            user=user_msg,
            schema={"bullets": []},
            max_tokens=400,
            temperature=0.3,
        )
        data = self.provider.parse_json_response(raw)
        bullets = data.get("bullets", [])
        return GeneratedSection(source_id=proj.id, bullets=bullets)

    def _reorder_skills(self, skills: list[str], jd_keywords: list[str]) -> list[str]:
        jd_lower = {k.lower() for k in jd_keywords}
        matched = [s for s in skills if s.lower() in jd_lower]
        unmatched = [s for s in skills if s.lower() not in jd_lower]
        return matched + unmatched

    def _default_prompt(self) -> str:
        return (
            "You are an expert resume writer. Generate ATS-optimised bullets "
            "using only facts from the source experience. Return ONLY valid JSON."
        )
```

---

## Step 14 — stages/stage4_review.py

```python
# smartresume/stages/stage4_review.py
from __future__ import annotations
from ..schemas.pipeline import ResumeContent, ApprovedContent, GeneratedSection
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt, Confirm

console = Console()


class ReviewGate:
    """
    Stage 4: Optional human review step between content generation and export.
    When review_mode=False (default for automated use), passes content through unchanged.
    When review_mode=True, presents each section in the terminal for approval/editing.

    This is the most important UX feature for trust — users can see exactly what
    the model generated and fix anything before it goes into the final document.
    """

    def review(self, content: ResumeContent, review_mode: bool = False) -> ApprovedContent:
        if not review_mode:
            return self._passthrough(content)
        return self._interactive_review(content)

    def _passthrough(self, content: ResumeContent) -> ApprovedContent:
        if content.flagged_bullets:
            console.print(
                Panel(
                    f"[yellow]Warning:[/yellow] {len(content.flagged_bullets)} bullet(s) "
                    f"may contain terms not in your source resume.\n"
                    f"Run with --review to inspect them.",
                    title="Faithfulness Warning",
                    border_style="yellow",
                )
            )
        return ApprovedContent(
            summary=content.summary,
            experience_sections=content.experience_sections,
            project_sections=content.project_sections,
            skills_reordered=content.skills_reordered,
        )

    def _interactive_review(self, content: ResumeContent) -> ApprovedContent:
        console.print("\n[bold]--- Review Generated Content ---[/bold]\n")

        # Review summary
        console.print(Panel(content.summary, title="Summary", border_style="blue"))
        action = Prompt.ask("Accept summary?", choices=["y", "edit", "skip"], default="y")
        final_summary = content.summary
        if action == "edit":
            final_summary = Prompt.ask("Enter new summary")

        # Review experience bullets
        final_exp_sections = []
        for section in content.experience_sections:
            final_bullets = self._review_bullets(section)
            final_exp_sections.append(GeneratedSection(
                source_id=section.source_id,
                bullets=final_bullets,
            ))

        # Review project bullets
        final_proj_sections = []
        for section in content.project_sections:
            final_bullets = self._review_bullets(section)
            final_proj_sections.append(GeneratedSection(
                source_id=section.source_id,
                bullets=final_bullets,
            ))

        return ApprovedContent(
            summary=final_summary,
            experience_sections=final_exp_sections,
            project_sections=final_proj_sections,
            skills_reordered=content.skills_reordered,
        )

    def _review_bullets(self, section: GeneratedSection) -> list[str]:
        console.print(f"\n[bold]Section: {section.source_id}[/bold]")
        approved = []
        for i, bullet in enumerate(section.bullets):
            console.print(f"  [{i+1}] {bullet}")
            action = Prompt.ask(
                f"  Bullet {i+1}", choices=["y", "edit", "delete"], default="y"
            )
            if action == "y":
                approved.append(bullet)
            elif action == "edit":
                approved.append(Prompt.ask("  New bullet"))
            # delete = skip
        return approved
```

---

## Step 15 — stages/stage5_export.py

```python
# smartresume/stages/stage5_export.py
from __future__ import annotations
from pathlib import Path
from jinja2 import Environment, FileSystemLoader
from ..schemas.resume import ResumeJSON
from ..schemas.pipeline import ApprovedContent

TEMPLATE_DIR = Path(__file__).parent.parent.parent / "templates"


class TemplateEngine:
    """
    Stage 5: Renders ApprovedContent + original ResumeJSON metadata into a final document.

    ATS requirements enforced by design:
    - Single column layout (no tables for layout)
    - Standard section headers: Summary, Experience, Projects, Education, Skills
    - No headers/footers containing critical data
    - Machine-readable fonts (Arial/Helvetica)
    - PDF via WeasyPrint from clean HTML (most ATS-friendly method)
    - DOCX via python-docx as alternative

    The template at templates/ats_resume.html is the source of truth for formatting.
    """

    def export_pdf(
        self,
        resume: ResumeJSON,
        content: ApprovedContent,
        output_path: str | Path,
    ) -> Path:
        html = self._render_html(resume, content)
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)

        try:
            from weasyprint import HTML
            HTML(string=html).write_pdf(str(output))
        except ImportError:
            raise ImportError(
                "WeasyPrint not installed. Run: pip install weasyprint\n"
                "Or use export_docx() instead."
            )
        return output

    def export_docx(
        self,
        resume: ResumeJSON,
        content: ApprovedContent,
        output_path: str | Path,
    ) -> Path:
        from docx import Document as DocxDocument
        from docx.shared import Pt, Inches
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        doc = DocxDocument()

        # Page margins
        for section in doc.sections:
            section.top_margin = Inches(0.75)
            section.bottom_margin = Inches(0.75)
            section.left_margin = Inches(0.75)
            section.right_margin = Inches(0.75)

        # Name
        name_para = doc.add_paragraph()
        name_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = name_para.add_run(resume.personal.full_name)
        run.bold = True
        run.font.size = Pt(16)

        # Contact line
        contact_parts = filter(None, [
            resume.personal.email,
            resume.personal.phone,
            resume.personal.location,
            resume.personal.linkedin,
        ])
        contact_para = doc.add_paragraph(" | ".join(contact_parts))
        contact_para.alignment = WD_ALIGN_PARAGRAPH.CENTER

        doc.add_paragraph()

        # Summary
        doc.add_heading("Summary", level=1)
        doc.add_paragraph(content.summary)

        # Experience
        doc.add_heading("Experience", level=1)
        exp_map = {e.id: e for e in resume.experiences}
        for section in content.experience_sections:
            exp = exp_map.get(section.source_id)
            if not exp:
                continue
            title_para = doc.add_paragraph()
            title_para.add_run(f"{exp.title} — {exp.company}").bold = True
            date_str = f"{exp.start_date} – {exp.end_date or 'Present'}"
            title_para.add_run(f"  |  {date_str}").italic = True
            for bullet in section.bullets:
                p = doc.add_paragraph(style="List Bullet")
                p.add_run(bullet)

        # Projects
        if content.project_sections:
            doc.add_heading("Projects", level=1)
            proj_map = {p.id: p for p in resume.projects}
            for section in content.project_sections:
                proj = proj_map.get(section.source_id)
                if not proj:
                    continue
                doc.add_paragraph().add_run(proj.name).bold = True
                for bullet in section.bullets:
                    p = doc.add_paragraph(style="List Bullet")
                    p.add_run(bullet)

        # Skills
        doc.add_heading("Skills", level=1)
        doc.add_paragraph(", ".join(content.skills_reordered))

        # Education
        doc.add_heading("Education", level=1)
        for edu in resume.education:
            p = doc.add_paragraph()
            p.add_run(f"{edu.degree} — {edu.institution}").bold = True
            if edu.graduation_year:
                p.add_run(f"  |  {edu.graduation_year}")

        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(output))
        return output

    def _render_html(self, resume: ResumeJSON, content: ApprovedContent) -> str:
        if (TEMPLATE_DIR / "ats_resume.html").exists():
            env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
            template = env.get_template("ats_resume.html")
            return template.render(resume=resume, content=content)
        return self._default_html(resume, content)

    def _default_html(self, resume: ResumeJSON, content: ApprovedContent) -> str:
        # Inline fallback — no external template needed
        exp_map = {e.id: e for e in resume.experiences}
        proj_map = {p.id: p for p in resume.projects}

        exp_html = ""
        for section in content.experience_sections:
            exp = exp_map.get(section.source_id)
            if not exp:
                continue
            bullets = "".join(f"<li>{b}</li>" for b in section.bullets)
            exp_html += (
                f"<div class='entry'>"
                f"<div class='entry-header'><strong>{exp.title}</strong> — {exp.company}"
                f"<span class='date'>{exp.start_date} – {exp.end_date or 'Present'}</span></div>"
                f"<ul>{bullets}</ul></div>"
            )

        proj_html = ""
        for section in content.project_sections:
            proj = proj_map.get(section.source_id)
            if not proj:
                continue
            bullets = "".join(f"<li>{b}</li>" for b in section.bullets)
            proj_html += (
                f"<div class='entry'><strong>{proj.name}</strong>"
                f"<ul>{bullets}</ul></div>"
            )

        edu_html = "".join(
            f"<p><strong>{e.degree}</strong> — {e.institution}"
            + (f" ({e.graduation_year})" if e.graduation_year else "") + "</p>"
            for e in resume.education
        )

        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  body {{ font-family: Arial, sans-serif; font-size: 11pt; margin: 0; padding: 20px 40px; color: #000; }}
  h1 {{ text-align: center; font-size: 18pt; margin-bottom: 4px; }}
  .contact {{ text-align: center; font-size: 10pt; color: #444; margin-bottom: 16px; }}
  h2 {{ font-size: 12pt; border-bottom: 1px solid #000; text-transform: uppercase;
        letter-spacing: 1px; margin-top: 14px; margin-bottom: 6px; }}
  .entry {{ margin-bottom: 10px; }}
  .entry-header {{ display: flex; justify-content: space-between; }}
  .date {{ color: #555; font-size: 10pt; }}
  ul {{ margin: 4px 0; padding-left: 18px; }}
  li {{ margin-bottom: 2px; }}
  p {{ margin: 4px 0; }}
</style>
</head><body>
<h1>{resume.personal.full_name}</h1>
<div class="contact">{resume.personal.email}
{" | " + resume.personal.phone if resume.personal.phone else ""}
{" | " + resume.personal.location if resume.personal.location else ""}
{" | " + resume.personal.linkedin if resume.personal.linkedin else ""}
</div>
<h2>Summary</h2><p>{content.summary}</p>
<h2>Experience</h2>{exp_html}
{"<h2>Projects</h2>" + proj_html if proj_html else ""}
<h2>Skills</h2><p>{", ".join(content.skills_reordered)}</p>
<h2>Education</h2>{edu_html}
</body></html>"""
```

---

## Step 16 — config.py

```python
# smartresume/config.py
from __future__ import annotations
from pydantic import BaseModel
from typing import Optional, Literal
from .providers.base import ModelProvider


class PipelineConfig(BaseModel):
    """
    Loaded from config.toml or passed programmatically.
    Controls which provider and models are used for each stage.
    """
    provider: Literal["ollama", "openai", "anthropic", "llamacpp"] = "ollama"

    # Model names for each stage (can use different models per stage)
    parse_model: str = "qwen2.5:1.5b"
    analyse_model: str = "qwen2.5:1.5b"
    build_model: str = "deepseek-r1:1.5b"

    # Provider settings
    ollama_base_url: str = "http://localhost:11434"
    openai_api_key: Optional[str] = None
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: Optional[str] = None

    # Pipeline settings
    ocr_backend: Literal["pymupdf", "tesseract", "auto"] = "auto"
    review_mode: bool = False
    output_format: Literal["pdf", "docx", "both"] = "docx"
    output_dir: str = "./output"

    def make_provider(self, model: str) -> ModelProvider:
        if self.provider == "ollama":
            from .providers.ollama import OllamaProvider
            return OllamaProvider(model=model, base_url=self.ollama_base_url)
        elif self.provider == "openai":
            from .providers.openai import OpenAIProvider
            return OpenAIProvider(model=model, api_key=self.openai_api_key,
                                  base_url=self.openai_base_url)
        elif self.provider == "anthropic":
            from .providers.anthropic import AnthropicProvider
            return AnthropicProvider(model=model, api_key=self.anthropic_api_key)
        else:
            raise ValueError(f"Unknown provider: {self.provider}")
```

---

## Step 17 — pipeline.py

```python
# smartresume/pipeline.py
from __future__ import annotations
from pathlib import Path
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from .config import PipelineConfig
from .stages.stage1_parse import DocumentParser
from .stages.stage2_analyse import GapAnalyser
from .stages.stage3_build import ContentBuilder
from .stages.stage4_review import ReviewGate
from .stages.stage5_export import TemplateEngine
from .schemas.resume import ResumeJSON
from .schemas.pipeline import GapReport, ResumeContent, ApprovedContent

console = Console()


class PipelineRunner:
    """
    Orchestrates all 5 stages. This is the single public API surface.
    Consumers (CLI, web server, test suite) interact with this class only.

    Usage:
        config = PipelineConfig(provider="ollama", analyse_model="qwen2.5:1.5b")
        runner = PipelineRunner(config)
        output_paths = runner.run(resume_path="resume.pdf", jd_path="jd.txt")
    """

    def __init__(self, config: PipelineConfig):
        self.config = config
        self.engine = TemplateEngine()
        self.review_gate = ReviewGate()

    def run(
        self,
        resume_path: str | Path,
        jd_path: str | Path,
        output_name: str = "tailored_resume",
    ) -> list[Path]:
        jd_text = Path(jd_path).read_text(encoding="utf-8")

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            transient=True,
        ) as progress:

            task = progress.add_task("Stage 1/5 — Parsing resume...", total=None)
            resume = self._run_stage1(resume_path)
            progress.update(task, description="Stage 1 complete")

            progress.update(task, description="Stage 2/5 — Analysing job fit...")
            gap = self._run_stage2(resume, jd_text)
            progress.update(task, description=f"Stage 2 complete — {gap.overall_match_pct:.0f}% match")

            progress.update(task, description="Stage 3/5 — Building tailored content...")
            content = self._run_stage3(resume, gap)
            progress.update(task, description="Stage 3 complete")

            progress.update(task, description="Stage 4/5 — Review gate...")
            approved = self.review_gate.review(content, self.config.review_mode)
            progress.update(task, description="Stage 4 complete")

            progress.update(task, description="Stage 5/5 — Exporting document...")
            paths = self._run_stage5(resume, approved, output_name)
            progress.update(task, description="Done")

        console.print(f"\n[green]Done![/green] Match score: {gap.overall_pct:.0f}%")
        for p in paths:
            console.print(f"  Output: {p}")
        return paths

    def _run_stage1(self, resume_path: str | Path) -> ResumeJSON:
        provider = self.config.make_provider(self.config.parse_model)
        return DocumentParser(provider).parse(resume_path)

    def _run_stage2(self, resume: ResumeJSON, jd: str) -> GapReport:
        provider = self.config.make_provider(self.config.analyse_model)
        return GapAnalyser(provider).analyse(resume, jd)

    def _run_stage3(self, resume: ResumeJSON, gap: GapReport) -> ResumeContent:
        provider = self.config.make_provider(self.config.build_model)
        return ContentBuilder(provider).build(resume, gap)

    def _run_stage5(
        self, resume: ResumeJSON, approved: ApprovedContent, name: str
    ) -> list[Path]:
        out_dir = Path(self.config.output_dir)
        paths = []
        if self.config.output_format in ("docx", "both"):
            p = self.engine.export_docx(resume, approved, out_dir / f"{name}.docx")
            paths.append(p)
        if self.config.output_format in ("pdf", "both"):
            p = self.engine.export_pdf(resume, approved, out_dir / f"{name}.pdf")
            paths.append(p)
        return paths
```

---

## Step 18 — cli.py

```python
# smartresume/cli.py
import typer
from pathlib import Path
from typing import Optional
from .config import PipelineConfig
from .pipeline import PipelineRunner

app = typer.Typer(help="SmartResume Engine — AI-powered resume tailoring")


@app.command()
def run(
    resume: Path = typer.Argument(..., help="Path to your resume (.pdf, .docx, or .txt)"),
    job: Path = typer.Argument(..., help="Path to job description (.txt)"),
    provider: str = typer.Option("ollama", help="Model provider: ollama | openai | anthropic"),
    analyse_model: str = typer.Option("qwen2.5:1.5b", help="Model for gap analysis"),
    build_model: str = typer.Option("deepseek-r1:1.5b", help="Model for content generation"),
    review: bool = typer.Option(False, "--review", help="Interactively review each section"),
    output_format: str = typer.Option("docx", help="Output format: pdf | docx | both"),
    output_dir: Path = typer.Option(Path("./output"), help="Output directory"),
    output_name: str = typer.Option("tailored_resume", help="Output filename (no extension)"),
):
    """
    Tailor your resume to a specific job description using local or cloud AI.

    Examples:
        smartresume resume.pdf jd.txt
        smartresume resume.pdf jd.txt --provider openai --analyse-model gpt-4o-mini
        smartresume resume.pdf jd.txt --review --output-format both
    """
    config = PipelineConfig(
        provider=provider,
        analyse_model=analyse_model,
        build_model=build_model,
        review_mode=review,
        output_format=output_format,
        output_dir=str(output_dir),
    )
    runner = PipelineRunner(config)
    runner.run(resume_path=resume, jd_path=job, output_name=output_name)


@app.command()
def providers():
    """List supported model providers and setup instructions."""
    from rich.console import Console
    from rich.table import Table
    c = Console()
    t = Table(title="Supported Providers")
    t.add_column("Provider")
    t.add_column("Setup")
    t.add_column("Example model")
    t.add_row("ollama", "Install ollama.ai, run: ollama pull qwen2.5:1.5b", "qwen2.5:1.5b")
    t.add_row("openai", "Set OPENAI_API_KEY env var", "gpt-4o-mini")
    t.add_row("anthropic", "Set ANTHROPIC_API_KEY env var", "claude-haiku-4-5-20251001")
    c.print(t)


if __name__ == "__main__":
    app()
```

---

## Step 19 — tests/fixtures/sample_resume.json

```json
{
  "personal": {
    "full_name": "Alex Johnson",
    "email": "alex@example.com",
    "phone": "+1 555 0123",
    "location": "Bangkok, Thailand",
    "github": "github.com/alexj"
  },
  "experiences": [
    {
      "id": "exp001",
      "title": "Backend Developer Intern",
      "company": "TechCorp",
      "start_date": "2023-06",
      "end_date": "2023-12",
      "bullets": [
        "Built REST APIs using FastAPI and PostgreSQL",
        "Reduced API response time by 40% through query optimization",
        "Wrote unit tests achieving 85% code coverage"
      ],
      "technologies": ["Python", "FastAPI", "PostgreSQL", "Docker"]
    }
  ],
  "education": [
    {
      "id": "edu001",
      "degree": "B.Sc. Computer Science",
      "institution": "King Mongkut University",
      "graduation_year": "2024",
      "gpa": "3.7"
    }
  ],
  "skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Git", "REST APIs", "SQL"],
  "projects": [
    {
      "id": "proj001",
      "name": "SmartResume Engine",
      "description": "Local-first AI pipeline for resume tailoring",
      "technologies": ["Python", "Ollama", "Pydantic"],
      "bullets": [
        "Built a 5-stage pipeline processing PDF resumes end-to-end",
        "Implemented provider-agnostic model adapter supporting Ollama and OpenAI"
      ]
    }
  ],
  "raw_text": "Alex Johnson Backend Developer Intern TechCorp Built REST APIs FastAPI PostgreSQL"
}
```

---

## Step 20 — tests/test_schemas.py

```python
# tests/test_schemas.py
import pytest
from smartresume.schemas.resume import ResumeJSON, PersonalInfo, Experience
from smartresume.schemas.pipeline import GapReport, RankedExperience
from smartresume.schemas.validators import FaithfulnessChecker
import json
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "sample_resume.json"


def test_resume_json_loads():
    data = json.loads(FIXTURE.read_text())
    resume = ResumeJSON(**data)
    assert resume.personal.full_name == "Alex Johnson"
    assert len(resume.experiences) == 1
    assert resume.experiences[0].id == "exp001"


def test_all_keywords_includes_skills():
    data = json.loads(FIXTURE.read_text())
    resume = ResumeJSON(**data)
    keywords = resume.all_keywords()
    assert "python" in keywords
    assert "fastapi" in keywords


def test_faithfulness_checker_passes_valid_bullet():
    data = json.loads(FIXTURE.read_text())
    resume = ResumeJSON(**data)
    checker = FaithfulnessChecker(resume)
    passed, reason = checker.check_bullet(
        "Built REST APIs using FastAPI with PostgreSQL integration"
    )
    assert passed, reason


def test_faithfulness_checker_flags_invented_tech():
    data = json.loads(FIXTURE.read_text())
    resume = ResumeJSON(**data)
    checker = FaithfulnessChecker(resume)
    passed, reason = checker.check_bullet(
        "Deployed Kubernetes cluster with Terraform on AWS EKS"
    )
    # Should flag Kubernetes, Terraform, EKS since they're not in resume
    assert not passed
```

---

## Build Sequence for OpenCode

Give OpenCode these instructions in order:

```
1. Create pyproject.toml from Step 1
2. Create smartresume/__init__.py (empty)
3. Create smartresume/schemas/__init__.py (empty)
4. Implement smartresume/schemas/resume.py (Step 2)
5. Implement smartresume/schemas/pipeline.py (Step 3)
6. Implement smartresume/schemas/validators.py (Step 4)
7. Create smartresume/providers/__init__.py (empty)
8. Implement smartresume/providers/base.py (Step 5)
9. Implement smartresume/providers/ollama.py (Step 6)
10. Implement smartresume/providers/openai.py (Step 7)
11. Implement smartresume/providers/anthropic.py (Step 8)
12. Create smartresume/stages/__init__.py (empty)
13. Implement smartresume/stages/stage1_parse.py (Step 9)
14. Create prompts/gap_analysis.txt (Step 10)
15. Implement smartresume/stages/stage2_analyse.py (Step 11)
16. Create prompts/content_build.txt (Step 12)
17. Implement smartresume/stages/stage3_build.py (Step 13)
18. Implement smartresume/stages/stage4_review.py (Step 14)
19. Implement smartresume/stages/stage5_export.py (Step 15)
20. Implement smartresume/config.py (Step 16)
21. Implement smartresume/pipeline.py (Step 17)
22. Implement smartresume/cli.py (Step 18)
23. Create tests/fixtures/sample_resume.json (Step 19)
24. Create tests/test_schemas.py (Step 20)
25. Run: pip install -e ".[dev]" && pytest tests/test_schemas.py
26. Run: smartresume tests/fixtures/sample_resume.json tests/fixtures/sample_jd.txt
```

## Test command after install

```bash
pip install -e ".[dev]"
pytest tests/
smartresume resume.pdf job_description.txt --provider ollama --review
```
