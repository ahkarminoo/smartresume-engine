from __future__ import annotations
from pydantic import BaseModel
from typing import Optional


class RankedExperience(BaseModel):
    experience_id: str              # References Experience.id
    relevance_score: float          # 0.0 – 1.0
    matched_skills: list[str]       # Skills in this experience that match JD
    emphasis_suggestion: str        # One sentence: "Emphasise the Kubernetes work"


class BoostAction(BaseModel):
    """A concrete action the candidate can take to raise their match score."""
    action: str          # "add_skill" | "add_certification" | "highlight_experience" | "add_project"
    item: str            # e.g. "Docker", "AWS Certified", "CI/CD pipeline work"
    rationale: str       # Why this matters for the JD ("JD requires containerisation, you have Linux")
    estimated_gain: float  # Estimated percentage point boost (1–15)


class GapReport(BaseModel):
    """
    CONTRACT: Output of Stage 2. Input to Stage 3.
    The model-generated analysis of fit between resume and job description.
    """
    matched_skills: list[str]           # Skills candidate has that JD wants
    missing_skills: list[str]           # Skills JD wants that candidate lacks
    transferable_skills: list[str]      # Candidate skills that partially satisfy JD requirements
    jd_keywords: list[str]              # All important keywords from the JD
    ranked_experiences: list[RankedExperience]
    overall_match_pct: float            # 0–100 honest score BEFORE tailoring
    post_tailoring_pct: float           # Projected score AFTER Stage 3 optimises framing
    role_level: str                     # "junior" | "mid" | "senior"
    summary_guidance: str               # One sentence for the summary section
    boost_actions: list[BoostAction] = []  # What to add/do to reach 90%+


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
    cover_letter: Optional[str] = None  # None when --cover-letter flag not set


class ApprovedContent(BaseModel):
    """
    CONTRACT: Output of Stage 4. Same shape as ResumeContent but user-approved.
    If review_mode=False, Stage 3 output is passed through unchanged.
    """
    summary: str
    experience_sections: list[GeneratedSection]
    project_sections: list[GeneratedSection]
    skills_reordered: list[str]
    cover_letter: Optional[str] = None  # None when --cover-letter flag not set
