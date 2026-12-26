package io.github.azurecj.flickcast

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import kotlin.math.roundToInt

@Composable
fun AdjustScreen(state: State, app: App, onOpens: () -> Unit, onBack: () -> Unit) {
    BackHandler(onBack = onBack)
    ScrollingColumn(topPadding = 0.dp, Arrangement.spacedBy(26.dp)) {
        TopBar("Adjust flicks", onBack)
        // First, because the screen starts at the top after a recording.
        state.suggestion?.let { SuggestionPanel(it, state.thresholds, app) }
        state.recordingProblem?.let { problem ->
            ResultPanel {
                Heading("No settings from this recording")
                Note(problem)
                OutlinedButton(app.recorder::dismissResult, shape = BLOCK) { Text("OK") }
            }
        }
        ActionGroup {
            ActionRow(WHAT_OPENS, if (state.wish.ring) "Choose first" else "This phone", "Change", onClick = onOpens)
        }
        Strength(state.thresholds, app)
        Recordings(state, app)
        if (state.movements.isNotEmpty()) Movements(state.movements)
    }
}

@Composable
private fun ResultPanel(content: @Composable ColumnScope.() -> Unit) = Surface(
    Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite },
    shape = ROW,
    color = PANEL,
) {
    Column(Modifier.padding(horizontal = 18.dp, vertical = 16.dp), Arrangement.spacedBy(10.dp), content = content)
}

@Composable
private fun SuggestionPanel(suggestion: Suggestion, current: Thresholds, app: App) = ResultPanel {
    val before = suggestion.before
    val after = suggestion.after
    val different = suggestion.thresholds != current
    // Without everyday movement, nothing is known about starts by mistake.
    val checked = after.handlingSeconds > 0
    if (!different) {
        Heading("Your settings already fit")
        Note("They catch ${after.caught} of ${after.flicks} flicks.")
    } else {
        Heading("New settings from your recordings")
        if (hasLargeText()) {
            for ((name, score) in listOf("Now" to before, "New" to after)) {
                val mistakes = if (checked) ", ${count(score.falseAlarms, "start")} by mistake" else ""
                Note("$name: ${score.caught} of ${score.flicks} flicks caught$mistakes.")
            }
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                TableRow("", "Now", "New")
                TableRow("Flicks caught", "${before.caught} of ${before.flicks}", "${after.caught} of ${after.flicks}")
                if (checked) TableRow("Starts by mistake", "${before.falseAlarms}", "${after.falseAlarms}")
            }
        }
    }
    if (!checked) Note("Record everyday movement too, to check for starts by mistake.")
    if (suggestion.weak > 0) {
        Note("Left out: ${count(suggestion.weak, "flick")} that ${if (suggestion.weak == 1) "was" else "were"} missing or much weaker.")
    }
    if (different) {
        Row(Modifier.padding(top = 4.dp), Arrangement.spacedBy(8.dp)) {
            val half = Modifier.weight(1f).heightIn(min = 48.dp)
            Button({ app.setThresholds(suggestion.thresholds) }, half, shape = BLOCK) { Text("Use new") }
            OutlinedButton(app.recorder::dismissResult, half, shape = BLOCK) { Text("Keep old") }
        }
    } else {
        OutlinedButton(app.recorder::dismissResult, shape = BLOCK) { Text("OK") }
    }
}

private fun count(number: Int, what: String) = if (number == 1) "1 $what" else "$number ${what}s"

@Composable
private fun TableRow(name: String, now: String, new: String) = Row(
    Modifier.fillMaxWidth().semantics(mergeDescendants = true) {},
    Arrangement.spacedBy(16.dp),
) {
    val number = Modifier.widthIn(min = 72.dp)
    val style = MaterialTheme.typography.bodyMedium.copy(textAlign = TextAlign.End)
    Note(name, Modifier.weight(1f))
    Text(now, number, MaterialTheme.colorScheme.onSurfaceVariant, style = style)
    Text(new, number, style = style.copy(fontWeight = FontWeight.Bold))
}

@Composable
private fun Strength(limits: Thresholds, app: App) = Column {
    var strength by remember(limits) { mutableFloatStateOf(limits.peakRotation.toFloat()) }
    val shown = strength.toDouble().show(1)
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Heading("How hard to flick", Modifier.weight(1f))
        Text(shown, style = MaterialTheme.typography.titleLarge)
    }
    val range = PEAKS.start.toFloat()..PEAKS.endInclusive.toFloat()
    Box(contentAlignment = Alignment.Center) {
        SliderDrawing((strength - range.start) / (range.endInclusive - range.start))
        // Drawn by the line above. This one is for the finger and for screen readers.
        val none = Color.Transparent
        Slider(
            value = strength,
            onValueChange = { strength = (it * 2).roundToInt() / 2f },
            onValueChangeFinished = { app.setThresholds(limits.withPeak(strength.toDouble())) },
            valueRange = range,
            colors = SliderDefaults.colors(none, none, none, none, none),
            // Its own handle is 4 wide and the drawn one 30, so this makes them meet at the ends.
            modifier = Modifier.padding(horizontal = 13.dp).semantics {
                contentDescription = "How hard to flick"
                stateDescription = "$shown of 15"
            },
        )
    }
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
        Note("Lighter")
        Note("Harder")
    }
    Note(
        "For flicking forward. Go lighter if flicks are missed, harder if sharing starts by mistake.",
        Modifier.padding(top = 8.dp),
    )
}

@Composable
private fun SliderDrawing(at: Float) = Canvas(Modifier.fillMaxWidth().height(36.dp)) {
    val thumb = Size(30.dp.toPx(), size.height)
    val x = (size.width - thumb.width) * at
    val high = 8.dp.toPx()
    translate(top = (size.height - high) / 2) {
        val line = lean(Size(size.width, high), high)
        drawPath(line, OFF)
        clipRect(right = x + thumb.width / 2) { drawPath(line, ICE) }
    }
    translate(left = x) { drawPath(lean(thumb, thumb.height), Color.White) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Recordings(state: State, app: App) = Column {
    val flicks = state.recordedFlicks
    val seconds = state.recordedHandlingSeconds
    val recorded = flicks > 0 || seconds > 0
    val large = hasLargeText()
    Heading("Let flickCast work it out")
    Note("Record both once. It then suggests settings.", Modifier.padding(top = 2.dp, bottom = 10.dp))
    ActionGroup {
        ActionRow(
            "10 forward flicks",
            if (flicks > 0) "$flicks recorded" else "Takes 45 seconds",
            "Record",
            "Record 10 forward flicks",
            app.recorder::recordFlicks,
        )
        ActionRow(
            "Everyday movement",
            if (seconds > 0) "$seconds seconds recorded" else "Takes 60 seconds",
            "Record",
            "Record everyday movement",
            app.recorder::recordHandling,
        )
    }
    FlowRow(
        Modifier.fillMaxWidth().padding(top = 4.dp),
        Arrangement.SpaceBetween,
        maxItemsInEachRow = if (large) 1 else 2,
    ) {
        // Moved by their own padding, so that their texts line up with everything else.
        if (recorded) {
            TextButton(app.recorder::deleteAll, Modifier.offset(x = (-12).dp)) { Text("Delete recordings") }
        }
        if (state.thresholds != Thresholds()) {
            TextButton({ app.setThresholds(Thresholds()) }, Modifier.offset(x = if (recorded && !large) 12.dp else (-12).dp)) {
                Text("Reset settings")
            }
        }
    }
}

@Composable
private fun Movements(movements: List<Event>) = Column {
    Heading("Recent movements", Modifier.padding(bottom = 6.dp))
    val large = hasLargeText()
    for (movement in movements) {
        val said = if (movement.good) "" else "Not a flick. "
        val at = time(movement.at)
        val text = short(movement.text)
        Row(
            Modifier.padding(vertical = 3.dp).semantics(mergeDescendants = true) { contentDescription = "$said$text, $at" },
            Arrangement.spacedBy(8.dp),
        ) {
            Box(Modifier.width(20.dp)) {
                if (movement.good) Icon(Icons.tick, null, Modifier.size(20.dp), MaterialTheme.colorScheme.primary)
            }
            val color = if (movement.good) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant
            if (large) {
                Column {
                    Note(at)
                    Text(text, color = color, style = MaterialTheme.typography.bodyMedium)
                }
            } else {
                Note(at, Modifier.widthIn(min = 76.dp))
                Text(text, color = color, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}

/** Without the units, which mean nothing to most people. */
internal fun short(text: String): String {
    val side = text.startsWith("Not a flick to a side: ")
    val reason = text.removePrefix("Not a flick: ").removePrefix("Not a flick to a side: ")
    val brief = if (reason.startsWith("Flick") || reason.startsWith("too gentle")) {
        reason.substringBefore(" rad/s").replace(" (", ", ").replace(": ", ", ")
    } else {
        reason.substringBefore(" (")
    }
    return if (side) "To the side: $brief" else brief.replaceFirstChar(Char::uppercase)
}
