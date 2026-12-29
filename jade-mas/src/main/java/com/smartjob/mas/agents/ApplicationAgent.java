package com.smartjob.mas.agents;

import static com.smartjob.mas.core.SmartJobOntology.*;

import com.smartjob.mas.core.SmartJobAgent;
import com.smartjob.mas.util.AgentException;
import com.smartjob.mas.util.Json;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * ApplicationAgent — prépare les candidatures (offre + CV adapté + lettre + score) et
 * décide de leur statut initial :
 * <ul>
 *   <li>« À postuler » si le dossier est complet et le score atteint le seuil ;</li>
 *   <li>« À examiner » sinon.</li>
 * </ul>
 * Il ne soumet jamais de candidature à l'extérieur : le passage à « Envoyée » exige
 * une validation explicite de l'utilisateur dans l'interface (contrôlée par le backend).
 */
public class ApplicationAgent extends SmartJobAgent {

    private static final long serialVersionUID = 1L;

    @Override
    protected String serviceType() {
        return SERVICE_APPLICATION;
    }

    @Override
    protected Set<String> supportedActions() {
        return Set.of(PREPARE_APPLICATIONS);
    }

    @Override
    protected Set<String> requiredServices() {
        return Set.of(SERVICE_STORAGE, SERVICE_SUBMISSION);
    }

    @Override
    protected Map<String, Object> handle(String action, Map<String, Object> c, RequestContext ctx)
            throws AgentException {
        long candidateId = Json.lng(c, "candidate_id", 0);
        double minScore = Json.dbl(c, "min_score", 50.0);
        List<Object> items = Json.list(c.get("items"));
        if (candidateId <= 0 || items.isEmpty()) {
            throw new AgentException("missing_parameters", "candidate_id et items sont requis");
        }
        List<Object> jobIds = items.stream().map(o -> Json.obj(o).get("job_id")).toList();
        Map<String, Object> plans = Json.obj(request(SERVICE_SUBMISSION, PLAN_SUBMISSIONS,
                Json.of("job_ids", jobIds), ctx.workflowId, 40_000).get("plans"));
        List<Object> prepared = new ArrayList<>();
        int ready = 0;
        for (Object o : items) {
            Map<String, Object> item = Json.obj(o);
            boolean complete = item.get("cv_document_id") != null && item.get("letter_document_id") != null;
            double score = Json.dbl(item, "match_score", 0);
            String status = complete && score >= minScore ? "to_apply" : "to_review";
            if ("to_apply".equals(status)) {
                ready++;
            }
            Map<String, Object> p = Json.of(
                    "job_id", item.get("job_id"), "match_score", item.get("match_score"),
                    "submission", plans.get(String.valueOf(item.get("job_id"))),
                    "cv_document_id", item.get("cv_document_id"), "letter_document_id", item.get("letter_document_id"),
                    "status", status,
                    "note", complete ? "Dossier préparé par SmartJob (CV adapté + lettre) — à relire avant envoi"
                            : "Dossier incomplet : documents à générer ou à vérifier");
            prepared.add(p);
        }
        Map<String, Object> saved = request(SERVICE_STORAGE, SAVE_APPLICATIONS,
                Json.of("candidate_id", candidateId, "items", prepared), ctx.workflowId, 60_000);
        return Json.of("application_ids", saved.get("application_ids"), "ready_to_apply", ready,
                "to_review", prepared.size() - ready,
                "notice", "Aucune candidature n'a été envoyée : validation explicite requise dans l'interface.");
    }
}
