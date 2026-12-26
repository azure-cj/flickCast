package io.github.azurecj.flickcast

import android.provider.Settings
import android.text.format.DateFormat
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.Crossfade
import androidx.compose.animation.animateColorAsState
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInRoot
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
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.min
import androidx.compose.ui.unit.sp
import androidx.compose.ui.unit.toSize
import java.util.Date

/** What the main screen can ask of Android. */
class Requests(
    val notifications: () -> Unit,
    val background: () -> Unit,
    val autoStart: () -> Unit,
    val button: () -> Unit,
    /** Opens a page of the settings, such as Settings.ACTION_WIFI_SETTINGS. */
    val settings: (String) -> Unit,
)

/** Text so large that side by side no longer fits. */
@Composable
fun hasLargeText() = LocalDensity.current.fontScale > 1.5f

@Composable
fun time(at: Long): String = DateFormat.getTimeFormat(LocalContext.current).format(Date(at))

/** The answer that belongs on the screen now, if it is a bad one. */
private val State.error get() = answer?.takeIf { !it.good && !sending && home != null }

@Composable
fun MainScreen(
    state: State,
    app: App,
    requests: Requests,
    opening: Opening,
    onAdjust: () -> Unit,
    onConnection: () -> Unit,
) = Box(Modifier.fillMaxSize()) {
    BoxWithConstraints(Modifier.fillMaxSize().graphicsLayer { alpha = opening.page }) {
        val stacked = hasLargeText() || maxWidth < 360.dp
        if (stacked || maxHeight < 600.dp) {
            ScrollingColumn(topPadding = 8.dp) {
                Status(state, onConnection)
                Spacer(Modifier.height(20.dp))
                Control(state, app, opening, stacked)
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
                        Modifier.graphicsLayer { translationY = (1 - opening.page) * 22.dp.toPx() }.widthIn(max = 600.dp).fillMaxWidth().verticalScroll(rememberScrollState())
                            .heightIn(min = maxHeight).padding(start = 16.dp, top = 8.dp, end = 16.dp),
                    ) {
                        Status(state, onConnection)
                        WifiHelp(state, requests)
                        Setup(state, requests)
                        // Takes the space that is left, which also keeps the flicks at the bottom.
                        Picture(state, Modifier.weight(1f))
                        Flicks(state, app, onAdjust)
                    }
                }
                Surface(
                    Modifier.fillMaxWidth(),
                    shape = SHEET,
                    color = PANEL,
                ) {
                    Box(
                        Modifier
                            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom + WindowInsetsSides.Horizontal))
                            .height(188.dp).padding(horizontal = 16.dp),
                        Alignment.Center,
                    ) { Control(state, app, opening, stacked = false) }
                }
            }
        }
    }
    if (opening.isPlaying) OpeningScreen(opening, colorOfMain(state))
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
    Text(text, modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)

@Composable
private fun Status(state: State, onConnection: () -> Unit) {
    val error = state.error
    val style = MaterialTheme.typography.headlineLarge
    val headline = @Composable { modifier: Modifier, fits: Boolean ->
        Text(
            if (error != null && !state.sharing) "That didn't work" else state.headline,
            modifier.semantics {
                heading()
                liveRegion = LiveRegionMode.Polite
            },
            autoSize = if (fits) TextAutoSize.StepBased(16.sp, style.fontSize, 1.sp) else null,
            maxLines = if (fits) 1 else Int.MAX_VALUE,
            style = style,
        )
    }
    // Moved by its own padding, so that its text lines up with everything else.
    if (hasLargeText()) {
        headline(Modifier, false)
        TextButton(onConnection, Modifier.offset(x = (-12).dp)) { Text("Connection") }
    } else {
        Row(verticalAlignment = Alignment.CenterVertically) {
            headline(Modifier.weight(1f), true)
            TextButton(onConnection, Modifier.offset(x = 12.dp)) { Text("Connection") }
        }
    }
    val line = when {
        state.sending -> "This can take a few seconds."
        state.home == null -> "Join the Wi-Fi your laptop is on."
        error != null -> if (state.sharing) null else "Tried at ${time(error.at)}."
        state.showing == Showing.RING ->
            if (state.enabled) "Flick left or right, then forward to open." else "Tap Next or Previous, then Open."
        state.showing == Showing.CHOSEN -> "${if (state.enabled) "Flick forward" else "Tap Back"} to go back to the ring."
        state.sharing -> state.answer?.text ?: "This phone is on the laptop's screen."
        !state.enabled -> "You can still tap Start."
        else -> "Flick forward or tap Start."
    }
    if (line != null) {
        Text(
            line,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodyLarge,
        )
    }
    if (error != null) ErrorPanel(error, withTitle = state.sharing)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ErrorPanel(error: Event, withTitle: Boolean) = Surface(
    Modifier.padding(top = 14.dp).fillMaxWidth(),
    shape = ROW,
    color = MaterialTheme.colorScheme.errorContainer,
) {
    Row(
        Modifier.padding(start = 18.dp, top = 14.dp, end = 18.dp, bottom = 14.dp),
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
                    Text(
                        time(error.at),
                        color = LocalContentColor.current.copy(alpha = 0.8f),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                }
            }
            Text(error.text, style = MaterialTheme.typography.bodyLarge)
        }
    }
}

@Composable
private fun WifiHelp(state: State, requests: Requests) {
    if (state.home != null || state.sending) return
    FilledTonalButton(
        { requests.settings(Settings.ACTION_WIFI_SETTINGS) },
        Modifier.padding(top = 14.dp).heightIn(min = 48.dp),
        shape = BLOCK,
    ) { Text("Open Wi-Fi settings") }
    Text(
        "Already on it? Then set it up again: tap Connection at the top.",
        Modifier.padding(top = 14.dp),
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        style = MaterialTheme.typography.bodyLarge,
    )
}

@Composable
fun Note(text: String, modifier: Modifier = Modifier) = Text(
    text,
    modifier,
    color = MaterialTheme.colorScheme.onSurfaceVariant,
    style = MaterialTheme.typography.bodyMedium,
)

/** The back arrow and title of every page but the main one. */
@Composable
fun TopBar(title: String, onBack: () -> Unit) = Row(
    // The arrow has empty space round it, so this lines it up with the text below.
    Modifier.heightIn(min = 64.dp).offset(x = (-12).dp),
    Arrangement.spacedBy(4.dp),
    Alignment.CenterVertically,
) {
    IconButton(onBack) { Icon(Icons.back, "Back", Modifier.size(24.dp)) }
    Text(title, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
}

/** What Android still has to allow. Empty once it has. */
@Composable
fun ColumnScope.Setup(state: State, requests: Requests) {
    val open = !state.canRunInBackground || state.suggestAutoStart || state.suggestButton || !state.canNotify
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
                AnimatedVisibility(state.suggestButton) {
                    ActionRow("Home screen button", "Or this phone stops noticing flicks", "Add", onClick = requests.button)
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
    Modifier.fillMaxWidth().clip(ROW),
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
) = Surface(Modifier.fillMaxWidth(), color = PANEL) {
    val texts = @Composable { modifier: Modifier ->
        Column(modifier) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            Note(subtitle)
        }
    }
    val action = @Composable {
        FilledTonalButton(
            onClick,
            Modifier.semantics { contentDescription = description },
            shape = BLOCK,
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
        val scene = when {
            state.home == null && !state.sending -> Scene.NO_WIFI
            state.showing == Showing.RING -> Scene.RING
            state.showing == Showing.CHOSEN -> Scene.CHOSEN
            state.sharing -> Scene.PHONE
            state.sending -> Scene.ASKING
            else -> Scene.EMPTY
        }
        Crossfade(scene, animationSpec = tween(250), label = "picture") {
            Image(remember(it) { sceneDrawing(it) }, null, Modifier.fillMaxWidth().height(height))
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
        Box(
            Modifier.toggleable(state.enabled, role = Role.Switch, onValueChange = app::setEnabled)
                .heightIn(min = 48.dp).semantics { contentDescription = "Flicks" },
            Alignment.Center,
        ) { SwitchDrawing(state.enabled) }
    }
    Column(Modifier.alpha(if (state.enabled) 1f else 0.5f)) {
        val forward = when (state.showing) {
            Showing.RING -> "Open the card"
            Showing.CHOSEN -> "Back to the ring"
            else -> "Start or stop"
        }
        FlickRow(Move.FORWARD, forward, "Flick forward")
        FlickRow(Move.LEFT, "Next ${state.what}", "Flick left")
        FlickRow(Move.RIGHT, "Previous ${state.what}", "Flick right")
    }
    Text(
        when {
            !state.enabled -> "Switch them on to use them."
            state.showing == Showing.RING -> "Forward opens the card in front."
            state.showing == Showing.CHOSEN -> "Left and right work in the ring."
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
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp)
            .clearAndSetSemantics { contentDescription = "$flick: ${action.lowercase()}" },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        // The drawing has empty space round it, so this lines it up with the text above.
        Image(remember(move) { moveDrawing(move) }, null, Modifier.offset(x = (-6).dp).size(48.dp))
        FlowRow(
            Modifier.weight(1f).padding(start = 6.dp, top = 6.dp, bottom = 6.dp),
            Arrangement.SpaceBetween,
            maxItemsInEachRow = if (hasLargeText()) 1 else Int.MAX_VALUE,
        ) {
            Text(action, Modifier.padding(end = 12.dp), style = MaterialTheme.typography.titleMedium)
            Text(flick, color = SOFT, style = MaterialTheme.typography.bodyLarge)
        }
    }
}

/** The Start button. While sharing, a bar with two more buttons opens behind it. */
@Composable
private fun Control(state: State, app: App, opening: Opening, stacked: Boolean) {
    val away = state.home == null && !state.sending
    val sharing = state.sharing && !away
    val toggle = { app.caster.toggle(byFlick = false) }
    val place = Modifier.onGloballyPositioned { opening.button = Rect(it.positionInRoot(), it.size.toSize()) }
    if (stacked) {
        Column(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp), Alignment.CenterHorizontally) {
            MainButton(state, away, sharing, toggle, place)
            if (sharing) {
                Spacer(Modifier.height(8.dp))
                for (forward in listOf(false, true)) WideButton(state, forward) { app.caster.move(forward, byFlick = false) }
            }
        }
        return
    }
    val open by animateFloatAsState(if (sharing) 1f else 0f, tween(350, easing = FastOutSlowInEasing), label = "open")
    BoxWithConstraints(Modifier.fillMaxWidth().height(MAIN.height), Alignment.Center) {
        if (open > 0) {
            Surface(
                Modifier.size(min(maxWidth, 420.dp) * open, 100.dp),
                shape = Lean(22.dp),
                color = RAISED,
            ) {
                Row(Modifier.alpha((open * 1.6f - 0.6f).coerceIn(0f, 1f))) {
                    val side = Modifier.weight(1f).fillMaxHeight()
                    SideButton(Icons.previous, "Previous", state, sharing, side.padding(start = 8.dp)) { app.caster.move(forward = false, byFlick = false) }
                    Spacer(Modifier.width(MAIN.width))
                    SideButton(Icons.next, "Next", state, sharing, side.padding(end = 8.dp)) { app.caster.move(forward = true, byFlick = false) }
                }
            }
        }
        MainButton(state, away, sharing, toggle, place)
    }
}

private val MAIN = DpSize(168.dp, 104.dp)

/** Its colour once nothing is moving. The opening ends in it. */
private fun colorOfMain(state: State) = when {
    state.sending -> OFF
    state.home == null -> RAISED
    state.sharing -> Color.White
    else -> EMBER
}

/** What a flick forward would do now, or a light that runs over it while the laptop is busy. */
@Composable
private fun MainButton(state: State, away: Boolean, sharing: Boolean, onClick: () -> Unit, modifier: Modifier) {
    val color by animateColorAsState(colorOfMain(state), tween(200), label = "main")
    val (icon, label, description) = when {
        !sharing -> Triple(Icons.start, "Start", "Start sharing")
        state.showing == Showing.RING -> Triple(Icons.start, "Open", "Open the card in front")
        state.showing == Showing.CHOSEN -> Triple(Icons.back, "Back", "Back to the ring")
        else -> Triple(Icons.stop, "Stop", "Stop sharing")
    }
    val waiting = state.sending
    Surface(
        modifier.size(MAIN),
        shape = BLOCK,
        color = color,
        contentColor = if (waiting) Color.White else if (away) SOFT else Color.Black,
    ) {
        Box(
            Modifier.fillMaxSize().clickable(!away && !waiting, role = Role.Button, onClick = onClick)
                .semantics { contentDescription = if (waiting) "Wait" else description },
            Alignment.Center,
        ) {
            if (waiting) {
                Sweep(ICE)
                Text("Wait", style = MaterialTheme.typography.headlineSmall)
            } else {
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(2.dp),
                ) {
                    Icon(icon, null, Modifier.size(46.dp, 36.dp))
                    Text(label, Modifier.lowerThanItsFont(36.sp), style = MaterialTheme.typography.headlineSmall)
                }
            }
        }
    }
}

/** For one line of the big lettering. Compose always gives it the height its font asks for, which is a lot. */
private fun Modifier.lowerThanItsFont(height: TextUnit) = layout { text, limits ->
    val line = text.measure(limits)
    val high = height.roundToPx()
    layout(line.width, high) { line.place(0, (high - line.height) / 2) }
}

/** What flicks to the left and right go through. */
private val State.what get() = if (showing == Showing.RING || showing == Showing.CHOSEN) "card" else "window"

@Composable
private fun SideButton(
    icon: ImageVector,
    which: String,
    state: State,
    sharing: Boolean,
    modifier: Modifier,
    onClick: () -> Unit,
) {
    val enabled = sharing && !state.sending && state.canMove
    val what = state.what
    Column(
        modifier.clickable(enabled, role = Role.Button, onClick = onClick)
            .alpha(if (enabled) 1f else 0.5f).semantics { contentDescription = "$which $what" },
        Arrangement.spacedBy(2.dp, Alignment.CenterVertically),
        Alignment.CenterHorizontally,
    ) {
        Icon(icon, null, Modifier.size(34.dp))
        val style = MaterialTheme.typography.labelLarge
        Text(which, Modifier.padding(horizontal = 4.dp), autoSize = TextAutoSize.StepBased(10.sp, style.fontSize), maxLines = 1, style = style)
    }
}

/** The same for large text and narrow screens, where the three don't fit side by side. */
@Composable
private fun WideButton(state: State, forward: Boolean, onClick: () -> Unit) {
    val enabled = !state.sending && state.canMove
    Surface(
        onClick,
        Modifier.fillMaxWidth().alpha(if (enabled) 1f else 0.5f).semantics { role = Role.Button },
        enabled = enabled,
        shape = ROW,
        color = RAISED,
    ) {
        Row(
            Modifier.heightIn(min = 72.dp).padding(horizontal = 20.dp, vertical = 12.dp),
            Arrangement.spacedBy(16.dp),
            Alignment.CenterVertically,
        ) {
            Icon(if (forward) Icons.next else Icons.previous, null, Modifier.size(36.dp))
            Text("${if (forward) "Next" else "Previous"} ${state.what}", style = MaterialTheme.typography.titleMedium)
        }
    }
}
