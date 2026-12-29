"""Utilitaires NLP partagés : détection de langue, chargement spaCy, nettoyage."""
from __future__ import annotations

import logging
import re
from functools import lru_cache

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

_FR_STOP = {
    "le", "la", "les", "des", "et", "de", "du", "une", "un", "pour", "avec", "dans", "sur", "est",
    "nous", "vous", "vos", "nos", "au", "aux", "en", "par", "ou", "qui", "que", "votre", "notre", "être",
    "expérience", "compétences", "poste", "formation", "été", "sont", "chez",
}
_EN_STOP = {
    "the", "and", "of", "to", "in", "for", "with", "on", "is", "are", "you", "we", "our", "your", "a",
    "an", "as", "at", "be", "will", "experience", "skills", "work", "team", "from", "this", "that",
}


def detect_language(text: str) -> str:
    """Détection FR/EN par fréquence de mots outils (robuste et sans dépendance)."""
    words = re.findall(r"[a-zA-Zàâçéèêëîïôûùüÿœ']+", (text or "").lower())
    if not words:
        return "fr"
    fr = sum(w in _FR_STOP for w in words)
    en = sum(w in _EN_STOP for w in words)
    return "en" if en > fr * 1.15 else "fr"


@lru_cache(maxsize=4)
def load_spacy(lang: str):
    """Charge le modèle spaCy configuré pour la langue (None si indisponible)."""
    import spacy

    from smartjob_config import get_settings

    settings = get_settings()
    name = settings.spacy_model_en if lang == "en" else settings.spacy_model_fr
    try:
        return spacy.load(name, disable=["lemmatizer"] if lang == "en" else [])
    except OSError:
        logger.warning("Modèle spaCy %s introuvable : NER désactivée (python -m spacy download %s)", name, name)
        return None


def html_to_text(html: str) -> str:
    """Convertit une description HTML d'offre en texte lisible avec puces."""
    if not html:
        return ""
    if "<" not in html:
        return html.strip()
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()
    for li in soup.find_all("li"):
        li.insert_before("\n• ")
    for br in soup.find_all(["br", "p", "div", "h1", "h2", "h3", "h4", "ul", "ol"]):
        br.insert_after("\n")
    text = soup.get_text()
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def clean_whitespace(text: str) -> str:
    text = text.replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
