from __future__ import annotations
from pathlib import Path
from ..schemas.resume import ResumeJSON
from ..schemas.pipeline import GapReport, RankedExperience, BoostAction
from ..providers.base import ModelProvider

PROMPT_PATH = Path(__file__).parent.parent.parent / "prompts" / "gap_analysis.txt"


class GapAnalyser:
    """
    Stage 2: Compares ResumeJSON against the job description.
    Returns a GapReport with matched/missing skills, transferable skills,
    boost recommendations, and honest + projected match scores.

    Key design decision: processes the ENTIRE resume at once here (not per-section)
    because gap analysis requires seeing the whole picture to rank experiences.
    Content building (Stage 3) processes per-section to avoid context limits.
    """

    SCHEMA = {
        "matched_skills": [],
        "missing_skills": [],
        "transferable_skills": [],
        "jd_keywords": [],
        "ranked_experiences": [],
        "overall_match_pct": 0.0,
        "post_tailoring_pct": 0.0,
        "role_level": "mid",
        "summary_guidance": "",
        "boost_actions": [],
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
            max_tokens=2000,
            temperature=0.1,  # very low — scoring must be deterministic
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

        boost_actions = []
        for item in data.get("boost_actions", []):
            try:
                boost_actions.append(BoostAction(
                    action=item.get("action", "add_skill"),
                    item=item.get("item", ""),
                    rationale=item.get("rationale", ""),
                    estimated_gain=float(item.get("estimated_gain", 0)),
                ))
            except Exception:
                pass

        overall = float(data.get("overall_match_pct", 0))
        post = float(data.get("post_tailoring_pct", 0))
        # Ensure post_tailoring_pct >= overall_match_pct
        post = max(post, overall)

        return GapReport(
            matched_skills=data.get("matched_skills", []),
            missing_skills=data.get("missing_skills", []),
            transferable_skills=data.get("transferable_skills", []),
            jd_keywords=data.get("jd_keywords", []),
            ranked_experiences=ranked,
            overall_match_pct=overall,
            post_tailoring_pct=post,
            role_level=data.get("role_level", "mid"),
            summary_guidance=data.get("summary_guidance", ""),
            boost_actions=boost_actions,
        )

    def _build_user_message(self, resume: ResumeJSON, jd: str) -> str:
        # Compact but complete resume representation
        experiences_text = "\n".join(
            f"  - {exp.title} at {exp.company} ({exp.start_date} to {exp.end_date or 'present'})\n"
            f"    Technologies: {', '.join(exp.technologies) or 'none listed'}\n"
            f"    Bullets: {'; '.join(exp.bullets[:3]) or 'none'}"
            for exp in resume.experiences
        )
        projects_text = "\n".join(
            f"  - {p.name}: {p.description[:120]} | Tech: {', '.join(p.technologies)}"
            for p in resume.projects
        )

        return (
            f"=== CANDIDATE RESUME ===\n"
            f"Skills: {', '.join(resume.skills)}\n\n"
            f"Experiences:\n{experiences_text}\n\n"
            f"Projects:\n{projects_text or '  none'}\n\n"
            f"Education: {', '.join(f'{e.degree} from {e.institution}' for e in resume.education)}\n\n"
            f"=== JOB DESCRIPTION ===\n{jd[:3500]}\n\n"
            f"=== INSTRUCTIONS ===\n"
            f"Follow the 6-step scoring methodology from your system prompt exactly.\n"
            f"For ranked_experiences, use the exact job title string as 'experience_title'.\n"
            f"Return ONLY the JSON object."
        )

    def _match_experience_id(self, resume: ResumeJSON, title: str) -> str | None:
        title_lower = title.lower()
        for exp in resume.experiences:
            if title_lower in exp.title.lower() or exp.title.lower() in title_lower:
                return exp.id
        # Fallback: fuzzy word overlap
        title_words = set(title_lower.split())
        for exp in resume.experiences:
            exp_words = set(exp.title.lower().split())
            if title_words & exp_words:
                return exp.id
        return resume.experiences[0].id if resume.experiences else None

    def _default_prompt(self) -> str:
        return (
            "You are an expert technical recruiter. Perform a structured gap analysis "
            "between the candidate resume and job description. "
            "Return ONLY valid JSON with keys: matched_skills, missing_skills, "
            "transferable_skills, jd_keywords, ranked_experiences, overall_match_pct, "
            "post_tailoring_pct, role_level, summary_guidance, boost_actions."
        )
