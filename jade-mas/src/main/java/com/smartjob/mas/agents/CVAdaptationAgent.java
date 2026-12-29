package com.smartjob.mas.agents;

import static com.smartjob.mas.core.SmartJobOntology.*;

import com.smartjob.mas.util.Json;

import java.util.Map;
import java.util.Set;

/**
 * CVAdaptationAgent — produit, pour chaque offre ciblée, un CV adapté (PDF et DOCX) :
 * sélection des expériences pertinentes, résumé ciblé, compétences demandées mises en
 * avant, sans jamais inventer de contenu (garde-fou vérifié côté IA).
 */
public class CVAdaptationAgent extends DocumentGenerationAgent {

    private static final long serialVersionUID = 1L;

    @Override
    protected String serviceType() {
        return SERVICE_CV_ADAPTATION;
    }

    @Override
    protected Set<String> supportedActions() {
        return Set.of(ADAPT_CV);
    }

    @Override
    protected String generationEndpoint() {
        return "/ai/cv/adapt";
    }

    @Override
    protected String documentKind() {
        return "cv";
    }

    @Override
    protected Map<String, Object> toDocument(Map<String, Object> generated, Map<String, Object> offer) {
        Map<String, Object> adapted = Json.obj(generated.get("adapted"));
        return Json.of(
                "title", "CV adapté — " + Json.str(offer, "title", "offre"),
                "content", adapted,
                "text", Json.str(adapted, "summary", ""),
                "generator", Json.str(adapted, "generator", "rules"));
    }
}
