package com.smartjob.mas.core;

import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;

/** État observable des agents du conteneur (exposé par la passerelle HTTP /agents). */
public final class AgentDirectory {

    public static final class Info {
        final String name;
        final String className;
        final String service;
        volatile String state = "starting";
        final AtomicLong handled = new AtomicLong();
        final AtomicLong failed = new AtomicLong();
        final AtomicLong active = new AtomicLong();
        volatile String lastAction;
        volatile String lastError;
        final String startedAt = Instant.now().toString();

        Info(String name, String className, String service) {
            this.name = name;
            this.className = className;
            this.service = service;
        }
    }

    private static final Map<String, Info> AGENTS = new ConcurrentHashMap<>();

    private AgentDirectory() {
    }

    static void register(String name, String className, String service) {
        Info info = new Info(name, className, service);
        info.state = "active";
        AGENTS.put(name, info);
    }

    static void unregister(String name) {
        Info info = AGENTS.get(name);
        if (info != null) {
            info.state = "stopped";
        }
    }

    static void started(String name, String action) {
        Info i = AGENTS.get(name);
        if (i != null) {
            i.active.incrementAndGet();
            i.lastAction = action;
        }
    }

    static void finished(String name, boolean ok, String error) {
        Info i = AGENTS.get(name);
        if (i != null) {
            i.active.decrementAndGet();
            i.handled.incrementAndGet();
            if (!ok) {
                i.failed.incrementAndGet();
                i.lastError = error;
            }
        }
    }

    public static List<Map<String, Object>> snapshot() {
        List<Map<String, Object>> list = new ArrayList<>();
        for (Info i : AGENTS.values()) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("name", i.name);
            m.put("class", i.className);
            m.put("service", i.service);
            m.put("state", i.state);
            m.put("requests_handled", i.handled.get());
            m.put("requests_failed", i.failed.get());
            m.put("active_tasks", i.active.get());
            m.put("last_action", i.lastAction);
            m.put("last_error", i.lastError);
            m.put("started_at", i.startedAt);
            list.add(m);
        }
        list.sort((a, b) -> String.valueOf(a.get("name")).compareTo(String.valueOf(b.get("name"))));
        return list;
    }
}
