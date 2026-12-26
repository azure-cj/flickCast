package io.github.azurecj.flickcast

import android.Manifest.permission.POST_NOTIFICATIONS
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.core.net.toUri
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.launch

private enum class Page { MAIN, ADJUST, CHOICE, CONNECTION }

/** After this long, the whole opening plays again. The same as in the ring. */
private const val LONG_AGO_MS = 30 * 60_000L

class MainActivity : ComponentActivity() {
    private val app get() = application as App

    private var refusedBefore = false
    private var opening by mutableStateOf(Opening(plays = false))

    private val askToNotify = registerForActivityResult(RequestPermission()) { allowed ->
        // After two refusals Android no longer asks, and only the settings page is left.
        if (!allowed && !refusedBefore && !shouldShowRequestPermissionRationale(POST_NOTIFICATIONS)) {
            startActivity(
                Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName),
            )
        }
    }

    private val requests = Requests(
        notifications = {
            refusedBefore = shouldShowRequestPermissionRationale(POST_NOTIFICATIONS)
            askToNotify.launch(POST_NOTIFICATIONS)
        },
        background = ::askForBackground,
        autoStart = { app.openAutoStart(this) },
        button = { app.addButton() },
        settings = ::openSettings,
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val bars = SystemBarStyle.dark(Color.TRANSPARENT)
        enableEdgeToEdge(bars, bars)
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.RESUMED) { app.caster.follow(every = 5_000) }
        }
        setContent {
            val state by app.state.collectAsStateWithLifecycle()
            FlickCastTheme {
                // After the first pairing it stays on the connection page, to see whether it works.
                var page by rememberSaveable { mutableStateOf(if (state.pairing == null) Page.CONNECTION else Page.MAIN) }
                val toMain = { page = Page.MAIN }
                val recording = state.recording
                val onMain = recording == null && page == Page.MAIN
                LaunchedEffect(opening, onMain) { if (onMain) opening.play() else opening.skip() }
                when {
                    recording != null -> RecordingScreen(recording, onCancel = app.recorder::cancel)
                    page == Page.CONNECTION -> ConnectionScreen(state, app, requests, onDone = toMain)
                    page == Page.ADJUST -> AdjustScreen(state, app, onOpens = { page = Page.CHOICE }, onBack = toMain)
                    page == Page.CHOICE -> ChoiceScreen(state.wish, app::setWish, onBack = { page = Page.ADJUST })
                    else -> MainScreen(
                        state, app, requests, opening,
                        onAdjust = { page = Page.ADJUST },
                        onConnection = { page = Page.CONNECTION },
                    )
                }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        // A changed clock counts as a long time too.
        if (System.currentTimeMillis() - app.lastSeen !in 0..LONG_AGO_MS) opening = Opening(plays = true)
    }

    override fun onResume() {
        super.onResume()
        app.checkScreen()
        app.checkSettings()
        app.dropOldAnswer()
        app.startWatching()
    }

    override fun onStop() {
        super.onStop()
        app.lastSeen = System.currentTimeMillis()
        // Whatever happens to the phone now is not a flick. Everyday movement can go on.
        if (!isChangingConfigurations && (app.state.value.recording?.total ?: 0) > 0) app.recorder.cancel()
    }

    private fun openSettings(page: String) {
        try {
            startActivity(Intent(page))
        } catch (err: ActivityNotFoundException) {
            app.note("This phone has no such page: ${err.message}")
            startActivity(Intent(Settings.ACTION_SETTINGS))
        }
    }

    /** Google Play restricts this request, but the app isn't there and can't work otherwise. */
    @SuppressLint("BatteryLife")
    private fun askForBackground() =
        startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, "package:$packageName".toUri()))
}
