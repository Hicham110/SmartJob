package com.smartjob.mas.core;

import com.smartjob.mas.util.Json;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Mémoire de travail d'un workflow, propre au ManagerAgent : résultats intermédiaires
 * des étapes et décisions de coordination (offres retenues pour la génération…).
 */
public final class WorkflowContext {

    public final String workflowId;
    public final String kind;
    public final Map<String, Object> params;

    public int searchRound;
    public int newJobs;
    public final java.util.Set<Object> seenKeys = new java.util.LinkedHashSet<>();
    public Long candidateId;
    public List<Object> foundJobIds = new ArrayList<>();
    public List<Object> ranking = new ArrayList<>();
    public List<Object> selectedJobIds = new ArrayList<>();
    public final Map<Long, Object> cvDocuments = new LinkedHashMap<>();
    public final Map<Long, Object> letterDocuments = new LinkedHashMap<>();
    public final Map<Long, Double> scores = new LinkedHashMap<>();
    public final Map<String, Object> summary = new LinkedHashMap<>();
    public final List<Object> warnings = new ArrayList<>();
    public String error;
    public String failedStep;
    public final long startedAt = System.currentTimeMillis();

    public WorkflowContext(String workflowId, String kind, Map<String, Object> params) {
        this.workflowId = workflowId;
        this.kind = kind;
        this.params = params;
        long cid = Json.lng(params, "candidate_id", 0);
        this.candidateId = cid > 0 ? cid : null;
        if (params.get("job_ids") != null) {
            selectedJobIds = new ArrayList<>(Json.list(params.get("job_ids")));
        }
    }

    public int topN() {
        return (int) Json.lng(params, "top_n", 3);
    }

    public double minScore() {
        return Json.dbl(params, "min_score", 50.0);
    }
}
