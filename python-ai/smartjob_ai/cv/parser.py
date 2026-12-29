"""Analyse structurée d'un CV : texte brut → profil candidat JSON.

Pipeline :
1. détection de langue (FR/EN) ;
2. extraction des coordonnées (regex) et du nom (NER spaCy + heuristiques) ;
3. segmentation en sections à partir d'un lexique de titres FR/EN ;
4. découpage des expériences / formations en entrées (périodes, intitulé, organisation) ;
5. extraction des compétences techniques et comportementales (référentiel) ;
6. langues, certifications, projets, centres d'intérêt ;
7. indicateurs dérivés : expérience totale, niveau d'études, séniorité.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from ..dates import Period, find_period, has_period, merge_months
from ..nlp import detect_language, load_spacy
from ..skills import get_taxonomy, normalize

logger = logging.getLogger(__name__)

SECTION_HEADINGS: dict[str, list[str]] = {
    "summary": ["profil", "profil professionnel", "résumé", "resume", "à propos", "a propos", "about", "about me",
                "summary", "professional summary", "objectif", "objectif professionnel", "profile", "présentation"],
    "experience": ["expérience", "expériences", "expérience professionnelle", "expériences professionnelles",
                   "parcours professionnel", "work experience", "experience", "professional experience",
                   "employment history", "employment", "stages", "stages et expériences", "expériences et stages"],
    "education": ["formation", "formations", "éducation", "education", "diplômes", "diplomes", "cursus",
                  "parcours académique", "academic background", "études", "formation académique", "diplômes et formations"],
    "skills": ["compétences", "competences", "compétences techniques", "skills", "technical skills", "savoir-faire",
               "outils", "technologies", "hard skills", "compétences informatiques", "stack technique",
               "compétences clés", "key skills", "outils et technologies", "informatique"],
    "soft_skills": ["savoir-être", "savoir être", "soft skills", "qualités", "qualités personnelles",
                    "compétences comportementales", "atouts"],
    "projects": ["projets", "projet", "projets académiques", "projects", "réalisations", "projets personnels",
                 "projets universitaires", "academic projects", "personal projects", "projets réalisés"],
    "languages": ["langues", "languages", "langues étrangères", "compétences linguistiques"],
    "certifications": ["certifications", "certificats", "certification", "licenses & certifications",
                       "licences et certifications", "mooc", "certifications et formations"],
    "interests": ["centres d'intérêt", "centres d’intérêt", "centre d'intérêt", "loisirs", "intérêts", "hobbies",
                  "interests", "activités extra-professionnelles", "activités", "vie associative", "engagements"],
    "contact": ["contact", "coordonnées", "informations personnelles", "personal information"],
}
_HEADING_INDEX = {normalize(h): sec for sec, hs in SECTION_HEADINGS.items() for h in hs}

TITLE_KEYWORDS = [
    "ingénieur", "ingenieur", "engineer", "développeur", "developpeur", "developer", "data scientist", "data analyst",
    "data engineer", "analyste", "analyst", "stagiaire", "stage", "intern", "internship", "alternant", "alternance",
    "apprenti", "consultant", "chef de projet", "project manager", "manager", "responsable", "assistant", "technicien",
    "chercheur", "researcher", "research", "lead", "architecte", "architect", "scientist", "doctorant", "phd student",
    "professeur", "enseignant", "teacher", "tech lead", "product owner", "scrum master", "devops", "administrateur",
    "freelance", "fondateur", "founder", "directeur", "director", "chargé", "chargée", "coordinateur", "auxiliaire",
    "vendeur", "conseiller", "moniteur", "tuteur", "tutor", "mlops", "full stack", "fullstack", "backend", "frontend",
]
DEGREE_PATTERNS: list[tuple[str, int, str]] = [
    (r"\b(doctorat|ph\.?\s?d|thèse|these)\b", 8, "Doctorat"),
    (r"\b(master|msc|m\.sc|mastère|mastere|mba|m2|m1|diplôme d'ingénieur|diplome d'ingenieur|cycle ingénieur|"
     r"cycle ingenieur|école d'ingénieur|ecole d'ingenieur|engineering degree|ingénieur)\b", 5, "Master / Ingénieur"),
    (r"\b(licence|bachelor|bsc|b\.sc|but|l3|bachelor's)\b", 3, "Licence / Bachelor"),
    (r"\b(bts|dut|deug|deust|classes? préparatoires?|cpge|prépa)\b", 2, "Bac+2"),
    (r"\b(baccalauréat|baccalaureat|bac|high school|lycée)\b", 0, "Baccalauréat"),
]
INSTITUTION_WORDS = ["université", "universite", "university", "école", "ecole", "school", "institut", "institute",
                     "iut", "lycée", "lycee", "faculté", "faculte", "college", "polytech", "insa", "ens", "sorbonne",
                     "academy", "académie", "campus", "upmc", "epita", "epitech", "esiea", "ece", "esilv", "centrale",
                     "mines", "telecom", "télécom", "sciences po", "hec", "essec", "isep", "efrei", "cnam", "ensimag"]
LANGUAGE_LEVELS = [
    (r"\b(maternelle|natif|native|langue maternelle|mother tongue)\b", "Langue maternelle"),
    (r"\b(bilingue|bilingual|c2)\b", "Bilingue (C2)"),
    (r"\b(courant|fluent|c1|toeic\s*9\d\d|ielts\s*[78])\b", "Courant (C1)"),
    (r"\b(professionnel|professional|avancé|advanced|b2|toeic\s*[78]\d\d)\b", "Avancé (B2)"),
    (r"\b(intermédiaire|intermediaire|intermediate|b1)\b", "Intermédiaire (B1)"),
    (r"\b(notions|débutant|debutant|beginner|basic|scolaire|a1|a2|élémentaire)\b", "Notions (A1-A2)"),
]
EMAIL_RE = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
PHONE_RE = re.compile(r"(?:(?:\+|00)\d{1,3}[\s.\-]?)?(?:\(0\)\s?)?(?:\d[\s.\-]?){8,11}\d")
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?[\w\-]+(?:\.[\w\-]+)+(?:/[\w\-./?%&=#]*)?", re.IGNORECASE)
# Puces typographiques + artefacts fréquents de l'OCR (« • » lu « + », « ¢ », « e »…)
BULLET_RE = re.compile(r"^\s*(?:[•●▪■◦○\-–—*►✓✔→·+¢©®»«]|\d+[.)]|[eo](?=\s+[A-ZÉÈÀ]))\s*")
LOCATION_RE = re.compile(
    r"\b(\d{5})?\s*(Paris|Lyon|Marseille|Toulouse|Nice|Nantes|Strasbourg|Montpellier|Bordeaux|Lille|Rennes|Reims|"
    r"Grenoble|Rouen|Nancy|Metz|Tours|Angers|Dijon|Brest|Le Mans|Clermont-Ferrand|Amiens|Limoges|Annecy|Orléans|"
    r"Caen|Mulhouse|Perpignan|Besançon|Poitiers|Pau|La Rochelle|Avignon|Saclay|Versailles|Nanterre|Créteil|"
    r"Boulogne-Billancourt|Saint-Denis|Montreuil|Évry|Cergy|Bruxelles|Genève|Lausanne|Montréal|Luxembourg|"
    r"Casablanca|Rabat|Tunis|Alger|Dakar|Abidjan|London|Berlin|Madrid|Barcelona|Amsterdam)\b"
    r"(?:\s*[,(]\s*(France|Belgique|Suisse|Canada|Maroc|Tunisie|Algérie|Sénégal|Côte d'Ivoire|UK|Germany|Spain)\)?)?",
)


@dataclass
class Section:
    name: str
    heading: str
    lines: list[str] = field(default_factory=list)


class CVParser:
    def __init__(self) -> None:
        self.taxonomy = get_taxonomy()

    # ------------------------------------------------------------------ API
    def parse(self, text: str) -> dict:
        lines = [l.rstrip() for l in text.splitlines()]
        language = detect_language(text)
        sections, header_lines = self._split_sections(lines)
        personal = self._personal_info(text, header_lines, language)
        experiences = self._parse_experiences(sections.get("experience"))
        education = self._parse_education(sections.get("education"))
        projects = self._parse_projects(sections.get("projects"))
        languages = self._parse_languages(sections.get("languages"), text)
        certifications = self._simple_list(sections.get("certifications"))
        interests = self._simple_list(sections.get("interests"), split_commas=True)
        summary = " ".join(l.strip() for l in (sections["summary"].lines if "summary" in sections else []) if l.strip())
        technical, soft, declared = self._skills(text, sections)
        exp_periods = [Period(*self._period_tuple(e)) for e in experiences if e.get("start")]
        total_months = merge_months(exp_periods)
        edu_level = max((e.get("level", -1) for e in education), default=-1)
        profile = {
            "personal": personal,
            "headline": personal.pop("headline", None),
            "summary": summary or None,
            "skills": {
                "technical": technical,
                "soft": soft,
                "declared_other": declared,
            },
            "experiences": experiences,
            "education": education,
            "projects": projects,
            "languages": languages,
            "certifications": certifications,
            "interests": interests,
            "derived": {
                "language": language,
                "total_experience_months": total_months,
                "total_experience_years": round(total_months / 12, 1),
                "education_level": edu_level if edu_level >= 0 else None,
                "education_label": self._level_label(edu_level),
                "seniority": self._seniority(total_months, experiences),
                "sections_found": sorted(sections),
            },
        }
        profile["derived"]["completeness"] = self._completeness(profile)
        return profile

    # -------------------------------------------------------- segmentation
    @staticmethod
    def _heading_of(line: str) -> str | None:
        raw = BULLET_RE.sub("", line).strip().strip(":：|").strip()
        if not raw or len(raw) > 60 or len(raw.split()) > 6:
            return None
        key = normalize(raw).rstrip(" :")
        key = re.sub(r"\s+", " ", key)
        if key in _HEADING_INDEX:
            return _HEADING_INDEX[key]
        # Titres du type « EXPÉRIENCES PROFESSIONNELLES & STAGES »
        for h, sec in _HEADING_INDEX.items():
            if len(h) >= 6 and key.startswith(h) and (raw.isupper() or len(key) <= len(h) + 15):
                return sec
        return None

    def _split_sections(self, lines: list[str]) -> tuple[dict[str, Section], list[str]]:
        sections: dict[str, Section] = {}
        current: Section | None = None
        header: list[str] = []
        for line in lines:
            sec = self._heading_of(line)
            if sec:
                current = sections.get(sec) or Section(sec, line.strip())
                sections[sec] = current
                continue
            if current is None:
                header.append(line)
            else:
                current.lines.append(line)
        return sections, header

    # ------------------------------------------------------------ contacts
    def _personal_info(self, text: str, header_lines: list[str], language: str) -> dict:
        info: dict = {"full_name": None, "email": None, "phone": None, "location": None,
                      "linkedin": None, "github": None, "website": None, "headline": None}
        emails = EMAIL_RE.findall(text)
        info["email"] = emails[0] if emails else None
        for m in PHONE_RE.finditer(text):
            digits = re.sub(r"\D", "", m.group(0))
            if 9 <= len(digits) <= 13 and not re.fullmatch(r"(19|20)\d{2}(19|20)\d{2}", digits):
                info["phone"] = m.group(0).strip()
                break
        for m in URL_RE.finditer(text):
            url = m.group(0)
            low = url.lower()
            if "@" in text[max(0, m.start() - 1):m.start()]:
                continue
            if "linkedin.com" in low and not info["linkedin"]:
                info["linkedin"] = url
            elif "github.com" in low and not info["github"]:
                info["github"] = url
            elif (low.startswith("http") or low.startswith("www.")) and not info["website"] \
                    and "linkedin" not in low and "github" not in low:
                info["website"] = url
        loc = LOCATION_RE.search("\n".join(header_lines[:15]) or text[:600]) or LOCATION_RE.search(text[:1500])
        if loc:
            info["location"] = loc.group(0).strip(" ,()")
        candidates = [l.strip() for l in (header_lines or text.splitlines()[:8]) if l.strip()][:8]
        info["full_name"] = self._guess_name(candidates, language)
        info["headline"] = self._guess_headline(candidates, info["full_name"])
        return info

    def _guess_name(self, lines: list[str], language: str) -> str | None:
        def is_contact(l: str) -> bool:
            return bool(EMAIL_RE.search(l) or PHONE_RE.search(l) or "http" in l.lower() or "www." in l.lower())

        clean = [BULLET_RE.sub("", l).split("|")[0].strip() for l in lines if not is_contact(l)]
        nlp = load_spacy(language)
        if nlp is not None:
            for l in clean[:4]:
                doc = nlp(l.title() if l.isupper() else l)
                for ent in doc.ents:
                    if ent.label_ in ("PER", "PERSON") and 2 <= len(ent.text.split()) <= 4:
                        return self._format_name(ent.text)
        for l in clean[:4]:
            words = l.split()
            if 2 <= len(words) <= 4 and not any(ch.isdigit() for ch in l) and \
                    all(w[0].isupper() for w in words if w[0].isalpha()) and \
                    not any(k in normalize(l) for k in TITLE_KEYWORDS) and not self._heading_of(l):
                return self._format_name(l)
        return None

    @staticmethod
    def _format_name(name: str) -> str:
        parts = []
        for w in name.split():
            parts.append(w if not w.isupper() or len(w) <= 2 else w.capitalize() if len(name.split()) > 1 and w == name.split()[0] else w)
        return " ".join(parts).strip()

    @staticmethod
    def _guess_headline(lines: list[str], name: str | None) -> str | None:
        for l in lines[:6]:
            s = BULLET_RE.sub("", l).strip()
            if not s or (name and normalize(name) in normalize(s)) or EMAIL_RE.search(s) or PHONE_RE.search(s):
                continue
            if len(s.split()) <= 14 and any(k in normalize(s) for k in TITLE_KEYWORDS):
                return s.strip(" |-–")
        return None

    # --------------------------------------------------------- expériences
    @staticmethod
    def _chunk_entries(lines: list[str]) -> list[list[str]]:
        """Regroupe les lignes en entrées : une entrée commence par une ligne d'en-tête
        (non-puce) portant une période, ou précédant directement une ligne datée."""
        content = [l for l in lines]
        n = len(content)
        starts: list[int] = []
        for i, line in enumerate(content):
            s = line.strip()
            if not s or BULLET_RE.match(line):
                continue
            if has_period(s):
                # l'en-tête peut commencer 1 ou 2 lignes plus haut (intitulé puis dates)
                j = i
                k = i - 1
                taken = 0
                blanks = 0
                while k >= 0 and taken < 2:
                    prev = content[k].strip()
                    if not prev:
                        blanks += 1
                        if blanks > 1:
                            break
                        k -= 1
                        continue
                    if (starts and k <= starts[-1]) or BULLET_RE.match(content[k]) or has_period(prev):
                        break
                    max_words = 18 if taken == 0 else 10
                    if len(prev.split()) > max_words or prev.endswith((".", ";")):
                        break
                    j = k
                    taken += 1
                    k -= 1
                if not starts or j > starts[-1]:
                    starts.append(j)
        if not starts:
            blocks, cur = [], []
            for l in content:
                if not l.strip():
                    if cur:
                        blocks.append(cur)
                        cur = []
                else:
                    cur.append(l)
            if cur:
                blocks.append(cur)
            return blocks
        first_line = next((i for i, l in enumerate(content) if l.strip()), 0)
        if starts[0] > first_line and not any(BULLET_RE.match(l) for l in content[first_line:starts[0]]):
            starts[0] = first_line  # lignes d'en-tête orphelines avant la première date
        chunks = []
        for idx, s in enumerate(starts):
            e = starts[idx + 1] if idx + 1 < len(starts) else n
            chunk = [l for l in content[s:e] if l.strip()]
            if chunk:
                chunks.append(chunk)
        return chunks

    def _split_title_org(self, header: str) -> tuple[str | None, str | None]:
        header = header.strip(" |-–—,")
        for sep in (" chez ", " at ", " @ ", " — ", " – ", " - ", " | ", ", ", " / "):
            if sep in header:
                left, right = header.split(sep, 1)
                left, right = left.strip(" ,|"), right.strip(" ,|")
                if not left or not right:
                    continue
                lt = any(k in normalize(left) for k in TITLE_KEYWORDS)
                rt = any(k in normalize(right) for k in TITLE_KEYWORDS)
                if rt and not lt:
                    return right, left
                return left, right
        return header or None, None

    def _parse_experiences(self, section: Section | None) -> list[dict]:
        if not section:
            return []
        entries = []
        for chunk in self._chunk_entries(section.lines):
            header_lines, bullets = [], []
            period: Period | None = None
            location = None
            for line in chunk:
                s = line.strip()
                p = find_period(s)
                if p and period is None:
                    period = p
                    rest = s.replace(p.raw, " ").strip(" |-–—,()")
                    rest = re.sub(r"\s{2,}", " ", rest)
                    loc_only = LOCATION_RE.fullmatch(rest) if rest else None
                    if loc_only:
                        location = rest
                        continue
                    if rest and not BULLET_RE.match(line) and len(header_lines) < 3:
                        header_lines.append(rest)
                    continue
                if BULLET_RE.match(line) or len(header_lines) >= 2:
                    bullets.append(BULLET_RE.sub("", s))
                else:
                    header_lines.append(s)
            title, org = None, None
            if header_lines:
                title, org = self._split_title_org(header_lines[0])
                if len(header_lines) > 1:
                    second = header_lines[1]
                    loc = LOCATION_RE.search(second)
                    if org is None:
                        t2, o2 = self._split_title_org(second)
                        org = o2 or t2
                        if loc and org and loc.group(0) in org:
                            org = org.replace(loc.group(0), "").strip(" ,|-–")
                    else:
                        bullets.insert(0, second) if not loc else None
                    if loc:
                        location = loc.group(0).strip(" ,()")
            if org:
                loc = LOCATION_RE.search(org)
                if loc and not location:
                    location = loc.group(0).strip(" ,()")
                    org = (org.replace(loc.group(0), "").strip(" ,|-–()") or org)
            description = " ".join(bullets)
            blob = " ".join(header_lines + bullets)
            low_blob = normalize(" ".join(header_lines) or blob)
            if re.search(r"\b(alternan\w*|apprenti\w*|work[- ]study|apprenticeship)", low_blob):
                exp_type = "work-study"
            elif re.search(r"\b(stage|stagiaire|intern|internship)\b", low_blob):
                exp_type = "internship"
            else:
                exp_type = "job"
            entry = {
                "title": title,
                "organization": org,
                "location": location,
                "start": period.start.isoformat() if period and period.start else None,
                "end": (None if period.current else period.end.isoformat() if period.end else None) if period else None,
                "current": bool(period and period.current),
                "duration_months": period.months if period else 0,
                "period_raw": period.raw if period else None,
                "type": exp_type,
                "bullets": [b for b in bullets if b],
                "description": description,
                "skills": self.taxonomy.extract_list(blob, "technical"),
            }
            if entry["title"] or entry["bullets"]:
                entries.append(entry)
        return entries

    @staticmethod
    def _period_tuple(e: dict):
        from datetime import date as _d

        start = _d.fromisoformat(e["start"]) if e.get("start") else None
        end = _d.fromisoformat(e["end"]) if e.get("end") else None
        return start, end, e.get("current", False), e.get("period_raw") or ""

    # ------------------------------------------------------------ formation
    @staticmethod
    def _degree_level(text: str) -> tuple[int, str] | None:
        low = normalize(text)
        for pattern, level, label in DEGREE_PATTERNS:
            if re.search(normalize(pattern), low):
                return level, label
        return None

    def _parse_education(self, section: Section | None) -> list[dict]:
        if not section:
            return []
        results = []
        for chunk in self._chunk_entries(section.lines):
            blob = " ".join(l.strip() for l in chunk)
            period = find_period(blob)
            year_only = None
            if not period:
                years = re.findall(r"(?<!\d)(19[89]\d|20[0-4]\d)(?!\d)", blob)
                year_only = years[-1] if years else None
            lines = [BULLET_RE.sub("", l).strip() for l in chunk]
            if period:
                lines = [l.replace(period.raw, "").strip(" |-–—,()") for l in lines]
            lines = [l for l in lines if l]
            degree, institution, details = None, None, []
            for l in lines:
                low = normalize(l)
                if institution is None and any(re.search(rf"\b{re.escape(w)}\b", low) for w in INSTITUTION_WORDS):
                    if degree is None and self._degree_level(l) and (" - " in l or " — " in l or " – " in l or "," in l):
                        parts = re.split(r"\s[-—–]\s|,\s", l, maxsplit=1)
                        if self._degree_level(parts[0]):
                            degree, institution = parts[0].strip(), parts[1].strip()
                            continue
                    institution = l
                elif degree is None and self._degree_level(l):
                    degree = l
                else:
                    details.append(l)
            if degree is None and lines:
                degree = lines[0]
                details = [d for d in details if d != degree]
            lvl = self._degree_level(degree or blob)
            from datetime import date as _date

            in_progress = bool(period and (period.current or (period.end and period.end > _date.today())))
            results.append({
                "degree": degree,
                "institution": institution,
                "start": period.start.isoformat() if period and period.start else None,
                "end": (period.end.isoformat() if period and period.end else None) if period else
                       (f"{year_only}-06-01" if year_only else None),
                "current": in_progress,
                "level": lvl[0] if lvl else None,
                "level_label": lvl[1] if lvl else None,
                "details": details,
                "skills": self.taxonomy.extract_list(blob, "technical"),
            })
        return [r for r in results if r["degree"] or r["institution"]]

    @staticmethod
    def _level_label(level: int) -> str | None:
        return {8: "Bac+8 (Doctorat)", 5: "Bac+5 (Master/Ingénieur)", 3: "Bac+3 (Licence/Bachelor)",
                2: "Bac+2", 0: "Baccalauréat"}.get(level)

    # -------------------------------------------------------------- projets
    def _parse_projects(self, section: Section | None) -> list[dict]:
        """Un projet commence par une ligne « Nom : description » ou par une ligne courte
        non terminée par un point ; les puces suivantes complètent sa description."""
        if not section:
            return []
        projects: list[dict] = []
        current: dict | None = None
        for line in section.lines:
            s = line.strip()
            if not s:
                continue
            is_bullet = bool(BULLET_RE.match(line))
            text = BULLET_RE.sub("", s)
            head = re.split(r"\s[:—–]\s|\s-\s|:\s", text, maxsplit=1)
            named = len(head) == 2 and 1 <= len(head[0].split()) <= 8 and head[0][:1].isupper()
            short_title = not is_bullet and len(text.split()) <= 8 and not text.endswith(".")
            if (named and (not is_bullet or current is None)) or short_title or current is None:
                if current:
                    projects.append(current)
                name, desc = (head[0].strip(), head[1].strip()) if named else (text, "")
                period = find_period(name)
                if period:
                    name = name.replace(period.raw, "").strip(" ()|-–,")
                current = {"name": name, "description": desc, "period": period.raw if period else None}
            else:
                current["description"] = (current["description"] + " " + text).strip()
        if current:
            projects.append(current)
        for p in projects:
            p["technologies"] = self.taxonomy.extract_list(p["name"] + " " + p["description"], "technical")
        return [p for p in projects if p["name"]]

    # -------------------------------------------------------------- langues
    def _parse_languages(self, section: Section | None, full_text: str) -> list[dict]:
        source_lines = section.lines if section else []
        results: dict[str, str | None] = {}
        source = "\n".join(source_lines)
        for chunk in re.split(r"[\n,;|•]", source):
            found = self.taxonomy.extract(chunk, ("language",))
            for lang in found:
                level = None
                for pattern, label in LANGUAGE_LEVELS:
                    if re.search(pattern, chunk, re.IGNORECASE):
                        level = label
                        break
                if lang not in results or (results[lang] is None and level):
                    results[lang] = level
        if not results:  # pas de section : recherche de motifs « Anglais : courant »
            for m in re.finditer(r"(\w+)\s*[:(\-]\s*(maternelle|natif|native|courant|fluent|bilingue|bilingual|"
                                 r"intermédiaire|intermediate|notions|[ABC][12])", full_text, re.IGNORECASE):
                lang = self.taxonomy.canonical(m.group(1))
                if lang and self.taxonomy.kind_of(lang) == "language":
                    level = next((lab for pat, lab in LANGUAGE_LEVELS if re.search(pat, m.group(2), re.I)), None)
                    results[lang] = level
        return [{"language": k, "level": v} for k, v in results.items()]

    # ---------------------------------------------------------- compétences
    def _skills(self, text: str, sections: dict[str, Section]) -> tuple[list[dict], list[str], list[str]]:
        counts = self.taxonomy.extract(text, ("technical",))
        skills_text = "\n".join(sections["skills"].lines) if "skills" in sections else ""
        declared_in_skills = set(self.taxonomy.extract(skills_text, ("technical",)))
        technical = [
            {
                "name": name,
                "category": self.taxonomy.category_of(name),
                "mentions": cnt,
                "declared": name in declared_in_skills,
            }
            for name, cnt in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        soft_text = text
        soft = sorted(self.taxonomy.extract(soft_text, ("soft",)))
        # Compétences listées dans la section mais absentes du référentiel
        declared_other: list[str] = []
        known_norm = {normalize(t["name"]) for t in technical}
        for line in skills_text.splitlines():
            line = BULLET_RE.sub("", line.strip())
            if ":" in line:
                line = line.split(":", 1)[1]
            for item in re.split(r"[,;/|•·]", line):
                item = item.strip(" .()")
                if 2 <= len(item) <= 35 and len(item.split()) <= 4 and not self.taxonomy.is_known(item) \
                        and normalize(item) not in known_norm and not re.fullmatch(r"[\d\s%+]+", item):
                    declared_other.append(item)
        return technical, soft, list(dict.fromkeys(declared_other))[:40]

    @staticmethod
    def _simple_list(section: Section | None, split_commas: bool = False) -> list[str]:
        if not section:
            return []
        items = []
        for line in section.lines:
            s = BULLET_RE.sub("", line.strip())
            if not s:
                continue
            parts = re.split(r"[,;•|]", s) if split_commas else [s]
            items.extend(p.strip() for p in parts if p.strip())
        return items

    @staticmethod
    def _seniority(months: int, experiences: list[dict]) -> str:
        jobs = [e for e in experiences if e.get("type") in ("job", "work-study")]
        job_months = merge_months([Period(*CVParser._period_tuple(e)) for e in jobs if e.get("start")])
        if job_months == 0:
            return "Étudiant / jeune diplômé"
        if job_months < 24:
            return "Junior"
        if job_months < 60:
            return "Confirmé"
        return "Senior"

    @staticmethod
    def _completeness(profile: dict) -> int:
        checks = [
            bool(profile["personal"].get("full_name")), bool(profile["personal"].get("email")),
            bool(profile["personal"].get("phone")), bool(profile["summary"] or profile["headline"]),
            bool(profile["skills"]["technical"]), bool(profile["experiences"] or profile["projects"]),
            bool(profile["education"]), bool(profile["languages"]),
        ]
        return round(100 * sum(checks) / len(checks))


def flat_skills(profile: dict) -> list[str]:
    """Liste des noms de compétences techniques d'un profil (déclarées ou ajoutées par l'utilisateur)."""
    names = [s["name"] if isinstance(s, dict) else s for s in profile.get("skills", {}).get("technical", [])]
    return list(dict.fromkeys(names))


def profile_text(profile: dict) -> str:
    """Représentation textuelle d'un profil pour la similarité (TF-IDF / embeddings)."""
    parts = [profile.get("headline") or "", profile.get("summary") or ""]
    parts += flat_skills(profile)
    parts += profile.get("skills", {}).get("declared_other", [])
    for e in profile.get("experiences", []):
        parts += [e.get("title") or "", e.get("description") or ""]
    for p in profile.get("projects", []):
        parts += [p.get("name") or "", p.get("description") or ""]
    for ed in profile.get("education", []):
        parts += [ed.get("degree") or "", " ".join(ed.get("details", []))]
    parts += profile.get("certifications", [])
    return "\n".join(x for x in parts if x)
