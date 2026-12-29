"""Extraction de texte (PDF, DOCX, OCR) et structuration du CV."""
import shutil

import pytest
from smartjob_config.exceptions import DocumentExtractionError, UnsupportedFormatError

from smartjob_ai.cv.extractor import extract_file, extract_text
from smartjob_ai.cv.parser import CVParser, flat_skills, profile_text


def test_pdf_extraction(fixtures_dir):
    r = extract_file(fixtures_dir / "cv_camille_martin.pdf")
    assert r.method == "pdf-text" and "Camille Martin" in r.text


def test_docx_extraction(fixtures_dir):
    r = extract_file(fixtures_dir / "cv_camille_martin.docx")
    assert r.method == "docx" and "Sopra Steria" in r.text


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract non installé")
def test_scanned_pdf_uses_ocr(fixtures_dir):
    r = extract_file(fixtures_dir / "cv_camille_martin_scan.pdf")
    assert r.method == "pdf-ocr" and r.ocr_pages == 1
    profile = CVParser().parse(r.text)
    assert profile["personal"]["email"] == "camille.martin@example.com"
    assert len(profile["experiences"]) == 2


def test_unsupported_and_empty_files():
    with pytest.raises(UnsupportedFormatError):
        extract_text(b"data", "cv.odt")
    with pytest.raises(DocumentExtractionError):
        extract_text(b"", "cv.pdf")
    with pytest.raises(DocumentExtractionError):
        extract_text(b"not a pdf at all", "cv.pdf")


def test_personal_information(profile):
    p = profile["personal"]
    assert p["full_name"] == "Camille Martin"
    assert p["email"] == "camille.martin@example.com"
    assert p["phone"].replace(" ", "") == "+33612345678"
    assert p["location"].startswith("Lyon")
    assert "linkedin.com/in/camille-martin-demo" in p["linkedin"]
    assert profile["headline"].startswith("Data Scientist junior")


def test_sections_and_experiences(profile):
    assert set(profile["derived"]["sections_found"]) >= {"summary", "experience", "education", "skills",
                                                          "languages", "projects", "certifications", "interests"}
    exps = profile["experiences"]
    assert [e["organization"] for e in exps] == ["Orange Innovation", "Sopra Steria"]
    assert exps[0]["type"] == "internship" and exps[0]["duration_months"] == 6 and len(exps[0]["bullets"]) == 3
    assert exps[1]["type"] == "work-study" and exps[1]["duration_months"] == 19
    assert "FastAPI" in exps[0]["skills"]


def test_education_levels_and_progress(profile):
    edu = profile["education"]
    assert edu[0]["level"] == 5 and edu[0]["current"] is True
    assert "Université Claude Bernard" in edu[0]["institution"]
    assert edu[1]["level"] == 3 and edu[1]["current"] is False
    assert profile["derived"]["education_level"] == 5


def test_skills_languages_projects(profile):
    names = flat_skills(profile)
    for skill in ("Python", "Java", "spaCy", "PostgreSQL", "JADE", "Docker", "PyTorch"):
        assert skill in names
    assert {"Rigueur", "Curiosité", "Travail en équipe"} <= set(profile["skills"]["soft"])
    assert "TF-IDF" in profile["skills"]["declared_other"]
    langs = {l["language"]: l["level"] for l in profile["languages"]}
    assert langs == {"Français": "Langue maternelle", "Anglais": "Courant (C1)", "Espagnol": "Notions (A1-A2)"}
    assert [p["name"] for p in profile["projects"]] == ["SmartAgents", "Analyse de sentiments"]
    assert profile["certifications"] and profile["interests"]
    assert profile["derived"]["completeness"] == 100
    assert "Stagiaire Data Scientist" in profile_text(profile)


def test_english_cv():
    text = """John Smith
Machine Learning Engineer
john.smith@example.org | +44 20 7946 0958 | London

SUMMARY
Engineer with experience in deep learning and MLOps.

WORK EXPERIENCE
ML Engineer at DataCorp
March 2020 - Present
- Built recommendation models with PyTorch and deployed them on AWS with Docker.

EDUCATION
MSc Computer Science, University of Manchester
2018 - 2019

SKILLS
Python, PyTorch, AWS, Kubernetes

LANGUAGES
English: native, French: intermediate
"""
    p = CVParser().parse(text)
    assert p["derived"]["language"] == "en"
    assert p["personal"]["full_name"] == "John Smith"
    assert p["experiences"][0]["organization"] == "DataCorp" and p["experiences"][0]["current"]
    assert p["education"][0]["level"] == 5
    assert {"Python", "PyTorch", "AWS", "Kubernetes", "Docker"} <= set(flat_skills(p))
    assert {"Anglais", "Français"} <= {l["language"] for l in p["languages"]}
