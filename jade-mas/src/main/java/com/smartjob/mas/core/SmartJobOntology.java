package com.smartjob.mas.core;

/**
 * Vocabulaire partagé par les agents SmartJob.
 *
 * Tous les messages ACL utilisent la langue {@link #LANGUAGE} (contenu JSON), l'ontologie
 * {@link #ONTOLOGY} et le protocole FIPA-Request. Le champ {@code action} du contenu
 * désigne l'opération demandée ; le paramètre utilisateur {@link #WORKFLOW_PARAM}
 * rattache chaque échange à un workflow.
 */
public final class SmartJobOntology {

    public static final String ONTOLOGY = "smartjob-ontology";
    public static final String LANGUAGE = "application/json";
    public static final String WORKFLOW_PARAM = "X-Workflow-Id";

    // Types de service enregistrés dans le DF (pages jaunes)
    public static final String SERVICE_CV_ANALYSIS = "cv-analysis";
    public static final String SERVICE_JOB_SEARCH = "job-search";
    public static final String SERVICE_MATCHING = "matching";
    public static final String SERVICE_CV_ADAPTATION = "cv-adaptation";
    public static final String SERVICE_COVER_LETTER = "cover-letter";
    public static final String SERVICE_STORAGE = "storage";
    public static final String SERVICE_APPLICATION = "application-management";
    public static final String SERVICE_SUBMISSION = "submission";
    public static final String SERVICE_COORDINATION = "coordination";

    // Actions
    public static final String ANALYZE_CV = "analyze-cv";
    public static final String SEARCH_JOBS = "search-jobs";
    public static final String IMPORT_OFFER = "import-offer";
    public static final String MATCH = "match-offers";
    public static final String ADAPT_CV = "adapt-cv";
    public static final String GENERATE_LETTER = "generate-letter";
    public static final String PREPARE_APPLICATIONS = "prepare-applications";

    public static final String DELIVER_APPROVED = "deliver-approved";
    public static final String PLAN_SUBMISSIONS = "plan-submissions";
    public static final String SAVE_CANDIDATE = "save-candidate";
    public static final String GET_CANDIDATE = "get-candidate";
    public static final String SAVE_OFFERS = "save-offers";
    public static final String GET_OFFERS = "get-offers";
    public static final String SAVE_MATCHES = "save-matches";
    public static final String GET_MATCH = "get-match";
    public static final String SAVE_DOCUMENT = "save-document";
    public static final String SAVE_APPLICATIONS = "save-applications";
    public static final String UPDATE_WORKFLOW = "update-workflow";

    private SmartJobOntology() {
    }
}
