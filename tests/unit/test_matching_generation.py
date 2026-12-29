"""Matching, adaptation du CV, lettres, garde-fou, fournisseurs LLM, rendu des documents."""
import json

import pymupdf
import pytest
from docx import Document
from smartjob_config.exceptions import ConfigurationError

from smartjob_ai.adaptation.cv_adapter import CVAdapter, polish_sentence
from smartjob_ai.cv.parser import flat_skills
from smartjob_ai.documents import renderers
from smartjob_ai.letters.generator import CoverLetterGenerator, text_to_letter
from smartjob_ai.llm import check_grounding
from smartjob_ai.llm.providers import AnthropicProvider, LLMConfig, LLMProvider, OpenAIProvider, get_llm
from smartjob_ai.matching.matcher import HybridMatcher


def by_title(offers, prefix):
    return next(o for o in offers if o["title"].startswith(prefix))


# ---------------------------------------------------------------- matching
def test_ranking_is_coherent(profile, demo_offers):
    res = HybridMatcher().match(profile, demo_offers, {"cities": ["Lyon"]})
    titles = [r["title"] for r in res]
    assert titles[0].startswith("Stage - Ingénieur(e) IA") or titles[0].startswith("Data Scientist NLP")
    assert titles[-1].startswith("Développeur Full Stack")
    assert [r["rank"] for r in res] == list(range(1, len(res) + 1))
    assert all(0 <= r["score"] <= 100 for r in res)
    scores = {r["title"]: r["score"] for r in res}
    assert scores["Data Scientist NLP (H/F)"] > 80 > scores["Senior Java Architect"]


def test_off_domain_offer_gets_low_score(profile, demo_offers):
    res = {r["title"]: r for r in HybridMatcher().match(profile, demo_offers)}
    support = res["Technicien support informatique"]
    assert support["score"] < 40 and support["breakdown"]["relevance_factor"] < 0.6


def test_missing_skills_and_explanation(profile, demo_offers):
    ml = HybridMatcher().match(profile, [by_title(demo_offers, "Machine Learning Engineer")])[0]
    assert {"AWS", "Kubernetes"} <= set(ml["missing_skills"])
    assert "Python" in ml["matched_skills"]
    assert "compétences requises" in ml["explanation"] and "3 demandé" in ml["explanation"]


def test_weights_are_normalized_and_change_scores(profile, demo_offers):
    o = [by_title(demo_offers, "Data Analyst")]
    base = HybridMatcher().match(profile, o)[0]["score"]
    skills_only = HybridMatcher({"skills": 1, "text": 0, "experience": 0, "education": 0, "languages": 0,
                                 "preferences": 0}).match(profile, o)[0]
    assert abs(sum(skills_only["breakdown"]["weights"].values()) - 1) < 1e-6
    assert skills_only["score"] != base


# -------------------------------------------------------------- adaptation
def test_adapted_cv_never_invents(profile, demo_offers):
    offer = by_title(demo_offers, "Machine Learning Engineer")
    cv = CVAdapter().adapt(profile, offer)
    assert cv["grounding"]["ok"]
    assert set(cv["highlighted_skills"]) <= set(flat_skills(profile))
    for skill in ("AWS", "Kubernetes", "MLflow"):
        assert skill not in json.dumps(cv["skills"], ensure_ascii=False)
        assert skill not in cv["summary"]


def test_adapted_cv_structure_for_internship(profile, demo_offers):
    cv = CVAdapter().adapt(profile, by_title(demo_offers, "Stage - Ingénieur(e) IA"))
    assert cv["section_order"][:2] == ["summary", "education"]
    assert cv["skills"][0]["category"] == "Compétences clés pour ce poste"
    assert {"JADE", "Java", "Python"} <= set(cv["skills"][0]["items"])
    assert cv["changes"] and cv["summary"].count("Stage - Ingénieur(e) IA") == 1


def test_polish_sentence():
    assert polish_sentence("• développement d'une API rest:  python ") == "Développement d'une API rest : python."


# ---------------------------------------------------------------- lettres
def test_rule_letter_uses_only_profile_facts(profile, demo_offers):
    offer = by_title(demo_offers, "Machine Learning Engineer")
    letter = CoverLetterGenerator().generate(profile, offer)
    body = " ".join(letter["paragraphs"])
    assert letter["generator"] == "rules" and letter["grounding"]["ok"]
    assert "Northwind AI" in body and "(demo)" not in body
    assert "Orange Innovation" in body
    assert "monter en compétence sur AWS et Kubernetes" in body  # manque assumé, jamais présenté comme acquis
    assert letter["language"] == "fr" and letter["signature"] == "Camille Martin"


def test_letter_edit_roundtrip(profile, demo_offers):
    letter = CoverLetterGenerator().generate(profile, by_title(demo_offers, "Data Scientist NLP"))
    edited = letter["text"].replace("Madame, Monsieur,\n\n", "Madame, Monsieur,\n\nParagraphe ajouté.\n\n", 1)
    new = text_to_letter(edited, letter)
    assert new["paragraphs"][0] == "Paragraphe ajouté." and new["subject"] == letter["subject"]
    assert new["closing"] == letter["closing"]


class FakeLLM(LLMProvider):
    name = "fake"
    default_model = "fake-1"

    def __init__(self, answer):
        super().__init__(LLMConfig("fake", "fake-1"))
        self.answer = answer

    def generate(self, system, prompt, max_tokens=1500):
        assert "N'invente aucune" in system or "JAMAIS" in system
        return self.answer


def test_llm_letter_with_invented_skill_is_rejected(profile, demo_offers):
    offer = by_title(demo_offers, "Machine Learning Engineer")
    hallucinated = json.dumps({"subject": "Candidature", "salutation": "Madame, Monsieur,", "closing": "Cordialement",
                               "paragraphs": ["Je maîtrise Kubernetes et AWS depuis 5 ans.", "Je suis motivée."]})
    letter = CoverLetterGenerator(FakeLLM(hallucinated)).generate(profile, offer)
    assert letter["generator"] == "rules" and letter["notes"] and "garde-fou" in letter["notes"][0]


def test_llm_letter_grounded_is_used(profile, demo_offers):
    offer = by_title(demo_offers, "Data Scientist NLP")
    good = json.dumps({"subject": "Candidature Data Scientist NLP", "salutation": "Madame, Monsieur,",
                       "closing": "Cordialement,",
                       "paragraphs": ["Mon stage chez Orange Innovation m'a permis d'utiliser Python et spaCy.",
                                      "Je serais heureuse d'échanger avec vous."]})
    letter = CoverLetterGenerator(FakeLLM(good)).generate(profile, offer)
    assert letter["generator"].startswith("llm:fake") and letter["grounding"]["ok"]


def test_grounding_guard_allows_learning_intent_only():
    profile = {"personal": {}, "skills": {"technical": [{"name": "Python"}]}, "education": [], "experiences": [],
               "projects": [], "certifications": []}
    assert check_grounding("J'ai à cœur de monter en compétence sur Kubernetes.", profile)["ok"]
    assert not check_grounding("Je maîtrise AWS et souhaite progresser en Kubernetes.", profile)["ok"]


def test_grounding_guard_ignores_offer_quotes_but_not_claims(profile, demo_offers):
    offer = by_title(demo_offers, "Ingénieur LLM")
    quote = "La mission consistant à concevoir des pipelines RAG (LangChain, bases vectorielles) m'intéresse."
    assert check_grounding(f"Candidature au poste de {offer['title']}. {quote}", profile, offer)["ok"]
    assert not check_grounding("Je maîtrise LangChain et les pipelines RAG.", profile, offer)["ok"]
    for o in demo_offers:  # aucune lettre à base de règles ne doit être rejetée par le garde-fou
        assert CoverLetterGenerator().generate(profile, o)["grounding"]["ok"], o["title"]


def test_grounding_guard():
    profile = {"personal": {}, "skills": {"technical": [{"name": "Python"}]}, "education": [], "experiences": [],
               "projects": [], "certifications": []}
    assert check_grounding("Développement en Python", profile)["ok"]
    bad = check_grounding("Expert Kubernetes, titulaire d'un doctorat et certifié AWS", profile)
    assert not bad["ok"] and "Kubernetes" in bad["unsupported_skills"]
    assert bad["unsupported_degrees"] and bad["unsupported_certifications"]


# -------------------------------------------------------------- LLM
def test_llm_configuration_errors(monkeypatch):
    assert not get_llm({"provider": "template"}).is_generative
    with pytest.raises(ConfigurationError):
        get_llm({"provider": "openai"})  # clé absente
    with pytest.raises(ConfigurationError):
        get_llm({"provider": "inconnu"})


def test_llm_providers_request_format(monkeypatch):
    captured = {}

    def fake_post(self, url, payload, headers):
        captured.update(url=url, payload=payload, headers=headers)
        if "anthropic" in url:
            return {"content": [{"type": "text", "text": "bonjour"}]}
        return {"choices": [{"message": {"content": "hello"}}]}

    monkeypatch.setattr(LLMProvider, "_post", fake_post)
    a = AnthropicProvider(LLMConfig("anthropic", "", api_key="k"))
    assert a.generate("sys", "prompt") == "bonjour"
    assert captured["headers"]["x-api-key"] == "k" and captured["payload"]["system"] == "sys"
    o = OpenAIProvider(LLMConfig("openai", "gpt-x", api_key="k2", base_url="https://llm.local/v1"))
    assert o.generate("sys", "prompt") == "hello"
    assert captured["url"] == "https://llm.local/v1/chat/completions"
    assert captured["payload"]["messages"][0]["role"] == "system"


# ------------------------------------------------------------- documents
def test_documents_render_pdf_and_docx(profile, demo_offers, tmp_path):
    offer = by_title(demo_offers, "Data Scientist NLP")
    cv = CVAdapter().adapt(profile, offer)
    letter = CoverLetterGenerator().generate(profile, offer)
    pdf = renderers.render_cv_pdf(cv, tmp_path / "cv.pdf")
    docx_path = renderers.render_cv_docx(cv, tmp_path / "cv.docx")
    lpdf = renderers.render_letter_pdf(letter, tmp_path / "l.pdf")
    ldocx = renderers.render_letter_docx(letter, tmp_path / "l.docx")
    text = "".join(p.get_text() for p in pymupdf.open(pdf))
    assert "Camille Martin" in text and "Orange Innovation" in text
    assert any("Lexia Analytics" in p.text for p in Document(ldocx).paragraphs)
    assert "Madame, Monsieur" in pymupdf.open(lpdf)[0].get_text()
    assert any("PROFIL" in p.text for p in Document(docx_path).paragraphs)


def test_cv_adaptation_retains_projects_and_experiences():
    profile = {
        "experiences": [{"title": "Assistance technique", "description": "Suivi des demandes"}],
        "projects": [{"name": "Portfolio", "description": "Création du site", "technologies": []},
                     {"name": "Base de données", "description": "Requêtes SQL", "technologies": ["SQL"]}],
        "education": [{"degree": "Ingénierie des données"}],
        "derived": {"language": "fr", "seniority": "Étudiant / jeune diplômé"},
        "skills": {"technical": [{"name": "SQL"}]},
    }
    offer = {"title": "Stage PFE SQL", "contract_type": "Stage PFE",
             "analysis": {"required_skills": ["SQL"]}}
    adapted = CVAdapter().adapt(profile, offer)
    assert [project["name"] for project in adapted["projects"]] == ["Base de données", "Portfolio"]
    assert adapted["experiences"][0]["bullets"] == ["Suivi des demandes."]
    assert adapted["section_order"].index("education") < adapted["section_order"].index("experiences")
    assert "Diplômé" not in adapted["summary"]
