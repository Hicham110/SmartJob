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
 * MatchingAgent — récupère le profil et les offres auprès du StorageAgent, calcule les
 * scores de compatibilité (matching hybride NLP / TF-IDF / embeddings), classe les
 * offres et fait enregistrer les résultats.
 */
public class MatchingAgent extends SmartJobAgent {

    private static final long serialVersionUID = 1L;

    @Override
    protected String serviceType() {
        return SERVICE_MATCHING;
    }

    @Override
    protected Set<String> supportedActions() {
        return Set.of(MATCH);
    }

    @Override
    protected Set<String> requiredServices() {
        return Set.of(SERVICE_STORAGE);
    }

    @Override
    protected Map<String, Object> handle(String action, Map<String, Object> c, RequestContext ctx)
            throws AgentException {
        long candidateId = Json.lng(c, "candidate_id", 0);
        if (candidateId <= 0) {
            throw new AgentException("missing_candidate", "candidate_id manquant");
        }
        Map<String, Object> candidate = request(SERVICE_STORAGE, GET_CANDIDATE,
                Json.of("candidate_id", candidateId), ctx.workflowId, 30_000);
        Map<String, Object> offerQuery = Json.of();
        if (c.get("job_ids") != null) {
            offerQuery.put("job_ids", c.get("job_ids"));
        }
        List<Object> offers = Json.list(request(SERVICE_STORAGE, GET_OFFERS, offerQuery, ctx.workflowId, 60_000)
                .get("offers"));
        if (offers.isEmpty()) {
            return Json.of("ranking", List.of(), "count", 0, "message", "Aucune offre à comparer");
        }
        Map<String, Object> body = Json.of("profile", candidate.get("profile"), "offers", offers,
                "preferences", Json.obj(c.get("preferences")));
        if (c.get("weights") != null) {
            body.put("weights", c.get("weights"));
        }
        List<Object> matches = Json.list(backend.post("/ai/match", body, Duration.ofMinutes(5)).get("matches"));
        request(SERVICE_STORAGE, SAVE_MATCHES, Json.of("candidate_id", candidateId, "matches", matches),
                ctx.workflowId, 60_000);
        List<Object> ranking = new ArrayList<>();
        double best = 0;
        for (Object o : matches) {
            Map<String, Object> m = Json.obj(o);
            ranking.add(Json.of("job_id", m.get("job_id"), "rank", m.get("rank"), "score", m.get("score"),
                    "title", m.get("title"), "company", m.get("company"), "label", m.get("label")));
            best = Math.max(best, Json.dbl(m, "score", 0));
        }
        return Json.of("ranking", ranking, "count", ranking.size(), "best_score", best);
    }
}
