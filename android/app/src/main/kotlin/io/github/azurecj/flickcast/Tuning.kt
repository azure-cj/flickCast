package io.github.azurecj.flickcast

import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** Peak rotations to choose from, on the slider and for suggestions. */
val PEAKS = 3.0..15.0

/** How a set of thresholds does on the recordings. */
data class Score(val caught: Int, val flicks: Int, val falseAlarms: Int, val handlingSeconds: Double)

/** [weak] flicks were much weaker than the rest or missing, and were left out. */
data class Suggestion(val thresholds: Thresholds, val before: Score, val after: Score, val weak: Int)

/** Works out thresholds from recorded flicks and recorded handling. */
class Tuning(private val flicks: List<List<Sample>>, private val handling: List<List<Sample>>) {

    fun score(limits: Thresholds) = Score(
        caught = flicks.count { countFlicks(it, limits) > 0 },
        flicks = flicks.size,
        falseAlarms = handling.sumOf { countFlicks(it, limits) },
        handlingSeconds = handling.sumOf { if (it.isEmpty()) 0.0 else it.last().t - it.first().t },
    )

    /** Loose enough for the recorded flicks, as strict as the handling requires. Null without flicks. */
    fun suggest(current: Thresholds): Suggestion? {
        val base = Thresholds(axis = findAxis())
        var found = flicks.mapNotNull { strongest(it, base) }.sortedBy { it.peak }
        if (found.isEmpty()) return null
        // A missed cue or a shifted grip is not a flick, and would loosen everything.
        val typical = median(found.map { it.peak })
        found = found.filter { it.peak >= typical / 2 }
        val weak = flicks.size - found.size
        if (found.size >= 8) found = found.drop(1) // and neither should the weakest real one

        val weakest = found.first().peak
        // Gentle flicks get a lower start, and so they last longer.
        val start = min(base.startRotation, 0.4 * weakest)
        found = flicks.mapNotNull { strongest(it, base.copy(startRotation = start)) }.filter { it.peak >= weakest }
        val calm = found.map { it.calm }.filter { it.isFinite() }
        val loose = base.copy(
            startRotation = start,
            peakRotation = (0.75 * weakest).coerceIn(PEAKS),
            maxDurationMs = max(200.0, 1.4 * found.maxOf { it.durationMs }),
            minAngle = 0.6 * found.minOf { it.angle },
            maxAngle = min(180.0, 1.3 * found.maxOf { it.angle }),
            axisShare = max(0.5, 0.85 * found.minOf { it.share }),
            minJolt = 0.6 * found.minOf { it.jolt },
            calmRotation = if (calm.isEmpty()) base.calmRotation else (1.5 * calm.max()).coerceIn(1.5, 4.0),
        )
        // If handling still sets it off, ask for a faster flick, but only while that doesn't
        // cost any recorded flicks.
        var best = loose.tidy()
        var bestScore = score(best)
        for (step in 1..10) {
            if (bestScore.falseAlarms == 0) break
            val stricter = loose.copy(peakRotation = (weakest * (0.75 + 0.025 * step)).coerceIn(PEAKS)).tidy()
            val newScore = score(stricter)
            if (newScore.caught < bestScore.caught) break
            best = stricter
            bestScore = newScore
        }
        return Suggestion(best, score(current), bestScore, weak)
    }

    /** The signed axis with the strongest bursts. The return swing is weaker. */
    private fun findAxis() = Thresholds.AXES.maxBy { axis ->
        median(flicks.map { strongest(it, Thresholds(axis = axis))?.peak ?: 0.0 })
    }

    private fun strongest(samples: List<Sample>, limits: Thresholds): Burst? {
        // A peak nobody can reach makes the detector measure each burst and move on.
        val detector = Detector(limits.copy(peakRotation = Double.POSITIVE_INFINITY))
        val bursts = LinkedHashSet<Burst>()
        for (sample in samples) {
            detector.feed(sample)
            detector.lastBurst?.let { bursts += it }
        }
        return bursts.maxByOrNull { it.peak }
    }

    private fun countFlicks(samples: List<Sample>, limits: Thresholds): Int {
        val detector = Detector(limits)
        return samples.count { detector.feed(it) != null }
    }

    private fun median(values: List<Double>): Double {
        if (values.isEmpty()) return 0.0
        val sorted = values.sorted()
        val middle = sorted.size / 2
        return if (sorted.size % 2 == 1) sorted[middle] else (sorted[middle - 1] + sorted[middle]) / 2
    }

    private fun Thresholds.tidy() = copy(
        peakRotation = peakRotation.to(0.1),
        startRotation = startRotation.to(0.1),
        maxDurationMs = maxDurationMs.to(10.0),
        minAngle = minAngle.to(1.0),
        maxAngle = maxAngle.to(1.0),
        axisShare = axisShare.to(0.01),
        minJolt = minJolt.to(0.1),
        calmRotation = calmRotation.to(0.1),
    )

    private fun Double.to(step: Double): Double = if (step < 1) (this / step).roundToInt() / (1 / step) else
        (this / step).roundToInt() * step
}
