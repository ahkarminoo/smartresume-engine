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

        ranked = []
        for item in data.get("ranked_experiences", []):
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
