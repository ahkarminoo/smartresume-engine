# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**SmartResume Engine** — a model-agnostic CLI pipeline that tailors resumes to job descriptions using local or cloud AI. The entire project is defined in `IMPLEMENTATION_SPEC.md`. No source files exist yet; this file must be implemented from the spec.

## Build & Run Commands

```bash
# Install in dev mode (run from repo root after creating pyproject.toml)
pip install -e ".[dev]"

# Run tests
pytest tests/
pytest tests/test_schemas.py   # Run a single test file

# Lint / type check
ruff check .
mypy smartresume/

# CLI usage
smartresume resume.pdf jd.txt                                    # default: ollama + docx output
smartresume resume.pdf jd.txt --provider openai --analyse-model gpt-4o-mini
smartresume resume.pdf jd.txt --provider anthropic --review
smartresume resume.pdf jd.txt --output-format both               # pdf + docx

# List providers
smartresume providers
```

## Implementation Order

Follow the numbered steps in `IMPLEMENTATION_SPEC.md` exactly. The dependency order matters:

1. `pyproject.toml`
2. `smartresume/schemas/` (resume → pipeline → validators)
3. `smartresume/providers/` (base → ollama → openai → anthropic)
4. `smartresume/stages/` (stage1 → stage2 → stage3 → stage4 → stage5)
5. `smartresume/config.py`
6. `smartresume/pipeline.py`
7. `smartresume/cli.py`
8. `tests/` and `prompts/`

## Architecture: 5-Stage Pipeline

```
resume file + JD text
       │
Stage 1: DocumentParser   → ResumeJSON        (PDF/DOCX/TXT → structured Pydantic model)
Stage 2: GapAnalyser      → GapReport         (resume vs JD: matched skills, ranked experiences)
Stage 3: ContentBuilder   → ResumeContent     (generate tailored bullets, one experience at a time)
Stage 4: ReviewGate       → ApprovedContent   (optional interactive CLI review; passthrough if disabled)
Stage 5: TemplateEngine   → PDF / DOCX        (Jinja2 + WeasyPrint or python-docx)
```

**PipelineRunner** (`smartresume/pipeline.py`) is the single public API — CLI and tests talk only to this class.

## Key Design Decisions

- **Provider abstraction**: All model calls go through `ModelProvider.complete(system, user, schema)`. Stages never import provider-specific libraries. `PipelineConfig.make_provider(model)` selects the implementation.
- **Per-section generation in Stage 3**: ContentBuilder processes one `Experience` at a time to stay within context limits. Failures are isolated per section.
- **Schema-first contracts**: Each stage has a typed Pydantic input/output. `ResumeJSON` is ground truth; `GapReport` feeds Stage 3; `ApprovedContent` feeds Stage 5.
- **Faithfulness checking**: `FaithfulnessChecker` flags bullets containing terms not found in the source `ResumeJSON`. Flagged bullets are included but surfaced to the user via `--review` or a warning banner.
- **JSON enforcement**: Providers that don't support native structured output append `_json_instruction()` to the system prompt. `parse_json_response()` strips markdown fences before parsing.

## Environment Variables

| Variable | Provider |
|---|---|
| `OPENAI_API_KEY` | OpenAI / OpenAI-compatible APIs |
| `ANTHROPIC_API_KEY` | Anthropic Claude |

Ollama runs locally at `http://localhost:11434` (no key needed). Default models: `qwen2.5:1.5b` for parse/analyse, `deepseek-r1:1.5b` for content build.

## Known Bug in Spec

`pipeline.py` Step 17 references `gap.overall_pct` but the `GapReport` schema defines the field as `overall_match_pct`. Fix on implementation.
