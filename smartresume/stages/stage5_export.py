from __future__ import annotations
from pathlib import Path
from jinja2 import Environment, FileSystemLoader
from ..schemas.resume import ResumeJSON
from ..schemas.pipeline import ApprovedContent

TEMPLATE_DIR = Path(__file__).parent.parent.parent / "templates"


class TemplateEngine:
    """
    Stage 5: Renders ApprovedContent + original ResumeJSON metadata into a final document.

    ATS requirements enforced by design:
    - Single column layout (no tables for layout)
    - Standard section headers: Summary, Experience, Projects, Education, Skills
    - No headers/footers containing critical data
    - Machine-readable fonts (Arial/Helvetica)
    - PDF via WeasyPrint from clean HTML (most ATS-friendly method)
    - DOCX via python-docx as alternative

    The template at templates/ats_resume.html is the source of truth for formatting.
    """

    def export_pdf(
        self,
        resume: ResumeJSON,
        content: ApprovedContent,
        output_path: str | Path,
    ) -> Path:
        html = self._render_html(resume, content)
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
        from docx.shared import Pt, Inches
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

        contact_parts = filter(None, [
            resume.personal.email,
            resume.personal.phone,
            resume.personal.location,
            resume.personal.linkedin,
        ])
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

    def _render_html(self, resume: ResumeJSON, content: ApprovedContent) -> str:
        if (TEMPLATE_DIR / "ats_resume.html").exists():
            env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
            template = env.get_template("ats_resume.html")
            return template.render(resume=resume, content=content)
        return self._default_html(resume, content)

    def _default_html(self, resume: ResumeJSON, content: ApprovedContent) -> str:
        exp_map = {e.id: e for e in resume.experiences}
        proj_map = {p.id: p for p in resume.projects}

        exp_html = ""
        for section in content.experience_sections:
            exp = exp_map.get(section.source_id)
            if not exp:
                continue
            bullets = "".join(f"<li>{b}</li>" for b in section.bullets)
            exp_html += (
                f"<div class='entry'>"
                f"<div class='entry-header'><strong>{exp.title}</strong> — {exp.company}"
                f"<span class='date'>{exp.start_date or ''} – {exp.end_date or 'Present'}</span></div>"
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

        edu_html = "".join(
            f"<p><strong>{e.degree}</strong> — {e.institution}"
            + (f" ({e.graduation_year})" if e.graduation_year else "") + "</p>"
            for e in resume.education
        )

        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  body {{ font-family: Arial, sans-serif; font-size: 11pt; margin: 0; padding: 20px 40px; color: #000; }}
  h1 {{ text-align: center; font-size: 18pt; margin-bottom: 4px; }}
  .contact {{ text-align: center; font-size: 10pt; color: #444; margin-bottom: 16px; }}
  h2 {{ font-size: 12pt; border-bottom: 1px solid #000; text-transform: uppercase;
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
<div class="contact">{resume.personal.email}
{" | " + resume.personal.phone if resume.personal.phone else ""}
{" | " + resume.personal.location if resume.personal.location else ""}
{" | " + resume.personal.linkedin if resume.personal.linkedin else ""}
</div>
<h2>Summary</h2><p>{content.summary}</p>
<h2>Experience</h2>{exp_html}
{"<h2>Projects</h2>" + proj_html if proj_html else ""}
<h2>Skills</h2><p>{", ".join(content.skills_reordered)}</p>
<h2>Education</h2>{edu_html}
</body></html>"""
