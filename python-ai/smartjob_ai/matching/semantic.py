"""Composante sémantique du matching.

* Si ``sentence-transformers`` est installé et le modèle disponible (téléchargé
  depuis HuggingFace au premier usage), on utilise des embeddings multilingues.
* Sinon, repli automatique sur une similarité TF-IDF en n-grammes de caractères
  (3–5), robuste aux flexions FR/EN (« développeur » / « développement »).

La méthode effectivement employée est exposée dans le détail du score.
"""
from __future__ import annotations

import logging
import threading

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from smartjob_config import get_settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_model = None
_model_error: str | None = None


def _load_model():
    global _model, _model_error
    if _model is not None or _model_error is not None:
        return _model
    with _lock:
        if _model is not None or _model_error is not None:
            return _model
        settings = get_settings()
        if not settings.embeddings_enabled:
            _model_error = "désactivé (EMBEDDINGS_ENABLED=false)"
            return None
        try:
            from sentence_transformers import SentenceTransformer

            _model = SentenceTransformer(settings.embeddings_model)
            logger.info("Modèle d'embeddings chargé : %s", settings.embeddings_model)
        except ImportError:
            _model_error = "sentence-transformers non installé"
        except Exception as exc:  # téléchargement impossible, modèle introuvable…
            _model_error = f"modèle indisponible ({type(exc).__name__}: {str(exc)[:120]})"
        if _model_error:
            logger.info("Embeddings indisponibles : %s → repli TF-IDF caractères", _model_error)
        return _model


def status() -> dict:
    model = _load_model()
    return {
        "embeddings_available": model is not None,
        "model": get_settings().embeddings_model if model is not None else None,
        "fallback_reason": _model_error,
        "method": "embeddings" if model is not None else "tfidf-char",
    }


def similarities(query: str, documents: list[str]) -> tuple[np.ndarray, str]:
    """Similarité calibrée dans [0, 1] entre ``query`` et chaque document."""
    if not documents:
        return np.array([]), "none"
    model = _load_model()
    if model is not None:
        vectors = model.encode([query] + documents, normalize_embeddings=True, show_progress_bar=False)
        raw = vectors[1:] @ vectors[0]
        # calibration empirique : ~0.15 = sans rapport, ~0.65 = très proche
        return np.clip((raw - 0.15) / 0.5, 0, 1), f"embeddings:{get_settings().embeddings_model.split('/')[-1]}"
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, strip_accents="unicode",
                          lowercase=True, min_df=1)
    matrix = vec.fit_transform([query] + documents)
    raw = cosine_similarity(matrix[0], matrix[1:]).ravel()
    return np.clip((raw - 0.05) / 0.45, 0, 1), "tfidf-char"
