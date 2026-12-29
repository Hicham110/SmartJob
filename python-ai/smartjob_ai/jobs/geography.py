"""Priorité géographique, sans déduire l'éligibilité du mot Remote seul."""
import re

from ..skills import normalize

MOROCCO = r"\b(?:morocco|maroc|casablanca|rabat|tanger|tangier|marrakech|agadir|fes|oujda|kenitra|mohammedia)\b"
GLOBAL = r"\b(?:worldwide|anywhere in the world|all countries|monde entier)\b"
PRIORITIES = {"maroc": 0, "remote_maroc": 1, "unknown": 2, "other": 3}


def geographic_fit(offer):
    location = normalize(" ".join(value for value in (offer.location, offer.city, offer.country) if value))
    if offer.remote:
        # Les mentions géographiques multiples ne garantissent pas une éligibilité mondiale.
        if re.search(GLOBAL, location) or re.search(MOROCCO, location):
            return "remote_maroc"
        return "unknown" if not location or location in {"remote", "teletravail", "emea", "africa", "afrique"} else "other"
    if re.search(MOROCCO, location):
        return "maroc"
    return "other" if location else "unknown"
