package io.github.azurecj.flickcast

import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.border
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat

/** Nothing on it moves between "Get ready" and "Flick now". */
@Composable
fun RecordingScreen(cue: Cue, onCancel: () -> Unit) {
    val view = LocalView.current
    BackHandler(onBack = onCancel)
    DisposableEffect(view) {
        view.keepScreenOn = true
        onDispose { view.keepScreenOn = false }
    }
    if (cue.now) DarkBarIcons()
    val colors = MaterialTheme.colorScheme
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val drawingSize = if (maxHeight < 600.dp) 120.dp else 208.dp
        Surface(
            Modifier.fillMaxSize(),
            color = if (cue.now) colors.tertiary else colors.surface,
            contentColor = if (cue.now) colors.onTertiary else colors.onSurface,
        ) {
            Column(
                Modifier.safeDrawingPadding().padding(start = 24.dp, top = 20.dp, end = 24.dp, bottom = 16.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    when {
                        cue.total == 0 -> "Everyday movement"
                        cue.number == 0 -> "${cue.total} flicks"
                        else -> "${cue.number} of ${cue.total}"
                    },
                    style = MaterialTheme.typography.titleLarge,
                )
                if (cue.total > 0) Bars(cue.number, cue.total)
                Column(
                    Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
                    Arrangement.Center,
                    Alignment.CenterHorizontally,
                ) {
                    if (cue.total > 0) {
                        val move = if (cue.now) Move.FORWARD else Move.UPRIGHT
                        Image(
                            remember(move, colors) { moveDrawing(move, colors, live = cue.now) },
                            null,
                            Modifier.padding(bottom = 28.dp).size(drawingSize),
                        )
                        Text(
                            if (cue.now) "Flick now" else "Get ready",
                            Modifier.semantics { liveRegion = LiveRegionMode.Assertive },
                            style = MaterialTheme.typography.displaySmall,
                            textAlign = TextAlign.Center,
                        )
                        Text(
                            when {
                                cue.now -> "Top edge away from you"
                                cue.number == 0 -> "Hold the phone upright. Flick forward at each buzz."
                                else -> "Wait for the buzz"
                            },
                            // Two lines high, so that a longer text doesn't move the rest.
                            Modifier.padding(top = 6.dp),
                            style = MaterialTheme.typography.bodyLarge,
                            textAlign = TextAlign.Center,
                            minLines = 2,
                        )
                    } else {
                        Column(
                            Modifier.clearAndSetSemantics { contentDescription = "${cue.secondsLeft} seconds left" },
                            horizontalAlignment = Alignment.CenterHorizontally,
                        ) {
                            Text("${cue.secondsLeft}", style = MaterialTheme.typography.displayMedium)
                            Text("seconds left", style = MaterialTheme.typography.titleLarge)
                        }
                        Text(
                            "Use the phone as usual, but don't flick it. Pocket it, put it down, walk, show it to someone.",
                            Modifier.padding(top = 28.dp).widthIn(max = 320.dp),
                            style = MaterialTheme.typography.bodyLarge,
                            textAlign = TextAlign.Center,
                        )
                    }
                }
                val ink = LocalContentColor.current
                OutlinedButton(
                    onCancel,
                    Modifier.widthIn(max = 600.dp).fillMaxWidth().heightIn(min = 56.dp),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = ink),
                    border = BorderStroke(1.5.dp, ink),
                ) { Text("Cancel", style = MaterialTheme.typography.titleMedium) }
            }
        }
    }
}

/** How many flicks are done, one bar each. */
@Composable
private fun Bars(done: Int, total: Int) = Row(
    Modifier.padding(top = 12.dp).widthIn(max = 600.dp).fillMaxWidth(),
    Arrangement.spacedBy(6.dp),
) {
    val ink = LocalContentColor.current
    for (number in 1..total) {
        Box(
            Modifier.weight(1f).height(10.dp).border(2.dp, ink, CircleShape)
                .background(if (number <= done) ink else Color.Transparent, CircleShape),
        )
    }
}

/** The amber screen is light in both themes, so the clock on it has to be dark. */
@Composable
private fun DarkBarIcons() {
    val window = LocalActivity.current?.window ?: return
    val view = LocalView.current
    val dark = isSystemInDarkTheme()
    DisposableEffect(window, dark) {
        val bars = WindowCompat.getInsetsController(window, view)
        fun lightBars(on: Boolean) {
            bars.isAppearanceLightStatusBars = on
            bars.isAppearanceLightNavigationBars = on
        }
        lightBars(true)
        onDispose { lightBars(!dark) }
    }
}
