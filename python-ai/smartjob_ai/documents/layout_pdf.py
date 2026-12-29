"""Personnalisation locale de la phrase d'objectif d'un CV PDF."""
import re
from pathlib import Path
from uuid import uuid4

import fitz

from smartjob_config.exceptions import ValidationError


OBJECTIVE = re.compile(r"^(?:[àa] la recherche (?:de|d[’'])|je recherche |je cherche |objectif professionnel\s*:)", re.I)


def write_targeted_pdf(source, destination, title, *, override=None):
    destination = Path(destination)
    title = " ".join((title or "").split())
    with fitz.open(source) as doc:
        page = doc[0]
        blocks = page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]
        matches = []
        for block in blocks:
            lines = block.get("lines", [])
            for index, line in enumerate(lines):
                spans = [s for s in line["spans"] if s["text"].strip()]
                if len(spans) != 1 or line["dir"] != (1.0, 0.0):
                    continue
                span = spans[0]
                if not OBJECTIVE.match(span["text"].strip()) or index != len(lines) - 1:
                    continue
                if not span["text"].rstrip().endswith((".", "!", "?")):
                    continue
                matches.append(span)
        if len(matches) != 1:
            raise ValidationError("Objectif introuvable ou ambigu. Ajoutez au CV une phrase d’objectif sur une seule ligne, par exemple « À la recherche de nouvelles opportunités. ».")
        span = matches[0]
        box = fitz.Rect(span["bbox"])
        fonts = [item for item in page.get_fonts() if item[3].split("+")[-1] == span["font"]]
        options = [override.strip()] if override is not None else [
            f"Mon objectif : rejoindre une équipe au poste de {title}.",
            f"Poste recherché : {title}.", f"Objectif : {title}."]
        if not title and override is None:
            raise ValidationError("Intitulé du poste manquant.")
        selected = None
        for option in options:
            if not option or "\n" in option:
                continue
            for item in fonts:
                data = doc.extract_font(item[0])[3]
                if not data:
                    continue
                font = fitz.Font(fontbuffer=data)
                if all(font.has_glyph(ord(c)) for c in option) and font.text_length(option, fontsize=span["size"]) <= box.width:
                    selected = option, font
                    break
            if selected:
                break
        if not selected:
            raise ValidationError("La phrase ciblée ne tient pas dans la zone d’origine avec la police du CV.")
        phrase, font = selected
        page.add_redact_annot(box, fill=False, cross_out=False)
        page.apply_redactions(images=0, graphics=0)
        writer = fitz.TextWriter(page.rect)
        writer.append(span["origin"], phrase, font=font, fontsize=span["size"])
        color = tuple(channel / 255 for channel in fitz.sRGB_to_rgb(span["color"]))
        writer.write_text(page, color=color)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_name(uuid4().hex + ".pdf")
        try:
            doc.save(temp, garbage=4, deflate=True)
            temp.replace(destination)
        finally:
            temp.unlink(missing_ok=True)
        return phrase
