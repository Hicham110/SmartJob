package com.smartjob.mas.gateway;

import com.smartjob.mas.agents.ManagerAgent;
import com.smartjob.mas.core.AgentDirectory;
import com.smartjob.mas.core.MessageTrace;
import com.smartjob.mas.core.WorkflowRequest;
import com.smartjob.mas.util.Json;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import jade.wrapper.AgentController;
import jade.wrapper.StaleProxyException;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Map;
import java.util.concurrent.Executors;
import java.util.function.Supplier;
import java.util.logging.Logger;

/**
 * Passerelle HTTP du système multi-agents (port {@code JADE_GATEWAY_PORT}, 8090 par défaut).
 *
 * <ul>
 *   <li>{@code POST /workflows} : transmet une demande au ManagerAgent par communication O2A ;</li>
 *   <li>{@code GET /agents} : état des agents, services découverts, messages échangés ;</li>
 *   <li>{@code GET /health} : disponibilité de la plateforme.</li>
 * </ul>
 * La passerelle ne contient aucune logique métier : elle ne fait que déposer les demandes
 * dans la file O2A du ManagerAgent, qui coordonne ensuite les agents par messages ACL.
 */
public final class GatewayServer {

    private static final Logger LOG = Logger.getLogger(GatewayServer.class.getName());

    private final HttpServer server;
    private final AgentController manager;
    private final Supplier<ManagerAgent> managerRef;
    private final String token;
    private final String platformName;

    public GatewayServer(int port, AgentController manager, Supplier<ManagerAgent> managerRef, String token,
                         String platformName) throws IOException {
        this.manager = manager;
        this.managerRef = managerRef;
        this.token = token;
        this.platformName = platformName;
        this.server = HttpServer.create(new InetSocketAddress("127.0.0.1", port), 0);
        server.setExecutor(Executors.newFixedThreadPool(4));
        server.createContext("/health", this::health);
        server.createContext("/agents", this::agents);
        server.createContext("/workflows", this::workflows);
    }

    public void start() {
        server.start();
        LOG.info("Passerelle JADE à l'écoute sur http://127.0.0.1:" + server.getAddress().getPort());
    }

    public void stop() {
        server.stop(0);
    }

    public int port() {
        return server.getAddress().getPort();
    }

    private boolean authorized(HttpExchange ex) {
        String given = ex.getRequestHeaders().getFirst("X-SmartJob-Token");
        return given != null && MessageDigest.isEqual(given.getBytes(StandardCharsets.UTF_8),
                token.getBytes(StandardCharsets.UTF_8));
    }

    private boolean ready() {
        ManagerAgent m = managerRef.get();
        return m != null && m.isDirectoryComplete();
    }

    private void health(HttpExchange ex) throws IOException {
        reply(ex, 200, Json.of("status", ready() ? "ok" : "starting", "platform", platformName));
    }

    private void agents(HttpExchange ex) throws IOException {
        if (!authorized(ex)) {
            reply(ex, 401, Json.of("error", "unauthorized"));
            return;
        }
        ManagerAgent m = managerRef.get();
        reply(ex, 200, Json.of(
                "platform", platformName,
                "jade_version", jade.core.Runtime.getVersionInfo(),
                "ready", ready(),
                "agents", AgentDirectory.snapshot(),
                "services", m == null ? Map.of() : m.knownServices(),
                "running_workflows", m == null ? 0 : m.runningWorkflows(),
                "acl_messages_sent", MessageTrace.total()));
    }

    private void workflows(HttpExchange ex) throws IOException {
        if (!"POST".equals(ex.getRequestMethod())) {
            reply(ex, 405, Json.of("error", "method_not_allowed"));
            return;
        }
        if (!authorized(ex)) {
            reply(ex, 401, Json.of("error", "unauthorized"));
            return;
        }
        Map<String, Object> body;
        try (InputStream in = ex.getRequestBody()) {
            body = Json.parseObject(new String(in.readAllBytes(), StandardCharsets.UTF_8));
        } catch (RuntimeException e) {
            reply(ex, 400, Json.of("error", "invalid_json", "message", e.getMessage()));
            return;
        }
        String id = Json.str(body, "workflow_id", null);
        String kind = Json.str(body, "kind", null);
        if (id == null || kind == null) {
            reply(ex, 400, Json.of("error", "invalid_request", "message", "workflow_id et kind requis"));
            return;
        }
        try {
            manager.putO2AObject(new WorkflowRequest(id, kind, Json.obj(body.get("params"))), AgentController.ASYNC);
        } catch (StaleProxyException e) {
            reply(ex, 503, Json.of("error", "manager_unavailable", "message", e.getMessage()));
            return;
        }
        LOG.info("Workflow " + id + " (" + kind + ") transmis au ManagerAgent");
        reply(ex, 202, Json.of("accepted", true, "workflow_id", id, "ready", ready()));
    }

    private static void reply(HttpExchange ex, int code, Map<String, Object> body) throws IOException {
        byte[] bytes = Json.stringify(body).getBytes(StandardCharsets.UTF_8);
        ex.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        ex.sendResponseHeaders(code, bytes.length);
        try (OutputStream out = ex.getResponseBody()) {
            out.write(bytes);
        }
    }
}
