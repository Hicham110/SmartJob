package com.smartjob.mas.util;

import java.io.IOException;
import java.net.ConnectException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Map;
import java.util.logging.Level;
import java.util.logging.Logger;

/**
 * Client HTTP vers le backend FastAPI (services IA et stockage).
 * Gère le jeton partagé, les délais d'attente et les réessais sur erreurs réseau.
 */
public class BackendClient {

    private static final Logger LOG = Logger.getLogger(BackendClient.class.getName());

    private final String baseUrl;
    private final String token;
    private final HttpClient http;
    private final int retries;

    public BackendClient() {
        this(Config.backendUrl(), Config.backendToken(), 2);
    }

    public BackendClient(String baseUrl, String token, int retries) {
        this.baseUrl = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
        this.token = token;
        this.retries = retries;
        this.http = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(5))
                .version(HttpClient.Version.HTTP_1_1)
                .proxy(HttpClient.Builder.NO_PROXY)
                .build();
    }

    public String getBaseUrl() {
        return baseUrl;
    }

    public Map<String, Object> post(String path, Map<String, Object> body, Duration timeout) throws AgentException {
        HttpRequest.Builder b = HttpRequest.newBuilder(URI.create(baseUrl + path))
                .timeout(timeout)
                .header("Content-Type", "application/json; charset=utf-8")
                .header("X-SmartJob-Token", token)
                .POST(HttpRequest.BodyPublishers.ofString(Json.stringify(body), StandardCharsets.UTF_8));
        return send(b.build(), path);
    }

    public Map<String, Object> get(String path, Duration timeout) throws AgentException {
        HttpRequest req = HttpRequest.newBuilder(URI.create(baseUrl + path))
                .timeout(timeout)
                .header("X-SmartJob-Token", token)
                .GET().build();
        return send(req, path);
    }

    private Map<String, Object> send(HttpRequest req, String path) throws AgentException {
        int attempt = 0;
        while (true) {
            attempt++;
            try {
                HttpResponse<String> resp = http.send(req, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
                int code = resp.statusCode();
                if (code >= 200 && code < 300) {
                    return Json.parseObject(resp.body());
                }
                String message = "HTTP " + code;
                String errorCode = "backend_error";
                try {
                    Map<String, Object> err = Json.parseObject(resp.body());
                    message = Json.str(err, "message", message);
                    errorCode = Json.str(err, "error", errorCode);
                } catch (Json.JsonException ignored) {
                    // corps non JSON : on garde le code HTTP
                }
                // les erreurs 5xx « réseau » (502/503/504) peuvent être réessayées ; les autres sont définitives
                if ((code == 502 || code == 503 || code == 504) && attempt <= retries
                        && !"external_service_error".equals(errorCode)) {
                    sleep(attempt);
                    continue;
                }
                throw new AgentException(errorCode, message + " [" + path + "]");
            } catch (HttpTimeoutException e) {
                throw new AgentException("backend_timeout", "Délai de traitement dépassé [" + path + "]");
            } catch (ConnectException e) {
                if (attempt <= retries) {
                    LOG.log(Level.WARNING, "Backend injoignable ({0}), nouvel essai {1}/{2}",
                            new Object[]{path, attempt, retries});
                    sleep(attempt);
                    continue;
                }
                throw new AgentException("backend_unreachable",
                        "Backend FastAPI injoignable sur " + baseUrl + " (" + e.getClass().getSimpleName() + ")");
            } catch (IOException e) {
                if (attempt <= retries) {
                    sleep(attempt);
                    continue;
                }
                throw new AgentException("backend_io_error", e.getMessage());
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new AgentException("interrupted", "Appel backend interrompu");
            } catch (Json.JsonException e) {
                throw new AgentException("invalid_response", "Réponse backend invalide : " + e.getMessage());
            }
        }
    }

    private static void sleep(int attempt) {
        try {
            Thread.sleep(500L * attempt);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
