"""Extraction du texte brut des CV : PDF (PyMuPDF), DOCX (python-docx), TXT et OCR.

Pour les PDF scannés (pages sans couche texte), chaque page est rastérisée à
300 dpi puis passée à Tesseract via ``pytesseract`` (langues ``OCR_LANGUAGES``).
"""
from __future__ import annotations

import io
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

from smartjob_config import get_settings
from smartjob_config.exceptions import DocumentExtractionError, UnsupportedFormatError

from ..nlp import clean_whitespace

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MIN_CHARS_PER_PAGE = 40


@dataclass
class ExtractionResult:
    text: str
    method: str  # pdf-text | pdf-ocr | pdf-mixed | docx | txt
    pages: int = 1
    ocr_pages: int = 0
    warnings: list[str] | None = None

    def to_dict(self) -> dict:
        return {
            "method": self.method,
            "pages": self.pages,
            "ocr_pages": self.ocr_pages,
            "characters": len(self.text),
            "warnings": self.warnings or [],
        }


def ocr_available() -> bool:
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return shutil.which("tesseract") is not None


def _ocr_image(png_bytes: bytes, languages: str) -> str:
    import pytesseract
    from PIL import Image

    image = Image.open(io.BytesIO(png_bytes))
    return pytesseract.image_to_string(image, lang=languages)


def extract_pdf(data: bytes) -> ExtractionResult:
    import pymupdf

    settings = get_settings()
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # PyMuPDF lève des types variés
        raise DocumentExtractionError(f"PDF illisible : {exc}") from exc
    warnings: list[str] = []
    parts: list[str] = []
    ocr_pages = 0
    can_ocr = settings.ocr_enabled and ocr_available()
    with doc:
        if doc.needs_pass:
            raise DocumentExtractionError("PDF protégé par mot de passe")
        for page in doc:
            text = page.get_text("text", sort=True)
            if len(text.strip()) < MIN_CHARS_PER_PAGE:
                if can_ocr:
                    pix = page.get_pixmap(dpi=300)
                    text = _ocr_image(pix.tobytes("png"), settings.ocr_languages)
                    ocr_pages += 1
                elif not text.strip():
                    warnings.append(f"Page {page.number + 1} sans texte et OCR indisponible")
            parts.append(text)
        pages = doc.page_count
    text = clean_whitespace("\n".join(parts))
    if ocr_pages == 0:
        method = "pdf-text"
    elif ocr_pages == pages:
        method = "pdf-ocr"
    else:
        method = "pdf-mixed"
    return ExtractionResult(text, method, pages, ocr_pages, warnings)


def extract_docx(data: bytes) -> ExtractionResult:
    import docx

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentExtractionError(f"DOCX illisible : {exc}") from exc
    lines: list[str] = []
    # Paragraphes et tableaux dans l'ordre du document
    body = document.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = "".join(node.text or "" for node in child.iter() if node.tag.endswith("}t"))
            lines.append(text)
        elif tag == "tbl":
            for row in child.iter():
                if row.tag.endswith("}tr"):
                    cells = []
                    for cell in row.iter():
                        if cell.tag.endswith("}tc"):
                            cells.append(
                                " ".join(n.text or "" for n in cell.iter() if n.tag.endswith("}t")).strip()
                            )
                    lines.append(" | ".join(c for c in cells if c))
    # En-têtes (coordonnées souvent placées dans l'en-tête Word)
    header_lines = []
    for section in document.sections:
        for p in section.header.paragraphs:
            if p.text.strip():
                header_lines.append(p.text)
    text = clean_whitespace("\n".join(header_lines + lines))
    return ExtractionResult(text, "docx")


def extract_text(data: bytes, filename: str) -> ExtractionResult:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFormatError(
            f"Format {ext or 'inconnu'} non supporté (formats acceptés : PDF, DOCX, TXT)",
            details={"filename": filename},
        )
    if not data:
        raise DocumentExtractionError("Fichier vide")
    if ext == ".pdf":
        result = extract_pdf(data)
    elif ext == ".docx":
        result = extract_docx(data)
    else:
        result = ExtractionResult(clean_whitespace(data.decode("utf-8", errors="replace")), "txt")
    if len(result.text) < 50:
        raise DocumentExtractionError(
            "Texte extrait insuffisant : le document est peut-être une image sans OCR disponible",
            details=result.to_dict(),
        )
    logger.info("Texte extrait de %s (%s, %d caractères)", filename, result.method, len(result.text))
    return result


def extract_file(path: str | Path) -> ExtractionResult:
    path = Path(path)
    return extract_text(path.read_bytes(), path.name)
