package io.github.azurecj.flickcast

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.sign
import kotlin.math.withSign

/** [sign] is that of the rotation: to the left is counterclockwise for the user. */
enum class Side(val sign: Int) { LEFT(1), RIGHT(-1) }

/**
 * Finds flicks to the left and to the right.
 *
 * For one to the left, the top edge tips to the left like a windscreen wiper, or the forearm turns
 * so that the screen faces left, or both. If the two disagree, the stronger one decides.
 *
 * A flick is one short turn, and then the hand comes back. If the turn is so fast and so far that
 * it can't be anything else, it counts before that. Other movement fails one of these tests:
 *
 *     turning to landscape    it stays there
 *     showing it to someone   slower, and it stays there
 *     swinging back           it starts with the hand out to the other side
 *     shaking                 turns the same way again at once
 *     flicking forward        most of the rotation is forward
 *     tapping, walking        too gentle
 *
 * Feed it all readings, also while nothing is shared, so that it knows how the phone is held.
 */
class SideFlicks {
    private var last: Sample? = null
    private var gravity = Vec(0.0, 0.0, 0.0)

    /** Degrees the hand is out to the left of where it last rested. To the right it is negative. */
    private var out = 0.0

    /** The fastest it moved on the way there. */
    private var outPeak = 0.0
    private var lastTurn: Turn? = null
    private var movedAt = Double.NEGATIVE_INFINITY
    private var turn: Turn? = null
    private var pending: Turn? = null
    private var blockedUntil = Double.NEGATIVE_INFINITY

    /** Why the latest turn was not a flick. */
    var lastReason = ""

    /**
     * One turn to a side. Before it, the hand was out to the other side by [outBefore] degrees, and
     * went there at up to [peakBefore] rad/s.
     */
    private class Turn(val side: Side, val outBefore: Double, val peakBefore: Double) {
        var end = 0.0
        var peak = 0.0
        var angle = 0.0

        /** Degrees turned around any axis. */
        var total = 0.0

        /** Degrees the hand has come back since. */
        var back = 0.0

        /** Too fast and too far for anything but a flick. */
        var snap = false

        /** How long a smooth turn this far and this fast takes. A slow sensor blurs the start and the end. */
        val seconds get() = Math.toRadians(angle) / peak * PI / 2

        /** Taking a swing goes slowly to the other side first. A hand swings back about as fast as it went. */
        val tookSwing get() = outBefore >= SWING_BACK * angle && peak >= TAKING_A_SWING * peakBefore

        /** Whether this is the hand swinging back. After a mere pull back, a flick goes much further than that. */
        val swingsBack get() = outBefore >= SWING_BACK * angle && !tookSwing

        fun add(was: Double, speed: Double, rotation: Double, step: Double) {
            angle += Math.toDegrees((max(was * side.sign, 0.0) + max(speed * side.sign, 0.0)) / 2 * step)
            total += Math.toDegrees(rotation * step)
            peak = max(peak, speed * side.sign)
        }
    }

    /**
     * Takes the next sample. Returns the side once the hand comes back from a flick, else null.
     * After every rejected turn, [lastReason] says which test it failed.
     */
    fun feed(sample: Sample): Side? {
        val before = last
        last = sample
        val step = if (before == null) 0.0 else sample.t - before.t
        if (before == null || step <= 0 || step >= GAP) {
            restart(sample)
            return null
        }
        // The jerk at the start of a flick would look like gravity from another side.
        if (sample.gyro.norm < STILL && abs(sample.accel.norm - GRAVITY) < STILL_ACCEL) {
            gravity = gravity.towards(sample.accel, step / SETTLE)
        }

        val was = leftward(before.gyro)
        val speed = leftward(sample.gyro)
        val moved = Math.toDegrees((was + speed) / 2 * step)
        val rotation = (before.gyro.norm + sample.gyro.norm) / 2
        val side = when {
            speed >= START -> Side.LEFT
            speed <= -START -> Side.RIGHT
            else -> null
        }
        val flick = pending
        var done: Turn? = null
        val current = turn
        if (current != null) {
            current.add(was, speed, rotation, step)
            if (side != current.side) {
                current.end = sample.t
                current.snap = current.angle > LANDSCAPE && current.seconds <= SNAP
                done = current
                lastTurn = current
                turn = null
            }
        }
        if (side != null) movedAt = sample.t
        // Flick or not, the hand will swing back, unless it has stayed there for a while.
        val outWas = out
        out = if (sample.t - movedAt > HOLD) 0.0 else out + moved
        outPeak = max(if (out * outWas > 0) outPeak else 0.0, speed * sign(out))
        if (done != null) {
            if (!done.swingsBack) {
                // Counted from where the turn began, whatever was pulled back before it.
                outPeak = if (out * done.side.sign > 0) max(outPeak, done.peak) else done.peak
                out = done.side.sign * max(out * done.side.sign, done.angle)
            } else if (done.angle >= SWING_BACK * done.outBefore) {
                out = 0.0 // back, or near enough
            }
        }
        if (side != null && turn == null) {
            // A swing after a flick may start where the flick ended. Then only the swing's own speed counts.
            val swing = lastTurn
            val swung = swing != null && swing.side != side && swing.angle >= MIN_ANGLE
            turn = Turn(side, (moved - out) * side.sign, if (swung) swing.peak else outPeak)
                .apply { add(was, speed, rotation, step) }
        }
        if (flick != null) flick.back = max(0.0, flick.back - moved * flick.side.sign)

        // Several flicks in a row can look like shaking, but shaking has no slow, wide swings in it.
        if (done != null && done.tookSwing && done.angle > WIDE) blockedUntil = Double.NEGATIVE_INFINITY
        if (sample.t < blockedUntil) {
            if (side != null) blockedUntil = sample.t + SHAKE_PAUSE
            return null
        }
        if (done != null) {
            lastReason = reject(done)
            if (lastReason.isEmpty()) {
                pending = done
                return null
            }
        }
        if (flick == null) return null
        val waited = sample.t - flick.end
        when {
            side == flick.side && abs(speed) >= 0.6 * flick.peak -> {
                lastReason = "more than one turn, like shaking"
                blockedUntil = sample.t + SHAKE_PAUSE
            }
            waited >= WATCH && flick.back >= COME_BACK * flick.angle -> {
                // If the hand moves faster than before, this may have been a pull back: see how far it goes.
                if ((turn?.peak ?: 0.0) > flick.peak) return null
                pending = null
                return flick.side
            }
            waited >= WATCH && flick.snap && (turn?.peak ?: 0.0) <= flick.peak / 2 -> {
                pending = null
                return flick.side
            }
            waited >= (if (flick.angle > LANDSCAPE) LANDSCAPE_HOLD else HOLD) -> lastReason = "turned and stayed there"
            else -> return null
        }
        pending = null
        return null
    }

    private fun restart(sample: Sample) {
        gravity = sample.accel
        out = 0.0
        movedAt = Double.NEGATIVE_INFINITY
        turn = null
        lastTurn = null
        pending = null
        blockedUntil = Double.NEGATIVE_INFINITY
        lastReason = ""
        outPeak = 0.0
    }

    /** Sideways rotation, positive to the left. In landscape, another edge of the phone points up. */
    private fun leftward(gyro: Vec): Double {
        val tip = gyro.z
        val twist = when {
            abs(gravity.x) < max(abs(gravity.y), SIDEWAYS) -> -gyro.y
            gravity.x > 0 -> -gyro.x
            else -> gyro.x
        }
        return hypot(tip, twist).withSign(if (abs(tip) > abs(twist)) tip else twist)
    }

    /** Why this turn is not a flick, or "" if it is one so far. */
    private fun reject(turn: Turn): String {
        return when {
            turn.peak < PEAK -> "too gentle (${turn.peak.show(1)} of ${PEAK.show(1)} rad/s)"
            turn.seconds > LONGEST -> "too slow (${(turn.seconds * 1000).show()} ms)"
            turn.angle < MIN_ANGLE -> "turned ${turn.angle.show()} degrees"
            turn.angle < SHARE * turn.total -> "wrong direction (${(turn.angle / turn.total * 100).show()}% sideways)"
            turn.swingsBack -> "swinging back"
            // Lying flat, unless it is that clear, or upside down or face down.
            !turn.snap && max(abs(gravity.x), abs(gravity.y)) < 2.0 || gravity.y < -5.0 || gravity.z < -3.0 ->
                "not held upright, facing you"
            else -> ""
        }
    }

    private fun Vec.towards(other: Vec, share: Double) =
        Vec(x + (other.x - x) * share, y + (other.y - y) * share, z + (other.z - z) * share)

    private companion object {
        /** rad/s where a turn starts and ends. */
        const val START = 3.0

        /** rad/s it must reach. */
        const val PEAK = 5.5

        /** Seconds it may take. */
        const val LONGEST = 0.26

        /** Degrees. Hard taps turn the phone less than this. */
        const val MIN_ANGLE = 20.0

        /** How much of the rotation is sideways, 0 to 1. */
        const val SHARE = 0.8

        /** A swing back starts at least this much of its angle out to the other side. */
        const val SWING_BACK = 0.65

        /** Seconds to watch after the turn, because shaking takes that long to turn the same way again. */
        const val WATCH = 0.20

        /**
         * How much of the angle the hand must come back, and within how many seconds. Settling in after
         * a turn to landscape can bring it back a quarter of the way.
         */
        const val COME_BACK = 0.4
        const val HOLD = 0.90

        /** Further than this many degrees may be a turn to landscape, so the hand must come back sooner. */
        const val LANDSCAPE = 72.0
        const val LANDSCAPE_HOLD = 0.35

        /** Unless the turn took no more than this many seconds. Real wide flicks took 0.10 to 0.15. */
        const val SNAP = 0.15

        /** This many times faster than the hand went out is a flick after taking a swing. */
        const val TAKING_A_SWING = 2.5

        /** Only a swing and a flick this many degrees wide end the pause for shaking. */
        const val WIDE = 60.0

        /**
         * With less than this on its long edge, m/s², the phone is not in landscape but nearly flat. If
         * the wrong edge were taken for the top, flicking forward would look like a flick to a side.
         */
        const val SIDEWAYS = 3.5

        /** Below this rotation, and this far from plain gravity, the readings tell how it is held. */
        const val STILL = 1.5
        const val STILL_ACCEL = 1.5

        /** Seconds it takes to get used to another way of holding it. */
        const val SETTLE = 0.50

        /** As in [Detector]. */
        const val SHAKE_PAUSE = 0.80
        const val GAP = 0.30
    }
}
