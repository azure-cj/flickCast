package io.github.azurecj.flickcast

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.util.Random

private const val EVERY = 0.02

class TuningTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val flicks = List(10) { flick(Random(100L + it), EVERY) }
    private val handling = List(3) { run -> HANDLING.values.map { it(Random(200L + run), EVERY) } }.flatten()

    private fun suggest(flicks: List<List<Sample>>, handling: List<List<Sample>> = emptyList()) =
        Tuning(flicks, handling).suggest(Thresholds())!!

    @Test
    fun `separates flicks from handling`() {
        val result = suggest(flicks, handling)
        assertTrue("${result.after}", result.after.caught >= 9)
        assertEquals(0, result.after.falseAlarms)
        assertEquals(0, result.weak)
    }

    @Test
    fun `finds the axis of an unusual flick`() {
        // The phone's x motion shows up on z.
        val sideways = flicks.map { all -> all.map { it.copy(gyro = Vec(it.gyro.y, it.gyro.z, -it.gyro.x)) } }
        assertEquals("z", suggest(sideways).thresholds.axis)
    }

    @Test
    fun `missed cues do not loosen the result`() {
        val shifts = List(2) { simulate(Random(it.toLong()), 60.0, listOf(Pulse(1.0, 0.3, -4.5, 1.0, 1.0)), 2.6, EVERY) }
        val result = suggest(flicks.take(8) + shifts, handling)
        assertEquals(2, result.weak)
        assertTrue(result.thresholds.peakRotation > 0.8 * suggest(flicks, handling).thresholds.peakRotation)
    }

    @Test
    fun `weak flicks lower the bar`() {
        val weak = flicks.map { all -> all.map { it.copy(gyro = Vec(it.gyro.x * .45, it.gyro.y * .45, it.gyro.z * .45)) } }
        val result = suggest(weak)
        assertTrue(result.thresholds.peakRotation < Thresholds().peakRotation)
        assertTrue(result.after.caught > result.before.caught)
    }

    @Test
    fun `catches the slow and gentle flicks it was made from`() {
        val slow = List(10) {
            val rng = seeded(it)
            val pulse = Pulse(1.2, rng.between(0.28, 0.45), -rng.between(3.3, 5.0), 0.2, 0.2)
            simulate(rng, 60.0, listOf(pulse), 2.6, EVERY)
        }
        assertTrue("${suggest(slow).after}", suggest(slow).after.caught >= 9)
    }

    @Test
    fun `suggestions stay on the slider`() {
        fun scaled(by: Double) = flicks.map { all -> all.map { it.copy(gyro = Vec(it.gyro.x * by, it.gyro.y * by, it.gyro.z * by)) } }
        for (by in listOf(0.3, 1.0, 3.0)) assertTrue(suggest(scaled(by)).thresholds.peakRotation in PEAKS)
    }

    @Test
    fun `the lighter end of the slider undoes strict limits`() {
        val strict = Thresholds(
            axis = "x", peakRotation = 12.0, maxDurationMs = 200.0, minAngle = 40.0, maxAngle = 90.0,
            axisShare = 0.9, minJolt = 20.0, calmRotation = 1.5,
        )
        assertEquals(Thresholds(axis = "x", peakRotation = 6.0), strict.withPeak(6.0))
        assertEquals(strict.copy(peakRotation = 14.0), strict.withPeak(14.0))
        assertEquals(1.65, strict.withPeak(3.0).startRotation, 0.001)
    }

    @Test
    fun `no flicks, no suggestion`() {
        assertNull(Tuning(emptyList(), handling).suggest(Thresholds()))
        val still = List(3) { simulate(Random(it.toLong()), 60.0, emptyList(), 2.0, EVERY) }
        assertNull(Tuning(still, handling).suggest(Thresholds()))
    }

    @Test
    fun `settings survive being saved`() {
        val limits = suggest(flicks, handling).thresholds
        assertEquals(limits, thresholdsFromJson(limits.toJson()))
    }

    @Test
    fun `a recording survives being saved, and is cut at the cues`() {
        // Three seconds of waiting, then two cues, four seconds each.
        val waiting = simulate(Random(1), 60.0, emptyList(), 3.0, EVERY).map { it to 0 }
        val cued = flicks.take(2).flatMapIndexed { i, samples ->
            val quiet = simulate(Random(2), 60.0, emptyList(), 1.4, EVERY).map { it.copy(t = it.t + 2.6) }
            (samples + quiet).map { it.copy(t = it.t + 3 + 4 * i) to i + 1 }
        }
        val file = folder.newFile("flicks-1.csv")
        Recording(waiting + cued).save(file)
        val loaded = Recording.load(file)
        assertEquals(waiting.size + cued.size, loaded.rows.size)
        val parts = loaded.flicks()
        assertEquals(2, parts.size)
        assertEquals("a second of lead", 5.0, parts[0].last().t - parts[0].first().t, 0.1)
        assertEquals(2, Tuning(parts, emptyList()).score(Thresholds()).caught)
    }
}
