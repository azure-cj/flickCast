package io.github.azurecj.flickcast

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.Collections

/** Records flicks and everyday movement, and works out settings from them. */
class Recorder(private val app: App) {
    private val folder = File(app.filesDir, "recordings")
    private var job: Job? = null

    @Volatile
    private var cue = 0

    fun recordFlicks() = record("flicks", Cue(0, FLICKS)) {
        delay(3_000)
        for (number in 1..FLICKS) {
            cue = number
            app.caster.buzz(40)
            show(Cue(number, FLICKS, now = true))
            delay(1_800)
            show(Cue(number, FLICKS))
            delay(2_200)
        }
    }

    fun recordHandling() = record("handling", Cue(0, 0, secondsLeft = HANDLING_SECONDS)) {
        for (left in HANDLING_SECONDS downTo 1) {
            show(Cue(0, 0, secondsLeft = left))
            delay(1_000)
        }
        app.caster.buzz(400)
    }

    fun cancel() {
        job?.cancel()
    }

    fun dismissResult() = app.state.update { it.copy(suggestion = null, recordingProblem = null) }

    fun deleteAll() {
        app.scope.launch {
            withContext(Dispatchers.IO) { folder.deleteRecursively() }
            dismissResult()
            refresh()
        }
    }

    /** Counts what has been recorded so far. */
    suspend fun refresh() {
        val (flicks, handling) = withContext(Dispatchers.IO) { load() }
        val seconds = handling.sumOf { if (it.isEmpty()) 0.0 else it.last().t - it.first().t }
        app.state.update { it.copy(recordedFlicks = flicks.size, recordedHandlingSeconds = seconds.toInt()) }
    }

    /** All recordings as text, for "listener.py phone-log". */
    fun export(): String = files().joinToString("") { "# ${it.name}\n${it.readText()}" }

    private fun show(cue: Cue) = app.state.update { it.copy(recording = cue) }

    private fun record(kind: String, first: Cue, steps: suspend () -> Unit) {
        if (job?.isActive == true) return
        cue = 0
        val rows = Collections.synchronizedList(mutableListOf<Pair<Sample, Int>>())
        job = app.scope.launch {
            // This also makes the service let go of the sensors.
            show(first)
            val feed = SensorFeed(app) { rows += it to cue }
            try {
                steps()
            } finally {
                feed.stop()
                app.state.update { it.copy(recording = null) }
            }
            dismissResult() // the one from before
            app.note("Recorded $kind: ${rows.size} readings")
            if (rows.isEmpty()) {
                app.state.update { it.copy(recordingProblem = "The motion sensors sent nothing. Is \"Sensors Off\" switched on?") }
                return@launch
            }
            val suggestion = withContext(Dispatchers.Default) {
                folder.mkdirs()
                Recording(rows.toList()).save(File(folder, "$kind-${System.currentTimeMillis()}.csv"))
                val (flicks, handling) = load()
                Tuning(flicks, handling).suggest(app.state.value.thresholds)
            }
            refresh()
            app.state.update {
                it.copy(
                    suggestion = suggestion,
                    recordingProblem = when {
                        suggestion != null -> null
                        it.recordedFlicks == 0 -> "Record 10 flicks too, so flickCast can work out settings."
                        else -> "None of the recorded flicks was strong enough to measure. Record them again."
                    },
                )
            }
        }
    }

    private fun files() = folder.listFiles { file -> file.extension == "csv" }.orEmpty().sortedBy { it.name }

    private fun load(): Pair<List<List<Sample>>, List<List<Sample>>> {
        val (flicks, handling) = files().partition { it.name.startsWith("flicks") }
        return flicks.flatMap { Recording.load(it).flicks() } to handling.map { file -> Recording.load(file).rows.map { it.first } }
    }

    private companion object {
        const val FLICKS = 10
        const val HANDLING_SECONDS = 60
    }
}
