"""Analyse des dates et périodes rencontrées dans les CV et les offres (FR/EN)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

MONTHS = {
    "janvier": 1, "janv": 1, "jan": 1, "january": 1,
    "février": 2, "fevrier": 2, "févr": 2, "fevr": 2, "fév": 2, "fev": 2, "feb": 2, "february": 2,
    "mars": 3, "mar": 3, "march": 3,
    "avril": 4, "avr": 4, "apr": 4, "april": 4,
    "mai": 5, "may": 5,
    "juin": 6, "jun": 6, "june": 6,
    "juillet": 7, "juil": 7, "jul": 7, "july": 7,
    "août": 8, "aout": 8, "aug": 8, "august": 8,
    "septembre": 9, "sept": 9, "sep": 9, "september": 9,
    "octobre": 10, "oct": 10, "october": 10,
    "novembre": 11, "nov": 11, "november": 11,
    "décembre": 12, "decembre": 12, "déc": 12, "dec": 12, "december": 12,
}
PRESENT_WORDS = r"(?:présent|present|aujourd'hui|aujourd’hui|ce jour|actuel(?:lement)?|en cours|now|current(?:ly)?|today)"
_MONTH_RE = "|".join(sorted((re.escape(m) for m in MONTHS), key=len, reverse=True))
DATE_TOKEN = rf"(?:(?:{_MONTH_RE})\.?\s+\d{{4}}|\d{{1,2}}\s*[/.\-]\s*\d{{4}}|\d{{4}})"
RANGE_RE = re.compile(
    rf"(?P<start>{DATE_TOKEN})\s*(?:-|–|—|à|au|a|to|until|jusqu'?(?:à|en)|>|→)\s*(?P<end>{DATE_TOKEN}|{PRESENT_WORDS})",
    re.IGNORECASE,
)
SINCE_RE = re.compile(rf"(?:depuis|since)\s+(?P<start>{DATE_TOKEN})", re.IGNORECASE)
SINGLE_YEAR_RE = re.compile(r"(?<!\d)(19[7-9]\d|20[0-4]\d)(?!\d)")


@dataclass
class Period:
    start: date | None
    end: date | None
    current: bool
    raw: str

    @property
    def months(self) -> int:
        if not self.start:
            return 0
        end = self.end or date.today()
        return max(0, (end.year - self.start.year) * 12 + end.month - self.start.month + 1)

    def to_dict(self) -> dict:
        return {
            "start": self.start.isoformat() if self.start else None,
            "end": None if self.current else (self.end.isoformat() if self.end else None),
            "current": self.current,
            "duration_months": self.months,
            "raw": self.raw,
        }


def parse_date_token(token: str, is_end: bool = False) -> date | None:
    token = token.strip().lower().rstrip(".")
    m = re.match(r"(\d{1,2})\s*[/.\-]\s*(\d{4})", token)
    if m:
        month, year = int(m.group(1)), int(m.group(2))
        if 1 <= month <= 12:
            return date(year, month, 1)
        return None
    m = re.match(rf"({_MONTH_RE})\.?\s+(\d{{4}})", token)
    if m:
        return date(int(m.group(2)), MONTHS[m.group(1)], 1)
    m = re.match(r"(\d{4})", token)
    if m:
        return date(int(m.group(1)), 12 if is_end else 1, 1)
    return None


def find_period(text: str) -> Period | None:
    m = RANGE_RE.search(text)
    if m:
        start = parse_date_token(m.group("start"))
        end_raw = m.group("end")
        current = bool(re.fullmatch(PRESENT_WORDS, end_raw.strip(), re.IGNORECASE))
        end = None if current else parse_date_token(end_raw, is_end=True)
        if start and end and end < start:
            start, end = end, start
        return Period(start, end, current, m.group(0))
    m = SINCE_RE.search(text)
    if m:
        return Period(parse_date_token(m.group("start")), None, True, m.group(0))
    return None


def has_period(text: str) -> bool:
    return bool(RANGE_RE.search(text) or SINCE_RE.search(text))


def merge_months(periods: list[Period]) -> int:
    """Durée totale en mois en fusionnant les chevauchements."""
    intervals = []
    for p in periods:
        if p.start:
            end = p.end or date.today()
            intervals.append((p.start.year * 12 + p.start.month, end.year * 12 + end.month))
    intervals.sort()
    total, cur_s, cur_e = 0, None, None
    for s, e in intervals:
        if cur_s is None:
            cur_s, cur_e = s, e
        elif s <= cur_e + 1:
            cur_e = max(cur_e, e)
        else:
            total += cur_e - cur_s + 1
            cur_s, cur_e = s, e
    if cur_s is not None:
        total += cur_e - cur_s + 1
    return total
