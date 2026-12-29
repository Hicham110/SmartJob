package com.smartjob.mas.core;

import com.smartjob.mas.util.Json;

import jade.lang.acl.ACLMessage;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Journal des messages ACL émis (observabilité). Chaque agent y dépose une trace de
 * ses envois ; le StorageAgent les persiste périodiquement en base pour l'affichage
 * dans l'interface. Ce journal n'intervient jamais dans la coordination.
 */
public final class MessageTrace {

    private static final ConcurrentLinkedQueue<Map<String, Object>> QUEUE = new ConcurrentLinkedQueue<>();
    private static final AtomicLong TOTAL = new AtomicLong();
    private static final int MAX_QUEUE = 5000;

    private MessageTrace() {
    }

    public static void record(ACLMessage msg) {
        TOTAL.incrementAndGet();
        if (QUEUE.size() > MAX_QUEUE) {
            QUEUE.poll();
        }
        String content = msg.getContent() == null ? "" : msg.getContent();
        String action = null;
        String summary;
        try {
            Map<String, Object> c = Json.parseObject(content);
            action = Json.str(c, "action", null);
            summary = summarize(c);
        } catch (RuntimeException e) {
            summary = content.length() > 200 ? content.substring(0, 200) + "…" : content;
        }
        StringBuilder receivers = new StringBuilder();
        jade.util.leap.Iterator it = msg.getAllReceiver();
        while (it.hasNext()) {
            if (receivers.length() > 0) {
                receivers.append(',');
            }
            receivers.append(((jade.core.AID) it.next()).getLocalName());
        }
        QUEUE.add(Json.of(
                "workflow_id", msg.getUserDefinedParameter(SmartJobOntology.WORKFLOW_PARAM),
                "sender", msg.getSender() == null ? "?" : msg.getSender().getLocalName(),
                "receiver", receivers.toString(),
                "performative", ACLMessage.getPerformative(msg.getPerformative()),
                "conversation_id", msg.getConversationId(),
                "ontology", msg.getOntology(),
                "action", action,
                "summary", summary,
                "sent_at", Instant.now().toString()));
    }

    /** Résumé lisible du contenu JSON (les gros tableaux sont réduits à leur taille). */
    static String summarize(Map<String, Object> c) {
        StringBuilder sb = new StringBuilder();
        for (Map.Entry<String, Object> e : c.entrySet()) {
            if (sb.length() > 0) {
                sb.append(", ");
            }
            Object v = e.getValue();
            if (v instanceof List) {
                sb.append(e.getKey()).append("=[").append(((List<?>) v).size()).append(" éléments]");
            } else if (v instanceof Map) {
                sb.append(e.getKey()).append("={").append(((Map<?, ?>) v).size()).append(" champs}");
            } else {
                String s = String.valueOf(v);
                sb.append(e.getKey()).append('=').append(s.length() > 80 ? s.substring(0, 80) + "…" : s);
            }
            if (sb.length() > 400) {
                sb.append(" …");
                break;
            }
        }
        return sb.toString();
    }

    public static List<Map<String, Object>> drain(int max) {
        List<Map<String, Object>> out = new ArrayList<>();
        Map<String, Object> m;
        while (out.size() < max && (m = QUEUE.poll()) != null) {
            out.add(m);
        }
        return out;
    }

    public static void requeue(List<Map<String, Object>> batch) {
        QUEUE.addAll(batch);
    }

    public static long total() {
        return TOTAL.get();
    }
}
