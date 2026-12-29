package com.smartjob.mas.agents;

import static com.smartjob.mas.core.SmartJobOntology.*;

import com.smartjob.mas.core.MessageTrace;
import com.smartjob.mas.core.SmartJobAgent;
import com.smartjob.mas.util.AgentException;
import com.smartjob.mas.util.Json;

import jade.core.behaviours.TickerBehaviour;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * StorageAgent — seul agent autorisé à écrire dans la base PostgreSQL (via les
 * endpoints {@code /storage} du backend). Il centralise la persistance des profils,
 * offres, scores, documents, candidatures, l'état des workflows et le journal des
 * messages ACL.
 */
public class StorageAgent extends SmartJobAgent {

    private static final long serialVersionUID = 1L;
    private static final Duration TIMEOUT = Duration.ofSeconds(60);

    @Override
    protected String serviceType() {
        return SERVICE_STORAGE;
    }

    @Override
    protected Set<String> supportedActions() {
        return Set.of(SAVE_CANDIDATE, GET_CANDIDATE, SAVE_OFFERS, GET_OFFERS, SAVE_MATCHES, GET_MATCH,
                SAVE_DOCUMENT, SAVE_APPLICATIONS, UPDATE_WORKFLOW);
    }

    /** Les mises à jour d'état d'un workflow doivent être appliquées dans l'ordre d'émission. */
    @Override
    protected Set<String> sequentialActions() {
        return Set.of(UPDATE_WORKFLOW);
    }

    @Override
    protected int workerThreads() {
        return 6;
    }

    @Override
    protected void onSetup() {
        // Persistance périodique du journal des messages ACL (observabilité)
        addBehaviour(new TickerBehaviour(this, 1500) {
            private static final long serialVersionUID = 1L;

            @Override
            protected void onTick() {
                flushTrace();
            }
        });
    }

    private void flushTrace() {
        List<Map<String, Object>> batch = MessageTrace.drain(500);
        if (batch.isEmpty()) {
            return;
        }
        Thread t = new Thread(() -> {
            try {
                backend.post("/storage/agent-messages", Json.of("messages", batch), TIMEOUT);
            } catch (AgentException e) {
                MessageTrace.requeue(batch);
                log.fine("Journal ACL non persisté : " + e.getMessage());
            }
        }, "trace-flush");
        t.setDaemon(true);
        t.start();
    }

    @Override
    protected Map<String, Object> handle(String action, Map<String, Object> c, RequestContext ctx)
            throws AgentException {
        Map<String, Object> body = new LinkedHashMap<>(c);
        body.remove("action");
        if (ctx.workflowId != null) {
            body.putIfAbsent("workflow_id", ctx.workflowId);
        }
        switch (action) {
            case SAVE_CANDIDATE:
                return backend.post("/storage/candidates", body, TIMEOUT);
            case GET_CANDIDATE:
                return backend.get("/storage/candidates/" + Json.lng(c, "candidate_id", 0), TIMEOUT);
            case SAVE_OFFERS:
                return backend.post("/storage/offers", body, TIMEOUT);
            case GET_OFFERS:
                return backend.post("/storage/offers/get", body, TIMEOUT);
            case SAVE_MATCHES:
                return backend.post("/storage/matches", body, TIMEOUT);
            case GET_MATCH:
                return backend.get("/storage/matches/" + Json.lng(c, "candidate_id", 0) + "/"
                        + Json.lng(c, "job_id", 0), TIMEOUT);
            case SAVE_DOCUMENT:
                return backend.post("/storage/documents", body, TIMEOUT);
            case SAVE_APPLICATIONS:
                return backend.post("/storage/applications/prepare", body, TIMEOUT);
            case UPDATE_WORKFLOW: {
                String id = Json.str(c, "workflow_id", ctx.workflowId);
                body.remove("workflow_id");
                return backend.post("/storage/workflows/" + id, body, TIMEOUT);
            }
            default:
                throw new AgentException("unsupported_action", action);
        }
    }
}
