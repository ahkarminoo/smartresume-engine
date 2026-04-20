import pytest
from smartresume.schemas.resume import ResumeJSON, PersonalInfo, Experience
from smartresume.schemas.pipeline import GapReport, RankedExperience
from smartresume.schemas.validators import FaithfulnessChecker
import json
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "sample_resume.json"


def test_resume_json_loads():
    data = json.loads(FIXTURE.read_text())
    resume = ResumeJSON(**data)
    assert resume.personal.full_name == "Alex Johnson"
    assert len(resume.experiences) == 1
    assert resume.experiences[0].id == "exp001"


def test_all_keywords_includes_skills():
    data = json.loads(FIXTURE.read_text())
    resume = ResumeJSON(**data)
    keywords = resume.all_keywords()
    assert "python" in keywords
    assert "fastapi" in keywords


def test_faithfulness_checker_passes_valid_bullet():
    data = json.loads(FIXTURE.read_text())
    resume = ResumeJSON(**data)
    checker = FaithfulnessChecker(resume)
    passed, reason = checker.check_bullet(
        "Built REST APIs using FastAPI with PostgreSQL integration"
    )
    assert passed, reason


def test_faithfulness_checker_flags_invented_tech():
    data = json.loads(FIXTURE.read_text())
    resume = ResumeJSON(**data)
    checker = FaithfulnessChecker(resume)
    passed, reason = checker.check_bullet(
        "Deployed Kubernetes cluster with Terraform on AWS EKS"
    )
    # Should flag Kubernetes, Terraform, EKS since they're not in resume
    assert not passed
