package io.github.azurecj.flickcast

import java.util.Random
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/** Simulated phone motion: what the gyroscope and accelerometer would report. */

/** Half a sine wave of rotation, with this peak in rad/s. */
class Pulse(val start: Double, val duration: Double, val x: Double, val y: Double, val z: Double)

/** The swing of the arm while walking: hertz, rad/s, m/s². */
class Sway(val hertz: Double, val turn: Double, val push: Double)

/** Neighbouring seeds of Java's Random start with nearly the same number, so spread them. */
fun seeded(seed: Int) = Random(seed * -7046029254386353131L)

fun Random.between(low: Double, high: Double) = low + (high - low) * nextDouble()
private fun Random.sign() = if (nextBoolean()) 1 else -1

private fun cross(a: Vec, b: Vec) = Vec(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x)

private const val STEP = 0.004
private val ARM = Vec(0.0, 0.15, 0.0) // metres from wrist to sensor

/**
 * [tilt] in degrees: 0 is flat on its back and 90 is upright. [knocks] are (time, m/s²), and
 * between [fall] the phone flies freely.
 */
fun simulate(
    rng: Random,
    tilt: Double,
    pulses: List<Pulse>,
    total: Double,
    every: Double,
    tremor: Double = 0.12,
    knocks: List<Pair<Double, Double>> = emptyList(),
    sway: Sway? = null,
    stillAfter: Double = Double.POSITIVE_INFINITY,
    fall: ClosedFloatingPointRange<Double> = -2.0..-1.0,
): List<Sample> {
    val angle = Math.toRadians(tilt)
    var down = Vec(0.0, GRAVITY * sin(angle), GRAVITY * cos(angle))
    var last = Vec(0.0, 0.0, 0.0)
    val samples = mutableListOf<Sample>()
    var due = rng.between(0.0, every)
    val phase = rng.between(0.0, 6.28)
    var t = 0.0
    while (t < total) {
        val gyro = doubleArrayOf(0.0, 0.0, 0.0)
        for (p in pulses) {
            if (t < p.start || t >= p.start + p.duration) continue
            val shape = sin(PI * (t - p.start) / p.duration)
            gyro[0] += p.x * shape
            gyro[1] += p.y * shape
            gyro[2] += p.z * shape
        }
        var pushY = 0.0
        if (sway != null) {
            val wave = sin(2 * PI * sway.hertz * t + phase)
            gyro[0] += sway.turn * wave
            gyro[1] += sway.turn * 0.6 * cos(PI * sway.hertz * t + phase)
            pushY = sway.push * wave
        }
        val turn = Vec(gyro[0], gyro[1], gyro[2])
        // Gravity seen from the turning phone.
        val change = cross(turn, down)
        down = Vec(down.x - change.x * STEP, down.y - change.y * STEP, down.z - change.z * STEP)
        val size = down.norm / GRAVITY
        down = Vec(down.x / size, down.y / size, down.z / size)
        val spinUp = Vec((turn.x - last.x) / STEP, (turn.y - last.y) / STEP, (turn.z - last.z) / STEP)
        last = turn
        val swing = cross(spinUp, ARM)
        val pull = cross(turn, cross(turn, ARM))
        val pushZ = knocks.filter { t >= it.first && t < it.first + 0.03 }.sumOf { it.second }
        if (t >= due) {
            val shake = if (t > stillAfter) 0.005 else tremor
            val weight = if (t >= fall.start && t < fall.endInclusive) 0.0 else 1.0
            fun noise(size: Double) = rng.nextGaussian() * size
            samples += Sample(
                t,
                Vec(turn.x + noise(shake), turn.y + noise(shake), turn.z + noise(shake)),
                Vec(
                    weight * (down.x + swing.x + pull.x) + noise(0.05 + shake),
                    weight * (down.y + swing.y + pull.y) + pushY + noise(0.05 + shake),
                    weight * (down.z + swing.z + pull.z) + pushZ + noise(0.05 + shake),
                ),
            )
            due += every * rng.between(0.7, 1.3)
        }
        t += STEP
    }
    return samples
}

/** Peak rad/s of a half sine that turns this far in this time. */
private fun bell(degrees: Double, duration: Double) = Math.toRadians(degrees) * PI / 2 / duration

fun flick(rng: Random, every: Double): List<Sample> {
    val duration = rng.between(0.11, 0.22)
    val peak = rng.between(10.0, 17.0)
    return simulate(
        rng, rng.between(35.0, 80.0),
        listOf(
            Pulse(1.0, 0.2, rng.between(0.0, 3.0), 0.0, 0.0),
            Pulse(1.2, duration, -peak, rng.between(-0.3, 0.3) * peak, rng.between(-0.3, 0.3) * peak),
            Pulse(1.2 + duration + rng.between(0.02, 0.1), rng.between(0.2, 0.35), peak * rng.between(0.2, 0.5), 0.0, 0.0),
        ),
        2.6, every,
    )
}

/** Ends pointing flat at the TV and stays there, with no swing back. */
fun flickHeldSteady(rng: Random, every: Double): List<Sample> {
    val tilt = rng.between(45.0, 75.0)
    val duration = rng.between(0.11, 0.18)
    val peak = bell(tilt + rng.between(-8.0, 8.0), duration)
    return simulate(rng, tilt, listOf(Pulse(1.2, duration, -peak, rng.between(-2.0, 2.0), 0.0)), 2.4, every, tremor = 0.05)
}

/** Everyday movement. None of it may count as a flick. */
val HANDLING: Map<String, (Random, Double) -> List<Sample>> = mapOf(
    "pocketing" to { rng, every ->
        val duration = rng.between(0.4, 0.9)
        val turn = Pulse(1.0, duration, -bell(rng.between(110.0, 160.0), duration), rng.between(-2.0, 2.0), rng.between(-3.0, 3.0))
        simulate(rng, rng.between(40.0, 75.0), listOf(turn), 2.8, every, knocks = listOf(1 + duration to 6.0))
    },
    "putting it down" to { rng, every ->
        val tilt = rng.between(30.0, 65.0)
        val duration = rng.between(0.18, 0.6)
        val turn = Pulse(1.0, duration, -bell(tilt, duration), rng.between(-0.5, 0.5), 0.0)
        val knock = 1 + duration to rng.between(5.0, 25.0)
        simulate(rng, tilt, listOf(turn), 2.4, every, knocks = listOf(knock), stillAfter = 1.03 + duration)
    },
    "picking it up" to { rng, every ->
        val duration = rng.between(0.2, 0.6)
        simulate(rng, 0.0, listOf(Pulse(1.0, duration, bell(rng.between(40.0, 70.0), duration), 1.0, 0.0)), 2.4, every)
    },
    "turning it sideways" to { rng, every ->
        val duration = rng.between(0.2, 0.5)
        val turn = Pulse(1.0, duration, rng.between(-2.0, 2.0), 0.0, bell(90.0, duration) * rng.sign())
        simulate(rng, rng.between(40.0, 75.0), listOf(turn), 2.4, every)
    },
    "taking a call" to { rng, every ->
        val duration = rng.between(0.35, 0.7)
        val turn = Pulse(1.0, duration, bell(60.0, duration), bell(rng.between(60.0, 100.0), duration), rng.between(-2.0, 2.0))
        simulate(rng, 45.0, listOf(turn), 2.6, every)
    },
    "showing it to someone" to { rng, every ->
        val duration = rng.between(0.25, 0.5)
        val turn = Pulse(1.0, duration, rng.between(-2.0, 2.0), bell(rng.between(120.0, 180.0), duration) * rng.sign(), 0.0)
        simulate(rng, rng.between(50.0, 80.0), listOf(turn), 2.6, every)
    },
    "shaking" to { rng, every ->
        val half = rng.between(0.09, 0.14)
        val peak = rng.between(9.0, 16.0)
        val swings = List(6 + rng.nextInt(7)) { Pulse(1.0 + it * half, half, if (it % 2 == 0) -peak else peak, 0.0, 0.0) }
        simulate(rng, 60.0, swings, 3.4, every)
    },
    "walking" to { rng, every ->
        val sway = Sway(rng.between(1.6, 2.2), rng.between(0.6, 1.8), rng.between(2.0, 5.0))
        simulate(rng, 50.0, emptyList(), 6.0, every, sway = sway)
    },
    "jogging" to { rng, every ->
        val sway = Sway(rng.between(2.4, 3.0), rng.between(3.0, 6.0), rng.between(6.0, 14.0))
        simulate(rng, 50.0, emptyList(), 6.0, every, sway = sway)
    },
    "tumbling" to { rng, every ->
        val turn = Pulse(1.0, rng.between(0.5, 0.8), -rng.between(7.0, 14.0), rng.between(-4.0, 4.0), rng.between(-3.0, 3.0))
        simulate(rng, 50.0, listOf(turn), 2.6, every, knocks = listOf(1.6 to 30.0), stillAfter = 1.9)
    },
    "tossing it onto the sofa" to { rng, every ->
        val tilt = rng.between(40.0, 65.0)
        val duration = rng.between(0.15, 0.3)
        val away = 1 + duration
        val landing = away + rng.between(0.2, 0.5)
        val turn = Pulse(1.0, duration, -bell(tilt * rng.between(0.7, 1.0), duration), rng.between(-1.0, 1.0), 0.0)
        simulate(
            rng, tilt, listOf(turn), 2.6, every,
            knocks = listOf(landing to 25.0), stillAfter = landing + 0.15, fall = away..landing,
        )
    },
)
