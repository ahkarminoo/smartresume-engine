from __future__ import annotations
from pathlib import Path
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table
from rich.panel import Panel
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
        self.provider = config.make_provider()  # single shared provider instance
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

            task = progress.add_task(f"Stage 1/5 — Parsing resume [{self.config.model}]...", total=None)
            resume = self._run_stage1(resume_path)
            progress.update(task, description="Stage 1 complete")

            progress.update(task, description="Stage 2/5 — Analysing job fit...")
            gap = self._run_stage2(resume, jd_text)
            progress.update(task, description=f"Stage 2 complete — {gap.overall_match_pct:.0f}% match")

            progress.update(task, description="Stage 3/5 — Building tailored content...")
            content = self._run_stage3(resume, gap, self.config.cover_letter)
            progress.update(task, description="Stage 3 complete")

            progress.update(task, description="Stage 4/5 — Review gate...")
            approved = self.review_gate.review(content, self.config.review_mode)
            progress.update(task, description="Stage 4 complete")

            cl_label = " + cover letter" if self.config.cover_letter else ""
            progress.update(task, description=f"Stage 5/5 — Exporting {self.config.template} template{cl_label}...")
            paths = self._run_stage5(resume, approved, output_name)
            progress.update(task, description="Done")

        self._print_results(gap, paths)
        return paths

    def _print_results(self, gap: GapReport, paths: list[Path]) -> None:
        # Score panel
        score_color = "green" if gap.post_tailoring_pct >= 90 else "yellow" if gap.post_tailoring_pct >= 70 else "red"
        console.print(
            Panel(
                f"[bold]Raw match:[/bold]        {gap.overall_match_pct:.0f}%\n"
                f"[bold]After tailoring:[/bold]  [{score_color}]{gap.post_tailoring_pct:.0f}%[/{score_color}]\n"
                f"[bold]Role level:[/bold]       {gap.role_level}",
                title="[bold green]Analysis Complete[/bold green]",
                border_style="green",
            )
        )

        # Transferable skills — the hidden gems Stage 3 reframed
        if gap.transferable_skills:
            console.print(f"\n[bold cyan]Transferable skills reframed:[/bold cyan] {', '.join(gap.transferable_skills)}")

        # Boost recommendations if below 90%
        if gap.post_tailoring_pct < 90 and gap.boost_actions:
            gap_to_90 = max(0, 90 - gap.post_tailoring_pct)
            console.print(
                f"\n[bold yellow]You need ~{gap_to_90:.0f}% more to reach 90%.[/bold yellow] "
                f"Top actions to get there:\n"
            )
            table = Table(show_header=True, header_style="bold", box=None, padding=(0, 2))
            table.add_column("#", style="dim", width=3)
            table.add_column("Action", min_width=18)
            table.add_column("What to add/do", min_width=22)
            table.add_column("Why it helps", min_width=40)
            table.add_column("+%", justify="right", style="green", width=5)

            running_total = 0.0
            for i, action in enumerate(gap.boost_actions, 1):
                running_total += action.estimated_gain
                table.add_row(
                    str(i),
                    action.action.replace("_", " ").title(),
                    action.item,
                    action.rationale,
                    f"+{action.estimated_gain:.0f}",
                )
                if running_total >= gap_to_90:
                    break  # showed enough to close the gap
            console.print(table)
            console.print(
                f"\n[dim]Adding the top {min(len(gap.boost_actions), i)} item(s) above "
                f"could bring your score to ~{min(gap.post_tailoring_pct + running_total, 95):.0f}%.[/dim]"
            )
        elif gap.post_tailoring_pct >= 90:
            console.print("\n[bold green]You are already projected above 90% — great match![/bold green]")

        # Output files
        console.print(f"\n[bold]Template:[/bold] {self.config.template}  [bold]Format:[/bold] {self.config.output_format}")
        for p in paths:
            label = "Cover letter → " if "cover_letter" in p.name else "Resume      → "
            console.print(f"  {label}[cyan]{p}[/cyan]")

    def _run_stage1(self, resume_path: str | Path) -> ResumeJSON:
        return DocumentParser(self.provider).parse(resume_path)

    def _run_stage2(self, resume: ResumeJSON, jd: str) -> GapReport:
        return GapAnalyser(self.provider).analyse(resume, jd)

    def _run_stage3(self, resume: ResumeJSON, gap: GapReport, cover_letter: bool = False) -> ResumeContent:
        return ContentBuilder(self.provider).build(resume, gap, generate_cover_letter=cover_letter)

    def _run_stage5(
        self, resume: ResumeJSON, approved: ApprovedContent, name: str
    ) -> list[Path]:
        out_dir = Path(self.config.output_dir)
        template = self.config.template
        paths = []
        if self.config.output_format in ("docx", "both"):
            p = self.engine.export_docx(resume, approved, out_dir / f"{name}.docx")
            paths.append(p)
        if self.config.output_format in ("pdf", "both"):
            p = self.engine.export_pdf(resume, approved, out_dir / f"{name}.pdf", template=template)
            paths.append(p)
        if approved.cover_letter:
            if self.config.output_format in ("docx", "both"):
                p = self.engine.export_cover_letter_docx(resume, approved.cover_letter, out_dir / f"{name}_cover_letter.docx")
                paths.append(p)
            if self.config.output_format in ("pdf", "both"):
                p = self.engine.export_cover_letter_pdf(resume, approved.cover_letter, out_dir / f"{name}_cover_letter.pdf")
                paths.append(p)
        return paths
