package com.smartjob.mas.agents;

import static com.smartjob.mas.core.SmartJobOntology.*;

import com.smartjob.mas.core.SmartJobAgent;
import com.smartjob.mas.util.AgentException;
import com.smartjob.mas.util.Json;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * CVAnalysisAgent — extrait et structure le CV (PDF/DOCX, OCR si scanné) grâce au
 * service NLP Python, évalue la qualité du profil puis demande au StorageAgent de
 * l'enregistrer.
 */
public class CVAnalysisAgent extends SmartJobAgent {

    private static final long serialVersionUID = 1L;

    @Override
    protected String serviceType() {
        return SERVICE_CV_ANALYSIS;
    }

    @Override
    protected Set<String> supportedActions() {
        return Set.of(ANALYZE_CV);
    }

    @Override
    protected Set<String> requiredServices() {
        return Set.of(SERVICE_STORAGE);
    }

    @Override
    protected Map<String, Object> handle(String action, Map<String, Object> c, RequestContext ctx)
            throws AgentException {
        String path = Json.str(c, "file_path", null);
        if (path == null) {
            throw new AgentException("missing_file", "Chemin du CV (file_path) manquant");
        }
        Map<String, Object> parsed = backend.post("/ai/cv/parse", Json.of("file_path", path), Duration.ofMinutes(4));
        Map<String, Object> profile = Json.obj(parsed.get("profile"));
        Map<String, Object> derived = Json.obj(profile.get("derived"));
        Map<String, Object> skills = Json.obj(profile.get("skills"));
        int skillCount = Json.list(skills.get("technical")).size();

        // Évaluation autonome de la qualité de l'extraction
        List<Object> warnings = new ArrayList<>();
        long completeness = Json.lng(derived, "completeness", 0);
        if (completeness < 50) {
            warnings.add("Profil incomplet (" + completeness + " %) : vérifiez et complétez le CV dans l'interface");
        }
        if (skillCount == 0) {
            warnings.add("Aucune compétence technique reconnue dans le CV");
        }
        Map<String, Object> extraction = Json.obj(parsed.get("extraction"));
        if (Json.lng(extraction, "ocr_pages", 0) > 0) {
            warnings.add("Texte obtenu par OCR sur " + Json.lng(extraction, "ocr_pages", 0)
                    + " page(s) : relisez les informations extraites");
        }

        Map<String, Object> save = Json.of(
                "profile", profile,
                "source_filename", parsed.get("source_filename"),
                "source_path", parsed.get("source_path"),
                "raw_text", parsed.get("raw_text"),
                "extraction_method", extraction.get("method"));
        if (c.get("candidate_id") != null) {
            save.put("candidate_id", c.get("candidate_id"));
        }
        Map<String, Object> saved = request(SERVICE_STORAGE, SAVE_CANDIDATE, save, ctx.workflowId, 60_000);
        return Json.of(
                "candidate_id", saved.get("candidate_id"),
                "full_name", Json.obj(profile.get("personal")).get("full_name"),
                "skills_count", skillCount,
                "experience_years", derived.get("total_experience_years"),
                "completeness", completeness,
                "extraction_method", extraction.get("method"),
                "suggested_keywords", suggestKeywords(profile),
                "warnings", warnings);
    }

    /** Mots-clés de recherche suggérés à partir du titre et des compétences principales. */
    private static List<Object> suggestKeywords(Map<String, Object> profile) {
        List<Object> out = new ArrayList<>();
        String headline = Json.str(profile, "headline", null);
        if (headline != null) {
            String first = headline.split("[—\\-|,(]")[0].trim();
            if (!first.isEmpty() && first.length() < 60) {
                out.add(first);
            }
        }
        for (Object section : List.of("experiences", "projects")) {
            for (Object item : Json.list(profile.get(section))) {
                String field = "projects".equals(section) ? "name" : "title";
                String title = Json.str(Json.obj(item), field, null);
                if (title != null && title.length() < 60 && !title.isBlank() && !out.contains(title)) {
                    out.add(title);
                    break;
                }
            }
        }
        for (Object s : Json.list(Json.obj(profile.get("skills")).get("technical"))) {
            if (out.size() >= 8) {
                break;
            }
            Object name = Json.obj(s).get("name");
            if (name instanceof String && !out.contains(name)) {
                out.add(name);
            }
        }
        return out;
    }
}
