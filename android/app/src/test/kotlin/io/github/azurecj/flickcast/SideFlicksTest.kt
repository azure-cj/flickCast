package io.github.azurecj.flickcast

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Random
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

/** Seconds between readings, as in DetectorTest. */
private val RATES = listOf(0.0125, 0.02, 0.04)
private const val RUNS = 400

/** Against simulated motion. [strongFlicks] is made like real flicks that the first version missed. */
class SideFlicksTest {
    private fun sides(samples: List<Sample>): List<Side> {
        val detector = SideFlicks()
        return samples.mapNotNull { detector.feed(it) }
    }

    /** At least this share of the runs must give exactly the flicks made, and at most [astray] a wrong side. */
    private fun assertCaught(share: Double, astray: Int = 0, make: (Random, Double) -> Motion) {
        for (every in RATES) {
            var right = 0
            val wrong = mutableListOf<Int>()
            for (seed in 0 until RUNS) {
                val motion = make(seeded(seed), every)
                val found = sides(motion.samples)
                if (found == motion.sides) right++
                if (!motion.sides.containsAll(found)) wrong += seed
            }
            assertTrue("a wrong side at $every s, seeds $wrong", wrong.size <= astray)
            assertTrue("$right of $RUNS at $every s", right >= share * RUNS)
        }
    }

    private fun assertNone(name: String, most: Int = 0, make: (Random, Double) -> List<Sample>) {
        for (every in RATES) {
            val found = (0 until RUNS).filter { sides(make(seeded(it), every)).isNotEmpty() }
            assertTrue("$name at $every s, seeds $found", found.size <= most)
        }
    }

    @Test
    fun `catches the top edge tipping to a side`() = assertCaught(0.95) { rng, every ->
        flickOnce(rng, every, mix = -15.0..15.0)
    }

    @Test
    fun `catches the forearm twisting to a side`() = assertCaught(0.95) { rng, every ->
        flickOnce(rng, every, mix = 75.0..105.0)
    }

    @Test
    fun `catches any mixture of the two`() = assertCaught(0.95) { rng, every -> flickOnce(rng, every) }

    @Test
    fun `a fast swing back is not a flick the other way`() = assertCaught(0.95) { rng, every ->
        flickOnce(rng, every, hold = 0.0..0.1, back = 0.1..0.16)
    }

    @Test
    fun `a swing back after holding still is not one either`() = assertCaught(0.8) { rng, every ->
        flickOnce(rng, every, hold = 0.1..0.8, back = 0.12..0.4)
    }

    @Test
    fun `nor is one in two parts`() = assertCaught(0.85, make = ::flicksBackInTwoParts)

    @Test
    fun `nor is one after a flick that was too gentle`() = assertCaught(0.95, astray = 4, make = ::gentleFlickFirst)

    @Test
    fun `a pull back before a far flick is not one either`() = assertCaught(0.95, make = ::farTwist)

    /** All four in a row. Only at 25 readings a second is one missed now and then. */
    @Test
    fun `catches strong flicks that begin with a swing the other way`() = assertCaught(0.9, make = ::strongFlicks)

    @Test
    fun `also in landscape`() = assertCaught(0.9) { rng, every ->
        val motion = strongFlicks(rng, every)
        Motion(motion.samples.rolled(90.0 * rng.side().sign), motion.sides, motion.end)
    }

    @Test
    fun `catches a strong flick back the other way at once`() = assertCaught(0.9, make = ::strongFlickEachWay)

    @Test
    fun `catches three flicks in a row`() = assertCaught(0.95, make = ::flickThreeTimes)

    @Test
    fun `catches a flick the other way a second later`() = assertCaught(0.9, make = ::flickBothWays)

    @Test
    fun `left stays left in landscape`() = assertCaught(0.95) { rng, every ->
        val motion = flickThreeTimes(rng, every)
        val roll = 90.0 * rng.side().sign + rng.between(-15.0, 15.0)
        Motion(motion.samples.rolled(roll), motion.sides, motion.end)
    }

    @Test
    fun `catches a flick soon after turning to landscape`() = assertCaught(0.95, make = ::flickAfterLandscape)

    @Test
    fun `decides soon after the flick`() {
        for (every in RATES) {
            val waits = (0 until RUNS).mapNotNull { seed ->
                val motion = flickOnce(seeded(seed), every)
                val detector = SideFlicks()
                motion.samples.firstOrNull { detector.feed(it) != null }?.let { it.t - motion.end }
            }.sorted()
            assertTrue("usually ${waits[waits.size / 2]} s, at $every s", waits[waits.size / 2] < 0.25)
            assertTrue("up to ${waits.last()} s, at $every s", waits.last() < 0.35)
        }
    }

    @Test
    fun `turning to landscape never counts`() {
        assertNone("in one go", make = ::toLandscape)
        assertNone("in two steps", make = ::landscapeInSteps)
        assertNone("and back", make = ::landscapeAndBack)
        assertNone("with a slipping grip", make = ::landscapeSlipping)
    }

    @Test
    fun `everyday movement never counts`() {
        for ((name, make) in HANDLING + SIDEWAYS_HANDLING) assertNone(name, make = make)
    }

    @Test
    fun `wild movement hardly ever counts`() {
        for ((name, make) in WILD_HANDLING) assertNone(name, most = RUNS / 50, make = make)
        // In under 0.16 s it looks like a flick. Asking for a swing first would miss half of the quick ones in a row.
        assertNone("to landscape in a snap, and settling in", most = RUNS / 100, make = ::landscapeSettlingIn)
        assertNone("ten seconds of gesturing", most = RUNS / 4, make = ::gesturing)
    }

    @Test
    fun `a forward flick is not one to a side`() {
        assertNone("forward flick", make = ::flick)
        assertNone("strong forward flick", make = ::strongForwardFlick)
        assertNone("with the phone nearly flat", make = ::forwardFromNearlyFlat)
    }

    @Test
    fun `a flick to a side is not a forward one`() {
        val motions = listOf(::flickThreeTimes, ::flickBothWays, ::strongFlicks)
        for (make in motions) for (every in RATES) for (seed in 0 until RUNS) {
            val samples = make(seeded(seed), every).samples
            for (limits in listOf(Thresholds(), Thresholds().withPeak(10.5))) {
                val detector = Detector(limits)
                assertEquals("seed $seed, $every s", 0, samples.count { detector.feed(it) != null })
            }
        }
    }

    @Test
    fun `a forward flick still counts after one to a side`() {
        // The strongest of these turn so far that some end upside down, also without the first flick.
        for (every in RATES) {
            val caught = (0 until RUNS).count { seed ->
                val detector = Detector(Thresholds().withPeak(10.5))
                thenForward(seeded(seed), every, pause = 0.6).count { detector.feed(it) != null } == 1
            }
            assertTrue("$caught of $RUNS at $every s", caught >= 0.7 * RUNS)
        }
    }

    /** Forward flicks, with both detectors working together as in FlickService. */
    private fun forward(samples: List<Sample>, limits: Thresholds): Int {
        val sides = SideFlicks()
        val detector = Detector(limits)
        return samples.count {
            if (sides.feed(it) != null) detector.sideFlickAt = it.t
            detector.feed(it) != null
        }
    }

    @Test
    fun `and also right after it`() {
        for (every in RATES) {
            val caught = (0 until RUNS).count {
                forward(thenForward(seeded(it), every, pause = 0.3), Thresholds().withPeak(10.5)) == 1
            }
            assertTrue("$caught of $RUNS at $every s", caught >= 0.65 * RUNS)
        }
    }

    @Test
    fun `nor with the phone held diagonally or in landscape`() {
        for (every in RATES) for (seed in 0 until RUNS) {
            val rng = seeded(seed)
            val flick = flickOnce(rng, every)
            val samples = flick.samples.rolled(rng.side().sign * rng.between(60.0, 105.0))
            assertEquals("seed $seed, $every s", 0, forward(samples, Thresholds()))
        }
    }

    @Test
    fun `readings from before and after a pause are not joined up`() {
        val motion = flickOnce(seeded(1), 0.02)
        assertEquals(motion.sides, sides(motion.samples))
        // By then the hand is on its way back.
        val cut = motion.samples.map { if (it.t < motion.end + 0.1) it else it.copy(t = it.t + 5) }
        assertEquals(emptyList<Side>(), sides(cut))
    }
}

/** Simulated motion, the flicks in it, and when the last one ended. */
private class Motion(val samples: List<Sample>, val sides: List<Side>, val end: Double)

private fun Random.side() = if (nextBoolean()) Side.LEFT else Side.RIGHT
private fun Random.within(range: ClosedFloatingPointRange<Double>) = between(range.start, range.endInclusive)

/** Peak rad/s of a half sine that turns this far in this time. */
private fun bell(degrees: Double, duration: Double) = Math.toRadians(degrees) * PI / 2 / duration

/** [mix] in degrees: 0 tips the top edge, 90 twists the forearm, and in between it is both. */
private fun sideways(start: Double, duration: Double, side: Int, mix: Double, peak: Double, lean: Double = 0.0): Pulse {
    val angle = Math.toRadians(mix)
    return Pulse(start, duration, lean * peak, -side * peak * sin(angle), side * peak * cos(angle))
}

/** A small pull back, the flick, and the hand swinging back. */
private class SideFlick(val pulses: List<Pulse>, val end: Double)

private fun sideFlick(
    rng: Random,
    start: Double,
    side: Int,
    mix: ClosedFloatingPointRange<Double> = -15.0..105.0,
    hold: ClosedFloatingPointRange<Double> = 0.02..0.1,
    back: ClosedFloatingPointRange<Double> = 0.15..0.4,
    pullBack: ClosedFloatingPointRange<Double> = 0.0..0.35,
): SideFlick {
    val angle = rng.between(25.0, 80.0)
    val peak = rng.between(max(6.0, bell(angle, 0.22)), min(16.0, bell(angle, 0.09)))
    val duration = bell(angle, 1.0) / peak
    val direction = rng.within(mix)
    val lean = rng.between(-0.3, 0.3)
    val pull = rng.within(pullBack)
    val end = start + duration
    val gap = rng.within(hold)
    val backTime = rng.within(back)
    val backPeak = bell(angle * rng.between(0.7, 1.1), backTime)
    return SideFlick(
        listOf(
            sideways(start - 0.15, 0.15, -side, direction, pull * peak, lean),
            sideways(start, duration, side, direction, peak, lean),
            sideways(end + gap, backTime, -side, direction, backPeak, lean),
        ),
        end,
    )
}

private fun flickOnce(
    rng: Random,
    every: Double,
    mix: ClosedFloatingPointRange<Double> = -15.0..105.0,
    hold: ClosedFloatingPointRange<Double> = 0.02..0.1,
    back: ClosedFloatingPointRange<Double> = 0.15..0.4,
): Motion {
    val side = rng.side()
    val tilt = rng.between(35.0, 85.0)
    val flick = sideFlick(rng, 1.2, side.sign, mix, hold, back)
    return Motion(simulate(rng, tilt, flick.pulses, 3.2, every), listOf(side), flick.end)
}

/** The same way every 0.6 s. */
private fun flickThreeTimes(rng: Random, every: Double): Motion {
    val side = rng.side()
    val tilt = rng.between(35.0, 85.0)
    val mix = rng.between(-15.0, 105.0)
    val flicks = List(3) {
        sideFlick(rng, 1.2 + 0.6 * it, side.sign, mix..mix, hold = 0.02..0.05, back = 0.15..0.25, pullBack = 0.0..0.1)
    }
    return Motion(simulate(rng, tilt, flicks.flatMap { it.pulses }, 4.2, every), List(3) { side }, flicks.last().end)
}

private fun flickBothWays(rng: Random, every: Double): Motion {
    val side = rng.side()
    val tilt = rng.between(35.0, 85.0)
    val first = sideFlick(rng, 1.2, side.sign)
    val second = sideFlick(rng, 1.2 + rng.between(1.0, 1.3), -side.sign)
    val other = if (side == Side.LEFT) Side.RIGHT else Side.LEFT
    return Motion(simulate(rng, tilt, first.pulses + second.pulses, 4.2, every), listOf(side, other), second.end)
}

/** Three the same way. The hand comes back a part of the way, waits a moment, and then comes back the rest. */
private fun flicksBackInTwoParts(rng: Random, every: Double): Motion {
    val side = rng.side()
    val tilt = rng.between(35.0, 85.0)
    val mix = rng.between(-15.0, 105.0)
    val pulses = mutableListOf<Pulse>()
    var start = 1.2
    var end = start
    repeat(3) {
        val angle = rng.between(35.0, 70.0)
        val duration = rng.between(0.1, 0.2)
        val part = rng.between(0.3, 0.5)
        val slow = rng.between(0.15, 0.3)
        val pause = rng.between(0.0, 0.2)
        val quick = rng.between(0.1, 0.18)
        end = start + duration
        val again = end + 0.03 + slow + pause
        pulses += sideways(start, duration, side.sign, mix, bell(angle, duration))
        pulses += sideways(end + 0.03, slow, -side.sign, mix, bell(part * angle, slow))
        pulses += sideways(again, quick, -side.sign, mix, bell((1 - part) * angle, quick))
        start = again + quick + 0.1
    }
    return Motion(simulate(rng, tilt, pulses, 4.6, every), List(3) { side }, end)
}

/** A first try that is too gentle, the hand quickly back, and two good ones. */
private fun gentleFlickFirst(rng: Random, every: Double): Motion {
    val side = rng.side()
    val tilt = rng.between(35.0, 85.0)
    val mix = rng.between(-15.0, 105.0)
    val pulses = mutableListOf<Pulse>()
    var start = 1.2
    var end = start
    for (gentle in listOf(true, false, false)) {
        val angle = rng.between(30.0, 60.0)
        val peak = if (gentle) rng.between(3.5, 4.8) else rng.between(7.0, 14.0)
        val duration = bell(angle, 1.0) / peak
        val faster = if (gentle) rng.between(1.2, 1.8) else rng.between(0.8, 1.2)
        val back = duration / faster
        end = start + duration
        pulses += sideways(start, duration, side.sign, mix, peak)
        pulses += sideways(end + 0.03, back, -side.sign, mix, bell(angle, back))
        start = end + 0.03 + back + 0.15
    }
    return Motion(simulate(rng, tilt, pulses, 4.2, every), List(2) { side }, end)
}

/** Four the same way every 0.7 s or so. The hand swings out slowly first, and comes back only for the next one. */
private fun strongFlicks(rng: Random, every: Double): Motion {
    val side = rng.side()
    val tilt = rng.between(20.0, 85.0)
    val mix = rng.between(-15.0, 15.0)
    val pulses = mutableListOf<Pulse>()
    var out = rng.between(40.0, 90.0)
    var start = 1.2
    var end = start
    repeat(4) {
        val angle = rng.between(75.0, 130.0)
        val duration = rng.between(0.1, 0.14)
        val slow = bell(out, 1.0) / rng.between(3.3, 5.0)
        pulses += sideways(start, slow, -side.sign, mix, bell(out, slow))
        end = start + slow + duration
        pulses += sideways(start + slow, duration, side.sign, mix, bell(angle, duration))
        out = angle * rng.between(0.85, 1.0)
        start = end + rng.between(0.1, 0.2)
    }
    pulses += sideways(start, 0.5, -side.sign, mix, bell(out, 0.5))
    return Motion(simulate(rng, tilt, pulses, start + 1.2, every), List(4) { side }, end)
}

/** One window too far, and back. The second swing starts where the first flick ended, and the hand comes back fast. */
private fun strongFlickEachWay(rng: Random, every: Double): Motion {
    val side = rng.side()
    val tilt = rng.between(30.0, 80.0)
    val mix = rng.between(-15.0, 15.0)
    val pulses = mutableListOf<Pulse>()
    var start = 1.2
    fun move(way: Int, angle: Double, duration: Double) {
        pulses += sideways(start, duration, way, mix, bell(angle, duration))
        start += duration
    }
    fun slowly(way: Int, angle: Double) = move(way, angle, bell(angle, 1.0) / rng.between(3.5, 5.0))
    slowly(-side.sign, rng.between(40.0, 80.0))
    move(side.sign, rng.between(75.0, 120.0), rng.between(0.1, 0.14))
    start += rng.between(0.1, 0.3)
    slowly(side.sign, rng.between(30.0, 70.0))
    move(-side.sign, rng.between(75.0, 120.0), rng.between(0.1, 0.14))
    val end = start
    start += rng.between(0.05, 0.2)
    val back = rng.between(40.0, 80.0)
    move(side.sign, back, bell(back, 1.0) / rng.between(6.0, 10.0))
    val other = if (side == Side.LEFT) Side.RIGHT else Side.LEFT
    return Motion(simulate(rng, tilt, pulses, start + 1.2, every), listOf(side, other), end)
}

/** The forearm twists far, after a clear pull back. */
private fun farTwist(rng: Random, every: Double): Motion {
    val side = rng.side()
    val tilt = rng.between(35.0, 85.0)
    val mix = rng.between(75.0, 105.0)
    val angle = rng.between(75.0, 110.0)
    val duration = rng.between(0.16, 0.24)
    val pull = rng.between(0.25, 0.4)
    val pullTime = rng.between(0.12, 0.2)
    val back = rng.between(0.15, 0.3)
    val pulses = listOf(
        sideways(1.2 - pullTime, pullTime, -side.sign, mix, bell(pull * angle, pullTime)),
        sideways(1.2, duration, side.sign, mix, bell(angle, duration)),
        sideways(1.23 + duration, back, -side.sign, mix, bell((1 - pull) * angle, back)),
    )
    return Motion(simulate(rng, tilt, pulses, 3.2, every), listOf(side), 1.2 + duration)
}

/** Turned to landscape, and 0.8 to 2 s later a flick to either side as the user then sees it. */
private fun flickAfterLandscape(rng: Random, every: Double): Motion {
    val way = rng.side().sign
    val side = rng.side()
    val tilt = rng.between(35.0, 85.0)
    val duration = rng.between(0.25, 0.6)
    val turn = Pulse(1.0, duration, 0.0, 0.0, way * bell(rng.between(85.0, 95.0), duration))
    val flick = sideFlick(rng, 1 + duration + rng.between(0.8, 2.0), side.sign)
    val turned = flick.pulses.map { Pulse(it.start, it.duration, way * it.y, -way * it.x, it.z) }
    return Motion(simulate(rng, tilt, listOf(turn) + turned, 5.0, every), listOf(side), flick.end)
}

/** The same movement with the phone rolled in the hand: 90 or -90 is landscape. */
private fun List<Sample>.rolled(degrees: Double): List<Sample> {
    val angle = Math.toRadians(degrees)
    fun Vec.roll() = Vec(cos(angle) * x - sin(angle) * y, sin(angle) * x + cos(angle) * y, z)
    return map { Sample(it.t, it.gyro.roll(), it.accel.roll()) }
}

/** From upright to landscape or back, and often a little too far at first. */
private fun toLandscape(rng: Random, every: Double): List<Sample> {
    val side = rng.side().sign
    val duration = rng.between(0.2, 0.6)
    val peak = bell(rng.between(75.0, 100.0), duration)
    val over = rng.between(0.0, 0.15)
    val settle = rng.between(0.15, 0.3)
    val pulses = listOf(
        Pulse(1.0, duration, rng.between(-0.3, 0.3) * peak, rng.between(-0.3, 0.3) * peak, side * peak),
        Pulse(1 + duration, settle, 0.0, 0.0, -side * over * peak * duration / settle),
    )
    val samples = simulate(rng, rng.between(35.0, 85.0), pulses, 2.6, every)
    return if (rng.nextBoolean()) samples.rolled(side * 90.0) else samples
}

/** Half way, a moment to shift the grip, and the rest. */
private fun landscapeInSteps(rng: Random, every: Double): List<Sample> {
    val side = rng.side().sign
    val first = rng.between(0.2, 0.35)
    val second = rng.between(0.2, 0.35)
    val part = rng.between(35.0, 55.0)
    val pulses = listOf(
        Pulse(1.0, first, rng.between(-1.0, 1.0), 0.0, side * bell(part, first)),
        Pulse(1 + first + rng.between(0.05, 0.5), second, rng.between(-1.0, 1.0), 0.0, side * bell(90 - part, second)),
    )
    return simulate(rng, rng.between(35.0, 85.0), pulses, 2.8, every)
}

private fun landscapeAndBack(rng: Random, every: Double): List<Sample> {
    val side = rng.side().sign
    val first = rng.between(0.2, 0.5)
    val second = rng.between(0.2, 0.5)
    val pulses = listOf(
        Pulse(1.0, first, rng.between(-1.0, 1.0), 0.0, side * bell(rng.between(80.0, 95.0), first)),
        Pulse(
            1 + first + rng.between(0.3, 2.0), second,
            rng.between(-1.0, 1.0), 0.0, -side * bell(rng.between(80.0, 95.0), second),
        ),
    )
    return simulate(rng, rng.between(35.0, 85.0), pulses, 4.6, every)
}

/** Turned quickly, and then settling back by up to 30 percent. */
private fun landscapeSettlingIn(rng: Random, every: Double): List<Sample> {
    val side = rng.side().sign
    val angle = rng.between(55.0, 105.0)
    val duration = rng.between(0.15, 0.4)
    val settle = rng.between(0.1, 0.3)
    val pause = rng.between(0.0, 0.3)
    val back = rng.between(0.15, 0.4)
    val pulses = listOf(
        Pulse(1.0, duration, rng.between(-1.0, 1.0), rng.between(-1.0, 1.0), side * bell(angle, duration)),
        Pulse(1 + duration + pause, back, 0.0, 0.0, -side * bell(settle * angle, back)),
    )
    return simulate(rng, rng.between(35.0, 85.0), pulses, 3.0, every)
}

/** In two steps, and each time the hand slips back a little to shift the grip. */
private fun landscapeSlipping(rng: Random, every: Double): List<Sample> {
    val side = rng.side().sign
    val pulses = mutableListOf<Pulse>()
    var start = 1.0
    repeat(2) {
        val angle = rng.between(45.0, 65.0)
        val duration = rng.between(0.12, 0.3)
        val slip = rng.between(0.1, 0.3)
        val back = rng.between(0.1, 0.25)
        val pause = rng.between(0.0, 0.4)
        pulses += Pulse(start, duration, rng.between(-1.0, 1.0), rng.between(-1.0, 1.0), side * bell(angle, duration))
        pulses += Pulse(start + duration, back, 0.0, 0.0, -side * bell(slip * angle, back))
        start += duration + back + pause
    }
    return simulate(rng, rng.between(35.0, 85.0), pulses, 3.8, every)
}

private fun showingAndBack(rng: Random, every: Double): List<Sample> {
    val side = rng.side().sign
    val first = rng.between(0.25, 0.6)
    val second = rng.between(0.25, 0.6)
    val angle = rng.between(50.0, 180.0)
    val pulses = listOf(
        Pulse(1.0, first, rng.between(-2.0, 2.0), side * bell(angle, first), rng.between(-1.5, 1.5)),
        Pulse(
            1 + first + rng.between(0.3, 2.0), second,
            rng.between(-2.0, 2.0), -side * bell(angle, second), rng.between(-1.5, 1.5),
        ),
    )
    return simulate(rng, rng.between(50.0, 80.0), pulses, 4.8, every)
}

/** Waving the phone about while talking. */
private fun gesturing(rng: Random, every: Double): List<Sample> {
    val pulses = mutableListOf<Pulse>()
    var t = 0.8
    while (t < 9.5) {
        val duration = rng.between(0.2, 0.7)
        val peak = rng.between(1.0, 7.0)
        val around = rng.between(0.0, 2 * PI)
        val z = rng.between(-1.0, 1.0)
        val flat = sqrt(1 - z * z)
        val turn = Vec(peak * flat * cos(around), peak * flat * sin(around), peak * z)
        pulses += Pulse(t, duration, turn.x, turn.y, turn.z)
        t += duration + rng.between(0.0, 0.3)
        val back = rng.between(0.2, 0.7)
        pulses += Pulse(t, back, -turn.x * duration / back, -turn.y * duration / back, -turn.z * duration / back)
        t += back + rng.between(0.0, 0.8)
    }
    return simulate(rng, rng.between(40.0, 80.0), pulses, 10.0, every)
}

/** As fast and as far as real ones, with sideways wobble that is not quite in step. */
private fun strongForwardFlick(rng: Random, every: Double): List<Sample> {
    val pulses = strongForward(rng, 1.2)
    return simulate(rng, rng.between(40.0, 80.0), pulses, 2.9, every)
}

/** The same, but the phone leans to a long edge at least as much as to the user. */
private fun forwardFromNearlyFlat(rng: Random, every: Double): List<Sample> {
    val lean = Pulse(0.2, 0.8, 0.0, rng.side().sign * bell(rng.between(5.0, 17.0), 0.8), 0.0)
    val pulses = strongForward(rng, 3.0)
    return simulate(rng, rng.between(2.0, 10.0), listOf(lean) + pulses, 4.7, every)
}

private fun strongForward(rng: Random, start: Double): List<Pulse> {
    val angle = rng.between(85.0, 112.0)
    val peak = rng.between(12.9, 21.8)
    val duration = bell(angle, 1.0) / peak
    val off = rng.between(-0.04, 0.04)
    val y = rng.between(-0.3, 0.3) * peak
    val z = rng.between(-0.3, 0.3) * peak
    val gap = rng.between(0.02, 0.3)
    val back = rng.between(0.2, 0.4)
    val backPeak = bell(angle * rng.between(0.7, 1.0), back)
    return listOf(
        Pulse(start - 0.2, 0.2, rng.between(0.0, 4.0), 0.0, 0.0),
        Pulse(start, duration, -peak, 0.0, 0.0),
        Pulse(start + off, duration, 0.0, y, z),
        Pulse(start + duration + gap, back, backPeak, 0.0, 0.0),
        Pulse(
            start + duration + gap + off, back,
            0.0, rng.between(-0.3, 0.3) * backPeak, rng.between(-0.3, 0.3) * backPeak,
        ),
    )
}

/** The everyday movements of Motion.kt with more turning to a side, and some new ones. */
private val SIDEWAYS_HANDLING: Map<String, (Random, Double) -> List<Sample>> = mapOf(
    "pocketing with a twist" to { rng, every ->
        val duration = rng.between(0.4, 0.9)
        val pulses = listOf(
            Pulse(1.0, duration, -bell(rng.between(90.0, 160.0), duration), 0.0, 0.0),
            Pulse(
                1 + rng.between(0.0, 0.3), rng.between(0.3, 0.7),
                0.0, rng.side().sign * rng.between(2.0, 6.0), rng.side().sign * rng.between(1.0, 5.0),
            ),
        )
        simulate(rng, rng.between(40.0, 75.0), pulses, 3.0, every, knocks = listOf(1 + duration to 6.0))
    },
    "putting it down with a twist" to { rng, every ->
        val tilt = rng.between(30.0, 65.0)
        val duration = rng.between(0.25, 0.6)
        val turn = Pulse(
            1.0, duration, -bell(tilt, duration),
            bell(rng.between(10.0, 50.0), duration) * rng.side().sign,
            bell(rng.between(10.0, 60.0), duration) * rng.side().sign,
        )
        val knock = 1 + duration to rng.between(5.0, 25.0)
        simulate(rng, tilt, listOf(turn), 2.6, every, knocks = listOf(knock), stillAfter = 1.03 + duration)
    },
    "picking it up with a twist" to { rng, every ->
        val duration = rng.between(0.25, 0.6)
        val turn = Pulse(
            1.0, duration, bell(rng.between(40.0, 70.0), duration),
            bell(rng.between(10.0, 60.0), duration) * rng.side().sign,
            bell(rng.between(10.0, 60.0), duration) * rng.side().sign,
        )
        simulate(rng, 5.0, listOf(turn), 2.6, every)
    },
    "taking a call with either hand" to { rng, every ->
        val duration = rng.between(0.35, 0.7)
        val side = rng.side().sign
        val pulses = listOf(
            Pulse(
                1.0, duration, bell(60.0, duration),
                side * bell(rng.between(60.0, 100.0), duration), rng.between(-2.0, 2.0),
            ),
            Pulse(1 + duration + rng.between(0.0, 0.2), 0.3, 0.0, 0.0, rng.between(-3.0, 3.0)),
        )
        simulate(rng, rng.between(40.0, 70.0), pulses, 2.8, every)
    },
    "swiping and tapping" to { rng, every ->
        val pulses = mutableListOf<Pulse>()
        val knocks = mutableListOf<Pair<Double, Double>>()
        for (i in 0 until 8) {
            val start = 0.8 + 0.5 * i + rng.between(0.0, 0.2)
            val duration = rng.between(0.06, 0.2)
            val peak = rng.between(0.5, 3.5)
            val side = rng.side().sign
            pulses += Pulse(
                start, duration,
                rng.between(-1.0, 1.0) * peak, rng.between(-1.0, 1.0) * peak, side * rng.between(0.0, 1.0) * peak,
            )
            pulses += Pulse(
                start + duration, duration * 1.5,
                0.0, rng.between(-0.5, 0.5) * peak, -side * rng.between(0.0, 0.7) * peak,
            )
            knocks += start to rng.between(0.5, 4.0)
        }
        simulate(rng, rng.between(35.0, 85.0), pulses, 5.2, every, knocks = knocks)
    },
    "walking and swaying" to { rng, every ->
        // Every other step rocks it the other way.
        val step = 1 / rng.between(1.6, 2.2)
        val size = rng.between(0.5, 2.0)
        val pulses = List(9) {
            val side = if (it % 2 == 1) 1 else -1
            Pulse(0.3 + it * step, step, 0.0, rng.between(0.3, 0.8) * size * side, size * side)
        }
        val tilt = rng.between(40.0, 75.0)
        val sway = Sway(1 / step, rng.between(0.6, 1.8), rng.between(2.0, 5.0))
        simulate(rng, tilt, pulses, 5.0, every, sway = sway)
    },
)

/** Rougher than anyone treats a phone every day, so a few of these may count. */
private val WILD_HANDLING: Map<String, (Random, Double) -> List<Sample>> = mapOf(
    "showing it to someone and back" to ::showingAndBack,
    "hard taps on a loosely held phone" to { rng, every ->
        val pulses = mutableListOf<Pulse>()
        val knocks = mutableListOf<Pair<Double, Double>>()
        for (i in 0 until 6) {
            val start = 0.8 + 0.7 * i + rng.between(0.0, 0.3)
            val duration = rng.between(0.05, 0.09)
            val push = sideways(
                start, duration, rng.side().sign, rng.between(0.0, 90.0), bell(rng.between(5.0, 15.0), duration),
            )
            pulses += push
            pulses += Pulse(start + duration, 2 * duration, -push.x / 2, -push.y / 2, -push.z / 2)
            knocks += start to rng.between(2.0, 12.0)
        }
        simulate(rng, rng.between(35.0, 85.0), pulses, 5.4, every, knocks = knocks)
    },
    "shaking it sideways" to { rng, every ->
        val half = rng.between(0.09, 0.14)
        val peak = rng.between(9.0, 16.0)
        val mix = rng.between(0.0, 90.0)
        val swings = List(6 + rng.nextInt(7)) {
            sideways(1 + it * half, half, if (it % 2 == 1) 1 else -1, mix, peak)
        }
        simulate(rng, 60.0, swings, 3.4, every)
    },
)

/** A flick to a side, and a forward one this long after the hand is back. */
private fun thenForward(rng: Random, every: Double, pause: Double): List<Sample> {
    val side = rng.side().sign
    val tilt = rng.between(60.0, 85.0)
    val flick = sideFlick(rng, 1.2, side)
    val angle = rng.between(85.0, 112.0)
    val peak = rng.between(12.9, 21.8)
    val duration = bell(angle, 1.0) / peak
    val start = flick.pulses.last().let { it.start + it.duration } + pause
    val forward = listOf(
        Pulse(start, duration, -peak, rng.between(-0.3, 0.3) * peak, rng.between(-0.3, 0.3) * peak),
        Pulse(
            start + duration + rng.between(0.02, 0.1), rng.between(0.2, 0.35),
            peak * rng.between(0.2, 0.5), 0.0, 0.0,
        ),
    )
    return simulate(rng, tilt, flick.pulses + forward, start + 1.6, every)
}
