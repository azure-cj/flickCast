package io.github.azurecj.flickcast

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File

/** Temporary: the Kotlin detector against the Python one it replaces. */
class ParityTest {
    private val file = File(System.getenv("PARITY_FILE") ?: "missing")

    private fun samples(rows: JSONArray) = List(rows.length()) { i ->
        val v = rows.getJSONArray(i)
        Sample(v.getDouble(0), Vec(v.getDouble(1), v.getDouble(2), v.getDouble(3)), Vec(v.getDouble(4), v.getDouble(5), v.getDouble(6)))
    }

    @Test
    fun `same answers as the Python detector`() {
        assumeTrue(file.exists())
        var compared = 0
        file.forEachLine { line ->
            val case = JSONObject(line)
            if (case.has("tuning")) return@forEachLine
            val detector = Detector(Thresholds())
            val found = samples(case.getJSONArray("samples")).mapNotNull { sample ->
                detector.lastReason = ""
                if (detector.feed(sample) != null) "flick" else detector.lastReason.substringBefore(" (").ifEmpty { null }
            }
            val expected = case.getJSONArray("events").let { list -> List(list.length()) { list.getString(it) } }
            assertEquals(case.getString("name"), expected, found)
            compared += 1
        }
        println("parity: $compared recordings agree")
        assertEquals(true, compared > 500)
    }

    @Test
    fun `same suggestions as the Python tuning`() {
        assumeTrue(file.exists())
        file.forEachLine { line ->
            val case = JSONObject(line)
            if (!case.has("tuning")) return@forEachLine
            fun all(name: String) = case.getJSONArray(name).let { list -> List(list.length()) { samples(list.getJSONArray(it)) } }
            val limits = Tuning(all("flicks"), all("other")).suggest(Thresholds())!!.thresholds
            val expected = case.getJSONObject("tuning")
            val actual = JSONObject(limits.toJson())
            for (key in expected.keys()) {
                if (key == "axis") assertEquals(expected.getString(key), actual.getString(key))
                else assertEquals(key, expected.getDouble(key), actual.getDouble(key), if (key == "max_duration_ms") 10.1 else if ("angle" in key) 1.01 else 0.11)
            }
        }
    }
}
