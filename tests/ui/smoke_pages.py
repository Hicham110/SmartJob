"""Rendu de chaque page Streamlit contre le backend en cours d'exécution (smoke test)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("config", "database", "python-ai", "backend", "interface")]
from streamlit.testing.v1 import AppTest  # noqa: E402

VIEWS = ["dashboard", "cv_upload", "profile", "jobs", "matching", "job_detail", "cv_adaptation", "cover_letters",
         "applications", "settings"]


def page_script(view: str, candidate_id: int) -> None:
    import importlib
    import sys
    from pathlib import Path

    root = Path.cwd()
    sys.path[:0] = [str(root / p) for p in ("config", "database", "python-ai", "backend", "interface")]
    import streamlit as st

    st.session_state["candidate_id"] = candidate_id
    importlib.import_module(f"smartjob_ui.views.{view}").render()


if __name__ == "__main__":
    cid = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    failures = 0
    for view in VIEWS:
        at = AppTest.from_function(page_script, args=(view, cid), default_timeout=90)
        at.run()
        errors = [e.value for e in at.exception] + [e.value for e in at.error]
        status = "OK" if not errors else f"ERREUR {errors}"
        failures += bool(errors)
        print(f"{view:15s} {status}  (widgets: {len(at.button)} boutons, {len(at.selectbox)} listes)")
    sys.exit(1 if failures else 0)
