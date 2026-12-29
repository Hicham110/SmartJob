"""Adaptation par zone du document importé. Aucune reconstruction depuis le profil aplati."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

import fitz
import numpy as np
from lxml import etree

WORDS = re.compile(r"[\w+#-]+", re.UNICODE)
STOP = set("avec pour des les une dans sur du par de aux and the with for from that this poste votre notre vous nous expérience experience recherche connaissances".split())
OBJECTIVE = re.compile(r"^(?:[àa] la recherche de nouvelles opportunités|seeking new opportunities|looking for new opportunities)\b", re.I)
SKILLS = re.compile(r"^((?:outils|technologies|programmation|langages|compétences techniques|tools|technologies used|programming languages|technical skills)\s*:\s*)(.+)$", re.I)
PHRASES = (
    ("dans le cadre de", "pour"), ("afin de", "pour"), ("à l’aide de", "avec"),
    ("à l'aide de", "avec"), ("en utilisant", "avec"), ("au moyen de", "avec"),
    ("expérience pratique en", "expérience en"), ("étude de la façon dont", "analyse de la façon dont"),
    ("participé à la conception de", "contribué à concevoir"),
    ("développé en Python un backend FastAPI", "backend FastAPI développé en Python"),
    ("mise en place d’un", "création d’un"), ("mise en place d'un", "création d'un"),
    ("in order to", "to"), ("through the use of", "using"),
    ("was responsible for managing", "managed"), ("hands-on experience with", "practice with"),
)


def vocabulary(text):
    return {w for w in WORDS.findall(text.casefold()) if len(w) > 1} - STOP


def alternatives(text, offer, context=""):
    title = " ".join(str(offer.get("title") or "").split())
    if OBJECTIVE.match(text) and text.rstrip().endswith(".") and title:
        label = "Target role" if text[0].lower() in "sl" else "Poste recherché"
        return [f"{label} : {title}.", f"{'Objectif' if label == 'Poste recherché' else 'Target'} : {title}."]
    if any(x in text for x in ("@", "http://", "https://")):
        return []
    terms = vocabulary(" ".join([title, offer.get("description") or "", *map(str, offer.get("skills") or [])]))
    def score(value):
        return len(terms & vocabulary(value))
    if not score(context or text):
        return []
    skills = SKILLS.fullmatch(text)
    if skills:
        parts = skills[2].split(", ")
        ranked = sorted(parts, key=score, reverse=True)
        if ranked != parts and all(re.fullmatch(r"[\w +#./-]+", item) for item in parts):
            return [skills[1] + ", ".join(ranked)]
    # Independent list items can be prioritised in any language without inventing facts.
    # Only reorder lists of short noun phrases, never dated or sequential instructions.
    if ";" in text and ":" in text:
        label, values = text.split(":", 1)
        items = values.strip().rstrip(".").split("; ")
        if re.fullmatch(r"[\w /&+-]{2,28}", label.strip()) and len(items) > 1 and all(
                1 <= len(item.split()) <= 4 and re.fullmatch(r"[\w +#/-]+", item) for item in items):
            ranked = sorted(items, key=score, reverse=True)
            if ranked != items:
                return [label + ": " + "; ".join(ranked) + ("." if text.endswith(".") else "")]
    result = text
    for before, after in PHRASES:
        result = re.sub(r"\b" + re.escape(before) + r"\b",
                        lambda m: after[0].upper() + after[1:] if m[0][0].isupper() else after,
                        result, flags=re.I)
    return [result] if result != text else []


def choices(text, offer, place):
    revisions = offer.get("_reviewed")
    if revisions is None:
        return alternatives(text, offer)
    return revisions.get((place, text), [])


def record(log, place, before, after, applied):
    log.append(dict(zone=place, before=before, after=after, applied=applied))


def pixels(page):
    pix = page.get_pixmap(colorspace=fitz.csRGB, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)


def outside_equal(original, modified, boxes):
    if original.rect != modified.rect:
        return False
    a, b = pixels(original), pixels(modified)
    if a.shape != b.shape:
        return False
    diff = np.any(a != b, axis=2)
    for box in boxes:
        r = (fitz.Rect(box) * original.rotation_matrix + (-2, -2, 2, 2)).irect
        diff[max(0,r.y0):max(0,r.y1), max(0,r.x0):max(0,r.x1)] = False
    return not diff.any()


def font_for(doc, page, span, cache):
    key = (page.number, span["font"])
    if key not in cache:
        cache[key] = []
        for ref, _, _, name, _, *_ in page.get_fonts():
            if name.split("+")[-1] != span["font"]:
                continue
            data = doc.extract_font(ref)[3]
            try:
                if data:
                    cache[key].append(fitz.Font(fontbuffer=data))
                elif name in fitz.Base14_fontnames:
                    cache[key].append(fitz.Font(fontname=name))
            except (ValueError, RuntimeError):
                continue
    return cache[key]


def edit_pdf(source, target, offer, log, notes, ocr_text):
    with fitz.open(source) as original, fitz.open(source) as doc:
        cache = {}
        all_boxes = []
        if any(any(a.type[0] == fitz.PDF_ANNOT_REDACT for a in p.annots()) for p in doc):
            notes.append("Annotations de caviardage existantes : original conservé pour relecture.")
            shutil.copyfile(source, target)
            return
        for page in doc:
            boxes, writers = [], []
            all_boxes.append(boxes)
            blocks = page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]
            spans = [(line, s) for block in blocks for line in block.get("lines", []) for s in line["spans"] if s["text"].strip()]
            if not spans:
                notes.append(f"Page {page.number + 1} en image : retouche manuelle.")
                continue
            for line, span in spans:
                before = span["text"].strip()
                opts = choices(before, offer, f"Page {page.number + 1}")
                if not opts:
                    continue
                box = fitz.Rect(span["bbox"])
                where = f"Page {page.number + 1}"
                style_safe = (line["dir"] == (1., 0.) and span.get("alpha",255) == 255
                              and span.get("char_flags",16) & 16 and not page.rotation
                              and not any((box & fitz.Rect(s["bbox"])).get_area() > 0.05 * box.get_area() for _, s in spans if s is not span)
                              and not any(box.intersects(link["from"]) for link in page.get_links()))
                choice = next(((t,f) for t in opts for f in font_for(doc,page,span,cache)
                               if all(f.has_glyph(ord(c)) for c in t)
                               and f.text_length(t, fontsize=span["size"]) <= box.width + .05), None) if style_safe else None
                if not choice:
                    record(log,where,before,opts[0],False)
                    continue
                text, font = choice
                writer = fitz.TextWriter(page.rect)
                writer.append(span["origin"],text,font=font,fontsize=span["size"])
                writers.append((writer, tuple(c/255 for c in fitz.sRGB_to_rgb(span["color"]))))
                # Redact only the interior to avoid neighbouring rows.
                interior = fitz.Rect(box.x0+.1, box.y0+box.height*.35, box.x1-.1, box.y1-box.height*.35)
                page.add_redact_annot(interior,fill=False,cross_out=False)
                boxes.append(box)
                record(log,where,before,text,True)
            if writers:
                page.apply_redactions(images=0, graphics=0)
                for writer, color in writers:
                    writer.write_text(page,color=color)
        if any(all_boxes):
            doc.save(target,garbage=4,deflate=True)
            with fitz.open(target) as out:
                ok = len(out)==len(original) and all(outside_equal(p,q,boxes) for p,q,boxes in zip(original,out,all_boxes))
                for item in log:
                    if item["applied"]:
                        page = out[int(item["zone"].split()[1])-1]
                        ok = ok and bool(page.search_for(item["after"]))
            if ok:
                return
            notes.append("Contrôle visuel non concluant : les reformulations sont proposées pour relecture.")
            for entry in log:
                entry["applied"] = False
        shutil.copyfile(source,target)
        if notes and ocr_text:
            for line in ocr_text.splitlines():
                options = alternatives(line.strip(),offer)
                if options and not any(x["before"]==line.strip() for x in log):
                    record(log,"Texte extrait à relire",line.strip(),options[0],False)


def office_pdf(source, folder):
    program = shutil.which("soffice") or shutil.which("libreoffice")
    if not program and os.name=="nt":
        default = Path(os.environ.get("ProgramFiles","C:/Program Files"))/"LibreOffice/program/soffice.exe"
        if default.is_file():
            program = str(default)
    if not program:
        return None
    folder.mkdir(parents=True,exist_ok=True)
    try:
        proc = subprocess.run([program,"-env:UserInstallation="+(folder/"profile").resolve().as_uri(),
                               "--headless","--convert-to","pdf","--outdir",str(folder),str(source.resolve())],
                              capture_output=True,timeout=60)
        output = folder/(source.stem+".pdf")
        return output if proc.returncode==0 and output.is_file() else None
    except (OSError,subprocess.TimeoutExpired):
        return None


def word_layout_ok(first, second, log):
    with fitz.open(first) as a, fitz.open(second) as b:
        if len(a)!=len(b):
            return False
        masks=[[] for _ in a]
        for item in log:
            if not item["applied"]:
                continue
            found=False
            for p,q in zip(a,b):
                old=p.search_for(item["before"]); new=q.search_for(item["after"])
                if len(old)!=len(new):
                    return False
                for x,y in zip(old,new):
                    if abs(x.y0-y.y0)>1 or abs(x.y1-y.y1)>1 or abs(x.x0-y.x0)>1 or y.x1>x.x1+1:
                        return False
                    masks[p.number].append(x | y)
                    found=True
            if not found:
                return False
        return all(outside_equal(p,q,boxes) for p,q,boxes in zip(a,b,masks))


def edit_word(source,target,offer,log,notes):
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(source) as archive:
        root=etree.fromstring(archive.read("word/document.xml"))
        for i,para in enumerate(root.iter(w+"p"),1):
            for node in para.iter(w+"t"):
                # Nested text boxes have their own paragraphs.
                if next(node.iterancestors(w+"p")) is not para:
                    continue
                raw=node.text or ""
                before=raw.strip()
                options=choices(before,offer,f"Paragraphe {i}")
                if not options:
                    continue
                option=next((t for t in options if len(t)<=len(before)),None)
                safe=bool(option) and not any(a.tag in {w+"hyperlink",w+"ins",w+"del",w+"fldSimple"} for a in node.iterancestors())
                if safe:
                    node.text=raw.replace(before,option,1)
                record(log,f"Paragraphe {i}",before,option or options[0],safe)
        with zipfile.ZipFile(target,"w") as out:
            for item in archive.infolist():
                out.writestr(item,etree.tostring(root,encoding="UTF-8",xml_declaration=True,standalone=True)
                             if item.filename=="word/document.xml" else archive.read(item))
    with tempfile.TemporaryDirectory() as tmp:
        original=office_pdf(source,Path(tmp)/"original")
        edited=office_pdf(target,Path(tmp)/"edited") if original else None
        if edited and word_layout_ok(original,edited,log):
            shutil.copyfile(edited,target.with_suffix(".pdf"))
            return
        shutil.copyfile(source,target)
        for item in log:
            item["applied"]=False
        if original:
            shutil.copyfile(original,target.with_suffix(".pdf"))
            notes.append("Le rendu Word a changé de disposition. Original conservé avec suggestions.")
        else:
            notes.append("Vérification du rendu Word indisponible. Original Word et suggestions fournis. LibreOffice permet la vérification automatique.")


def model_suggestions(model, source, offer, raw, log):
    """Propositions génératives relues par le candidat, indépendantes du rendu vérifié."""
    if source.suffix.lower() == ".pdf":
        with fitz.open(source) as doc:
            passages = [(f"Page {p.number+1}", block[4]) for p in doc for block in p.get_text("blocks") if block[6]==0]
    elif source.suffix.lower() == ".docx":
        with zipfile.ZipFile(source) as archive:
            root = etree.fromstring(archive.read("word/document.xml"))
        ns = {"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        passages = [(f"Paragraphe {i}", "".join(p.xpath(".//w:t/text()", namespaces=ns)))
                    for i,p in enumerate(root.xpath("//w:p",namespaces=ns),1)]
    else:
        passages = []
    if not passages:
        passages = [(f"Ligne {i}", s) for i,s in enumerate(raw.splitlines(),1)]
    terms = vocabulary((offer.get("title") or "") + " " + (offer.get("description") or ""))
    candidates = []
    for place, value in passages:
        value = " ".join(value.split())
        if not 45 <= len(value) <= 700 or "@" in value or "http" in value:
            continue
        if any(e["before"] in value for e in log):
            continue
        candidates.append((len(vocabulary(value) & terms),place,value))
    candidates.sort(key=lambda item: -item[0])
    candidates = candidates[:8]
    if not candidates:
        return
    prompt = json.dumps({"poste":offer.get("title"),"missions":(offer.get("description") or "")[:1400],
                         "passages":[v for _,_,v in candidates]},ensure_ascii=False)
    response=model.generate("Reformule brièvement les passages utiles à cette offre dans la langue du CV. "
        "Reste fidèle à chaque passage, sans changer dates, chiffres, outils, organismes ni niveau de responsabilité. "
        "Réponds par un tableau JSON de chaînes dans le même ordre. Chaîne vide si inutile.",prompt,max_tokens=1200)
    values=json.loads(response[response.index("["):response.rindex("]")+1])
    if len(values)!=len(candidates):
        return
    for (_, place, before), after in zip(candidates,values):
        if isinstance(after,str) and 10 <= len(after.strip()) <= len(before)*1.2 and after.strip()!=before:
            if sorted(re.findall(r"\d+(?:[,.]\d+)?",before)) == sorted(re.findall(r"\d+(?:[,.]\d+)?",after)):
                record(log,place,before,after.strip(),False)


def adapt_source(source,target,offer,ocr_text="",model=None):
    source,target=Path(source),Path(target)
    target.parent.mkdir(parents=True,exist_ok=True)
    log,notes=[],[]
    ext=source.suffix.lower()
    if ext==".pdf":
        edit_pdf(source,target,offer,log,notes,ocr_text)
    elif ext==".docx":
        edit_word(source,target,offer,log,notes)
    elif ext==".txt":
        raw=source.read_bytes()
        try:
            text=raw.decode("utf-8")
        except UnicodeDecodeError:
            shutil.copyfile(source,target)
            notes.append("Encodage non reconnu : fichier original conservé.")
        else:
            lines=text.splitlines(keepends=True)
            for i,line in enumerate(lines):
                before=line.strip()
                opts=choices(before,offer,f"Ligne {i+1}")
                if opts:
                    lines[i]=line.replace(before,opts[0],1)
                    record(log,f"Ligne {i+1}",before,opts[0],True)
            target.write_bytes("".join(lines).encode("utf-8"))
    else:
        raise ValueError("Format de CV non pris en charge")
    if model is not None:
        try:
            model_suggestions(model,source,offer,ocr_text,log)
        except Exception:
            logging.getLogger(__name__).warning("Propositions du modèle indisponibles.")
            notes.append("Propositions du modèle indisponibles ; le traitement local a été utilisé.")
    count=sum(item["applied"] for item in log)
    summary=(f"{count} passage(s) adapté(s) dans le CV original." if count else "CV original conservé.")
    changes=notes+[f"{x['zone']} — {'Appliqué' if x['applied'] else 'Suggestion'} : « {x['before']} » → « {x['after']} »" for x in log]
    if not changes:
        changes.append("Aucune reformulation pertinente et vérifiable pour cette offre.")
    files={ext[1:]:str(target)}
    if ext==".docx" and target.with_suffix(".pdf").exists():
        files["pdf"]=str(target.with_suffix(".pdf"))
    return {"generator":"source_cv","summary":summary,"changes":changes,"edits":log,"filename":target.stem},files
