package com.smartjob.mas.core;

import java.util.Map;

/** Demande de workflow transmise par la passerelle HTTP au ManagerAgent (communication O2A). */
public final class WorkflowRequest {

    public final String workflowId;
    public final String kind;
    public final Map<String, Object> params;

    public WorkflowRequest(String workflowId, String kind, Map<String, Object> params) {
        this.workflowId = workflowId;
        this.kind = kind;
        this.params = params;
    }
}
