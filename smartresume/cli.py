import typer
from pathlib import Path
from typing import Optional
from .config import PipelineConfig
from .pipeline import PipelineRunner

app = typer.Typer(help="SmartResume Engine — AI-powered resume tailoring")


@app.command()
def run(
    resume: Path = typer.Argument(..., help="Path to your resume (.pdf, .docx, or .txt)"),
    job: Path = typer.Argument(..., help="Path to job description (.txt)"),
    provider: str = typer.Option("ollama", help="Model provider: ollama | openai | anthropic"),
    model: str = typer.Option("qwen2.5:7b", help="Model name (single model for all stages)"),
    review: bool = typer.Option(False, "--review", help="Interactively review each section"),
    output_format: str = typer.Option("both", help="Output format: pdf | docx | both"),
    output_dir: Path = typer.Option(Path("./output"), help="Output directory"),
    output_name: str = typer.Option("tailored_resume", help="Output filename (no extension)"),
    template: str = typer.Option("classic", help="Resume PDF template: classic | modern | minimal"),
    cover_letter: bool = typer.Option(False, "--cover-letter", help="Also generate a tailored cover letter"),
):
    """
    Tailor your resume to a specific job description using local or cloud AI.

    Examples:
        smartresume resume.pdf jd.txt
        smartresume resume.pdf jd.txt --model qwen2.5:14b
        smartresume resume.pdf jd.txt --provider openai --model gpt-4o-mini
        smartresume resume.pdf jd.txt --cover-letter --template modern
        smartresume resume.pdf jd.txt --review --output-format pdf
    """
    config = PipelineConfig(
        provider=provider,
        model=model,
        review_mode=review,
        output_format=output_format,
        output_dir=str(output_dir),
        template=template,
        cover_letter=cover_letter,
    )
    runner = PipelineRunner(config)
    runner.run(resume_path=resume, jd_path=job, output_name=output_name)


@app.command()
def providers():
    """List supported model providers and setup instructions."""
    from rich.console import Console
    from rich.table import Table
    c = Console()
    t = Table(title="Supported Providers")
    t.add_column("Provider")
    t.add_column("Setup")
    t.add_column("Example model")
    t.add_row("ollama", "ollama pull qwen2.5:7b", "qwen2.5:7b  (default)")
    t.add_row("ollama", "ollama pull qwen2.5:14b  (better quality)", "qwen2.5:14b")
    t.add_row("openai", "Set OPENAI_API_KEY env var", "gpt-4o-mini")
    t.add_row("anthropic", "Set ANTHROPIC_API_KEY env var", "claude-haiku-4-5-20251001")
    c.print(t)


if __name__ == "__main__":
    app()
