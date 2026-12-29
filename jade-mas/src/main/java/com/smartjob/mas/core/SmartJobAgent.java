package com.smartjob.mas.core;

import com.smartjob.mas.util.AgentException;
import com.smartjob.mas.util.BackendClient;
import com.smartjob.mas.util.Json;

import jade.core.AID;
import jade.core.Agent;
import jade.core.behaviours.CyclicBehaviour;
import jade.domain.DFService;
import jade.domain.FIPAAgentManagement.DFAgentDescription;
import jade.domain.FIPAAgentManagement.ServiceDescription;
import jade.domain.FIPAException;
import jade.domain.FIPANames;
import jade.lang.acl.ACLMessage;
import jade.lang.acl.MessageTemplate;
import jade.proto.SubscriptionInitiator;

import java.util.Collections;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.logging.Level;
import java.util.logging.Logger;

/**
 * Classe de base des agents SmartJob.
 *
 * <ul>
 *   <li>enregistrement du service de l'agent dans le DF (pages jaunes) ;</li>
 *   <li>abonnement au DF : annuaire local des autres services, mis à jour par notifications ;</li>
 *   <li>serveur FIPA-Request : REQUEST → AGREE → INFORM/FAILURE, ou REFUSE / NOT_UNDERSTOOD ;</li>
 *   <li>traitement des requêtes hors du thread de l'agent (pool de threads) afin que l'agent
 *       reste réactif pendant les appels longs aux services IA ;</li>
 *   <li>requêtes synchrones vers un autre agent ({@link #request}) utilisables depuis ces threads ;</li>
 *   <li>traçage de tous les messages ACL émis ({@link MessageTrace}).</li>
 * </ul>
 */
public abstract class SmartJobAgent extends Agent {

    private static final long serialVersionUID = 1L;
    protected final Logger log = Logger.getLogger(getClass().getName());

    protected transient BackendClient backend;
    private final Map<String, AID> directory = new ConcurrentHashMap<>();
    private transient ExecutorService workers;
    private transient ExecutorService sequential;

    /** Type de service publié dans le DF. */
    protected abstract String serviceType();

    /** Actions acceptées par cet agent (champ {@code action} du contenu JSON). */
    protected abstract Set<String> supportedActions();

    /** Traitement métier d'une requête ; exécuté dans un thread de travail. */
    protected abstract Map<String, Object> handle(String action, Map<String, Object> content, RequestContext ctx)
            throws AgentException;

    /** Actions à traiter strictement dans l'ordre de réception (file mono-thread). */
    protected Set<String> sequentialActions() {
        return Collections.emptySet();
    }

    /** Services dont l'agent a besoin (abonnement DF). */
    protected Set<String> requiredServices() {
        return Collections.emptySet();
    }

    protected int workerThreads() {
        return 4;
    }

    @Override
    protected void setup() {
        Object[] args = getArguments();
        backend = args != null && args.length > 0 && args[0] instanceof BackendClient
                ? (BackendClient) args[0] : new BackendClient();
        workers = Executors.newFixedThreadPool(workerThreads(), r -> {
            Thread t = new Thread(r, getLocalName() + "-worker");
            t.setDaemon(true);
            return t;
        });
        sequential = Executors.newSingleThreadExecutor(r -> {
            Thread t = new Thread(r, getLocalName() + "-sequential");
            t.setDaemon(true);
            return t;
        });
        registerService();
        subscribeDirectory();
        addBehaviour(new RequestServer());
        AgentDirectory.register(getLocalName(), getClass().getSimpleName(), serviceType());
        onSetup();
        log.info(getLocalName() + " prêt (service « " + serviceType() + " »)");
    }

    /** Point d'extension pour les sous-classes. */
    protected void onSetup() {
    }

    @Override
    protected void takeDown() {
        try {
            DFService.deregister(this);
        } catch (FIPAException e) {
            log.log(Level.FINE, "Désinscription DF impossible", e);
        }
        if (workers != null) {
            workers.shutdownNow();
        }
        if (sequential != null) {
            sequential.shutdownNow();
        }
        AgentDirectory.unregister(getLocalName());
        log.info(getLocalName() + " arrêté");
    }

    // ------------------------------------------------------------ pages jaunes
    private void registerService() {
        DFAgentDescription dfd = new DFAgentDescription();
        dfd.setName(getAID());
        ServiceDescription sd = new ServiceDescription();
        sd.setType(serviceType());
        sd.setName("smartjob-" + serviceType());
        sd.addOntologies(SmartJobOntology.ONTOLOGY);
        sd.addLanguages(SmartJobOntology.LANGUAGE);
        sd.addProtocols(FIPANames.InteractionProtocol.FIPA_REQUEST);
        dfd.addServices(sd);
        try {
            DFService.register(this, dfd);
        } catch (FIPAException e) {
            log.log(Level.SEVERE, "Enregistrement DF impossible pour " + getLocalName(), e);
        }
    }

    private void subscribeDirectory() {
        for (String type : requiredServices()) {
            DFAgentDescription template = new DFAgentDescription();
            ServiceDescription sd = new ServiceDescription();
            sd.setType(type);
            template.addServices(sd);
            ACLMessage sub = DFService.createSubscriptionMessage(this, getDefaultDF(), template, null);
            addBehaviour(new SubscriptionInitiator(this, sub) {
                private static final long serialVersionUID = 1L;

                @Override
                protected void handleInform(ACLMessage inform) {
                    try {
                        for (DFAgentDescription d : DFService.decodeNotification(inform.getContent())) {
                            boolean registered = d.getAllServices().hasNext();
                            if (registered) {
                                directory.put(type, d.getName());
                            } else if (d.getName().equals(directory.get(type))) {
                                directory.remove(type);
                            }
                        }
                    } catch (FIPAException e) {
                        log.log(Level.WARNING, "Notification DF illisible", e);
                    }
                }
            });
        }
    }

    /** Vrai lorsque tous les services requis ont été découverts dans le DF. */
    public boolean isDirectoryComplete() {
        return directory.keySet().containsAll(requiredServices());
    }

    public Map<String, String> knownServices() {
        Map<String, String> m = new java.util.TreeMap<>();
        directory.forEach((k, v) -> m.put(k, v.getLocalName()));
        return m;
    }

    /** AID de l'agent fournissant le service, en attendant (au plus {@code waitMs}) sa découverte via le DF. */
    public AID findService(String type, long waitMs) throws AgentException {
        long deadline = System.currentTimeMillis() + waitMs;
        AID aid = directory.get(type);
        while (aid == null && System.currentTimeMillis() < deadline) {
            sleepQuietly(50);
            aid = directory.get(type);
        }
        if (aid == null) {
            throw new AgentException("service_unavailable", "Aucun agent ne fournit le service « " + type + " »");
        }
        return aid;
    }

    // ------------------------------------------------------------ messages
    /** File de messages traçante (extension officielle de JADE). */
    @Override
    protected jade.core.MessageQueue createMessageQueue() {
        return new TracingMessageQueue();
    }

    public ACLMessage newRequest(AID receiver, String action, Map<String, Object> content, String workflowId) {
        ACLMessage req = new ACLMessage(ACLMessage.REQUEST);
        req.addReceiver(receiver);
        req.setProtocol(FIPANames.InteractionProtocol.FIPA_REQUEST);
        req.setLanguage(SmartJobOntology.LANGUAGE);
        req.setOntology(SmartJobOntology.ONTOLOGY);
        req.setConversationId(getLocalName() + "-" + action + "-" + UUID.randomUUID().toString().substring(0, 8));
        req.setReplyWith("r" + System.nanoTime());
        if (workflowId != null) {
            req.addUserDefinedParameter(SmartJobOntology.WORKFLOW_PARAM, workflowId);
        }
        Map<String, Object> body = new java.util.LinkedHashMap<>();
        body.put("action", action);
        body.putAll(content);
        req.setContent(Json.stringify(body));
        return req;
    }

    /**
     * Requête FIPA-Request synchrone vers l'agent fournissant {@code serviceType}.
     * Utilisable uniquement depuis un thread de travail (jamais depuis le thread de l'agent).
     */
    public Map<String, Object> request(String serviceType, String action, Map<String, Object> content,
                                       String workflowId, long timeoutMs) throws AgentException {
        AID target = findService(serviceType, 10_000);
        ACLMessage req = newRequest(target, action, content, workflowId);
        MessageTemplate tpl = MessageTemplate.and(
                MessageTemplate.MatchConversationId(req.getConversationId()),
                MessageTemplate.MatchInReplyTo(req.getReplyWith()));
        send(req);
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (System.currentTimeMillis() < deadline) {
            ACLMessage reply = receive(tpl);
            if (reply == null) {
                sleepQuietly(15);
                continue;
            }
            switch (reply.getPerformative()) {
                case ACLMessage.AGREE:
                    continue; // accepté : on attend le résultat
                case ACLMessage.INFORM:
                    return Json.parseObject(reply.getContent());
                default:
                    Map<String, Object> err = safeParse(reply.getContent());
                    throw new AgentException(Json.str(err, "error", ACLMessage.getPerformative(reply.getPerformative())
                            .toLowerCase()), target.getLocalName() + " : " + Json.str(err, "message",
                            reply.getContent()));
            }
        }
        throw new AgentException("timeout", "Pas de réponse de " + target.getLocalName() + " pour « " + action
                + " » après " + timeoutMs / 1000 + " s");
    }

    /** Réponse conservant le rattachement au workflow (non recopié par {@code createReply}). */
    protected static ACLMessage replyTo(ACLMessage msg) {
        ACLMessage reply = msg.createReply();
        String wf = msg.getUserDefinedParameter(SmartJobOntology.WORKFLOW_PARAM);
        if (wf != null) {
            reply.addUserDefinedParameter(SmartJobOntology.WORKFLOW_PARAM, wf);
        }
        return reply;
    }

    protected static Map<String, Object> safeParse(String content) {
        try {
            return Json.parseObject(content);
        } catch (RuntimeException e) {
            return Json.of("message", content);
        }
    }

    protected static void sleepQuietly(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    // ------------------------------------------------------------ serveur
    /** Contexte d'une requête reçue (workflow, émetteur). */
    public static final class RequestContext {
        public final String workflowId;
        public final AID sender;
        public final String conversationId;

        RequestContext(String workflowId, AID sender, String conversationId) {
            this.workflowId = workflowId;
            this.sender = sender;
            this.conversationId = conversationId;
        }
    }

    private final class RequestServer extends CyclicBehaviour {
        private static final long serialVersionUID = 1L;
        private final MessageTemplate template = MessageTemplate.and(
                MessageTemplate.MatchPerformative(ACLMessage.REQUEST),
                MessageTemplate.MatchOntology(SmartJobOntology.ONTOLOGY));

        @Override
        public void action() {
            ACLMessage msg = myAgent.receive(template);
            if (msg == null) {
                block();
                return;
            }
            Map<String, Object> content;
            try {
                content = Json.parseObject(msg.getContent());
            } catch (RuntimeException e) {
                ACLMessage reply = replyTo(msg);
                reply.setPerformative(ACLMessage.NOT_UNDERSTOOD);
                reply.setContent(Json.stringify(Json.of("error", "invalid_content",
                        "message", "Contenu JSON invalide : " + e.getMessage())));
                send(reply);
                return;
            }
            String action = Json.str(content, "action", "");
            if (!supportedActions().contains(action)) {
                ACLMessage reply = replyTo(msg);
                reply.setPerformative(ACLMessage.REFUSE);
                reply.setContent(Json.stringify(Json.of("error", "unsupported_action",
                        "message", getLocalName() + " ne sait pas traiter l'action « " + action + " »")));
                send(reply);
                return;
            }
            ACLMessage agree = replyTo(msg);
            agree.setPerformative(ACLMessage.AGREE);
            agree.setContent(Json.stringify(Json.of("action", action, "status", "accepted")));
            send(agree);
            RequestContext ctx = new RequestContext(msg.getUserDefinedParameter(SmartJobOntology.WORKFLOW_PARAM),
                    msg.getSender(), msg.getConversationId());
            Runnable task = () -> process(msg, action, content, ctx);
            try {
                (sequentialActions().contains(action) ? sequential : workers).submit(task);
            } catch (RejectedExecutionException e) {
                ACLMessage reply = replyTo(msg);
                reply.setPerformative(ACLMessage.FAILURE);
                reply.setContent(Json.stringify(Json.of("error", "agent_stopping", "message", "Agent en arrêt")));
                send(reply);
            }
        }
    }

    private void process(ACLMessage msg, String action, Map<String, Object> content, RequestContext ctx) {
        AgentDirectory.started(getLocalName(), action);
        ACLMessage reply = replyTo(msg);
        long start = System.currentTimeMillis();
        try {
            Map<String, Object> result = handle(action, content, ctx);
            reply.setPerformative(ACLMessage.INFORM);
            Map<String, Object> body = new java.util.LinkedHashMap<>();
            body.put("action", action);
            body.put("status", "done");
            body.put("duration_ms", System.currentTimeMillis() - start);
            body.putAll(result);
            reply.setContent(Json.stringify(body));
            AgentDirectory.finished(getLocalName(), true, null);
        } catch (AgentException e) {
            log.warning(getLocalName() + " — échec de « " + action + " » : " + e.getMessage());
            reply.setPerformative(ACLMessage.FAILURE);
            reply.setContent(Json.stringify(Json.of("error", e.getCode(), "message", e.getMessage())));
            AgentDirectory.finished(getLocalName(), false, e.getMessage());
        } catch (RuntimeException e) {
            log.log(Level.SEVERE, getLocalName() + " — erreur inattendue sur « " + action + " »", e);
            reply.setPerformative(ACLMessage.FAILURE);
            reply.setContent(Json.stringify(Json.of("error", "internal_error",
                    "message", e.getClass().getSimpleName() + " : " + e.getMessage())));
            AgentDirectory.finished(getLocalName(), false, e.getMessage());
        }
        send(reply);
    }

    /** Attend la fin des tâches en cours (utilisé à l'arrêt propre). */
    public void awaitWorkers(long ms) throws InterruptedException {
        if (workers != null) {
            workers.awaitTermination(ms, TimeUnit.MILLISECONDS);
        }
    }
}
