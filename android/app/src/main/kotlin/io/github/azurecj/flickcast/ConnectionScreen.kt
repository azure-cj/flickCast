package io.github.azurecj.flickcast

import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleStartEffect

/** How to connect the phone and the laptop, and once they are paired, whether it works. */
@Composable
fun ConnectionScreen(state: State, app: App, requests: Requests, onDone: () -> Unit) {
    if (state.pairing == null) {
        FirstTime(state, requests)
        return
    }
    BackHandler(onBack = onDone)
    val untested = state.check == null && state.home != null
    LaunchedEffect(untested) { if (untested) app.caster.check() }
    // Not on pause: Android's question about USB debugging pauses the app too, and a new test
    // after each No would bring it up again.
    LifecycleStartEffect(app) { onStopOrDispose { app.caster.forgetCheck() } }
    ScrollingColumn(topPadding = 0.dp, Arrangement.spacedBy(26.dp)) {
        TopBar("Connection", onDone)
        Checks(state, app, requests, onDone)
        Column {
            Heading("How to set it up")
            Note(
                "Also for a new laptop or router, or a changed address. If flickCast only stopped on the laptop, step 4 is enough.",
                Modifier.padding(top = 2.dp, bottom = 16.dp),
            )
            Steps(state, requests)
        }
    }
}

@Composable
private fun FirstTime(state: State, requests: Requests) = BoxWithConstraints(Modifier.fillMaxSize()) {
    val roomy = maxHeight >= 600.dp && !hasLargeText()
    val colors = MaterialTheme.colorScheme
    ScrollingColumn(topPadding = 8.dp) {
        Text("Connect your laptop", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
        Text(
            "Then a flick shows this phone on it.",
            Modifier.padding(top = 2.dp, bottom = 24.dp),
            color = colors.onSurfaceVariant,
            style = MaterialTheme.typography.bodyLarge,
        )
        if (roomy) {
            Image(
                remember(colors) { cableDrawing(colors) },
                null,
                Modifier.fillMaxWidth().padding(bottom = 24.dp).height(120.dp),
            )
        }
        Steps(state, requests)
    }
}

private enum class Outcome { WORKS, FAILS, TESTING, UNKNOWN }

@Composable
private fun Checks(state: State, app: App, requests: Requests, onDone: () -> Unit) = Column {
    val here = state.home != null
    val check = state.check.takeIf { here }
    val testing = here && check?.running != false // without one yet, it starts right away
    val answered = !testing && check?.answered == true
    val works = answered && check.problem == null
    ActionGroup {
        CheckRow(
            "Wi-Fi",
            if (here) "On the same Wi-Fi as the laptop" else "Not on the laptop's Wi-Fi",
            if (here) Outcome.WORKS else Outcome.FAILS,
        ) {
            if (!here) SmallButton("Open", "Open Wi-Fi settings") { requests.settings(Settings.ACTION_WIFI_SETTINGS) }
        }
        CheckRow(
            "Laptop",
            when {
                !here -> "Needs the Wi-Fi first"
                testing -> "Asking it"
                answered -> "Answers at ${state.pairing?.laptopIp}"
                check?.waiting == true -> "Waiting for step 4 below. ${check?.problem.orEmpty()}"
                else -> check?.problem.orEmpty()
            },
            when {
                !here -> Outcome.UNKNOWN
                testing -> Outcome.TESTING
                answered -> Outcome.WORKS
                check?.waiting == true -> Outcome.TESTING
                else -> Outcome.FAILS
            },
        )
        CheckRow(
            "Screen sharing",
            when {
                works -> "The laptop can show this phone"
                testing -> "Trying it without showing anything"
                answered && !state.usbDebugging -> "USB debugging is off on this phone. Turn it on in step 2 below."
                answered -> check.problem.orEmpty()
                else -> "Needs the laptop first"
            },
            when {
                works -> Outcome.WORKS
                testing -> Outcome.TESTING
                answered -> Outcome.FAILS
                else -> Outcome.UNKNOWN
            },
        )
    }
    val wide = Modifier.padding(top = 14.dp).fillMaxWidth().heightIn(min = 56.dp)
    if (works) {
        Text(
            when {
                state.showing == Showing.PHONE -> "Everything works. This phone is on the laptop's screen now."
                state.showing == Showing.CHOSEN -> "Everything works. What you chose is open on the laptop now."
                state.sharing -> "Everything works. The ring is open on the laptop now."
                state.enabled -> "Everything works. Flick forward to start."
                else -> "Everything works. Flicks are off, but you can tap Start."
            },
            Modifier.padding(top = 14.dp).semantics { liveRegion = LiveRegionMode.Polite },
            style = MaterialTheme.typography.bodyLarge,
        )
        Button(onDone, wide) { Text("Done", style = MaterialTheme.typography.titleMedium) }
    } else {
        Button(app.caster::check, wide, enabled = here && !testing) {
            Text(if (testing) "Checking" else "Check again", style = MaterialTheme.typography.titleMedium)
        }
    }
    Setup(state, requests)
}

@Composable
private fun CheckRow(title: String, text: String, result: Outcome, action: @Composable () -> Unit = {}) =
    Surface(Modifier.fillMaxWidth(), color = MaterialTheme.colorScheme.surfaceContainerLow) {
        Row(
            Modifier.heightIn(min = 64.dp).padding(start = 16.dp, top = 10.dp, end = 12.dp, bottom = 10.dp),
            Arrangement.spacedBy(14.dp),
            Alignment.CenterVertically,
        ) {
            Row(
                Modifier.weight(1f).semantics(mergeDescendants = true) {
                    if (result == Outcome.FAILS) liveRegion = LiveRegionMode.Polite
                },
                Arrangement.spacedBy(14.dp),
                Alignment.CenterVertically,
            ) {
                ResultIcon(result)
                Column {
                    Text(title, style = MaterialTheme.typography.titleMedium)
                    Note(text)
                }
            }
            action()
        }
    }

@Composable
private fun ResultIcon(result: Outcome) = Box(Modifier.size(24.dp), Alignment.Center) {
    val colors = MaterialTheme.colorScheme
    when (result) {
        Outcome.WORKS -> Icon(Icons.tick, "Works", tint = colors.primary)
        Outcome.FAILS -> Icon(Icons.alert, "Problem", tint = colors.error)
        Outcome.TESTING -> CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.5.dp)
        Outcome.UNKNOWN -> Surface(Modifier.size(8.dp), CircleShape, colors.outline) {}
    }
}

@Composable
private fun SmallButton(text: String, description: String, onClick: () -> Unit) =
    FilledTonalButton(onClick, Modifier.semantics { contentDescription = description }) { Text(text) }

@Composable
private fun Steps(state: State, requests: Requests) = Column(verticalArrangement = Arrangement.spacedBy(18.dp)) {
    Step(1, "Join the Wi-Fi your laptop is on", done = state.onWifi && (state.pairing == null || state.home != null)) {
        if (!state.onWifi) SmallButton("Open Wi-Fi", "Open Wi-Fi settings") { requests.settings(Settings.ACTION_WIFI_SETTINGS) }
    }
    Step(2, "Turn on USB debugging", done = state.usbDebugging) {
        when {
            state.usbDebugging -> {}
            state.developerOptions -> {
                Note("It is in Developer options.")
                SmallButton("Open Developer options", "Open Developer options") {
                    requests.settings(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS)
                }
            }
            else -> {
                Note("First tap Build number seven times. It is in About phone, on some phones under the version.")
                SmallButton("Open About phone", "Open About phone") { requests.settings(Settings.ACTION_DEVICE_INFO_SETTINGS) }
            }
        }
    }
    Step(3, "Plug this phone into the laptop by USB. On the laptop, open a terminal in the flickCast folder and run this:") {
        Command("python laptop\\listener.py pair")
        Note("If this phone asks, tick Always allow, then tap Allow.")
    }
    Step(4, "When that is done, start flickCast on the laptop with this:") {
        Command("powershell -ExecutionPolicy Bypass -File laptop\\install.ps1")
        Note("Windows asks for permission, because only this phone is let through the firewall. Then unplug the cable.")
    }
}

@Composable
private fun Step(number: Int, text: String, done: Boolean = false, content: @Composable () -> Unit) = Row(
    Modifier.fillMaxWidth(),
    Arrangement.spacedBy(14.dp),
) {
    val colors = MaterialTheme.colorScheme
    // The circle grows with the number in it.
    val size = with(LocalDensity.current) { 25.sp.toDp() }
    Surface(
        Modifier.size(size),
        CircleShape,
        if (done) colors.primary else colors.secondaryContainer,
        if (done) colors.onPrimary else colors.onSecondaryContainer,
    ) {
        Box(contentAlignment = Alignment.Center) {
            if (done) Icon(Icons.tick, "Done", Modifier.size(size * 0.6f))
            else Text("$number", style = MaterialTheme.typography.labelLarge)
        }
    }
    Column(Modifier.weight(1f).padding(top = 2.dp), Arrangement.spacedBy(8.dp)) {
        Text(text, style = MaterialTheme.typography.bodyLarge)
        content()
    }
}

@Composable
private fun Command(text: String) = Surface(
    Modifier.fillMaxWidth(),
    shape = RoundedCornerShape(12.dp),
    color = MaterialTheme.colorScheme.surfaceContainerLow,
) {
    Text(
        text,
        Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
        style = MaterialTheme.typography.bodyMedium.copy(fontFamily = FontFamily.Monospace, fontSize = 13.sp),
    )
}
