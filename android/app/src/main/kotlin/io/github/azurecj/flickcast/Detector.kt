package io.github.azurecj.flickcast

import java.util.Locale
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

const val GRAVITY = 9.81

data class Vec(val x: Double, val y: Double, val z: Double) {
    val norm get() = sqrt(x * x + y * y + z * z)
    operator fun get(axis: Int) = when (axis) {
        0 -> x
        1 -> y
        else -> z
    }
}

/** One reading: seconds, rad/s around x, y, z, and m/s² along them with gravity included. */
data class Sample(val t: Double, val gyro: Vec, val accel: Vec)

data class Thresholds(
    /** Rotation axis of the flick. -x tips the top edge away from you. */
    val axis: String = "-x",
    /** rad/s the burst must reach. */
    val peakRotation: Double = 7.0,
    /** rad/s where a burst starts and ends. */
    val startRotation: Double = 3.0,
    /** Longest burst. */
    val maxDurationMs: Double = 300.0,
    /** Degrees turned during the burst. */
    val minAngle: Double = 20.0,
    val maxAngle: Double = 165.0,
    /** How much of the rotation is around the axis, 0 to 1. */
    val axisShare: Double = 0.7,
    /** m/s² away from plain gravity. */
    val minJolt: Double = 4.0,
    /** rad/s allowed on average before the burst. */
    val calmRotation: Double = 2.5,
    /** How long to watch after the burst. */
    val afterMs: Double = 300.0,
) {
    val axisIndex = "xyz".indexOf(axis.last())
    val axisSign = if (axis.startsWith("-")) -1 else 1

    init {
        require(axis in AXES) { "axis must be one of $AXES, not '$axis'" }
    }

    /**
     * For the slider. Gentler flicks are also slower and less sharp, so a lower peak loosens every
     * limit that was stricter than usual.
     */
    fun withPeak(peak: Double): Thresholds {
        val usual = Thresholds()
        val moved = copy(peakRotation = peak, startRotation = min(usual.startRotation, 0.55 * peak))
        if (peak >= peakRotation) return moved
        return moved.copy(
            maxDurationMs = max(maxDurationMs, usual.maxDurationMs),
            minAngle = min(minAngle, usual.minAngle),
            maxAngle = max(maxAngle, usual.maxAngle),
            axisShare = min(axisShare, usual.axisShare),
            minJolt = min(minJolt, usual.minJolt),
            calmRotation = max(calmRotation, usual.calmRotation),
        )
    }

    companion object {
        val AXES = listOf("-x", "x", "-y", "y", "-z", "z")
    }
}

/** What one burst of rotation looked like. */
class Burst(
    val start: Double,
    val end: Double,
    val peak: Double,
    val angle: Double,
    val share: Double,
    val jolt: Double,
    /** Average rotation just before; the wind-up is left out. */
    val calm: Double,
    /** Fastest rotation the other way just before it. */
    val windUp: Double,
    /** Screen towards you, top edge up, before the burst. */
    val upright: Boolean,
) {
    val durationMs get() = (end - start) * 1000
}

fun Double.show(decimals: Int = 0): String = String.format(Locale.US, "%.${decimals}f", this)

/**
 * Decides whether a stretch of motion was one sharp forward flick.
 *
 * Android's axes, with the phone upright in front of you: x points right, y points to the top
 * edge, z points out of the screen. Tipping the top edge away from you is a negative rotation
 * around x.
 *
 * A flick is one short, strong burst of rotation around that axis. Ordinary handling fails at
 * least one of these tests:
 *
 *     pocketing      slower, turns further, and ends upside down
 *     putting down   slower, and then lies perfectly still
 *     tossing        weightless afterwards
 *     shaking        more than one burst
 *     flicking back  the phone swings forward again, but slower than it went back
 *     walking        no strong burst, and no calm moment before one
 *     turning        the rotation is around another axis
 */
class Detector(private val limits: Thresholds) {
    private val samples = ArrayDeque<Sample>()
    private var burstStart: Double? = null
    private var pending: Burst? = null
    private var blockedUntil = Double.NEGATIVE_INFINITY

    /** Why the latest burst was not a flick. */
    var lastReason = ""

    /** The latest burst measured, flick or not. */
    var lastBurst: Burst? = null
        private set

    /** When a flick to a side was last recognised. A forward one may follow without a calm moment. */
    var sideFlickAt = Double.NEGATIVE_INFINITY

    private fun reset() {
        samples.clear()
        burstStart = null
        pending = null
        blockedUntil = Double.NEGATIVE_INFINITY
        lastReason = ""
        lastBurst = null
    }

    /** Rotation speed in the flick direction. */
    private fun along(sample: Sample) = limits.axisSign * sample.gyro[limits.axisIndex]

    /**
     * Takes the next sample. Returns the [Burst] when it completes a flick, else null.
     * After every rejected burst, [lastReason] says which test it failed.
     */
    fun feed(sample: Sample): Burst? {
        val previous = samples.lastOrNull()
        if (previous != null) {
            val step = sample.t - previous.t
            if (step <= 0 || step >= GAP) reset()
        }
        samples.addLast(sample)
        while (sample.t - samples.first().t > HISTORY) samples.removeFirst()

        val speed = along(sample)
        val fast = speed >= limits.startRotation

        pending?.let { burst ->
            val result = watchAfter(burst, sample, speed) ?: return null
            pending = null
            if (fast) blockedUntil = sample.t + SHAKE_PAUSE
            lastReason = result
            return if (result.isEmpty()) burst else null
        }
        if (sample.t < blockedUntil) {
            if (fast) blockedUntil = sample.t + SHAKE_PAUSE
            return null
        }
        val start = burstStart
        if (start == null) {
            if (fast) burstStart = sample.t
            return null
        }
        if (fast) return null

        val burst = measure(start, sample.t)
        lastBurst = burst
        burstStart = null
        lastReason = reject(burst)
        if (lastReason.isEmpty()) pending = burst
        // More may follow, as in shaking.
        if (lastReason == SWINGING_BACK) blockedUntil = sample.t + SHAKE_PAUSE
        return null
    }

    private fun measure(start: Double, end: Double): Burst {
        val inside = samples.filter { it.t >= start && it.t < end }
        // One sample either side, so a slow sensor doesn't lose the edges.
        val edge = listOfNotNull(samples.lastOrNull { it.t < start }) + inside +
            listOfNotNull(samples.firstOrNull { it.t >= end })
        var angle = 0.0
        var total = 0.0
        for ((a, b) in edge.zipWithNext()) {
            val dt = b.t - a.t
            angle += (max(along(a), 0.0) + max(along(b), 0.0)) / 2 * dt
            total += (a.gyro.norm + b.gyro.norm) / 2 * dt
        }
        val calmEnd = start - WIND_UP
        val windUp = samples.filter { it.t >= calmEnd && it.t < start }.maxOfOrNull { -along(it) } ?: 0.0
        val quiet = samples.filter { it.t >= calmEnd - CALM_WINDOW && it.t < calmEnd }
        return Burst(
            start = start,
            end = end,
            peak = inside.maxOf { along(it) },
            angle = angle * 180 / PI,
            share = if (total > 0) angle / total else 0.0,
            jolt = edge.maxOf { abs(it.accel.norm - GRAVITY) },
            // Nothing to go by when the readings only just started.
            calm = if (quiet.isEmpty()) Double.POSITIVE_INFINITY else quiet.map { it.gyro.norm }.average(),
            windUp = windUp,
            upright = quiet.isNotEmpty() && heldFacingUser(quiet.averageAccel()),
        )
    }

    /** Portrait, screen not facing down, top edge not pointing down. */
    private fun heldFacingUser(accel: Vec) = accel.y > 1.0 && accel.z > -3.0 && abs(accel.x) < 6.5

    /** Why this burst is not a flick, or "" if it is one so far. */
    private fun reject(burst: Burst): String = when {
        burst.peak < limits.peakRotation ->
            "too gentle (${burst.peak.show(1)} of ${limits.peakRotation.show(1)} rad/s)"
        burst.durationMs > limits.maxDurationMs -> "too slow (${burst.durationMs.show()} ms)"
        burst.angle < limits.minAngle || burst.angle > limits.maxAngle ->
            "turned ${burst.angle.show()} degrees"
        burst.share < limits.axisShare -> "wrong direction (${(burst.share * 100).show()}% around ${limits.axis})"
        burst.jolt < limits.minJolt -> "no jolt (${burst.jolt.show(1)} of ${limits.minJolt.show(1)} m/s²)"
        burst.calm > limits.calmRotation && burst.start - sideFlickAt > 1.0 -> "already moving before it"
        burst.windUp >= burst.peak -> SWINGING_BACK
        !burst.upright -> "not held upright, facing you"
        else -> ""
    }

    /** null while still watching, "" for a flick, or why it is not one. */
    private fun watchAfter(burst: Burst, sample: Sample, speed: Double): String? {
        if (speed >= max(limits.startRotation, 0.6 * burst.peak)) return "more than one burst, like shaking"
        // Different readings only: one that is merely repeated proves nothing.
        val falling = samples.filter { sample.t - it.t <= 0.15 }.map { it.accel }.distinct()
        if (falling.size >= 2 && falling.all { it.norm < 3.0 }) return "tossed"
        if ((sample.t - burst.end) * 1000 < limits.afterMs) return null

        val recent = samples.filter { sample.t - it.t <= 0.12 }
        val pose = recent.averageAccel()
        return when {
            pose.y < -6.0 || pose.z < -4.0 -> "ended upside down or face down"
            // Stiller than a hand can hold it.
            pose.z > 9.0 && recent.map { it.gyro.norm }.average() < 0.03 -> "put down on something"
            // With the phone held diagonally, a twist to a side can look like a forward flick.
            burst.start < sideFlickAt -> "a flick to a side"
            else -> ""
        }
    }

    private fun List<Sample>.averageAccel() =
        Vec(map { it.accel.x }.average(), map { it.accel.y }.average(), map { it.accel.z }.average())

    private companion object {
        /** Seconds of samples kept. */
        const val HISTORY = 1.6

        /** A flick often starts with a small pull back. */
        const val WIND_UP = 0.30
        const val CALM_WINDOW = 0.40

        const val SWINGING_BACK = "swinging back from the other way"

        /** After shaking, wait for this long without a burst. */
        const val SHAKE_PAUSE = 0.80

        /** A longer hole in the readings means they were interrupted. */
        const val GAP = 0.30
    }
}
