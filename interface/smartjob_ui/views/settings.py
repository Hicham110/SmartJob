"""Paramètres (LLM, matching, sources) et supervision du système multi-agents."""
from __future__ import annotations

import os

import pandas as pd
import streamlit as st

from ..components import STEP_LABELS, api, handle_errors, hero

WEIGHT_LABELS = {"skills": "Compétences", "text": "Similarité texte (TF-IDF + sémantique)",
                 "experience": "Expérience", "education": "Formation", "languages": "Langues",
                 "preferences": "Préférences (ville, contrat)"}


def render() -> None:
    hero("Paramètres & agents", "Configuration de l'IA et supervision de la plateforme JADE")
    client = api()
    with handle_errors():
        s = client.get("/api/settings")
        status = client.get("/api/status")
    t1, t2, t3, t4 = st.tabs(["🧠 IA & LLM", "🏆 Matching", "🔎 Sources", "🤖 Agents JADE"])

    with t1:
        ai = status["ai"]
        c = st.columns(4)
        c[0].metric("spaCy FR / EN", f"{'✅' if ai['spacy']['fr'] else '❌'} / {'✅' if ai['spacy']['en'] else '❌'}")
        c[1].metric("OCR (Tesseract)", "✅" if ai["ocr"]["available"] else "❌")
        c[2].metric("Sémantique", ai["semantic"]["method"])
        c[3].metric("LLM", ai["llm"].get("provider", "?"), "prêt" if ai["llm"].get("ready") else "non configuré")
        if not ai["semantic"]["embeddings_available"]:
            st.caption(f"Embeddings indisponibles ({ai['semantic']['fallback_reason']}) : repli TF-IDF caractères. "
                       "Installez requirements-optional.txt pour activer Sentence Transformers.")
        if ai["llm"].get("error"):
            st.warning(ai["llm"]["error"])
        llm = s["llm"]
        with st.form("llm"):
            providers = llm["available_providers"]
            current = llm.get("provider") or llm["effective_provider"]
            provider = st.selectbox("Fournisseur", providers, index=providers.index(current),
                                    format_func=lambda p: f"{p}{' (clé configurée)' if llm['keys_configured'].get(p) else ' (clé absente de .env)'}"
                                    if p not in ("template", "ollama") else
                                    ("template — rédaction à base de règles, sans IA générative" if p == "template"
                                     else "ollama — modèle local"))
            model = st.text_input("Modèle (vide = défaut du fournisseur)", llm.get("model") or "")
            temperature = st.slider("Température", 0.0, 1.0, float(llm.get("temperature") or 0.4), 0.05)
            tone = st.selectbox("Ton par défaut des lettres", ["professionnel", "chaleureux", "dynamique", "sobre"],
                                index=["professionnel", "chaleureux", "dynamique", "sobre"].index(llm.get("tone")
                                                                                                 or "professionnel"))
            st.caption("Les clés API se configurent uniquement dans le fichier .env (jamais stockées en base).")
            if st.form_submit_button("Enregistrer", type="primary"):
                with handle_errors():
                    client.put("/api/settings/llm", {"provider": provider, "model": model or None,
                                                     "temperature": temperature, "tone": tone})
                    st.success("Paramètres LLM enregistrés.")
                    st.rerun()

    with t2:
        m = s["matching"]
        with st.form("matching"):
            st.markdown("**Pondération des composantes du score** (normalisée automatiquement)")
            weights = {k: st.slider(WEIGHT_LABELS[k], 0.0, 1.0, float(v), 0.05) for k, v in m["weights"].items()}
            top_n = st.number_input("Offres préparées automatiquement (workflow complet)", 0, 20, int(m["top_n"]))
            min_score = st.slider("Score minimal pour préparer un dossier", 0, 100, int(m["min_score"]))
            if st.form_submit_button("Enregistrer", type="primary"):
                with handle_errors():
                    client.put("/api/settings/matching", {"weights": weights, "top_n": int(top_n),
                                                          "min_score": float(min_score)})
                    st.success("Paramètres de matching enregistrés (appliqués au prochain matching).")

    with t3:
        srch = s["search"]
        with st.form("search"):
            sources = st.multiselect("Sources utilisées par défaut", srch["available_sources"],
                                     default=srch["effective_sources"])
            limit = st.number_input("Offres maximum par source", 5, 200, int(srch.get("limit_per_source") or 50))
            if st.form_submit_button("Enregistrer", type="primary"):
                with handle_errors():
                    client.put("/api/settings/search", {"sources": sources, "limit_per_source": int(limit)})
                    st.success("Sources enregistrées.")

    with t4:
        jade = status["jade"]
        if not jade.get("online"):
            st.error(f"Plateforme JADE hors ligne ({jade.get('error')}). Vérifiez le journal `logs/jade.out`.")
        else:
            c = st.columns(4)
            c[0].metric("Plateforme", jade.get("platform"))
            c[1].metric("Version JADE", (jade.get("jade_version") or "").split(" - ")[0].replace("JADE ", ""))
            c[2].metric("Workflows en cours", jade.get("running_workflows"))
            c[3].metric("Messages ACL échangés", jade.get("acl_messages_sent"))
            st.dataframe(pd.DataFrame([{
                "Agent": a["name"], "Service (DF)": a["service"], "État": a["state"],
                "Requêtes traitées": a["requests_handled"], "Échecs": a["requests_failed"],
                "En cours": a["active_tasks"], "Dernière action": a["last_action"],
                "Dernière erreur": (a["last_error"] or "")[:80]} for a in jade["agents"]]),
                hide_index=True, width="stretch")
        st.markdown("#### Conversation ACL d'un workflow")
        with handle_errors():
            wfs = client.get("/api/workflows", limit=20)
        if wfs:
            wid = st.selectbox("Workflow", [w["id"] for w in wfs], format_func=lambda i: next(
                f"{w['started_at'][:19].replace('T', ' ')} · {w['kind']} · {w['status']}" for w in wfs if w["id"] == i))
            with handle_errors():
                wf = client.get(f"/api/workflows/{wid}")
            st.markdown("**Étapes** : " + " → ".join(
                f"{STEP_LABELS.get(e['step'], e['step'])} ({e['status']})" for e in wf["steps"]
                if e["status"] in ("completed", "failed", "skipped")))
            if wf.get("error"):
                st.error(wf["error"])
            st.dataframe(pd.DataFrame([{
                "Heure": msg["sent_at"][11:23], "Émetteur": msg["sender"], "Destinataire": msg["receiver"],
                "Performatif": msg["performative"], "Action": msg["action"], "Contenu (résumé)": msg["summary"]}
                for msg in wf["messages"]]), hide_index=True, width="stretch", height=380)
            if os.name != "nt":
                st.caption("Astuce : `scripts/start_jade.sh --gui` ouvre l'interface RMA de JADE (Sniffer, DF).")
