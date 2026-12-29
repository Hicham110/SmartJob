package com.smartjob.mas.agents;

import static com.smartjob.mas.core.SmartJobOntology.*;

import com.smartjob.mas.core.SmartJobAgent;
import com.smartjob.mas.core.WorkflowContext;
import com.smartjob.mas.core.WorkflowPlan;
import com.smartjob.mas.core.WorkflowPlan.Step;
import com.smartjob.mas.core.WorkflowRequest;
import com.smartjob.mas.util.AgentException;
import com.smartjob.mas.util.Json;

import jade.core.AID;
import jade.core.behaviours.CyclicBehaviour;
import jade.core.behaviours.FSMBehaviour;
import jade.core.behaviours.OneShotBehaviour;
import jade.lang.acl.ACLMessage;
import jade.proto.AchieveREInitiator;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.Vector;
import java.util.concurrent.ConcurrentHashMap;

/**
 * ManagerAgent — coordination générale.
 *
 * <p>Il reçoit les demandes de workflow de la passerelle HTTP (communication O2A), choisit
 * le plan d'étapes, puis pilote chaque workflow par un {@link FSMBehaviour} dont chaque
 * état est une interaction FIPA-Request ({@link AchieveREInitiator}) avec l'agent
 * spécialisé découvert dans le DF. Il prend les décisions de coordination (offres
 * retenues pour la génération de documents, poursuite ou arrêt en cas d'erreur) et
 * fait enregistrer la progression par le StorageAgent. Plusieurs workflows peuvent
 * s'exécuter en parallèle.</p>
 */
public class ManagerAgent extends SmartJobAgent {

    private static final long serialVersionUID = 1L;
    private static final int OK = 0;
    private static final int SEARCH_AGAIN = 2;
    private static final int ERROR = 1;

    private static final java.util.concurrent.atomic.AtomicReference<ManagerAgent> CURRENT =
            new java.util.concurrent.atomic.AtomicReference<>();

    private final Map<String, WorkflowContext> running = new ConcurrentHashMap<>();
    private final java.util.Deque<WorkflowRequest> pending = new java.util.ArrayDeque<>();

    @Override
    protected String serviceType() {
        return SERVICE_COORDINATION;
    }

    @Override
    protected Set<String> supportedActions() {
        return Collections.emptySet();
    }

    @Override
    protected Set<String> requiredServices() {
        return Set.of(SERVICE_CV_ANALYSIS, SERVICE_JOB_SEARCH, SERVICE_MATCHING, SERVICE_CV_ADAPTATION,
                SERVICE_COVER_LETTER, SERVICE_STORAGE, SERVICE_APPLICATION, SERVICE_SUBMISSION);
    }

    @Override
    protected Map<String, Object> handle(String action, Map<String, Object> content, RequestContext ctx)
            throws AgentException {
        throw new AgentException("unsupported_action", "Le ManagerAgent ne traite pas de requêtes directes");
    }

    /** Instance active (lecture de l'état par la passerelle HTTP). */
    public static ManagerAgent current() {
        return CURRENT.get();
    }

    @Override
    protected void onSetup() {
        CURRENT.set(this);
        setEnabledO2ACommunication(true, 100);
        addBehaviour(new CyclicBehaviour(this) {
            private static final long serialVersionUID = 1L;

            @Override
            public void action() {
                Object o = myAgent.getO2AObject();
                if (o instanceof WorkflowRequest) {
                    pending.add((WorkflowRequest) o);
                }
                // Les workflows attendent que tous les services aient été découverts dans le DF
                while (!pending.isEmpty() && isDirectoryComplete()) {
                    startWorkflow(pending.poll());
                }
                if (o == null) {
                    block(200);
                }
            }
        });
    }

    public int runningWorkflows() {
        return running.size();
    }

    // ------------------------------------------------------------ workflow
    private void startWorkflow(WorkflowRequest req) {
        WorkflowContext ctx = new WorkflowContext(req.workflowId, req.kind, req.params);
        List<Step> plan;
        try {
            plan = WorkflowPlan.forKind(req.kind, req.params);
        } catch (IllegalArgumentException e) {
            ctx.error = e.getMessage();
            notifyStorage(ctx, Json.of("status", "failed", "error", e.getMessage()));
            return;
        }
        running.put(ctx.workflowId, ctx);
        log.info("Workflow " + ctx.workflowId + " (" + ctx.kind + ") : " + plan);
        List<Object> planNames = new ArrayList<>();
        for (Step s : plan) {
            planNames.add(s.name());
        }
        notifyStorage(ctx, Json.of("status", "running", "current_step", plan.isEmpty() ? null : plan.get(0).name(),
                "step_event", Json.of("step", "PLAN", "status", "created", "agent", getLocalName(),
                        "summary", Json.of("plan", planNames)),
                "result", Json.of("plan", planNames)));

        FSMBehaviour fsm = new FSMBehaviour(this) {
            private static final long serialVersionUID = 1L;

            @Override
            public int onEnd() {
                running.remove(ctx.workflowId);
                return super.onEnd();
            }
        };
        for (int i = 0; i < plan.size(); i++) {
            Step step = plan.get(i);
            String state = stateName(i, step);
            if (i == 0) {
                fsm.registerFirstState(new StepBehaviour(ctx, step), state);
            } else {
                fsm.registerState(new StepBehaviour(ctx, step), state);
            }
        }
        fsm.registerLastState(new FinishBehaviour(ctx, true), "DONE");
        fsm.registerLastState(new FinishBehaviour(ctx, false), "FAILED");
        for (int i = 0; i < plan.size(); i++) {
            String next = i + 1 < plan.size() ? stateName(i + 1, plan.get(i + 1)) : "DONE";
            fsm.registerTransition(stateName(i, plan.get(i)), next, OK);
            fsm.registerTransition(stateName(i, plan.get(i)), "FAILED", ERROR);
        }
        if (req.params.containsKey("match_target") && plan.contains(Step.MATCH)) {
            String search = stateName(plan.indexOf(Step.SEARCH_JOBS), Step.SEARCH_JOBS);
            String match = stateName(plan.indexOf(Step.MATCH), Step.MATCH);
            fsm.registerTransition(match, search, SEARCH_AGAIN, new String[]{search, match});
        }
        addBehaviour(fsm);
    }

    private static String stateName(int i, Step step) {
        return i + "_" + step.name();
    }

    /** Enregistrement asynchrone de la progression (FIPA-Request vers le StorageAgent). */
    private void notifyStorage(WorkflowContext ctx, Map<String, Object> update) {
        AID storage;
        try {
            storage = findService(SERVICE_STORAGE, 0); // thread de l'agent : pas d'attente bloquante
        } catch (AgentException e) {
            log.warning("StorageAgent indisponible : progression non enregistrée");
            return;
        }
        update.put("workflow_id", ctx.workflowId);
        if (ctx.candidateId != null) {
            update.putIfAbsent("candidate_id", ctx.candidateId);
        }
        ACLMessage msg = newRequest(storage, UPDATE_WORKFLOW, update, ctx.workflowId);
        addBehaviour(new AchieveREInitiator(this, msg) {
            private static final long serialVersionUID = 1L;

            @Override
            protected void handleFailure(ACLMessage failure) {
                log.warning("Mise à jour du workflow refusée : " + failure.getContent());
            }
        });
    }

    /** Une étape = une conversation FIPA-Request avec l'agent fournissant le service. */
    private final class StepBehaviour extends AchieveREInitiator {
        private static final long serialVersionUID = 1L;
        private final WorkflowContext ctx;
        private final Step step;
        private int exitCode = OK;
        private boolean skipped;
        private long start;
        private String agentName = "?";

        StepBehaviour(WorkflowContext ctx, Step step) {
            super(ManagerAgent.this, null);
            this.ctx = ctx;
            this.step = step;
        }

        @Override
        protected Vector<ACLMessage> prepareRequests(ACLMessage ignored) {
            Vector<ACLMessage> v = new Vector<>();
            start = System.currentTimeMillis();
            Map<String, Object> content;
            try {
                content = buildContent(ctx, step);
            } catch (AgentException e) {
                fail(e.getMessage());
                return v;
            }
            if (content == null) { // étape sans objet : décision du Manager
                skipped = true;
                notifyStorage(ctx, Json.of("step_event", Json.of("step", step.name(), "status", "skipped",
                        "agent", getLocalName(), "summary", Json.of("reason", ctx.summary.get("skip_reason")))));
                return v;
            }
            AID target;
            try {
                target = findService(step.service, 0);
            } catch (AgentException e) {
                fail(e.getMessage());
                return v;
            }
            agentName = target.getLocalName();
            ACLMessage req = newRequest(target, step.action, content, ctx.workflowId);
            req.setReplyByDate(new Date(System.currentTimeMillis() + step.timeoutSeconds * 1000L));
            notifyStorage(ctx, Json.of("current_step", step.name(),
                    "step_event", Json.of("step", step.name(), "status", "started", "agent", agentName)));
            v.add(req);
            return v;
        }

        @Override
        protected void handleAgree(ACLMessage agree) {
            log.fine(agree.getSender().getLocalName() + " accepte " + step.action);
        }

        @Override
        protected void handleInform(ACLMessage inform) {
            try {
                Map<String, Object> result = Json.parseObject(inform.getContent());
                Map<String, Object> summary = consumeResult(ctx, step, result);
                notifyStorage(ctx, Json.of(
                        "candidate_id", ctx.candidateId,
                        "step_event", Json.of("step", step.name(), "status", "completed", "agent", agentName,
                                "duration_ms", System.currentTimeMillis() - start, "summary", summary),
                        "result", Json.of(step.name().toLowerCase(), summary)));
            } catch (RuntimeException e) {
                fail("Résultat illisible de " + agentName + " : " + e.getMessage());
            }
        }

        @Override
        protected void handleRefuse(ACLMessage refuse) {
            fail(agentName + " a refusé la requête : " + safeParse(refuse.getContent()).get("message"));
        }

        @Override
        protected void handleNotUnderstood(ACLMessage nu) {
            fail(agentName + " n'a pas compris la requête");
        }

        @Override
        protected void handleFailure(ACLMessage failure) {
            Map<String, Object> err = safeParse(failure.getContent());
            fail(Json.str(err, "message", "échec de " + agentName));
        }

        @Override
        protected void handleAllResultNotifications(Vector resultNotifications) {
            if (!skipped && exitCode == OK && resultNotifications.isEmpty()) {
                fail("Délai dépassé : pas de réponse de " + agentName + " après " + step.timeoutSeconds + " s");
            }
        }

        private void fail(String message) {
            exitCode = ERROR;
            ctx.error = "[" + step.name() + "] " + message;
            ctx.failedStep = step.name();
            log.warning("Workflow " + ctx.workflowId + " : " + ctx.error);
            notifyStorage(ctx, Json.of("step_event", Json.of("step", step.name(), "status", "failed",
                    "agent", agentName, "error", message, "duration_ms", System.currentTimeMillis() - start)));
        }

        @Override
        public int onEnd() {
            int target = (int) Json.lng(ctx.params, "match_target", 0);
            if (exitCode == OK && step == Step.MATCH && target > ctx.selectedJobIds.size()
                    && ctx.newJobs > 0) {
                return SEARCH_AGAIN;
            }
            return exitCode;
        }
    }

    /** État final : succès ou échec du workflow, résumé enregistré. */
    private final class FinishBehaviour extends OneShotBehaviour {
        private static final long serialVersionUID = 1L;
        private final WorkflowContext ctx;
        private final boolean success;

        FinishBehaviour(WorkflowContext ctx, boolean success) {
            super(ManagerAgent.this);
            this.ctx = ctx;
            this.success = success;
        }

        @Override
        public void action() {
            ctx.summary.put("duration_s", (System.currentTimeMillis() - ctx.startedAt) / 1000.0);
            ctx.summary.put("warnings", ctx.warnings);
            if (ctx.candidateId != null) {
                ctx.summary.put("candidate_id", ctx.candidateId);
            }
            Map<String, Object> update = Json.of("status", success ? "succeeded" : "failed",
                    "current_step", success ? "DONE" : ctx.failedStep,
                    "result", Json.of("summary", ctx.summary));
            if (!success) {
                update.put("error", ctx.error);
            }
            notifyStorage(ctx, update);
            log.info("Workflow " + ctx.workflowId + (success ? " terminé avec succès" : " en échec : " + ctx.error));
        }
    }

    // ------------------------------------------------------ décisions
    /** Construit le contenu de la requête d'une étape ; {@code null} = étape sautée. */
    private Map<String, Object> buildContent(WorkflowContext ctx, Step step) throws AgentException {
        Map<String, Object> p = ctx.params;
        switch (step) {
            case ANALYZE_CV: {
                Map<String, Object> c = Json.of("file_path", p.get("upload_path"));
                if (ctx.candidateId != null) {
                    c.put("candidate_id", ctx.candidateId);
                }
                return c;
            }
            case SEARCH_JOBS: {
                Map<String, Object> criteria = Json.obj(p.get("criteria"));
                if (Json.list(criteria.get("keywords")).isEmpty() && Json.list(criteria.get("technologies")).isEmpty()
                        && ctx.summary.get("suggested_keywords") != null) {
                    // Critères absents : le Manager utilise les mots-clés suggérés par l'analyse du CV
                    criteria = new java.util.LinkedHashMap<>(criteria);
                    criteria.put("keywords", ctx.summary.get("suggested_keywords"));
                    ctx.warnings.add("Aucun mot-clé fourni : recherche basée sur le profil analysé");
                }
                if (p.containsKey("match_target")) {
                    criteria = new java.util.LinkedHashMap<>(criteria);
                    criteria.put("excluded_keys", new ArrayList<>(ctx.seenKeys));
                    List<Object> keywords = new ArrayList<>(Json.list(criteria.get("keywords")));
                    if (!keywords.isEmpty()) {
                        Collections.rotate(keywords, -ctx.searchRound);
                        criteria.put("keywords", keywords);
                    }
                    ctx.searchRound++;
                }
                return Json.of("criteria", criteria);
            }
            case DELIVER_APPROVED:
                return Json.of("workflow_id", ctx.workflowId);
            case IMPORT_OFFER:
                return Json.of("url", p.get("url"), "use_browser", p.getOrDefault("use_browser", false));
            case MATCH: {
                requireCandidate(ctx);
                Map<String, Object> c = Json.of("candidate_id", ctx.candidateId,
                        "preferences", Json.obj(p.get("preferences")), "weights", p.get("weights"));
                if (!ctx.foundJobIds.isEmpty()) {
                    c.put("job_ids", ctx.foundJobIds);
                } else if ("search".equals(ctx.kind) || "full".equals(ctx.kind) || "import_offer".equals(ctx.kind)) {
                    ctx.summary.put("skip_reason", "aucune offre trouvée");
                    return null;
                }
                return c;
            }
            case ADAPT_CV:
            case COVER_LETTER: {
                requireCandidate(ctx);
                if (ctx.selectedJobIds.isEmpty()) {
                    ctx.summary.put("skip_reason", "aucune offre n'atteint le score minimal de " + ctx.minScore());
                    return null;
                }
                Map<String, Object> c = Json.of("candidate_id", ctx.candidateId, "job_ids", ctx.selectedJobIds,
                        "llm", Json.obj(p.get("llm")), "tone", p.getOrDefault("tone", "professionnel"));
                if (p.get("language") != null) {
                    c.put("language", p.get("language"));
                }
                if (p.get("motivation") != null) {
                    c.put("motivation", p.get("motivation"));
                }
                return c;
            }
            case PREPARE_APPLICATIONS: {
                requireCandidate(ctx);
                if (ctx.selectedJobIds.isEmpty()) {
                    ctx.summary.put("skip_reason", "aucune offre retenue");
                    return null;
                }
                List<Object> items = new ArrayList<>();
                for (Object id : ctx.selectedJobIds) {
                    long jobId = ((Number) id).longValue();
                    items.add(Json.of("job_id", jobId, "match_score", ctx.scores.get(jobId),
                            "cv_document_id", ctx.cvDocuments.get(jobId),
                            "letter_document_id", ctx.letterDocuments.get(jobId)));
                }
                return Json.of("candidate_id", ctx.candidateId, "items", items, "min_score", ctx.minScore());
            }
            default:
                throw new AgentException("unknown_step", step.name());
        }
    }

    private static void requireCandidate(WorkflowContext ctx) throws AgentException {
        if (ctx.candidateId == null) {
            throw new AgentException("missing_candidate", "Aucun candidat : analysez d'abord un CV");
        }
    }

    /** Intègre le résultat d'une étape au contexte et retourne un résumé pour l'historique. */
    private Map<String, Object> consumeResult(WorkflowContext ctx, Step step, Map<String, Object> r) {
        switch (step) {
            case ANALYZE_CV: {
                ctx.candidateId = Json.lng(r, "candidate_id", 0);
                ctx.summary.put("suggested_keywords", r.get("suggested_keywords"));
                ctx.warnings.addAll(Json.list(r.get("warnings")));
                return Json.of("candidate_id", ctx.candidateId, "full_name", r.get("full_name"),
                        "skills_count", r.get("skills_count"), "completeness", r.get("completeness"),
                        "extraction_method", r.get("extraction_method"), "warnings", r.get("warnings"));
            }
            case SEARCH_JOBS:
            case IMPORT_OFFER: {
                int previous = ctx.foundJobIds.size();
                java.util.Set<Object> distinct = new java.util.LinkedHashSet<>(ctx.foundJobIds);
                distinct.addAll(Json.list(r.get("job_ids")));
                ctx.foundJobIds = new ArrayList<>(distinct);
                ctx.newJobs = distinct.size() - previous;
                ctx.seenKeys.addAll(Json.list(r.get("seen_keys")));
                ctx.summary.put("search_round", ctx.searchRound);
                if ("import_offer".equals(ctx.kind)) {
                    ctx.summary.put("imported_job_ids", ctx.foundJobIds);
                }
                ctx.summary.put("offers_found", ctx.foundJobIds.size());
                return Json.of("offers", ctx.foundJobIds.size(), "new_offers", r.get("new_offers"),
                        "duplicates_removed", r.get("duplicates_removed"), "sources", r.get("sources"));
            }
            case MATCH: {
                ctx.ranking = Json.list(r.get("ranking"));
                // Décision du Manager : offres retenues pour la génération de documents
                if (ctx.params.get("job_ids") == null) {
                    ctx.ranking.sort(java.util.Comparator.comparingInt(o ->
                            (int) Json.lng(Json.obj(o), "geographic_priority", 2)));
                    List<Object> selected = new ArrayList<>();
                    for (Object o : ctx.ranking) {
                        Map<String, Object> m = Json.obj(o);
                        if (selected.size() < Json.lng(ctx.params, "match_target", Integer.MAX_VALUE)
                                && Json.dbl(m, "score", 0) >= ctx.minScore() && (ctx.topN() == 0 || selected.size() < ctx.topN())) {
                            selected.add(Json.lng(m, "job_id", 0));
                        }
                    }
                    ctx.selectedJobIds = selected;
                }
                for (Object o : ctx.ranking) {
                    Map<String, Object> m = Json.obj(o);
                    ctx.scores.put(Json.lng(m, "job_id", 0), Json.dbl(m, "score", 0));
                }
                List<Object> top = ctx.ranking.subList(0, Math.min(5, ctx.ranking.size()));
                ctx.summary.put("top_matches", new ArrayList<>(top));
                ctx.summary.put("selected_job_ids", ctx.selectedJobIds);
                return Json.of("round", ctx.searchRound, "target", ctx.params.get("match_target"), "ranked", ctx.ranking.size(), "best_score", r.get("best_score"),
                        "top", new ArrayList<>(top), "selected_for_documents", ctx.selectedJobIds);
            }
            case ADAPT_CV:
            case COVER_LETTER: {
                Map<Long, Object> target = step == Step.ADAPT_CV ? ctx.cvDocuments : ctx.letterDocuments;
                for (Object o : Json.list(r.get("documents"))) {
                    Map<String, Object> d = Json.obj(o);
                    target.put(Json.lng(d, "job_id", 0), d.get("document_id"));
                }
                ctx.summary.put(step == Step.ADAPT_CV ? "cv_documents" : "letter_documents", new ArrayList<>(
                        Json.list(r.get("documents"))));
                if (!Json.list(r.get("errors")).isEmpty()) {
                    ctx.warnings.add(step.name() + " : " + Json.list(r.get("errors")).size() + " offre(s) en échec");
                }
                return Json.of("documents", Json.list(r.get("documents")).size(), "errors", r.get("errors"));
            }
            case DELIVER_APPROVED: {
                ctx.summary.put("deliveries", r.get("deliveries"));
                return Json.of("processed", Json.obj(r.get("deliveries")).size());
            }
            case PREPARE_APPLICATIONS: {
                ctx.summary.put("application_ids", r.get("application_ids"));
                return Json.of("applications", r.get("application_ids"), "ready_to_apply", r.get("ready_to_apply"),
                        "to_review", r.get("to_review"), "notice", r.get("notice"));
            }
            default:
                return r;
        }
    }
}
