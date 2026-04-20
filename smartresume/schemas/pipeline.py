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
