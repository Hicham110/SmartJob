package com.smartjob.mas;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import com.smartjob.mas.util.BackendClient;
import com.smartjob.mas.util.Config;
import com.smartjob.mas.util.Json;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

import org.junit.AfterClass;
import org.junit.Before;
import org.junit.BeforeClass;
import org.junit.Test;

/**
 * Test d'intégration du système multi-agents : la vraie plateforme JADE (9 agents, DF,
 * messages ACL FIPA-Request, FSM du ManagerAgent) est démarrée face à un backend HTTP
 * simulé qui enregistre les appels. On vérifie le déroulement complet d'un workflow,
 * les décisions du Manager et la gestion des erreurs.
 */
public class PlatformIntegrationTest {

    private static HttpServer fakeBackend;
    private static SmartJobPlatform platform;
    private static final List<Map<String, Object>> workflowUpdates = new CopyOnWriteArrayList<>();
    private static final List<String> calls = new CopyOnWriteArrayList<>();
    private static final List<Map<String, Object>> preparedApplications = new CopyOnWriteArrayList<>();
    private static final AtomicInteger tracedMessages = new AtomicInteger();
    private static final List<Map<String, Object>> traces = new CopyOnWriteArrayList<>();
    private static final AtomicInteger documentIds = new AtomicInteger(500);
    private static final AtomicBoolean searchFails = new AtomicBoolean(false);
    private static final HttpClient http = HttpClient.newBuilder().proxy(HttpClient.Builder.NO_PROXY).build();

    @BeforeClass
    public static void startPlatform() throws Exception {
        fakeBackend = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        fakeBackend.setExecutor(Executors.newFixedThreadPool(8));
        fakeBackend.createContext("/", PlatformIntegrationTest::route);
        fakeBackend.start();
        String url = "http://127.0.0.1:" + fakeBackend.getAddress().getPort();
        platform = SmartJobPlatform.start(1219, 0, false, new BackendClient(url, "test-token", 0));
        // attendre la découverte des services dans le DF
        long deadline = System.currentTimeMillis() + 20_000;
        while (System.currentTimeMillis() < deadline) {
            HttpResponse<String> r = get("/health");
            if (r.body().contains("\"ok\"")) {
                return;
            }
            Thread.sleep(100);
        }
        throw new IllegalStateException("La plateforme n'est pas prête");
    }

    @AfterClass
    public static void stop() {
        if (platform != null) {
            platform.shutdown();
        }
        if (fakeBackend != null) {
            fakeBackend.stop(0);
        }
    }

    @Before
    public void reset() {
        workflowUpdates.clear();
        calls.clear();
        preparedApplications.clear();
        searchFails.set(false);
    }

    // ------------------------------------------------------------------ tests
    @Test
    public void fullWorkflowIsCoordinatedByAgents() throws Exception {
        submit("wf-full", "full", Json.of("upload_path", "/uploads/cv.pdf", "top_n", 3L, "min_score", 50.0,
                "criteria", Json.of("keywords", List.of("data")), "preferences", Json.of()));
        Map<String, Object> last = awaitFinal("wf-full");
        assertEquals("Workflow : " + last, "succeeded", last.get("status"));

        List<String> completed = new ArrayList<>();
        for (Map<String, Object> u : workflowUpdates) {
            Map<String, Object> ev = Json.obj(u.get("step_event"));
            if ("completed".equals(ev.get("status"))) {
                completed.add(String.valueOf(ev.get("step")));
            }
        }
        assertEquals(List.of("ANALYZE_CV", "SEARCH_JOBS", "MATCH", "ADAPT_CV", "COVER_LETTER",
                "PREPARE_APPLICATIONS"), completed);

        // Décision du Manager : seule l'offre 11 (score 82 ≥ 50) reçoit des documents
        assertEquals(1, preparedApplications.size());
        Map<String, Object> item = preparedApplications.get(0);
        assertEquals(11L, item.get("job_id"));
        assertNotNull(item.get("cv_document_id"));
        assertNotNull(item.get("letter_document_id"));
        assertEquals("to_apply", item.get("status"));
        assertEquals("website", Json.obj(item.get("submission")).get("method"));

        // Les agents spécialisés passent par le StorageAgent pour la persistance
        assertTrue(calls.contains("POST /storage/candidates"));
        assertTrue(calls.contains("POST /storage/offers"));
        assertTrue(calls.contains("POST /storage/matches"));
        assertTrue(calls.stream().filter(c -> c.equals("POST /storage/documents")).count() >= 2);

        // Le journal ACL est persisté par le StorageAgent
        long deadline = System.currentTimeMillis() + 5000;
        while (tracedMessages.get() == 0 && System.currentTimeMillis() < deadline) {
            Thread.sleep(100);
        }
        assertTrue("messages ACL tracés", tracedMessages.get() > 10);
        // Chaque échange (requête, accord, résultat) est rattaché au workflow
        for (String perf : List.of("REQUEST", "AGREE", "INFORM")) {
            assertTrue(perf + " rattaché au workflow", traces.stream().anyMatch(
                    t -> perf.equals(t.get("performative")) && "wf-full".equals(t.get("workflow_id"))));
        }
    }

    @Test
    public void failingStepStopsWorkflowWithExplicitError() throws Exception {
        searchFails.set(true);
        submit("wf-fail", "search", Json.of("candidate_id", 7L, "criteria", Json.of("keywords", List.of("x"))));
        Map<String, Object> last = awaitFinal("wf-fail");
        assertEquals("failed", last.get("status"));
        assertTrue(String.valueOf(last.get("error")).contains("SEARCH_JOBS"));
        assertTrue(String.valueOf(last.get("error")).contains("source indisponible"));
        assertTrue("le matching ne doit pas être lancé", !calls.contains("POST /ai/match"));
    }

    @Test
    public void unknownWorkflowKindIsRejected() throws Exception {
        submit("wf-unknown", "teleport", Json.of());
        Map<String, Object> last = awaitFinal("wf-unknown");
        assertEquals("failed", last.get("status"));
    }

    @Test
    public void gatewayRequiresToken() throws Exception {
        HttpRequest req = HttpRequest.newBuilder(gatewayUri("/workflows"))
                .POST(HttpRequest.BodyPublishers.ofString("{}")).build();
        assertEquals(401, http.send(req, HttpResponse.BodyHandlers.ofString()).statusCode());
        HttpResponse<String> agents = http.send(HttpRequest.newBuilder(gatewayUri("/agents"))
                .header("X-SmartJob-Token", Config.gatewayToken()).build(), HttpResponse.BodyHandlers.ofString());
        Map<String, Object> body = Json.parseObject(agents.body());
        assertEquals(9, Json.list(body.get("agents")).size());
        assertEquals(8, Json.obj(body.get("services")).size());
    }

    // --------------------------------------------------------------- outils
    private static URI gatewayUri(String path) {
        return URI.create("http://127.0.0.1:" + platform.gateway().port() + path);
    }

    private static HttpResponse<String> get(String path) throws Exception {
        return http.send(HttpRequest.newBuilder(gatewayUri(path)).build(), HttpResponse.BodyHandlers.ofString());
    }

    private static void submit(String id, String kind, Map<String, Object> params) throws Exception {
        HttpRequest req = HttpRequest.newBuilder(gatewayUri("/workflows"))
                .header("X-SmartJob-Token", Config.gatewayToken())
                .POST(HttpRequest.BodyPublishers.ofString(Json.stringify(
                        Json.of("workflow_id", id, "kind", kind, "params", params)))).build();
        assertEquals(202, http.send(req, HttpResponse.BodyHandlers.ofString()).statusCode());
    }

    private static Map<String, Object> awaitFinal(String id) throws InterruptedException {
        long deadline = System.currentTimeMillis() + 30_000;
        while (System.currentTimeMillis() < deadline) {
            for (Map<String, Object> u : workflowUpdates) {
                if (id.equals(u.get("_id")) && ("succeeded".equals(u.get("status"))
                        || "failed".equals(u.get("status")))) {
                    return u;
                }
            }
            Thread.sleep(50);
        }
        throw new AssertionError("Workflow " + id + " non terminé ; mises à jour : " + workflowUpdates);
    }

    // ------------------------------------------------------- faux backend
    private static void route(HttpExchange ex) throws IOException {
        String path = ex.getRequestURI().getPath();
        String method = ex.getRequestMethod();
        calls.add(method + " " + path);
        Map<String, Object> body = "POST".equals(method)
                ? Json.parseObject(new String(ex.getRequestBody().readAllBytes(), StandardCharsets.UTF_8))
                : Json.of();
        Map<String, Object> profile = Json.of("personal", Json.of("full_name", "Test Candidat"), "headline",
                "Data Scientist", "skills", Json.of("technical", List.of(Json.of("name", "Python"))),
                "derived", Json.of("completeness", 90L, "total_experience_years", 2.0));
        Object resp;
        int code = 200;
        if (path.equals("/ai/cv/parse")) {
            resp = Json.of("profile", profile, "extraction", Json.of("method", "pdf-text", "ocr_pages", 0L),
                    "raw_text", "texte", "source_filename", "cv.pdf", "source_path", body.get("file_path"));
        } else if (path.equals("/storage/candidates")) {
            resp = Json.of("candidate_id", 7L, "full_name", "Test Candidat");
        } else if (path.startsWith("/storage/candidates/")) {
            resp = Json.of("id", 7L, "profile", profile);
        } else if (path.equals("/ai/jobs/search")) {
            if (searchFails.get()) {
                code = 502;
                resp = Json.of("error", "external_service_error", "message", "source indisponible");
            } else {
                resp = Json.of("offers", List.of(Json.of("title", "A", "fingerprint", "f1"),
                        Json.of("title", "B", "fingerprint", "f2")), "stats", Json.of("local", Json.of("fetched", 2L)),
                        "duplicates_removed", 0L, "total_fetched", 2L);
            }
        } else if (path.equals("/storage/offers")) {
            resp = Json.of("job_ids", List.of(11L, 12L), "created", 2L, "updated", 0L);
        } else if (path.equals("/storage/offers/get")) {
            List<Object> ids = Json.list(body.get("job_ids"));
            List<Object> offers = new ArrayList<>();
            for (Object id : ids.isEmpty() ? List.of(11L, 12L) : ids) {
                offers.add(Json.of("id", id, "title", "Offre " + id, "submission",
                        Json.of("method", "website", "destination", "https://example.com/jobs/" + id)));
            }
            resp = Json.of("offers", offers);
        } else if (path.equals("/ai/match")) {
            resp = Json.of("matches", List.of(
                    Json.of("job_id", 11L, "score", 82.0, "rank", 1L, "title", "Offre 11"),
                    Json.of("job_id", 12L, "score", 40.0, "rank", 2L, "title", "Offre 12")));
        } else if (path.equals("/storage/matches")) {
            resp = Json.of("saved", 2L);
        } else if (path.startsWith("/storage/matches/")) {
            resp = Json.of("match", Json.of("score", 82.0));
        } else if (path.equals("/ai/cv/adapt")) {
            resp = Json.of("adapted", Json.of("summary", "résumé", "generator", "rules",
                    "grounding", Json.of("ok", true)), "files", Json.of("pdf", "/tmp/cv.pdf"));
        } else if (path.equals("/ai/letters/generate")) {
            resp = Json.of("letter", Json.of("text", "lettre", "generator", "rules"), "files", Json.of());
        } else if (path.equals("/storage/documents")) {
            resp = Json.of("document_id", (long) documentIds.incrementAndGet(), "version", 1L);
        } else if (path.equals("/storage/applications/prepare")) {
            for (Object o : Json.list(body.get("items"))) {
                preparedApplications.add(Json.obj(o));
            }
            resp = Json.of("application_ids", List.of(100L));
        } else if (path.startsWith("/storage/workflows/")) {
            Map<String, Object> u = new java.util.LinkedHashMap<>(body);
            u.put("_id", path.substring("/storage/workflows/".length()));
            workflowUpdates.add(u);
            resp = Json.of("id", u.get("_id"), "status", body.get("status"));
        } else if (path.equals("/storage/agent-messages")) {
            tracedMessages.addAndGet(Json.list(body.get("messages")).size());
            for (Object m : Json.list(body.get("messages"))) {
                traces.add(Json.obj(m));
                if (String.valueOf(Json.obj(m).get("conversation_id")).startsWith("ManagerAgent-analyze-cv-")) System.out.println("ACL " + Json.stringify(m));
            }
            resp = Json.of("saved", 1L);
        } else {
            code = 404;
            resp = Json.of("error", "not_found", "message", path);
        }
        byte[] bytes = Json.stringify(resp).getBytes(StandardCharsets.UTF_8);
        ex.getResponseHeaders().set("Content-Type", "application/json");
        ex.sendResponseHeaders(code, bytes.length);
        try (OutputStream out = ex.getResponseBody()) {
            out.write(bytes);
        }
    }
}
