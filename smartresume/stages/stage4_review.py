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
            cover_letter=content.cover_letter,
        )

    def _interactive_review(self, content: ResumeContent) -> ApprovedContent:
        console.print("\n[bold]--- Review Generated Content ---[/bold]\n")

        console.print(Panel(content.summary, title="Summary", border_style="blue"))
        action = Prompt.ask("Accept summary?", choices=["y", "edit", "skip"], default="y")
        final_summary = content.summary
        if action == "edit":
            final_summary = Prompt.ask("Enter new summary")

        final_exp_sections = []
        for section in content.experience_sections:
            final_bullets = self._review_bullets(section)
            final_exp_sections.append(GeneratedSection(
                source_id=section.source_id,
                bullets=final_bullets,
            ))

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
            cover_letter=content.cover_letter,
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
