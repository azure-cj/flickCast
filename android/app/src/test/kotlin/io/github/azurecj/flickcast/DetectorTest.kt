package io.github.azurecj.flickcast

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Random

/** Seconds between readings: the most the app lets through, what it asks for, and half of that. */
private val RATES = listOf(0.0125, 0.02, 0.04)
private const val RUNS = 400

/** Against simulated motion. Real recordings are the real test: see Tuning in the app. */
class DetectorTest {
    private fun count(samples: List<Sample>, limits: Thresholds = Thresholds()): Int {
        val detector = Detector(limits)
        return samples.count { detector.feed(it) != null }
    }

    private fun caught(every: Double, limits: Thresholds = Thresholds(), make: (Random, Double) -> List<Sample>): Double {
        val counts = List(RUNS) { count(make(seeded(it), every), limits) }
        assertTrue("one flick must never count twice", counts.max() <= 1)
        return counts.average()
    }

    @Test
    fun `catches flicks`() {
        for (every in RATES) {
            val share = caught(every, make = ::flick)
            println("caught ${(share * 100).show()}% of flicks at $every s")
            // Some of the simulated ones turn so far that the phone ends upside down.
            assertTrue("$share at $every s", share >= 0.9)
        }
    }

    @Test
    fun `catches a flick held steady at the end`() {
        // A low speed limit, so that only the check for lying still can reject them.
        val share = caught(0.02, Thresholds(peakRotation = 5.0), ::flickHeldSteady)
        assertTrue("$share", share >= 0.95)
    }

    @Test
    fun `everyday movement never counts`() {
        for ((name, make) in HANDLING) for (every in RATES) for (seed in 0 until RUNS) {
            assertEquals("$name, seed $seed, $every s", 0, count(make(seeded(seed), every)))
        }
    }

    @Test
    fun `two flicks a few seconds apart both count`() {
        val first = flick(Random(3), 0.02)
        val pause = simulate(Random(4), 60.0, emptyList(), 0.4, 0.02)
        val second = flick(Random(5), 0.02)
        assertEquals(2, count(first + pause.later(2.6) + second.later(3.0)))
    }

    @Test
    fun `a backward flick does not count`() {
        // Nor does the phone swinging forward again after it.
        for (every in RATES) for (seed in 0 until RUNS) {
            assertEquals("seed $seed, $every s", 0, count(flick(seeded(seed), every), Thresholds(axis = "x")))
        }
    }

    @Test
    fun `readings from before and after a pause are not joined up`() {
        val cut = flick(Random(1), 0.02).map { if (it.t < 1.25) it else it.copy(t = it.t + 5) }
        assertEquals(0, count(cut))
    }

    @Test
    fun `rejects an unknown axis`() {
        assertThrows(IllegalArgumentException::class.java) { Thresholds(axis = "up") }
    }

    private fun List<Sample>.later(seconds: Double) = map { it.copy(t = it.t + seconds) }
}
