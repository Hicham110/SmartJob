package com.smartjob.mas.core;

import static com.smartjob.mas.core.SmartJobOntology.*;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * Plans de workflow : séquence d'étapes, chacune confiée à un service d'agent.
 *
 * <pre>
 * full         : ANALYZE_CV → SEARCH_JOBS → MATCH → ADAPT_CV → COVER_LETTER → PREPARE_APPLICATIONS
 * analyze_cv   : ANALYZE_CV
 * search       : SEARCH_JOBS → MATCH
 * match        : MATCH
 * documents    : ADAPT_CV → COVER_LETTER → PREPARE_APPLICATIONS
 * adapt_cv     : ADAPT_CV
 * cover_letter : COVER_LETTER
 * import_offer : IMPORT_OFFER → MATCH (si un candidat est indiqué)
 * </pre>
 */
public final class WorkflowPlan {

    public enum Step {
        ANALYZE_CV(SERVICE_CV_ANALYSIS, SmartJobOntology.ANALYZE_CV, 300),
        SEARCH_JOBS(SERVICE_JOB_SEARCH, SmartJobOntology.SEARCH_JOBS, 420),
        IMPORT_OFFER(SERVICE_JOB_SEARCH, SmartJobOntology.IMPORT_OFFER, 180),
        MATCH(SERVICE_MATCHING, SmartJobOntology.MATCH, 420),
        ADAPT_CV(SERVICE_CV_ADAPTATION, SmartJobOntology.ADAPT_CV, 900),
        COVER_LETTER(SERVICE_COVER_LETTER, GENERATE_LETTER, 1200),
        PREPARE_APPLICATIONS(SERVICE_APPLICATION, SmartJobOntology.PREPARE_APPLICATIONS, 300),
        DELIVER_APPROVED(SERVICE_SUBMISSION, SmartJobOntology.DELIVER_APPROVED, 1500);

        public final String service;
        public final String action;
        public final int timeoutSeconds;

        Step(String service, String action, int timeoutSeconds) {
            this.service = service;
            this.action = action;
            this.timeoutSeconds = timeoutSeconds;
        }
    }

    private WorkflowPlan() {
    }

    public static List<Step> forKind(String kind, Map<String, Object> params) {
        List<Step> steps = new ArrayList<>();
        switch (kind) {
            case "deliver":
                steps.add(Step.DELIVER_APPROVED);
                break;
            case "full":
                if (params.get("upload_path") != null) {
                    steps.add(Step.ANALYZE_CV);
                }
                steps.add(Step.SEARCH_JOBS);
                steps.add(Step.MATCH);
                steps.add(Step.ADAPT_CV);
                steps.add(Step.COVER_LETTER);
                steps.add(Step.PREPARE_APPLICATIONS);
                break;
            case "analyze_cv":
                steps.add(Step.ANALYZE_CV);
                break;
            case "search":
                steps.add(Step.SEARCH_JOBS);
                steps.add(Step.MATCH);
                break;
            case "match":
                steps.add(Step.MATCH);
                break;
            case "documents":
                steps.add(Step.ADAPT_CV);
                steps.add(Step.COVER_LETTER);
                steps.add(Step.PREPARE_APPLICATIONS);
                break;
            case "adapt_cv":
                steps.add(Step.ADAPT_CV);
                break;
            case "cover_letter":
                steps.add(Step.COVER_LETTER);
                break;
            case "import_offer":
                steps.add(Step.IMPORT_OFFER);
                if (params.get("candidate_id") != null) {
                    steps.add(Step.MATCH);
                }
                break;
            default:
                throw new IllegalArgumentException("Type de workflow inconnu : " + kind);
        }
        return steps;
    }
}
