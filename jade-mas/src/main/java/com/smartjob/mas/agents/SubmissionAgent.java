package com.smartjob.mas.agents;

import static com.smartjob.mas.core.SmartJobOntology.*;

import com.smartjob.mas.core.SmartJobAgent;
import com.smartjob.mas.util.AgentException;
import com.smartjob.mas.util.Json;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Prépare le canal de postulation publié pour chaque offre, avant la validation humaine. */
public class SubmissionAgent extends SmartJobAgent {
    private static final long serialVersionUID = 1L;

    @Override
    protected String serviceType() {
        return SERVICE_SUBMISSION;
    }

    @Override
    protected Set<String> supportedActions() {
        return Set.of(PLAN_SUBMISSIONS, DELIVER_APPROVED);
    }

    @Override
    protected Set<String> requiredServices() {
        return Set.of(SERVICE_STORAGE);
    }

    @Override
    protected Map<String, Object> handle(String action, Map<String, Object> requestBody, RequestContext ctx)
            throws AgentException {
        if (DELIVER_APPROVED.equals(action)) {
            return backend.post("/submission/approved/" + ctx.workflowId, Json.of(), Duration.ofMinutes(24));
        }
        List<Object> ids = Json.list(requestBody.get("job_ids"));
        if (ids.isEmpty()) {
            throw new AgentException("missing_parameters", "job_ids est requis");
        }
        Map<String, Object> data = request(SERVICE_STORAGE, GET_OFFERS, Json.of("job_ids", ids),
                ctx.workflowId, 35_000);
        Map<String, Object> plans = new LinkedHashMap<>();
        for (Object row : Json.list(data.get("offers"))) {
            Map<String, Object> offer = Json.obj(row);
            Map<String, Object> channel = Json.obj(offer.get("submission"));
            if (!channel.isEmpty()) {
                plans.put(String.valueOf(offer.get("id")), channel);
            }
        }
        return Json.of("plans", plans);
    }
}
