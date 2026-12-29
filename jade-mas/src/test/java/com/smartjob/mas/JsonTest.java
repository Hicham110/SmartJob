package com.smartjob.mas;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import com.smartjob.mas.util.Json;

import java.util.Arrays;
import java.util.List;
import java.util.Map;

import org.junit.Test;

public class JsonTest {

    @Test
    public void parsesNestedStructures() {
        Map<String, Object> m = Json.parseObject(
                "{\"a\": 1, \"b\": [true, false, null], \"c\": {\"d\": \"x\\\"y\\n\\u00e9\"}, \"e\": -2.5e2}");
        assertEquals(1L, m.get("a"));
        assertEquals(Arrays.asList(true, false, null), m.get("b"));
        assertEquals("x\"y\né", Json.obj(m.get("c")).get("d"));
        assertEquals(-250.0, (Double) m.get("e"), 1e-9);
    }

    @Test
    public void roundTripPreservesValues() {
        Map<String, Object> src = Json.of("name", "Camille « Martin »", "score", 87.5, "ids", List.of(1L, 2L),
                "nested", Json.of("ok", true, "none", null), "tab", "a\tb");
        String text = Json.stringify(src);
        assertEquals(src, Json.parseObject(text));
    }

    @Test
    public void handlesUnicodeAndEmptyContainers() {
        Map<String, Object> m = Json.parseObject("{\"vide\":{},\"liste\":[],\"txt\":\"Développeuse — Lyon\"}");
        assertTrue(Json.obj(m.get("vide")).isEmpty());
        assertTrue(Json.list(m.get("liste")).isEmpty());
        assertEquals("Développeuse — Lyon", m.get("txt"));
    }

    @Test
    public void typedAccessorsHaveDefaults() {
        Map<String, Object> m = Json.parseObject("{\"n\": \"42\", \"d\": 3}");
        assertEquals(42L, Json.lng(m, "n", 0));
        assertEquals(3.0, Json.dbl(m, "d", 0), 1e-9);
        assertEquals(7L, Json.lng(m, "absent", 7));
        assertNull(Json.str(m, "absent", null));
    }

    @Test
    public void rejectsInvalidJson() {
        for (String bad : new String[]{"{\"a\":}", "[1,2", "{\"a\":1} x", "nul", "\"abc"}) {
            try {
                Json.parse(bad);
                fail("JSON invalide accepté : " + bad);
            } catch (Json.JsonException expected) {
                // attendu
            }
        }
    }
}
