package io.github.azurecj.flickcast

import android.text.format.DateFormat
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardColors
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import java.util.Date
import kotlin.math.roundToInt

@Composable
fun FlickCastTheme(content: @Composable () -> Unit) {
    val context = LocalContext.current
    val colors = if (isSystemInDarkTheme()) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
    MaterialTheme(colorScheme = colors) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface, content = content)
    }
}

@Composable
fun MainScreen(
    state: State,
    app: App,
    onAllowNotifications: () -> Unit,
    onAllowBackground: () -> Unit,
    onAllowAutoStart: () -> Unit,
) {
    Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).safeDrawingPadding(), Alignment.TopCenter) {
        Column(
            Modifier.widthIn(max = 600.dp).padding(horizontal = 16.dp, vertical = 24.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Text("flickCast", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineLarge)
            StatusCard(state, app)
            if (state.pairing != null) {
                state.suggestion?.let { SuggestionBox(it, state.thresholds, app) }
                state.recordingProblem?.let { ProblemBox(it, app) }
                if (!state.canRunInBackground) {
                    Notice(
                        "Let it run in the background",
                        "Otherwise Android can close flickCast, and flicks stop working.",
                        "Allow",
                        onAllowBackground,
                    )
                }
                if (state.suggestAutoStart) {
                    Notice(
                        "Let it start by itself",
                        "This phone closes apps that are not allowed to auto-start. Switch flickCast on in its list.",
                        "Open the list",
                        onAllowAutoStart,
                    )
                }
                if (!state.canNotify) {
                    Notice(
                        "Allow notifications",
                        "Otherwise flickCast can't tell you why a flick failed.",
                        "Allow",
                        onAllowNotifications,
                    )
                }
                TuningCard(state, app)
                if (state.movements.isNotEmpty()) MovementsCard(state.movements)
            }
        }
    }
}

@Composable
private fun Section(
    colors: CardColors = CardDefaults.cardColors(),
    content: @Composable ColumnScope.() -> Unit,
) = Card(Modifier.fillMaxWidth(), colors = colors) {
    Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
}

@Composable
private fun Title(text: String) =
    Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)

@Composable
private fun StatusCard(state: State, app: App) = Section(
    CardDefaults.cardColors(
        containerColor = MaterialTheme.colorScheme.primaryContainer,
        contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
    ),
) {
    if (state.pairing == null) {
        Text(state.headline, style = MaterialTheme.typography.headlineSmall)
        Text("Connect this phone to the laptop with a USB cable. Then run this in the flickCast folder on the laptop:")
        SelectionContainer { Text("python laptop\\listener.py pair", fontFamily = FontFamily.Monospace) }
        return@Section
    }
    Row(
        Modifier.fillMaxWidth().toggleable(state.enabled, role = Role.Switch, onValueChange = app::setEnabled),
        horizontalArrangement = Arrangement.spacedBy(16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(
                state.headline,
                Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                style = MaterialTheme.typography.headlineSmall,
            )
            Text(
                when {
                    !state.enabled -> "Switch it on to use flicks."
                    state.home == null ->
                        "Flicks work on the Wi-Fi your laptop is on. If you are on it now, connect the phone to the " +
                            "laptop by USB and run pair and install.ps1 again."
                    else -> "Hold the phone upright and tip its top edge sharply toward the TV. Do it again to stop."
                },
            )
        }
        Switch(state.enabled, onCheckedChange = null)
    }
    Button(
        onClick = { app.caster.toggle(byFlick = false) },
        enabled = !state.sending && state.home != null,
        modifier = Modifier.fillMaxWidth(),
    ) { Text("Start or stop without a flick") }
    state.answer?.let { answer ->
        Text(
            "${time(answer.at)}  ${answer.text}",
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            color = if (answer.good) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.error,
        )
    }
}

@Composable
private fun Notice(title: String, text: String, button: String, onClick: () -> Unit) = Section(
    CardDefaults.cardColors(
        containerColor = MaterialTheme.colorScheme.tertiaryContainer,
        contentColor = MaterialTheme.colorScheme.onTertiaryContainer,
    ),
) {
    Title(title)
    Text(text)
    // Several of these can be on the screen, so a screen reader needs the title too.
    Button(onClick, Modifier.semantics { contentDescription = "$button: $title" }) { Text(button) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TuningCard(state: State, app: App) = Section {
    Title("How hard to flick")
    var strength by remember(state.thresholds) { mutableFloatStateOf(state.thresholds.peakRotation.toFloat()) }
    Slider(
        value = strength,
        onValueChange = { strength = (it * 2).roundToInt() / 2f },
        onValueChangeFinished = { app.setThresholds(state.thresholds.withPeak(strength.toDouble())) },
        valueRange = PEAKS.start.toFloat()..PEAKS.endInclusive.toFloat(),
        modifier = Modifier.semantics {
            contentDescription = "How hard to flick"
            stateDescription = "${strength.toDouble().show(1)} of 15"
        },
    )
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
        Text("Lighter", style = MaterialTheme.typography.labelLarge)
        Text("Harder", style = MaterialTheme.typography.labelLarge)
    }
    Text(
        "Choose lighter if your flicks are missed, and harder if everyday movement starts the mirror. " +
            "Or record some flicks, and flickCast works out all its settings from them.",
    )
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        FilledTonalButton(app.recorder::recordFlicks) { Text("Record 10 flicks") }
        FilledTonalButton(app.recorder::recordHandling) { Text("Record everyday movement") }
    }
    if (state.recordedFlicks > 0 || state.recordedHandlingSeconds > 0) {
        Text(
            "Recorded so far: ${state.recordedFlicks} flicks and " +
                "${state.recordedHandlingSeconds} seconds of everyday movement.",
        )
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (state.recordedFlicks > 0 || state.recordedHandlingSeconds > 0) {
            TextButton(app.recorder::deleteAll) { Text("Delete recordings") }
        }
        if (state.thresholds != Thresholds()) {
            TextButton({ app.setThresholds(Thresholds()) }) { Text("Reset settings") }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SuggestionBox(suggestion: Suggestion, current: Thresholds, app: App) = ResultBox {
    val better = suggestion.thresholds != current
    if (better) {
        Title("New settings from your recordings")
        Text("Now: ${describe(suggestion.before)}")
        Text("New: ${describe(suggestion.after)}")
    } else {
        Title("No better settings found")
        Text("Your settings: ${describe(suggestion.after)}")
    }
    if (suggestion.after.handlingSeconds == 0.0) {
        Text("Not checked for false alarms yet. Record everyday movement to check.")
    }
    if (suggestion.weak > 0) {
        Text("Left out: ${suggestion.weak} flicks that were missing or much weaker than the rest.")
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (better) Button({ app.setThresholds(suggestion.thresholds) }) { Text("Use the new settings") }
        OutlinedButton(app.recorder::dismissResult) { Text(if (better) "Keep the old ones" else "OK") }
    }
}

@Composable
private fun ProblemBox(problem: String, app: App) = ResultBox {
    Title("No settings from this recording")
    Text(problem)
    OutlinedButton(app.recorder::dismissResult) { Text("OK") }
}

/** Right below the status, because the screen starts at the top after a recording. */
@Composable
private fun ResultBox(content: @Composable ColumnScope.() -> Unit) = Section(
    CardDefaults.cardColors(
        containerColor = MaterialTheme.colorScheme.secondaryContainer,
        contentColor = MaterialTheme.colorScheme.onSecondaryContainer,
    ),
    content,
)

private fun describe(score: Score): String {
    val caught = "catches ${score.caught} of ${score.flicks} flicks"
    return if (score.handlingSeconds == 0.0) caught else "$caught, ${score.falseAlarms} false alarms"
}

@Composable
private fun MovementsCard(movements: List<Event>) = Section {
    Title("Recent movements")
    for (movement in movements) {
        Text(
            "${time(movement.at)}  ${movement.text}",
            color = if (movement.good) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun time(at: Long): String = DateFormat.getTimeFormat(LocalContext.current).format(Date(at))

@Composable
fun RecordingScreen(cue: Cue, onCancel: () -> Unit) {
    val view = LocalView.current
    BackHandler(onBack = onCancel)
    DisposableEffect(view) {
        view.keepScreenOn = true
        onDispose { view.keepScreenOn = false }
    }
    val flicks = cue.total > 0
    Surface(
        Modifier.fillMaxSize(),
        color = if (cue.now) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surface,
    ) {
        Column(
            Modifier.safeDrawingPadding().verticalScroll(rememberScrollState()).padding(32.dp),
            verticalArrangement = Arrangement.spacedBy(24.dp, Alignment.CenterVertically),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                when {
                    cue.now -> "Flick now"
                    flicks -> "Get ready"
                    else -> "${cue.secondsLeft} seconds left"
                },
                Modifier.semantics { if (flicks) liveRegion = LiveRegionMode.Assertive },
                style = MaterialTheme.typography.displayMedium,
                textAlign = TextAlign.Center,
            )
            Text(
                if (flicks) {
                    if (cue.number > 0) "${cue.number} of ${cue.total}"
                    else "Hold the phone upright, as you would facing the TV. Flick once each time it buzzes."
                } else {
                    "Handle the phone as usual, but don't flick it. Pocket it and take it out, put it down and " +
                        "pick it up, walk, turn it sideways, show it to someone."
                },
                style = MaterialTheme.typography.titleLarge,
                textAlign = TextAlign.Center,
            )
            OutlinedButton(
                onCancel,
                colors = ButtonDefaults.outlinedButtonColors(
                    contentColor = LocalContentColor.current,
                ),
            ) { Text("Cancel") }
        }
    }
}
