package io.github.azurecj.flickcast

import java.io.File

/**
 * Motion recorded for tuning. Each sample carries the number of the cue it followed: 0 before the
 * first "flick now", then 1, 2, 3. Recordings of ordinary handling only have cue 0.
 */
class Recording(val rows: List<Pair<Sample, Int>>) {

    /** The samples of each cued flick, with the second before the cue to show if the phone was calm. */
    fun flicks(): List<List<Sample>> {
        val byCue = rows.groupBy({ it.second }, { it.first })
        return byCue.keys.filter { it > 0 }.sorted().map { cue ->
            val own = byCue.getValue(cue)
            byCue[cue - 1].orEmpty().filter { own.first().t - it.t < 1.0 } + own
        }
    }

    fun toCsv() = buildString {
        appendLine(HEADER)
        for ((s, cue) in rows) {
            val values = listOf(s.t, s.gyro.x, s.gyro.y, s.gyro.z, s.accel.x, s.accel.y, s.accel.z)
            appendLine(values.joinToString(",") { it.show(4) } + ",$cue")
        }
    }

    fun save(file: File) = file.writeText(toCsv())

    companion object {
        private const val HEADER = "t,gx,gy,gz,ax,ay,az,cue"

        fun load(file: File) = Recording(
            file.readLines().drop(1).mapNotNull { line ->
                val v = line.split(",").mapNotNull { it.toDoubleOrNull() }
                if (v.size != 8) null
                else Sample(v[0], Vec(v[1], v[2], v[3]), Vec(v[4], v[5], v[6])) to v[7].toInt()
            },
        )
    }
}

/** The last two minutes of movement, to find out why a flick was missed. It stays in memory. */
class RecentMovement {
    private val samples = ArrayDeque<Sample>()

    @Synchronized
    fun add(sample: Sample) {
        samples.addLast(sample)
        while (sample.t - samples.first().t > 120) samples.removeFirst()
    }

    @Synchronized
    fun toCsv() = Recording(samples.map { it to 0 }).toCsv()
}
