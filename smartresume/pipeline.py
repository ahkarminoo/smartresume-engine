from __future__ import annotations
from pathlib import Path
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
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

            task = progress.add_task("Stage 1/5 — Parsing resume...", total=None)
            resume = self._run_stage1(resume_path)
            progress.update(task, description="Stage 1 complete")

            progress.update(task, description="Stage 2/5 — Analysing job fit...")
            gap = self._run_stage2(resume, jd_text)
            progress.update(task, description=f"Stage 2 complete — {gap.overall_match_pct:.0f}% match")

            progress.update(task, description="Stage 3/5 — Building tailored content...")
            content = self._run_stage3(resume, gap)
            progress.update(task, description="Stage 3 complete")

            progress.update(task, description="Stage 4/5 — Review gate...")
            approved = self.review_gate.review(content, self.config.review_mode)
            progress.update(task, description="Stage 4 complete")

            progress.update(task, description="Stage 5/5 — Exporting document...")
            paths = self._run_stage5(resume, approved, output_name)
            progress.update(task, description="Done")

        console.print(f"\n[green]Done![/green] Match score: {gap.overall_match_pct:.0f}%")
        for p in paths:
            console.print(f"  Output: {p}")
        return paths

    def _run_stage1(self, resume_path: str | Path) -> ResumeJSON:
        provider = self.config.make_provider(self.config.parse_model)
        return DocumentParser(provider).parse(resume_path)

    def _run_stage2(self, resume: ResumeJSON, jd: str) -> GapReport:
        provider = self.config.make_provider(self.config.analyse_model)
        return GapAnalyser(provider).analyse(resume, jd)

    def _run_stage3(self, resume: ResumeJSON, gap: GapReport) -> ResumeContent:
        provider = self.config.make_provider(self.config.build_model)
        return ContentBuilder(provider).build(resume, gap)

    def _run_stage5(
        self, resume: ResumeJSON, approved: ApprovedContent, name: str
    ) -> list[Path]:
        out_dir = Path(self.config.output_dir)
        paths = []
        if self.config.output_format in ("docx", "both"):
            p = self.engine.export_docx(resume, approved, out_dir / f"{name}.docx")
            paths.append(p)
        if self.config.output_format in ("pdf", "both"):
            p = self.engine.export_pdf(resume, approved, out_dir / f"{name}.pdf")
            paths.append(p)
        return paths
