from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional
import uuid


class PersonalInfo(BaseModel):
    full_name: str
    email: str
    phone: Optional[str] = None
    location: Optional[str] = None
    linkedin: Optional[str] = None
    github: Optional[str] = None
    website: Optional[str] = None


class Experience(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    title: str                        # "Software Engineer"
    company: str                      # "Acme Corp"
    start_date: Optional[str] = None  # "2022-01" (YYYY-MM), None if not found
    end_date: Optional[str] = None    # None = present
    location: Optional[str] = None
    bullets: list[str] = []           # Original bullets from resume
    technologies: list[str] = []      # Extracted tech stack


class Education(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    degree: str                       # "B.Sc. Computer Science"
    institution: str
    graduation_year: Optional[str] = None
    gpa: Optional[str] = None
    relevant_courses: list[str] = []


class Project(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    name: str
    description: str
    technologies: list[str] = []
    url: Optional[str] = None
    bullets: list[str] = []


class ResumeJSON(BaseModel):
    """
    CONTRACT: Output of Stage 1. Input to Stage 2 and Stage 3.
    Every field here is sourced directly from the user's original resume.
    Nothing is invented. This is the ground truth the faithfulness checker uses.
    """
    personal: PersonalInfo
    experiences: list[Experience] = []
    education: list[Education] = []
    skills: list[str] = []
    projects: list[Project] = []
    raw_text: str = ""               # Full extracted text, for fuzzy matching

    def all_keywords(self) -> set[str]:
        """Returns every meaningful word in the resume for faithfulness checking."""
        words = set()
        words.update(s.lower() for s in self.skills)
        for exp in self.experiences:
            words.update(t.lower() for t in exp.technologies)
            words.add(exp.title.lower())
            words.add(exp.company.lower())
        for proj in self.projects:
            words.update(t.lower() for t in proj.technologies)
        words.update(self.raw_text.lower().split())
        return words
