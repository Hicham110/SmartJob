package com.smartjob.mas.util;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Configuration du système multi-agents : variables d'environnement, puis fichier
 * {@code .env} à la racine du projet (même fichier que le backend Python).
 */
public final class Config {

    private static final Map<String, String> DOTENV = new HashMap<>();

    static {
        Path root = projectRoot();
        Path env = root.resolve(".env");
        if (Files.exists(env)) {
            try {
                List<String> lines = Files.readAllLines(env, StandardCharsets.UTF_8);
                for (String line : lines) {
                    String l = line.trim();
                    if (l.isEmpty() || l.startsWith("#") || !l.contains("=")) {
                        continue;
                    }
                    int i = l.indexOf('=');
                    String value = l.substring(i + 1).trim();
                    if (value.length() >= 2 && (value.startsWith("\"") && value.endsWith("\"")
                            || value.startsWith("'") && value.endsWith("'"))) {
                        value = value.substring(1, value.length() - 1);
                    }
                    DOTENV.put(l.substring(0, i).trim(), value);
                }
            } catch (IOException e) {
                System.err.println("[SmartJob] Lecture de .env impossible : " + e.getMessage());
            }
        }
    }

    private Config() {
    }

    /** Racine du projet : propriété smartjob.home, sinon parent de jade-mas/. */
    public static Path projectRoot() {
        String home = System.getProperty("smartjob.home");
        if (home != null) {
            return Paths.get(home).toAbsolutePath();
        }
        Path cwd = Paths.get("").toAbsolutePath();
        if (cwd.getFileName() != null && cwd.getFileName().toString().equals("jade-mas")) {
            return cwd.getParent();
        }
        return cwd;
    }

    public static String get(String key, String def) {
        String v = System.getenv(key);
        if (v == null || v.isEmpty()) {
            v = System.getProperty(key);
        }
        if (v == null || v.isEmpty()) {
            v = DOTENV.get(key);
        }
        return v == null || v.isEmpty() ? def : v;
    }

    public static int getInt(String key, int def) {
        try {
            return Integer.parseInt(get(key, String.valueOf(def)));
        } catch (NumberFormatException e) {
            return def;
        }
    }

    public static String backendUrl() {
        return get("SMARTJOB_BACKEND_URL", "http://127.0.0.1:" + get("BACKEND_PORT", "8000"));
    }

    public static String backendToken() {
        return get("BACKEND_API_TOKEN", "change-me");
    }

    public static String gatewayToken() {
        return get("JADE_GATEWAY_TOKEN", "change-me");
    }

    public static int gatewayPort() {
        return getInt("JADE_GATEWAY_PORT", 8090);
    }
}
