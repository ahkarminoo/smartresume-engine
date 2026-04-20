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

        summary = self._build_summary(resume, gap)

        ranked_ids = [r.experience_id for r in gap.ranked_experiences]
        sorted_experiences = sorted(
            resume.experiences,
            key=lambda e: ranked_ids.index(e.id) if e.id in ranked_ids else 999
        )

        exp_sections = []
        for exp in sorted_experiences:
            section = self._build_experience_section(exp, gap, checker)
            exp_sections.append(section)

        proj_sections = []
        for proj in resume.projects:
            section = self._build_project_section(proj, gap, checker)
            proj_sections.append(section)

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
