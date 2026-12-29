"""Démonstration en ligne de commande du workflow complet SmartJob.

    python scripts/demo_workflow.py [--cv chemin/vers/cv.pdf] [--sources demo] [--keywords "data,IA"]

Prérequis : services démarrés (scripts/start_all.sh). Par défaut, le CV de démonstration
(scanné) et la source « demo » (offres fictives) sont utilisés pour un résultat
reproductible hors-ligne.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / p) for p in ("config", "interface")]

from smartjob_ui.api import APIError, SmartJobAPI  # noqa: E402

LABELS = {"PLAN": "Plan", "ANALYZE_CV": "Analyse du CV", "SEARCH_JOBS": "Recherche des offres",
          "MATCH": "Matching & classement", "ADAPT_CV": "Adaptation du CV", "COVER_LETTER": "Lettres de motivation",
          "PREPARE_APPLICATIONS": "Préparation des candidatures"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cv", default=str(ROOT / "tests" / "fixtures" / "cv_camille_martin_scan.pdf"))
    ap.add_argument("--sources", default="demo")
    ap.add_argument("--keywords", default="data,IA,NLP,machine learning")
    ap.add_argument("--country", default="France")
    ap.add_argument("--top-n", type=int, default=3)
    ap.add_argument("--min-score", type=float, default=60)
    args = ap.parse_args()

    api = SmartJobAPI()
    if not api.health():
        print("Backend injoignable : lancez scripts/start_all.sh")
        return 1
    cv = Path(args.cv)
    print(f"1. Import du CV : {cv.name}")
    up = api.upload_cv(cv.name, cv.read_bytes())
    t0 = time.time()
    try:
        wf = api.start_workflow("full", upload_path=up["upload_path"], top_n=args.top_n, min_score=args.min_score,
                                criteria={"keywords": [k.strip() for k in args.keywords.split(",")],
                                          "countries": [args.country] if args.country else [],
                                          "sources": [s.strip() for s in args.sources.split(",")]})
    except APIError as exc:
        print(f"Échec : {exc.message}")
        return 1
    print(f"2. Workflow {wf['id']} transmis au ManagerAgent (JADE)\n")

    seen = set()

    def show(w):
        for ev in w["steps"]:
            key = (ev["step"], ev["status"])
            if key in seen or ev["status"] not in ("completed", "failed", "skipped"):
                continue
            seen.add(key)
            mark = {"completed": "✔", "failed": "✘", "skipped": "↷"}[ev["status"]]
            dur = f"{(ev.get('duration_ms') or 0) / 1000:5.1f} s" if ev.get("duration_ms") else "       "
            print(f"   {mark} {LABELS.get(ev['step'], ev['step']):32s} {dur}  {ev.get('agent', '')}")

    done = api.wait_workflow(wf["id"], show)
    print(f"\nStatut : {done['status']} en {time.time() - t0:.1f} s")
    if done["status"] != "succeeded":
        print("Erreur :", done["error"])
        return 1
    summary = done["result"]["summary"]
    cid = summary["candidate_id"]
    print("\nClassement des offres :")
    for m in api.get("/api/matches", candidate_id=cid)[:8]:
        job = m["job"]
        print(f"   {m['score']:5.1f}  {job['title'][:45]:45s} {(job['company'] or '')[:28]}")
    print("\nCandidatures préparées (aucune n'est envoyée sans votre validation) :")
    for a in api.get("/api/applications", candidate_id=cid):
        print(f"   #{a['id']} {a['status_label']:11s} {a['job']['title'][:45]:45s} CV #{a['cv_document_id']} "
              f"· lettre #{a['letter_document_id']}")
    msgs = api.get(f"/api/workflows/{wf['id']}")["messages"]
    print(f"\nMessages ACL échangés entre agents : {len(msgs)}")
    print(f"Documents : {len(api.get('/api/documents', candidate_id=cid))} versions de CV adaptés et de lettres "
          f"(PDF + DOCX) dans documents/generated/candidate_{cid}/")
    print(f"Interface React : {api.base_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
