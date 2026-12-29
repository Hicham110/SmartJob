package com.smartjob.mas.agents;

import static com.smartjob.mas.core.SmartJobOntology.*;

import com.smartjob.mas.core.SmartJobAgent;
import com.smartjob.mas.util.AgentException;
import com.smartjob.mas.util.Json;

import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * JobSearchAgent — interroge les sources d'offres (APIs autorisées, fichiers locaux,
 * import d'URL) via le service Python, puis confie les offres retenues au StorageAgent,
 * qui écarte les doublons déjà connus.
 */
public class JobSearchAgent extends SmartJobAgent {

    private static final long serialVersionUID = 1L;

    @Override
    protected String serviceType() {
        return SERVICE_JOB_SEARCH;
    }

    @Override
    protected Set<String> supportedActions() {
        return Set.of(SEARCH_JOBS, IMPORT_OFFER);
    }

    @Override
    protected Set<String> requiredServices() {
        return Set.of(SERVICE_STORAGE);
    }

    @Override
    protected Map<String, Object> handle(String action, Map<String, Object> c, RequestContext ctx)
            throws AgentException {
        Map<String, Object> result;
        if (IMPORT_OFFER.equals(action)) {
            String url = Json.str(c, "url", null);
            if (url == null) {
                throw new AgentException("missing_url", "URL de l'offre manquante");
            }
            result = backend.post("/ai/jobs/import", Json.of("url", url,
                    "use_browser", Boolean.TRUE.equals(c.get("use_browser"))), Duration.ofMinutes(2));
        } else {
            result = backend.post("/ai/jobs/search", Json.of("criteria", Json.obj(c.get("criteria"))),
                    Duration.ofMinutes(5));
        }
        List<Object> offers = Json.list(result.get("offers"));
        Map<String, Object> stats = Json.obj(result.get("stats"));
        if (offers.isEmpty() && !stats.isEmpty()) {
            boolean allFailed = stats.values().stream().allMatch(s -> Json.obj(s).get("error") != null);
            if (allFailed && Json.list(Json.obj(c.get("criteria")).get("excluded_keys")).isEmpty()) {
                throw new AgentException("no_source_available",
                        "Toutes les sources d'offres ont échoué : " + Json.stringify(stats));
            }
        }
        Map<String, Object> saved = offers.isEmpty() ? Json.of("job_ids", List.of(), "created", 0, "updated", 0)
                : request(SERVICE_STORAGE, SAVE_OFFERS, Json.of("offers", offers), ctx.workflowId, 120_000);
        return Json.of(
                "job_ids", saved.get("job_ids"),
                "seen_keys", offers.stream().flatMap(o -> {
                    Map<String, Object> job = Json.obj(o);
                    return java.util.stream.Stream.of(Json.str(job, "fingerprint", ""), Json.str(job, "url", "").split("#", 2)[0]);
                }).filter(key -> !key.isEmpty()).distinct().toList(),
                "found", offers.size(),
                "new_offers", saved.get("created"),
                "already_known", saved.get("updated"),
                "duplicates_removed", result.getOrDefault("duplicates_removed", 0),
                "total_fetched", result.getOrDefault("total_fetched", offers.size()),
                "sources", stats);
    }
}
