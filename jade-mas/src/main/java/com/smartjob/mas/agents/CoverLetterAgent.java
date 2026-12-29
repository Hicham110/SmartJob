package com.smartjob.mas.agents;

import static com.smartjob.mas.core.SmartJobOntology.*;

import com.smartjob.mas.util.Json;

import java.util.Map;
import java.util.Set;

/**
 * CoverLetterAgent — rédige une lettre de motivation personnalisée par offre (LLM
 * configurable ou rédaction à base de règles), exportée en PDF et DOCX, éditable
 * ensuite par l'utilisateur.
 */
public class CoverLetterAgent extends DocumentGenerationAgent {

    private static final long serialVersionUID = 1L;

    @Override
    protected String serviceType() {
        return SERVICE_COVER_LETTER;
    }

    @Override
    protected Set<String> supportedActions() {
        return Set.of(GENERATE_LETTER);
    }

    @Override
    protected String generationEndpoint() {
        return "/ai/letters/generate";
    }

    @Override
    protected String documentKind() {
        return "cover_letter";
    }

    @Override
    protected Map<String, Object> toDocument(Map<String, Object> generated, Map<String, Object> offer) {
        Map<String, Object> letter = Json.obj(generated.get("letter"));
        return Json.of(
                "title", "Lettre de motivation — " + Json.str(offer, "title", "offre"),
                "content", letter,
                "text", Json.str(letter, "text", ""),
                "generator", Json.str(letter, "generator", "rules"));
    }
}
