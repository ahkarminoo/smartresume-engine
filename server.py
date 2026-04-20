from __future__ import annotations
import asyncio, json, logging, os, tempfile, threading, traceback
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("D:/Ai_resume_builder/server.log", encoding="utf-8"),
    ],
)
log = logging.getLogger("smartresume")

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import httpx as _httpx
from smartresume.providers.ollama import OllamaProvider


def _available_ollama_models(base_url: str = "http://localhost:11434") -> set[str]:
    try:
        r = _httpx.get(f"{base_url}/api/tags", timeout=5.0)
        return {m["name"] for m in r.json().get("models", [])}
    except Exception:
        return set()


def _pick_build_model(base_url: str = "http://localhost:11434") -> str:
    available = _available_ollama_models(base_url)
    for preferred in ("deepseek-r1:7b", "deepseek-r1:1.5b", "deepseek-r1:latest"):
        if preferred in available:
            return preferred
    log.warning("deepseek-r1 not found in Ollama — falling back to qwen2.5:1.5b for Stage 3. "
                "Run: ollama pull deepseek-r1:1.5b")
    return "qwen2.5:1.5b"
from smartresume.schemas.pipeline import ApprovedContent, GeneratedSection
from smartresume.schemas.resume import ResumeJSON
from smartresume.schemas.validators import FaithfulnessChecker
from smartresume.stages.stage1_parse import DocumentParser
from smartresume.stages.stage2_analyse import GapAnalyser
from smartresume.stages.stage5_export import TemplateEngine

BASE_DIR      = Path(__file__).parent.resolve()
FRONTEND_DIR  = BASE_DIR / "frontend"
CONTENT_PROMPT = (BASE_DIR / "prompts" / "content_build.txt").read_text()

app = FastAPI(title="SmartResume Engine")
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def root():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.post("/api/stream")
async def stream_pipeline(
    resume_file: UploadFile = File(...),
    job_description: str = Form(...),
):
    suffix = Path(resume_file.filename or "resume.pdf").suffix or ".pdf"
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    tmp.write(await resume_file.read())
    tmp.close()
    resume_path = tmp.name

    loop = asyncio.get_event_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def send(event: dict):
        loop.call_soon_threadsafe(queue.put_nowait, event)

    def run():
        try:
            log.info("Pipeline started | file=%s size=%d jd_len=%d",
                     resume_file.filename, os.path.getsize(resume_path), len(job_description))
            # qwen: fast JSON extraction for structured stages 1 & 2
            qwen_provider = OllamaProvider(model="qwen2.5:7b")
            # deepseek: reasoning model for stage 3 (falls back to qwen if not pulled)
            build_model = _pick_build_model()
            deepseek_provider = OllamaProvider(model=build_model)
            log.info("Model split: stages 1+2 → qwen2.5:7b | stage 3 → %s", build_model)

            # ── Stage 1: parse ──────────────────────────────────────────
            send({"type": "progress", "stage": 1, "msg": "Reading and parsing your resume…"})
            log.info("Stage 1 start: parsing %s", resume_path)
            resume = DocumentParser(qwen_provider).parse(resume_path)
            log.info("Stage 1 done: name=%s exps=%d skills=%d",
                     resume.personal.full_name, len(resume.experiences), len(resume.skills))
            send({"type": "stage_done", "stage": 1, "resume": resume.model_dump()})

            # ── Stage 2: gap analysis ────────────────────────────────────
            send({"type": "progress", "stage": 2, "msg": "Analysing job fit…"})
            log.info("Stage 2 start: gap analysis")
            gap = GapAnalyser(qwen_provider).analyse(resume, job_description)
            log.info("Stage 2 done: match=%.0f%% role=%s missing=%s",
                     gap.overall_match_pct, gap.role_level, gap.missing_skills[:3])
            send({
                "type": "stage_done", "stage": 2,
                "gap": {
                    "match_pct": gap.overall_match_pct,
                    "role_level": gap.role_level,
                    "matched": gap.matched_skills,
                    "missing": gap.missing_skills,
                    "jd_keywords": gap.jd_keywords,
                    "summary_guidance": gap.summary_guidance,
                },
            })

            # ── Stage 3: content generation (streaming) ──────────────────
            send({"type": "progress", "stage": 3, "msg": "Building tailored content…"})
            checker = FaithfulnessChecker(resume)

            def match_jd_terms(source_techs: list[str]) -> str:
                """
                For each technology in source_techs, find if any JD keyword is a
                close match (substring or case-insensitive). Returns a hint string
                like 'use "RESTful APIs" instead of "REST APIs"' so deepseek can
                rephrase existing skills to JD wording without inventing new ones.
                """
                hints = []
                jd_kws = gap.jd_keywords
                for tech in source_techs:
                    tech_l = tech.lower()
                    for kw in jd_kws:
                        kw_l = kw.lower()
                        if tech_l == kw_l:
                            continue  # exact match, no hint needed
                        if tech_l in kw_l or kw_l in tech_l:
                            hints.append(f'prefer "{kw}" over "{tech}"')
                            break
                return (", ".join(hints)) if hints else ""

            def stream_section(section_id: str, user_msg: str, schema: dict, max_tokens: int = 3000) -> str:
                """Streams chunks to client using deepseek, strips <think> reasoning blocks.
                Collects raw output fully, then extracts visible content.
                If deepseek wraps everything in <think> (common with 7B), falls back to
                extracting JSON from inside the think block."""
                import re as _re
                log.info("  stream_section start: id=%s", section_id)
                raw_parts = []

                for chunk in deepseek_provider.stream_complete(
                    system=CONTENT_PROMPT, user=user_msg,
                    schema=None, max_tokens=max_tokens, temperature=0.3,
                ):
                    raw_parts.append(chunk)
                    # stream only non-think content to client in real time
                    send({"type": "chunk", "id": section_id, "text": ""})  # keep connection alive

                raw = "".join(raw_parts)

                # strip <think>...</think> blocks to get the visible answer
                visible = _re.sub(r"<think>.*?</think>", "", raw, flags=_re.DOTALL).strip()

                # if deepseek buried its answer inside <think> (7B quirk), extract from there
                if not visible or len(visible) < 5:
                    think_match = _re.search(r"<think>(.*?)</think>", raw, _re.DOTALL)
                    if think_match:
                        visible = think_match.group(1).strip()
                        log.warning("  stream_section %s: answer was inside <think>, extracted from reasoning", section_id)

                # send visible content as one chunk to update the stream display
                if visible:
                    send({"type": "chunk", "id": section_id, "text": visible})

                log.info("  stream_section done: id=%s raw=%d visible=%d", section_id, len(raw), len(visible))
                return visible

            def parse_bullets(raw: str) -> list[str]:
                try:
                    return deepseek_provider.parse_json_response(raw).get("bullets", [])
                except ValueError:
                    return [l.strip(" -•") for l in raw.splitlines() if l.strip(" -•")]

            def flagged_set(bullets: list[str]) -> list[str]:
                flagged = []
                for item in checker.check_section(bullets):
                    idx = item.find(" [Potentially")
                    flagged.append(item[:idx] if idx > 0 else item)
                return flagged

            # Summary
            send({"type": "section_start", "id": "summary", "kind": "summary", "label": "Professional Summary"})
            summary_msg = (
                f"Write a 2-3 sentence professional summary.\n"
                f"Guidance: {gap.summary_guidance}\n"
                f"Name: {resume.personal.full_name}\n"
                f"Top skills: {', '.join(resume.skills[:10])}\n"
                f"Role level: {gap.role_level}\n"
                f"JD keywords (weave in naturally): {', '.join(gap.jd_keywords[:8])}\n"
                f"Return JSON: {{\"summary\": \"...\"}}"
            )
            raw = stream_section("summary", summary_msg, {"summary": ""}, max_tokens=3000)
            try:
                summary_text = deepseek_provider.parse_json_response(raw).get("summary", raw.strip())
            except ValueError:
                summary_text = raw.strip().strip('"')
            send({"type": "section_done", "id": "summary", "kind": "summary",
                  "content": summary_text, "flagged": []})

            # Experiences (sorted by relevance)
            ranked_ids = [r.experience_id for r in gap.ranked_experiences]
            sorted_exps = sorted(
                resume.experiences,
                key=lambda e: ranked_ids.index(e.id) if e.id in ranked_ids else 999,
            )
            for exp in sorted_exps:
                rank = next((r for r in gap.ranked_experiences if r.experience_id == exp.id), None)
                send({
                    "type": "section_start", "id": exp.id, "kind": "experience",
                    "label": exp.title, "sub": exp.company,
                    "dates": f"{exp.start_date} – {exp.end_date or 'Present'}",
                })
                term_hints = match_jd_terms(exp.technologies)
                exp_msg = (
                    f"Write 3-4 resume bullets.\n\n"
                    f"SOURCE EXPERIENCE — use ONLY these facts, do not invent anything:\n"
                    f"Title: {exp.title}\nCompany: {exp.company}\n"
                    f"Period: {exp.start_date} to {exp.end_date or 'present'}\n"
                    f"Technologies: {', '.join(exp.technologies)}\n"
                    f"Original bullets: {exp.bullets}\n\n"
                    f"JD keywords to weave in (only where truthful): {', '.join(gap.jd_keywords[:10])}\n"
                    + (f"Terminology hints (rephrase existing skills to JD wording, do NOT add new skills): {term_hints}\n" if term_hints else "")
                    + (f"Focus: {rank.emphasis_suggestion}\n" if rank else "")
                    + "Return JSON: {\"bullets\": [\"...\"]}"
                )
                raw = stream_section(exp.id, exp_msg, {"bullets": []})
                bullets = parse_bullets(raw)
                send({"type": "section_done", "id": exp.id, "kind": "experience",
                      "bullets": bullets, "flagged": flagged_set(bullets)})

            # Projects
            for proj in resume.projects:
                send({"type": "section_start", "id": proj.id, "kind": "project",
                      "label": proj.name, "sub": ""})
                term_hints = match_jd_terms(proj.technologies)
                proj_msg = (
                    f"Write 2-3 resume bullets.\n\n"
                    f"SOURCE PROJECT — use ONLY these facts:\n"
                    f"Name: {proj.name}\nDescription: {proj.description}\n"
                    f"Technologies: {', '.join(proj.technologies)}\n"
                    f"Original bullets: {proj.bullets}\n\n"
                    f"JD keywords: {', '.join(gap.jd_keywords[:8])}\n"
                    + (f"Terminology hints (rephrase existing skills to JD wording, do NOT add new skills): {term_hints}\n" if term_hints else "")
                    + "Return JSON: {\"bullets\": [\"...\"]}"
                )
                raw = stream_section(proj.id, proj_msg, {"bullets": []}, max_tokens=2000)
                bullets = parse_bullets(raw)
                send({"type": "section_done", "id": proj.id, "kind": "project",
                      "bullets": bullets, "flagged": flagged_set(bullets)})

            # Skills reordered by JD relevance
            jd_lower = {k.lower() for k in gap.jd_keywords}
            skills = (
                [s for s in resume.skills if s.lower() in jd_lower]
                + [s for s in resume.skills if s.lower() not in jd_lower]
            )
            send({"type": "complete", "skills": skills, "resume": resume.model_dump()})

        except Exception as e:
            log.error("Pipeline FAILED: %s\n%s", e, traceback.format_exc())
            send({"type": "error", "message": str(e), "detail": traceback.format_exc()})
        finally:
            try:
                os.unlink(resume_path)
            except OSError:
                pass

    threading.Thread(target=run, daemon=True).start()

    async def event_stream():
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=240.0)
                yield f"data: {json.dumps(event)}\n\n"
                if event.get("type") in ("complete", "error"):
                    break
            except asyncio.TimeoutError:
                yield f"data: {json.dumps({'type': 'error', 'message': 'Pipeline timed out after 4 minutes.'})}\n\n"
                break

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class ExportBody(BaseModel):
    resume: dict
    content: dict


@app.post("/api/export/{fmt}")
async def export_resume(fmt: str, body: ExportBody):
    if fmt not in ("docx", "pdf"):
        return JSONResponse({"error": "Invalid format"}, status_code=400)
    try:
        resume = ResumeJSON(**body.resume)
        c = body.content
        approved = ApprovedContent(
            summary=c.get("summary", ""),
            experience_sections=[
                GeneratedSection(source_id=s["source_id"], bullets=s["bullets"])
                for s in c.get("experience_sections", [])
            ],
            project_sections=[
                GeneratedSection(source_id=s["source_id"], bullets=s["bullets"])
                for s in c.get("project_sections", [])
            ],
            skills_reordered=c.get("skills", []),
        )
        engine = TemplateEngine()
        with tempfile.NamedTemporaryFile(suffix=f".{fmt}", delete=False) as f:
            out_path = f.name
        if fmt == "docx":
            engine.export_docx(resume, approved, out_path)
            media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            engine.export_pdf(resume, approved, out_path)
            media = "application/pdf"
        return FileResponse(out_path, media_type=media,
                            filename=f"tailored_resume.{fmt}",
                            headers={"Content-Disposition": f"attachment; filename=tailored_resume.{fmt}"})
    except Exception as e:
        return JSONResponse({"error": str(e), "detail": traceback.format_exc()}, status_code=500)
