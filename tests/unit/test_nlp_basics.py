"""Référentiel de compétences, dates, détection de langue."""
from datetime import date

from smartjob_ai.dates import Period, find_period, merge_months
from smartjob_ai.nlp import detect_language, html_to_text
from smartjob_ai.skills import get_taxonomy


def test_technical_names_with_symbols_are_detected():
    found = get_taxonomy().extract("Expérience en C++, C#, Node.js, CI/CD et scikit-learn.", ("technical",))
    assert {"C++", "C#", "Node.js", "CI/CD", "Scikit-learn"} <= set(found)


def test_ambiguous_french_words_are_not_skills():
    text = "Le tableau de bord donne une vue d'ensemble ; le reste de l'organisation est responsable du projet."
    found = get_taxonomy().extract(text, ("technical", "soft"))
    assert "Tableau" not in found and "Vue.js" not in found and "REST API" not in found
    assert "Organisation" not in found and "Sens des responsabilités" not in found


def test_case_sensitive_skills():
    tax = get_taxonomy()
    assert "React" not in tax.extract("we react quickly to incidents", ("technical",))
    assert "React" in tax.extract("Frontend en React et TypeScript", ("technical",))
    assert "Go" in tax.extract("Microservices en Go", ("technical",))


def test_overlapping_aliases_count_once():
    counts = get_taxonomy().extract("systèmes multi-agents", ("technical",))
    assert counts["Systèmes multi-agents"] == 1


def test_implied_skills_expansion():
    expanded = get_taxonomy().expand(["Django", "PyTorch"])
    assert {"Python", "Deep Learning"} <= expanded


def test_canonical_lookup_is_accent_and_case_insensitive():
    tax = get_taxonomy()
    assert tax.canonical("postgres") == "PostgreSQL"
    assert tax.canonical("Apprentissage automatique") == "Machine Learning"


def test_period_parsing_french_and_present():
    p = find_period("Stagiaire — Avril 2025 - Septembre 2025, Lyon")
    assert p.start == date(2025, 4, 1) and p.end == date(2025, 9, 1) and p.months == 6
    cur = find_period("Data engineer (09/2023 – aujourd'hui)")
    assert cur.current and cur.start == date(2023, 9, 1)
    since = find_period("Consultant depuis janvier 2022")
    assert since.current and since.start == date(2022, 1, 1)
    en = find_period("Software Engineer, March 2020 to June 2021")
    assert en.months == 16


def test_merge_months_handles_overlaps():
    a = Period(date(2020, 1, 1), date(2020, 12, 1), False, "")
    b = Period(date(2020, 6, 1), date(2021, 5, 1), False, "")
    c = Period(date(2022, 1, 1), date(2022, 3, 1), False, "")
    assert merge_months([a, b, c]) == 17 + 3


def test_language_detection():
    assert detect_language("Nous recherchons un développeur pour notre équipe avec de l'expérience") == "fr"
    assert detect_language("We are looking for a developer to join our team with experience") == "en"


def test_html_to_text_keeps_bullets():
    text = html_to_text("<p>Profil</p><ul><li>Python</li><li>SQL</li></ul><script>x()</script>")
    assert "• Python" in text and "• SQL" in text and "x()" not in text
