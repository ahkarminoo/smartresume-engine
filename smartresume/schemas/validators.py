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
        words = bullet.split()
        suspicious = []

        for word in words:
            clean = word.strip(".,;:()[]").lower()
            if len(clean) <= 3:
                continue
            if clean in {"with", "using", "through", "across", "within",
                         "developed", "built", "created", "managed", "led",
                         "improved", "reduced", "increased", "designed",
                         "integration", "performance", "scalable", "system",
                         "service", "platform", "solution", "process",
                         "team", "project", "product", "framework",
                         "multiple", "various", "ensuring", "enabling",
                         "supporting", "including", "resulting", "achieving"}:
                continue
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
