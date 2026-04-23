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

    SYSTEM_PROMPT = """You are a resume parser. Extract structured data from resume text exactly as written.
Do not add, infer, or embellish anything not present in the text.
Return ONLY a valid JSON object with no explanation, no markdown."""

    USER_PROMPT_TEMPLATE = """Parse the resume text below into this exact JSON structure.

RULES:
- experiences[].title and experiences[].company MUST be non-empty strings. If you cannot find the company name, write "Unknown".
- skills MUST be a flat array of individual skill strings. Do NOT group them (wrong: "Frontend: React, Next.js" — right: ["React", "Next.js"]).
- If a date is not found, use null. Dates should be "YYYY-MM" format.
- Copy bullet text exactly as written in the resume.

JSON structure:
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
      "title": "job title string — REQUIRED, never null",
      "company": "company name string — REQUIRED, never null",
      "start_date": "YYYY-MM or null",
      "end_date": "YYYY-MM or null",
      "location": "string or null",
      "bullets": ["original bullet text"],
      "technologies": ["individual tech name"]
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
  "skills": ["React", "Python", "Docker"],
  "projects": [
    {{
      "name": "project name — REQUIRED, never null",
      "description": "one sentence description — REQUIRED, never null",
      "technologies": ["tech"],
      "url": "string or null",
      "bullets": ["bullet text"]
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
            temperature=0.1,
        )

        data = self.provider.parse_json_response(raw_json)
        data = self._sanitise(data)
        data = self._clean(data)
        try:
            resume = ResumeJSON(**data, raw_text=raw_text)
        except Exception as e:
            raise ValueError(f"Parsed JSON does not match ResumeJSON schema: {e}\nJSON: {data}")

        return resume

    def _sanitise(self, data: dict) -> dict:
        """Convert string 'null'/'None' values to Python None, recursively."""
        if isinstance(data, dict):
            return {k: self._sanitise(v) for k, v in data.items()}
        if isinstance(data, list):
            return [self._sanitise(v) for v in data]
        if isinstance(data, str) and data.strip().lower() in ("null", "none", "n/a", ""):
            return None
        return data

    def _clean(self, data: dict) -> dict:
        """
        Drop malformed entries and flatten grouped skills before Pydantic sees the data.
        This handles cases where the model returns null for required string fields.
        """
        # Drop experiences missing required string fields
        exps = data.get("experiences") or []
        data["experiences"] = [
            e for e in exps
            if isinstance(e.get("title"), str) and e["title"].strip()
            and isinstance(e.get("company"), str) and e["company"].strip()
        ]

        # Drop projects missing required string fields
        projs = data.get("projects") or []
        data["projects"] = [
            p for p in projs
            if isinstance(p.get("name"), str) and p["name"].strip()
            and isinstance(p.get("description"), str) and p["description"].strip()
        ]

        # Flatten grouped skills: "Frontend: React, Next.js" → ["React", "Next.js"]
        raw_skills = data.get("skills") or []
        flat: list[str] = []
        for item in raw_skills:
            if not isinstance(item, str):
                continue
            # Strip a "Category: " prefix if present
            item = re.sub(r"^[^:]{1,30}:\s*", "", item)
            for skill in item.split(","):
                skill = skill.strip()
                if skill and len(skill) < 60:
                    flat.append(skill)
        data["skills"] = flat

        return data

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
