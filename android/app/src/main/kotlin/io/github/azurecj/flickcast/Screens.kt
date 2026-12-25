package io.github.azurecj.flickcast

import android.text.format.DateFormat
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.lerp
import androidx.compose.ui.unit.min
import androidx.compose.ui.unit.sp
import java.util.Date

/** What the main screen can ask of Android. */
class Requests(
    val notifications: () -> Unit,
    val background: () -> Unit,
    val autoStart: () -> Unit,
    val wifi: () -> Unit,
)

/** Text so large that side by side no longer fits. */
@Composable
fun hasLargeText() = LocalDensity.current.fontScale > 1.5f

@Composable
fun time(at: Long): String = DateFormat.getTimeFormat(LocalContext.current).format(Date(at))

/** The answer that belongs on the screen now, if it is a bad one. */
private val State.error get() = answer?.takeIf { !it.good && !sending && home != null }

@Composable
fun MainScreen(state: State, app: App, requests: Requests, onAdjust: () -> Unit) {
    if (state.pairing == null) {
        PairingScreen()
        return
    }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val stacked = hasLargeText() || maxWidth < 360.dp
        if (stacked || maxHeight < 600.dp) {
            ScrollingColumn(topPadding = 8.dp) {
                Status(state)
                Spacer(Modifier.height(20.dp))
                Control(state, app, stacked)
                WifiHelp(state, requests)
                Setup(state, requests)
                Spacer(Modifier.height(16.dp))
                Flicks(state, app, onAdjust)
            }
        } else {
            Column(Modifier.fillMaxSize()) {
                BoxWithConstraints(
                    Modifier.weight(1f).fillMaxWidth()
                        .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal)),
                    contentAlignment = Alignment.TopCenter,
                ) {
                    Column(
                        Modifier.widthIn(max = 600.dp).fillMaxWidth().verticalScroll(rememberScrollState())
                            .heightIn(min = maxHeight).padding(start = 16.dp, top = 8.dp, end = 16.dp),
                    ) {
                        Status(state)
                        WifiHelp(state, requests)
                        Setup(state, requests)
                        // Takes the space that is left, which also keeps the flicks at the bottom.
                        Picture(state, Modifier.weight(1f))
                        Flicks(state, app, onAdjust)
                    }
                }
                Surface(
                    Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(topStart = 32.dp, topEnd = 32.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                ) {
                    Box(
                        Modifier
                            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom + WindowInsetsSides.Horizontal))
                            .height(196.dp).padding(start = 16.dp, top = 14.dp, end = 16.dp, bottom = 4.dp),
                        Alignment.Center,
                    ) { Control(state, app, stacked = false) }
                }
            }
        }
    }
}

/** A whole screen that scrolls, not too wide on tablets. */
@Composable
fun ScrollingColumn(
    topPadding: Dp,
    arrangement: Arrangement.Vertical = Arrangement.Top,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        // The top inset stays outside, so that nothing scrolls under the clock.
        Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top))
            .verticalScroll(rememberScrollState()).safeDrawingPadding(),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Column(
            Modifier.widthIn(max = 600.dp).fillMaxWidth()
                .padding(start = 16.dp, top = topPadding, end = 16.dp, bottom = 16.dp),
            verticalArrangement = arrangement,
            content = content,
        )
    }
}

@Composable
fun Heading(text: String, modifier: Modifier = Modifier) =
    Text(text, modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Status(state: State) {
    val error = state.error
    val headline = if (error != null && !state.sharing) "That didn't work" else state.headline
    FlowRow(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
        Text(
            headline,
            Modifier.alignByBaseline().semantics {
                heading()
                liveRegion = LiveRegionMode.Polite
            },
            style = MaterialTheme.typography.headlineMedium,
        )
        if (error != null && !state.sharing) ErrorTime(error, Modifier.alignByBaseline())
    }
    val line = when {
        state.sending -> "This can take a few seconds."
        state.home == null -> "Join the Wi-Fi your laptop is on."
        error != null -> null
        state.sharing -> state.answer?.text ?: "This phone is on the laptop's screen."
        !state.enabled -> "You can still tap Start."
        else -> "Flick forward or tap Start."
    }
    if (line != null) {
        Text(
            line,
            Modifier.padding(top = 2.dp),
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodyLarge,
        )
    }
    if (error != null) ErrorPanel(error, withTitle = state.sharing)
}

@Composable
private fun ErrorTime(error: Event, modifier: Modifier = Modifier) = Text(
    time(error.at),
    modifier,
    color = LocalContentColor.current.copy(alpha = 0.8f),
    style = MaterialTheme.typography.bodyMedium,
)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ErrorPanel(error: Event, withTitle: Boolean) = Surface(
    Modifier.padding(top = 14.dp).fillMaxWidth(),
    shape = RoundedCornerShape(20.dp),
    color = MaterialTheme.colorScheme.errorContainer,
) {
    Row(
        Modifier.padding(start = 14.dp, top = 14.dp, end = 16.dp, bottom = 14.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Icon(
            Icons.alert, null, Modifier.padding(top = 2.dp).size(24.dp),
            tint = MaterialTheme.colorScheme.error,
        )
        Column(Modifier.semantics { liveRegion = LiveRegionMode.Polite }) {
            if (withTitle) {
                FlowRow(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                    Text("That didn't work", style = MaterialTheme.typography.titleMedium)
                    ErrorTime(error)
                }
            }
            Text(error.text, style = MaterialTheme.typography.bodyLarge)
        }
    }
}

@Composable
private fun WifiHelp(state: State, requests: Requests) {
    if (state.home != null || state.sending) return
    FilledTonalButton(requests.wifi, Modifier.padding(top = 14.dp).heightIn(min = 48.dp)) { Text("Open Wi-Fi settings") }
    Text(
        "Already on it? Connect the phone to the laptop by USB, then run pair and install.ps1 there again.",
        Modifier.padding(top = 14.dp),
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        style = MaterialTheme.typography.bodyLarge,
    )
}

@Composable
private fun ColumnScope.Setup(state: State, requests: Requests) {
    val open = !state.canRunInBackground || state.suggestAutoStart || !state.canNotify
    AnimatedVisibility(open && !(state.sharing && state.home != null)) {
        Column {
            Heading("Finish setting up", Modifier.padding(top = 20.dp, bottom = 8.dp))
            ActionGroup {
                AnimatedVisibility(!state.canRunInBackground) {
                    ActionRow("Run in the background", "So Android doesn't close it", "Allow", onClick = requests.background)
                }
                AnimatedVisibility(state.suggestAutoStart) {
                    ActionRow("Start by itself", "Switch it on in the list", "Open list", onClick = requests.autoStart)
                }
                AnimatedVisibility(!state.canNotify) {
                    ActionRow("Notifications", "So you see why a flick failed", "Allow", onClick = requests.notifications)
                }
            }
        }
    }
}

@Composable
fun ActionGroup(content: @Composable ColumnScope.() -> Unit) = Column(
    Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)),
    verticalArrangement = Arrangement.spacedBy(2.dp),
    content = content,
)

/** Several of these are on a screen, so a screen reader needs more than what is on the button. */
@Composable
fun ActionRow(
    title: String,
    subtitle: String,
    button: String,
    description: String = "$button: $title",
    onClick: () -> Unit,
) = Surface(Modifier.fillMaxWidth(), color = MaterialTheme.colorScheme.surfaceContainerLow) {
    val texts = @Composable { modifier: Modifier ->
        Column(modifier) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            Text(
                subtitle,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.bodyMedium,
            )
        }
    }
    val action = @Composable {
        FilledTonalButton(
            onClick,
            Modifier.semantics { contentDescription = description },
            contentPadding = PaddingValues(horizontal = 18.dp, vertical = 4.dp),
        ) { Text(button) }
    }
    if (hasLargeText()) {
        Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp), Arrangement.spacedBy(8.dp)) {
            texts(Modifier)
            action()
        }
    } else {
        Row(
            Modifier.heightIn(min = 64.dp).padding(start = 16.dp, top = 8.dp, end = 12.dp, bottom = 8.dp),
            Arrangement.spacedBy(12.dp),
            Alignment.CenterVertically,
        ) {
            texts(Modifier.weight(1f))
            action()
        }
    }
}

/** Shows what is on the laptop's screen, if there is room for it. */
@Composable
private fun Picture(state: State, modifier: Modifier) =
    BoxWithConstraints(modifier.fillMaxWidth(), Alignment.Center) {
        if (maxHeight < 130.dp) return@BoxWithConstraints
        val height = min(maxHeight - 32.dp, 184.dp)
        val colors = MaterialTheme.colorScheme
        val scene = when {
            state.home == null && !state.sending -> Scene.NO_WIFI
            state.sharing -> Scene.SHARING
            state.sending -> Scene.ASKING
            else -> Scene.EMPTY
        }
        Crossfade(scene, animationSpec = tween(250), label = "picture") {
            Image(remember(it, colors) { sceneDrawing(it, colors) }, null, Modifier.fillMaxWidth().height(height))
        }
    }

@Composable
private fun Flicks(state: State, app: App, onAdjust: () -> Unit) {
    Row(
        Modifier.padding(top = 4.dp).heightIn(min = 52.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Heading("Flicks", Modifier.weight(1f))
        TextButton(onAdjust, Modifier.semantics { contentDescription = "Adjust flicks" }) { Text("Adjust") }
        Spacer(Modifier.size(8.dp))
        Switch(state.enabled, app::setEnabled, Modifier.semantics { contentDescription = "Flicks" })
    }
    Column(Modifier.alpha(if (state.enabled) 1f else 0.5f)) {
        FlickRow(Move.FORWARD, "Start or stop", "Flick forward")
        FlickRow(Move.LEFT, "Next window", "Flick left")
        FlickRow(Move.RIGHT, "Previous window", "Flick right")
    }
    Text(
        when {
            !state.enabled -> "Switch them on to use them."
            state.sharing -> "The window opens when you stop flicking."
            else -> "Left and right work while sharing."
        },
        Modifier.padding(top = 4.dp, bottom = 12.dp),
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        style = MaterialTheme.typography.bodyMedium,
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FlickRow(move: Move, action: String, flick: String) {
    val colors = MaterialTheme.colorScheme
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp)
            .clearAndSetSemantics { contentDescription = "$flick: ${action.lowercase()}" },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        // The drawing has empty space round it, so this lines it up with the text above.
        Image(remember(move, colors) { moveDrawing(move, colors) }, null, Modifier.offset(x = (-6).dp).size(48.dp))
        FlowRow(
            Modifier.weight(1f).padding(start = 6.dp, top = 6.dp, bottom = 6.dp),
            Arrangement.SpaceBetween,
            maxItemsInEachRow = if (hasLargeText()) 1 else Int.MAX_VALUE,
        ) {
            Text(action, Modifier.padding(end = 12.dp), style = MaterialTheme.typography.titleMedium)
            Text(flick, color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyLarge)
        }
    }
}

/** The round Start button, which opens into a bar with three buttons while sharing. */
@Composable
private fun Control(state: State, app: App, stacked: Boolean) {
    val colors = MaterialTheme.colorScheme
    val away = state.home == null && !state.sending
    val sharing = state.sharing && !away
    val toggle = { app.caster.toggle(byFlick = false) }
    if (stacked && sharing) {
        StackedControl(state, app, toggle)
        return
    }
    val open by animateFloatAsState(if (sharing) 1f else 0f, tween(300, easing = FastOutSlowInEasing), label = "open")
    BoxWithConstraints(Modifier.fillMaxWidth().height(START), Alignment.Center) {
        val quiet = !sharing && (away || state.sending)
        Surface(
            Modifier.size(lerp(START, min(maxWidth, 420.dp), open), lerp(START, 152.dp, open)),
            shape = RoundedCornerShape(percent = 50),
            color = lerp(if (quiet) colors.surfaceContainer else colors.primary, colors.tertiary, open),
            contentColor = when {
                sharing -> colors.onTertiary
                quiet -> colors.onSurfaceVariant
                else -> colors.onPrimary
            },
        ) {
            if (sharing) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    val sides = Modifier.weight(1f).fillMaxHeight().alpha(((open - 0.6f) / 0.4f).coerceIn(0f, 1f))
                    WindowButton(Icons.previous, "Previous", !state.sending, sides.padding(start = 8.dp)) {
                        app.caster.move(forward = false, byFlick = false)
                    }
                    // On the light theme's amber, the page colour would look like a hole.
                    val dark = colors.surface.luminance() < 0.5f
                    Surface(
                        Modifier.size(136.dp).alpha(open),
                        shape = CircleShape,
                        color = if (dark) colors.surface else colors.primary,
                        contentColor = if (dark) colors.tertiary else colors.onPrimary,
                    ) { MainButton(Icons.stop, "Stop", "Stop sharing", state.sending, true, toggle) }
                    WindowButton(Icons.next, "Next", !state.sending, sides.padding(end = 8.dp)) {
                        app.caster.move(forward = true, byFlick = false)
                    }
                }
            } else {
                MainButton(Icons.start, "Start", "Start sharing", state.sending, !away, toggle, colors.primary, 0.dp)
            }
        }
    }
}

private val START = 164.dp

/** Start or Stop, or a ring that turns while the laptop is busy. */
@Composable
private fun MainButton(
    icon: ImageVector,
    label: String,
    description: String,
    waiting: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
    ring: Color = LocalContentColor.current,
    ringInset: Dp = 6.dp,
) = Box(
    Modifier.fillMaxSize().clickable(enabled && !waiting, role = Role.Button, onClick = onClick)
        .semantics { contentDescription = if (waiting) "Wait" else description },
    Alignment.Center,
) {
    if (waiting) {
        CircularProgressIndicator(Modifier.padding(ringInset).fillMaxSize(), ring, 6.dp, trackColor = Color.Transparent)
        Text("Wait", style = MaterialTheme.typography.titleLarge)
    } else {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Icon(icon, null, Modifier.height(if (icon === Icons.start) 39.dp else 36.dp))
            Text(label, style = MaterialTheme.typography.titleLarge)
        }
    }
}

@Composable
private fun WindowButton(icon: ImageVector, which: String, enabled: Boolean, modifier: Modifier, onClick: () -> Unit) =
    Column(
        Modifier.clickable(enabled, role = Role.Button, onClick = onClick).then(modifier)
            .alpha(if (enabled) 1f else 0.5f).semantics { contentDescription = "$which window" },
        Arrangement.Center,
        Alignment.CenterHorizontally,
    ) {
        Icon(icon, null, Modifier.size(36.dp))
        Text(
            "$which\nwindow",
            Modifier.padding(top = 4.dp),
            style = MaterialTheme.typography.labelLarge.copy(lineHeight = 18.sp),
            textAlign = TextAlign.Center,
        )
    }

/** The same three buttons below each other, for large text and narrow screens. */
@Composable
private fun StackedControl(state: State, app: App, toggle: () -> Unit) = Column(
    Modifier.fillMaxWidth(),
    Arrangement.spacedBy(8.dp),
    Alignment.CenterHorizontally,
) {
    val colors = MaterialTheme.colorScheme
    Surface(Modifier.padding(bottom = 8.dp).size(START), CircleShape, colors.tertiary, colors.onTertiary) {
        MainButton(Icons.stop, "Stop", "Stop sharing", state.sending, true, toggle)
    }
    for (forward in listOf(false, true)) {
        Surface(
            { app.caster.move(forward, byFlick = false) },
            Modifier.fillMaxWidth().alpha(if (state.sending) 0.5f else 1f).semantics { role = Role.Button },
            enabled = !state.sending,
            shape = RoundedCornerShape(20.dp),
            color = colors.tertiary,
            contentColor = colors.onTertiary,
        ) {
            Row(
                Modifier.heightIn(min = 72.dp).padding(horizontal = 20.dp, vertical = 12.dp),
                Arrangement.spacedBy(16.dp),
                Alignment.CenterVertically,
            ) {
                Icon(if (forward) Icons.next else Icons.previous, null, Modifier.size(36.dp))
                Text(if (forward) "Next window" else "Previous window", style = MaterialTheme.typography.titleMedium)
            }
        }
    }
}

@Composable
private fun PairingScreen() = BoxWithConstraints(Modifier.fillMaxSize()) {
    val roomy = maxHeight >= 600.dp
    val colors = MaterialTheme.colorScheme
    ScrollingColumn(topPadding = 8.dp) {
        Text("Connect your laptop", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
        Text(
            "Then a flick shows this phone on it.",
            Modifier.padding(top = 2.dp),
            color = colors.onSurfaceVariant,
            style = MaterialTheme.typography.bodyLarge,
        )
        if (roomy) {
            Image(
                remember(colors) { cableDrawing(colors) },
                null,
                Modifier.fillMaxWidth().padding(vertical = 24.dp).height(166.dp),
            )
        } else {
            Spacer(Modifier.height(24.dp))
        }
        Step(1, "Connect this phone to the laptop with a USB cable.")
        Step(2, "On the laptop, open a terminal in the flickCast folder and run this:")
        Surface(
            Modifier.fillMaxWidth().padding(bottom = 18.dp),
            shape = RoundedCornerShape(12.dp),
            color = colors.surfaceContainerLow,
        ) {
            SelectionContainer(Modifier.padding(horizontal = 16.dp, vertical = 14.dp)) {
                Text(
                    "python laptop\\listener.py pair",
                    style = MaterialTheme.typography.bodyMedium.copy(fontFamily = FontFamily.Monospace, fontSize = 13.sp),
                )
            }
        }
        Step(3, "Tap Allow if this phone asks. This screen then changes by itself.")
    }
}

@Composable
private fun Step(number: Int, text: String) = Row(
    Modifier.padding(bottom = if (number == 2) 12.dp else 18.dp),
    Arrangement.spacedBy(14.dp),
) {
    val colors = MaterialTheme.colorScheme
    // The circle grows with the text in it.
    val size = with(LocalDensity.current) { 25.sp.toDp() }
    Surface(Modifier.size(size), CircleShape, colors.secondaryContainer, colors.onSecondaryContainer) {
        Box(contentAlignment = Alignment.Center) { Text("$number", style = MaterialTheme.typography.labelLarge) }
    }
    Text(text, Modifier.padding(top = 2.dp), style = MaterialTheme.typography.bodyLarge)
}
