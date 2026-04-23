from __future__ import annotations
from pathlib import Path
from jinja2 import Environment, FileSystemLoader
from ..schemas.resume import ResumeJSON
from ..schemas.pipeline import ApprovedContent

TEMPLATE_DIR = Path(__file__).parent.parent.parent / "templates"

_TEMPLATE_FILES = {
    "classic": "resume_classic.html",
    "modern": "resume_modern.html",
    "minimal": "resume_minimal.html",
}


class TemplateEngine:
    """
    Stage 5: Renders ApprovedContent + original ResumeJSON metadata into final documents.

    Resume templates: classic (ATS-safe, black/white), modern (accent colour bar),
    minimal (clean whitespace-first). All are single-column and ATS-compatible.
    Cover letter: rendered as a separate PDF/DOCX alongside the resume.
    """

    def export_pdf(
        self,
        resume: ResumeJSON,
        content: ApprovedContent,
        output_path: str | Path,
        template: str = "classic",
    ) -> Path:
        html = self._render_html(resume, content, template)
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)

        try:
            from weasyprint import HTML
            HTML(string=html).write_pdf(str(output))
        except ImportError:
            raise ImportError(
                "WeasyPrint not installed. Run: pip install weasyprint\n"
                "Or use export_docx() instead."
            )
        return output

    def export_docx(
        self,
        resume: ResumeJSON,
        content: ApprovedContent,
        output_path: str | Path,
    ) -> Path:
        from docx import Document as DocxDocument
        from docx.shared import Pt, Inches, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        doc = DocxDocument()

        for section in doc.sections:
            section.top_margin = Inches(0.75)
            section.bottom_margin = Inches(0.75)
            section.left_margin = Inches(0.75)
            section.right_margin = Inches(0.75)

        name_para = doc.add_paragraph()
        name_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = name_para.add_run(resume.personal.full_name)
        run.bold = True
        run.font.size = Pt(16)

        contact_parts = list(filter(None, [
            resume.personal.email,
            resume.personal.phone,
            resume.personal.location,
            resume.personal.linkedin,
            resume.personal.github,
        ]))
        contact_para = doc.add_paragraph(" | ".join(contact_parts))
        contact_para.alignment = WD_ALIGN_PARAGRAPH.CENTER

        doc.add_paragraph()

        doc.add_heading("Summary", level=1)
        doc.add_paragraph(content.summary)

        doc.add_heading("Experience", level=1)
        exp_map = {e.id: e for e in resume.experiences}
        for section in content.experience_sections:
            exp = exp_map.get(section.source_id)
            if not exp:
                continue
            title_para = doc.add_paragraph()
            title_para.add_run(f"{exp.title} — {exp.company}").bold = True
            date_str = f"{exp.start_date or ''} – {exp.end_date or 'Present'}".strip(" –")
            title_para.add_run(f"  |  {date_str}").italic = True
            for bullet in section.bullets:
                p = doc.add_paragraph(style="List Bullet")
                p.add_run(bullet)

        if content.project_sections:
            doc.add_heading("Projects", level=1)
            proj_map = {p.id: p for p in resume.projects}
            for section in content.project_sections:
                proj = proj_map.get(section.source_id)
                if not proj:
                    continue
                doc.add_paragraph().add_run(proj.name).bold = True
                for bullet in section.bullets:
                    p = doc.add_paragraph(style="List Bullet")
                    p.add_run(bullet)

        doc.add_heading("Skills", level=1)
        doc.add_paragraph(", ".join(content.skills_reordered))

        doc.add_heading("Education", level=1)
        for edu in resume.education:
            p = doc.add_paragraph()
            p.add_run(f"{edu.degree} — {edu.institution}").bold = True
            if edu.graduation_year:
                p.add_run(f"  |  {edu.graduation_year}")

        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(output))
        return output

    def export_cover_letter_pdf(
        self,
        resume: ResumeJSON,
        cover_letter_text: str,
        output_path: str | Path,
    ) -> Path:
        html = self._render_cover_letter_html(resume, cover_letter_text)
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)

        try:
            from weasyprint import HTML
            HTML(string=html).write_pdf(str(output))
        except ImportError:
            raise ImportError("WeasyPrint not installed. Run: pip install weasyprint")
        return output

    def export_cover_letter_docx(
        self,
        resume: ResumeJSON,
        cover_letter_text: str,
        output_path: str | Path,
    ) -> Path:
        from docx import Document as DocxDocument
        from docx.shared import Pt, Inches
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        doc = DocxDocument()
        for section in doc.sections:
            section.top_margin = Inches(1.0)
            section.bottom_margin = Inches(1.0)
            section.left_margin = Inches(1.25)
            section.right_margin = Inches(1.25)

        header_para = doc.add_paragraph()
        header_para.add_run(resume.personal.full_name).bold = True
        header_para.runs[0].font.size = Pt(13)

        contact_parts = list(filter(None, [
            resume.personal.email,
            resume.personal.phone,
            resume.personal.location,
            resume.personal.linkedin,
        ]))
        doc.add_paragraph(" | ".join(contact_parts))
        doc.add_paragraph()

        for paragraph in cover_letter_text.split("\n\n"):
            para = paragraph.strip()
            if para:
                doc.add_paragraph(para)

        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(output))
        return output

    # ── HTML rendering ──────────────────────────────────────────────────────

    def _render_html(self, resume: ResumeJSON, content: ApprovedContent, template: str = "classic") -> str:
        template_file = _TEMPLATE_FILES.get(template, "resume_classic.html")
        template_path = TEMPLATE_DIR / template_file
        if template_path.exists():
            env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
            tmpl = env.get_template(template_file)
            return tmpl.render(resume=resume, content=content)
        # Fallback to built-in renderers
        if template == "modern":
            return self._modern_html(resume, content)
        if template == "minimal":
            return self._minimal_html(resume, content)
        return self._classic_html(resume, content)

    def _render_cover_letter_html(self, resume: ResumeJSON, cover_letter_text: str) -> str:
        cl_path = TEMPLATE_DIR / "cover_letter.html"
        if cl_path.exists():
            env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
            tmpl = env.get_template("cover_letter.html")
            return tmpl.render(resume=resume, cover_letter=cover_letter_text)
        return self._default_cover_letter_html(resume, cover_letter_text)

    # ── Built-in HTML templates ─────────────────────────────────────────────

    def _build_exp_html(self, resume: ResumeJSON, content: ApprovedContent) -> tuple[str, str]:
        exp_map = {e.id: e for e in resume.experiences}
        proj_map = {p.id: p for p in resume.projects}

        exp_html = ""
        for section in content.experience_sections:
            exp = exp_map.get(section.source_id)
            if not exp:
                continue
            bullets = "".join(f"<li>{b}</li>" for b in section.bullets)
            date_str = f"{exp.start_date or ''} – {exp.end_date or 'Present'}".strip(" –")
            exp_html += (
                f"<div class='entry'>"
                f"<div class='entry-header'>"
                f"<span><strong>{exp.title}</strong> — {exp.company}</span>"
                f"<span class='date'>{date_str}</span>"
                f"</div>"
                f"<ul>{bullets}</ul></div>"
            )

        proj_html = ""
        for section in content.project_sections:
            proj = proj_map.get(section.source_id)
            if not proj:
                continue
            bullets = "".join(f"<li>{b}</li>" for b in section.bullets)
            proj_html += (
                f"<div class='entry'><strong>{proj.name}</strong>"
                f"<ul>{bullets}</ul></div>"
            )

        return exp_html, proj_html

    def _edu_html(self, resume: ResumeJSON) -> str:
        return "".join(
            f"<p><strong>{e.degree}</strong> — {e.institution}"
            + (f" ({e.graduation_year})" if e.graduation_year else "") + "</p>"
            for e in resume.education
        )

    def _contact_line(self, resume: ResumeJSON) -> str:
        parts = list(filter(None, [
            resume.personal.email,
            resume.personal.phone,
            resume.personal.location,
            resume.personal.linkedin,
            resume.personal.github,
        ]))
        return " | ".join(parts)

    def _classic_html(self, resume: ResumeJSON, content: ApprovedContent) -> str:
        exp_html, proj_html = self._build_exp_html(resume, content)
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  body {{ font-family: Arial, sans-serif; font-size: 11pt; margin: 0; padding: 20px 40px; color: #000; }}
  h1 {{ text-align: center; font-size: 18pt; margin-bottom: 4px; }}
  .contact {{ text-align: center; font-size: 10pt; color: #444; margin-bottom: 16px; }}
  h2 {{ font-size: 12pt; border-bottom: 1.5px solid #000; text-transform: uppercase;
        letter-spacing: 1px; margin-top: 14px; margin-bottom: 6px; }}
  .entry {{ margin-bottom: 10px; }}
  .entry-header {{ display: flex; justify-content: space-between; }}
  .date {{ color: #555; font-size: 10pt; }}
  ul {{ margin: 4px 0; padding-left: 18px; }}
  li {{ margin-bottom: 2px; }}
  p {{ margin: 4px 0; }}
</style>
</head><body>
<h1>{resume.personal.full_name}</h1>
<div class="contact">{self._contact_line(resume)}</div>
<h2>Summary</h2><p>{content.summary}</p>
<h2>Experience</h2>{exp_html}
{"<h2>Projects</h2>" + proj_html if proj_html else ""}
<h2>Skills</h2><p>{", ".join(content.skills_reordered)}</p>
<h2>Education</h2>{self._edu_html(resume)}
</body></html>"""

    def _modern_html(self, resume: ResumeJSON, content: ApprovedContent) -> str:
        exp_html, proj_html = self._build_exp_html(resume, content)
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 10.5pt;
         margin: 0; padding: 0; color: #1a1a2e; background: #fff; }}
  .header {{ background: #16213e; color: #fff; padding: 28px 40px 20px; }}
  .header h1 {{ margin: 0 0 6px; font-size: 22pt; letter-spacing: 1px; }}
  .header .contact {{ font-size: 9.5pt; color: #a8d8ea; }}
  .body {{ padding: 20px 40px; }}
  h2 {{ font-size: 11pt; text-transform: uppercase; letter-spacing: 1.5px;
        color: #16213e; border-left: 4px solid #0f3460; padding-left: 8px;
        margin-top: 18px; margin-bottom: 8px; }}
  .entry {{ margin-bottom: 12px; }}
  .entry-header {{ display: flex; justify-content: space-between; align-items: baseline; }}
  .date {{ color: #777; font-size: 9.5pt; }}
  ul {{ margin: 4px 0; padding-left: 18px; }}
  li {{ margin-bottom: 3px; line-height: 1.4; }}
  p {{ margin: 4px 0; line-height: 1.5; }}
</style>
</head><body>
<div class="header">
  <h1>{resume.personal.full_name}</h1>
  <div class="contact">{self._contact_line(resume)}</div>
</div>
<div class="body">
<h2>Summary</h2><p>{content.summary}</p>
<h2>Experience</h2>{exp_html}
{"<h2>Projects</h2>" + proj_html if proj_html else ""}
<h2>Skills</h2><p>{", ".join(content.skills_reordered)}</p>
<h2>Education</h2>{self._edu_html(resume)}
</div>
</body></html>"""

    def _minimal_html(self, resume: ResumeJSON, content: ApprovedContent) -> str:
        exp_html, proj_html = self._build_exp_html(resume, content)
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  body {{ font-family: Georgia, 'Times New Roman', serif; font-size: 11pt;
         margin: 0; padding: 32px 48px; color: #222; background: #fff; }}
  h1 {{ font-size: 20pt; font-weight: normal; letter-spacing: 2px; margin-bottom: 2px; }}
  .contact {{ font-size: 9.5pt; color: #666; margin-bottom: 24px; }}
  h2 {{ font-size: 10pt; font-weight: bold; text-transform: uppercase;
        letter-spacing: 2px; color: #555; margin-top: 20px; margin-bottom: 4px;
        border-bottom: 0.5px solid #ccc; padding-bottom: 2px; }}
  .entry {{ margin-bottom: 14px; }}
  .entry-header {{ display: flex; justify-content: space-between; font-style: italic; }}
  .date {{ color: #888; font-size: 9.5pt; }}
  ul {{ margin: 4px 0; padding-left: 16px; }}
  li {{ margin-bottom: 3px; font-style: normal; }}
  p {{ margin: 4px 0; line-height: 1.6; }}
</style>
</head><body>
<h1>{resume.personal.full_name}</h1>
<div class="contact">{self._contact_line(resume)}</div>
<h2>Profile</h2><p>{content.summary}</p>
<h2>Experience</h2>{exp_html}
{"<h2>Projects</h2>" + proj_html if proj_html else ""}
<h2>Skills</h2><p>{", ".join(content.skills_reordered)}</p>
<h2>Education</h2>{self._edu_html(resume)}
</body></html>"""

    def _default_cover_letter_html(self, resume: ResumeJSON, cover_letter_text: str) -> str:
        paragraphs = "".join(
            f"<p>{para.strip()}</p>"
            for para in cover_letter_text.split("\n\n")
            if para.strip()
        )
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  body {{ font-family: Arial, sans-serif; font-size: 11pt; margin: 0;
         padding: 48px 64px; color: #000; line-height: 1.6; }}
  .sender {{ margin-bottom: 32px; }}
  .sender strong {{ font-size: 13pt; display: block; margin-bottom: 4px; }}
  .sender span {{ font-size: 10pt; color: #444; }}
  p {{ margin: 0 0 14px; }}
</style>
</head><body>
<div class="sender">
  <strong>{resume.personal.full_name}</strong>
  <span>{self._contact_line(resume)}</span>
</div>
{paragraphs}
</body></html>"""
