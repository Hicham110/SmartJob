package com.smartjob.mas.agents;

import static com.smartjob.mas.core.SmartJobOntology.*;

import com.smartjob.mas.core.SmartJobAgent;
import com.smartjob.mas.util.AgentException;
import com.smartjob.mas.util.Json;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Comportement commun au CVAdaptationAgent et au CoverLetterAgent : pour chaque offre
 * ciblée, obtenir le profil, l'offre et le score auprès du StorageAgent, générer le
 * document via le service IA, puis le faire enregistrer. Les échecs sont isolés par
 * offre ; la requête n'échoue que si aucun document n'a pu être produit.
 */
public abstract class DocumentGenerationAgent extends SmartJobAgent {

    private static final long serialVersionUID = 1L;

    /** Endpoint IA de génération. */
    protected abstract String generationEndpoint();

    /** Type de document : "cv" ou "cover_letter". */
    protected abstract String documentKind();

    /** Construit le titre, le contenu structuré et le texte à enregistrer depuis la réponse IA. */
    protected abstract Map<String, Object> toDocument(Map<String, Object> generated, Map<String, Object> offer);

    @Override
    protected Set<String> requiredServices() {
        return Set.of(SERVICE_STORAGE);
    }

    @Override
    protected int workerThreads() {
        return 2;
    }

    @Override
    protected Map<String, Object> handle(String action, Map<String, Object> c, RequestContext ctx)
            throws AgentException {
        long candidateId = Json.lng(c, "candidate_id", 0);
        List<Object> jobIds = Json.list(c.get("job_ids"));
        if (candidateId <= 0 || jobIds.isEmpty()) {
            throw new AgentException("missing_parameters", "candidate_id et job_ids sont requis");
        }
        Map<String, Object> candidate = request(SERVICE_STORAGE, GET_CANDIDATE,
                Json.of("candidate_id", candidateId), ctx.workflowId, 30_000);
        List<Object> offers = Json.list(request(SERVICE_STORAGE, GET_OFFERS, Json.of("job_ids", jobIds),
                ctx.workflowId, 60_000).get("offers"));
        List<Object> documents = new ArrayList<>();
        List<Object> errors = new ArrayList<>();
        long modelDeadline = System.nanoTime() + Duration.ofSeconds(90).toNanos();
        for (Object o : offers) {
            Map<String, Object> offer = Json.obj(o);
            Object jobId = offer.get("id");
            try {
                Map<String, Object> match = Json.obj(request(SERVICE_STORAGE, GET_MATCH,
                        Json.of("candidate_id", candidateId, "job_id", jobId), ctx.workflowId, 30_000).get("match"));
                Map<String, Object> body = Json.of(
                        "profile", candidate.get("profile"), "offer", offer, "match", match.isEmpty() ? null : match,
                        "candidate_id", candidateId, "llm", System.nanoTime() < modelDeadline
                                ? Json.obj(c.get("llm")) : Json.of("provider", "template"),
                        "tone", Json.str(c, "tone", "professionnel"));
                if (c.get("language") != null) {
                    body.put("language", c.get("language"));
                }
                if (c.get("motivation") != null) {
                    body.put("motivation", c.get("motivation"));
                }
                Map<String, Object> generated = backend.post(generationEndpoint(), body, Duration.ofMinutes(5));
                Map<String, Object> doc = toDocument(generated, offer);
                Map<String, Object> save = Json.of("candidate_id", candidateId, "job_id", jobId,
                        "kind", documentKind(), "title", doc.get("title"), "content", doc.get("content"),
                        "text", doc.get("text"), "files", generated.get("files"), "generator", doc.get("generator"));
                Map<String, Object> saved = request(SERVICE_STORAGE, SAVE_DOCUMENT, save, ctx.workflowId, 60_000);
                Map<String, Object> grounding = Json.obj(Json.obj(doc.get("content")).get("grounding"));
                documents.add(Json.of("job_id", jobId, "document_id", saved.get("document_id"),
                        "version", saved.get("version"), "generator", doc.get("generator"),
                        "grounded", grounding.isEmpty() || Boolean.TRUE.equals(grounding.get("ok"))));
            } catch (AgentException e) {
                log.warning(getLocalName() + " : échec pour l'offre " + jobId + " — " + e.getMessage());
                errors.add(Json.of("job_id", jobId, "error", e.getMessage()));
            }
        }
        return Json.of("documents", documents, "errors", errors, "kind", documentKind());
    }
}
