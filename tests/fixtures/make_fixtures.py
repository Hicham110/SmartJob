"""Génère les CV de test (candidat fictif) : DOCX, PDF texte et PDF scanné (image seule).

    python tests/fixtures/make_fixtures.py
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).parent

CV_LINES = [
    "Camille Martin",
    "Data Scientist junior — NLP & systèmes multi-agents",
    "camille.martin@example.com | +33 6 12 34 56 78 | Lyon, France",
    "linkedin.com/in/camille-martin-demo | github.com/camille-demo",
    "",
    "PROFIL",
    "Étudiante en Master 2 Intelligence Artificielle et Science des Données, passionnée par le traitement "
    "automatique du langage et les systèmes multi-agents. Rigoureuse, curieuse et à l'aise en travail en équipe.",
    "",
    "EXPÉRIENCES PROFESSIONNELLES",
    "Stagiaire Data Scientist — Orange Innovation",
    "Avril 2025 - Septembre 2025, Lyon",
    "• Conception d'un classifieur de tickets clients avec scikit-learn et spaCy (F1 = 0,87).",
    "• Mise en place d'un pipeline ETL en Python et PostgreSQL pour 2 millions de documents.",
    "• Déploiement d'une API FastAPI conteneurisée avec Docker.",
    "Développeuse Python (alternance) chez Sopra Steria",
    "09/2023 - 03/2025",
    "• Développement de microservices REST en Python (Flask) et Java (Spring Boot).",
    "• Tests unitaires avec Pytest, intégration continue GitLab CI, méthode Agile Scrum.",
    "",
    "FORMATION",
    "Master Intelligence Artificielle et Science des Données — Université Claude Bernard Lyon 1",
    "2024 - 2026",
    "Machine Learning, Deep Learning, NLP, systèmes multi-agents (JADE), Big Data.",
    "Licence Informatique — Université Grenoble Alpes",
    "2021 - 2024",
    "",
    "PROJETS",
    "SmartAgents : plateforme multi-agents JADE pour la planification de tâches (Java, JADE, ACL).",
    "Analyse de sentiments : fine-tuning de modèles Hugging Face (PyTorch) sur des avis clients.",
    "",
    "COMPÉTENCES",
    "Langages : Python, Java, SQL, JavaScript",
    "Data & IA : scikit-learn, Pandas, NumPy, PyTorch, spaCy, TF-IDF, Sentence Transformers",
    "Outils : Git, Docker, Linux, Streamlit, PostgreSQL, Power BI",
    "",
    "LANGUES",
    "Français : langue maternelle",
    "Anglais : courant (C1, TOEIC 945)",
    "Espagnol : notions",
    "",
    "CERTIFICATIONS",
    "Deep Learning Specialization (Coursera, 2024)",
    "",
    "CENTRES D'INTÉRÊT",
    "Escalade, bénévolat associatif, échecs",
]


def make_docx(path: Path) -> None:
    import docx
    from docx.shared import Pt

    d = docx.Document()
    for line in CV_LINES:
        p = d.add_paragraph(line)
        if line.isupper() and line:
            p.runs[0].bold = True
            p.runs[0].font.size = Pt(13)
    d.save(path)


def make_pdf(path: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    font = "Helvetica"
    for candidate in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",):
        if Path(candidate).exists():
            pdfmetrics.registerFont(TTFont("DejaVu", candidate))
            font = "DejaVu"
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    y = height - 50
    from reportlab.lib.utils import simpleSplit

    for line in CV_LINES:
        size = 12 if line.isupper() else 9.5
        for chunk in simpleSplit(line, font, size, width - 100) or [""]:
            c.setFont(font, size)
            c.drawString(50, y, chunk)
            y -= size + 4
            if y < 50:
                c.showPage()
                y = height - 50
    c.save()


def make_scanned_pdf(src_pdf: Path, path: Path) -> None:
    """Rastérise le PDF texte puis l'insère en image : aucune couche texte (simule un scan)."""
    import pymupdf

    src = pymupdf.open(src_pdf)
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=200)
        new = out.new_page(width=page.rect.width, height=page.rect.height)
        new.insert_image(new.rect, pixmap=pix)
    out.save(path)


def main() -> None:
    make_docx(HERE / "cv_camille_martin.docx")
    make_pdf(HERE / "cv_camille_martin.pdf")
    make_scanned_pdf(HERE / "cv_camille_martin.pdf", HERE / "cv_camille_martin_scan.pdf")
    print("Fixtures générées dans", HERE)


if __name__ == "__main__":
    main()
