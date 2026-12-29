"""Extraction de compétences à partir du référentiel ``resources/skills_taxonomy.json``.

Chaque compétence canonique possède des alias FR/EN. La détection repose sur des
expressions régulières à frontières de mots adaptées aux noms techniques
(``C++``, ``Node.js``, ``CI/CD``…). Les compétences induites (``implies``) sont
utilisées par le matching : un candidat maîtrisant Django maîtrise Python.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

TAXONOMY_PATH = Path(__file__).parent / "resources" / "skills_taxonomy.json"

# Frontières : on refuse lettres/chiffres et +, # (pour ne pas couper « C++ » ou « C# »)
_LEFT = r"(?<![\w+#/.])"
_RIGHT = r"(?![\w+#]|\.[a-zA-Z])"


def normalize(text: str) -> str:
    """Minuscule + suppression des accents (pour comparaisons robustes)."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.lower().strip()


@dataclass
class SkillEntry:
    name: str
    kind: str  # technical | soft | language
    category: str
    patterns: list[re.Pattern] = field(default_factory=list)
    implies: list[str] = field(default_factory=list)


class SkillTaxonomy:
    def __init__(self, path: Path = TAXONOMY_PATH):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.entries: dict[str, SkillEntry] = {}
        for name, meta in data["technical"].items():
            self._add(name, "technical", meta.get("category", "Technique"), meta)
        for name, meta in data["soft"].items():
            self._add(name, "soft", "Savoir-être", meta)
        for name, meta in data["languages"].items():
            self._add(name, "language", "Langues", meta)
        self._lower_index = {normalize(n): n for n in self.entries}
        for entry in self.entries.values():
            for alias in data.get(self._section(entry.kind), {}).get(entry.name, {}).get("aliases", []):
                self._lower_index.setdefault(normalize(alias), entry.name)

    @staticmethod
    def _section(kind: str) -> str:
        return {"technical": "technical", "soft": "soft", "language": "languages"}[kind]

    def _add(self, name: str, kind: str, category: str, meta: dict) -> None:
        case_sensitive = bool(meta.get("case_sensitive"))
        terms = list(meta.get("aliases", []))
        if not meta.get("no_name_match"):
            terms.insert(0, name)
        patterns = []
        for term in dict.fromkeys(terms):
            escaped = re.escape(term).replace(r"\ ", r"[\s\-]+")
            flags = 0 if case_sensitive else re.IGNORECASE
            patterns.append(re.compile(_LEFT + escaped + _RIGHT, flags))
        self.entries[name] = SkillEntry(name, kind, category, patterns, list(meta.get("implies", [])))

    # ------------------------------------------------------------------
    def canonical(self, skill: str) -> str | None:
        """Retourne le nom canonique d'une compétence saisie librement."""
        return self._lower_index.get(normalize(skill))

    def kind_of(self, skill: str) -> str | None:
        entry = self.entries.get(skill) or self.entries.get(self.canonical(skill) or "")
        return entry.kind if entry else None

    def category_of(self, skill: str) -> str:
        entry = self.entries.get(skill)
        return entry.category if entry else "Autre"

    def expand(self, skills: list[str]) -> set[str]:
        """Ajoute récursivement les compétences induites."""
        result: set[str] = set()
        stack = list(skills)
        while stack:
            s = stack.pop()
            if s in result:
                continue
            result.add(s)
            entry = self.entries.get(s)
            if entry:
                stack.extend(entry.implies)
        return result

    def extract(self, text: str, kinds: tuple[str, ...] = ("technical", "soft")) -> dict[str, int]:
        """Retourne {compétence canonique: nombre d'occurrences}."""
        if not text:
            return {}
        found: dict[str, int] = {}
        for entry in self.entries.values():
            if entry.kind not in kinds:
                continue
            # occurrences = segments disjoints : deux alias imbriqués (« multi-agents » dans
            # « systèmes multi-agents ») ne comptent qu'une fois
            spans = sorted((m.start(), m.end()) for p in entry.patterns for m in p.finditer(text))
            count, last_end = 0, -1
            for start, end in spans:
                if start >= last_end:
                    count += 1
                last_end = max(last_end, end)
            if count:
                found[entry.name] = count
        return found

    def extract_list(self, text: str, kind: str = "technical") -> list[str]:
        counts = self.extract(text, (kind,))
        return sorted(counts, key=lambda k: (-counts[k], k))

    def is_known(self, skill: str) -> bool:
        return skill in self.entries or self.canonical(skill) is not None


@lru_cache(maxsize=1)
def get_taxonomy() -> SkillTaxonomy:
    return SkillTaxonomy()
