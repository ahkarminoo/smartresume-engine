from __future__ import annotations
from pathlib import Path
from ..schemas.resume import ResumeJSON, Experience, Project
from ..schemas.pipeline import GapReport, ResumeContent, GeneratedSection
from ..schemas.validators import FaithfulnessChecker
from ..providers.base import ModelProvider

PROMPT_PATH = Path(__file__).parent.parent.parent / "prompts" / "content_build.txt"


class ContentBuilder:
    """
    Stage 3: Generates tailored resume content in two calls total.

    Call 1 — batch all sections:
      Sends the full resume + gap report once and asks for summary + all
      experience/project bullets in a single response. One round trip regardless
      of how many jobs or projects are on the resume.

    Call 2 — cover letter (optional, only when --cover-letter is set).

    This beats the old N-calls-per-experience approach: less latency, more
    consistent tone, and the model can see all sections at once so it avoids
    repeating the same keywords across every bullet.
    """

    def __init__(self, provider: ModelProvider):
        self.provider = provider
        self.system_prompt = PROMPT_PATH.read_text() if PROMPT_PATH.exists() else self._default_prompt()

    def build(self, resume: ResumeJSON, gap: GapReport, generate_cover_letter: bool = False) -> ResumeContent:
        checker = FaithfulnessChecker(resume)

        summary, exp_sections, proj_sections, skills_reordered = self._batch_build(resume, gap)

        cover_letter = None
        if generate_cover_letter:
            cover_letter = self._build_cover_letter(resume, gap)

        all_bullets = [b for s in exp_sections + proj_sections for b in s.bullets]
        return ResumeContent(
            summary=summary,
            experience_sections=exp_sections,
            project_sections=proj_sections,
            skills_reordered=skills_reordered,
            flagged_bullets=checker.check_section(all_bullets),
            cover_letter=cover_letter,
        )

    # ── Batch call ──────────────────────────────────────────────────────────

    def _batch_build(
        self, resume: ResumeJSON, gap: GapReport
    ) -> tuple[str, list[GeneratedSection], list[GeneratedSection], list[str]]:
        """
        Single LLM call that returns summary + every section at once.
        Schema: {"summary": "...", "sections": [{"id": "...", "bullets": [...]}]}
        """
        ranked_ids = [r.experience_id for r in gap.ranked_experiences]
        sorted_exps = sorted(
            resume.experiences,
            key=lambda e: ranked_ids.index(e.id) if e.id in ranked_ids else 999,
        )

        # Build a compact but complete representation of every section
        sections_text = ""
        section_ids: list[tuple[str, str]] = []  # (id, "exp"|"proj")

        for exp in sorted_exps:
            rank = next((r for r in gap.ranked_experiences if r.experience_id == exp.id), None)
            sections_text += (
                f"\n[EXPERIENCE id={exp.id}]\n"
                f"Title: {exp.title} at {exp.company}\n"
                f"Duration: {exp.start_date} to {exp.end_date or 'present'}\n"
                f"Technologies: {', '.join(exp.technologies) or 'none'}\n"
                f"Original bullets: {'; '.join(exp.bullets) or 'none'}\n"
                + (f"Emphasis: {rank.emphasis_suggestion}\n" if rank else "")
            )
            section_ids.append((exp.id, "exp"))

        for proj in resume.projects:
            sections_text += (
                f"\n[PROJECT id={proj.id}]\n"
                f"Name: {proj.name}\n"
                f"Description: {proj.description}\n"
                f"Technologies: {', '.join(proj.technologies) or 'none'}\n"
                f"Original bullets: {'; '.join(proj.bullets) or 'none'}\n"
            )
            section_ids.append((proj.id, "proj"))

        schema = {"summary": "", "sections": []}

        user_msg = (
            f"Generate tailored resume content for ALL sections below in one pass.\n\n"
            f"=== GAP ANALYSIS ===\n"
            f"JD keywords (weave in naturally): {', '.join(gap.jd_keywords[:14])}\n"
            f"Transferable skills (reframe using JD language): {', '.join(gap.transferable_skills[:8])}\n"
            f"Summary guidance: {gap.summary_guidance}\n"
            f"Role level: {gap.role_level}\n"
            f"Candidate name: {resume.personal.full_name}\n"
            f"Top matched skills: {', '.join((gap.matched_skills + gap.transferable_skills)[:12])}\n\n"
            f"=== RESUME SECTIONS ===\n{sections_text}\n\n"
            f"=== OUTPUT INSTRUCTIONS ===\n"
            f"Return a single JSON object with:\n"
            f"- \"summary\": 2-3 sentence professional summary\n"
            f"- \"sections\": array, one entry per section, in the SAME ORDER as above\n"
            f"  Each entry: {{\"id\": \"<exact id from above>\", \"bullets\": [\"bullet1\", ...]}}\n"
            f"  Experiences: 3-4 bullets each. Projects: 2-3 bullets each.\n"
            f"Do NOT repeat the same keyword phrase across more than 2 bullets total.\n"
            f"Return ONLY valid JSON."
        )

        raw = self.provider.complete(
            system=self.system_prompt,
            user=user_msg,
            schema=schema,
            max_tokens=3000,
            temperature=0.3,
        )
        data = self.provider.parse_json_response(raw)

        summary = data.get("summary", "")
        raw_sections: list[dict] = data.get("sections", [])

        # Map returned sections back to exp / proj by id
        section_map = {s.get("id", ""): s.get("bullets", []) for s in raw_sections}

        exp_sections: list[GeneratedSection] = []
        proj_sections: list[GeneratedSection] = []
        for sid, kind in section_ids:
            bullets = section_map.get(sid, [])
            gs = GeneratedSection(source_id=sid, bullets=bullets)
            if kind == "exp":
                exp_sections.append(gs)
            else:
                proj_sections.append(gs)

        skills_reordered = self._reorder_skills(resume.skills, gap.jd_keywords)
        return summary, exp_sections, proj_sections, skills_reordered

    # ── Cover letter (separate call — different format) ─────────────────────

    def _build_cover_letter(self, resume: ResumeJSON, gap: GapReport) -> str:
        recent_exp = resume.experiences[0] if resume.experiences else None
        user_msg = (
            f"Write a professional, concise cover letter (3-4 paragraphs) for this candidate.\n\n"
            f"Candidate: {resume.personal.full_name}\n"
            f"Email: {resume.personal.email}\n"
            f"Most recent role: {recent_exp.title + ' at ' + recent_exp.company if recent_exp else 'N/A'}\n"
            f"Directly matched skills: {', '.join(gap.matched_skills[:8])}\n"
            f"Transferable skills to highlight: {', '.join(gap.transferable_skills[:6])}\n"
            f"JD keywords to weave in: {', '.join(gap.jd_keywords[:10])}\n"
            f"Role level: {gap.role_level}\n"
            f"Summary guidance: {gap.summary_guidance}\n\n"
            f"Structure: opening hook tied to the role, why this company/role fits the candidate, "
            f"specific value the candidate brings (use transferable skills where relevant), "
            f"professional closing. Do NOT invent facts not grounded in the resume.\n"
            f"Return JSON: {{\"cover_letter\": \"full letter text with newlines as \\n\"}}"
        )
        raw = self.provider.complete(
            system=self.system_prompt,
            user=user_msg,
            schema={"cover_letter": ""},
            max_tokens=800,
            temperature=0.5,
        )
        data = self.provider.parse_json_response(raw)
        return data.get("cover_letter", "")

    # ── Helpers ─────────────────────────────────────────────────────────────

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
