package io.github.azurecj.flickcast

import android.Manifest.permission.POST_NOTIFICATIONS
import android.annotation.SuppressLint
import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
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

class MainActivity : ComponentActivity() {
    private val app get() = application as App

    private var refusedBefore = false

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
        wifi = { startActivity(Intent(Settings.ACTION_WIFI_SETTINGS)) },
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.RESUMED) { app.caster.follow(every = 5_000) }
        }
        setContent {
            val state by app.state.collectAsStateWithLifecycle()
            FlickCastTheme {
                var adjusting by rememberSaveable { mutableStateOf(false) }
                val recording = state.recording
                when {
                    recording != null -> RecordingScreen(recording, onCancel = app.recorder::cancel)
                    adjusting && state.pairing != null -> AdjustScreen(state, app, onBack = { adjusting = false })
                    else -> MainScreen(state, app, requests, onAdjust = { adjusting = true })
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        app.checkPermissions()
        app.dropOldAnswer()
        app.startWatching()
    }

    override fun onStop() {
        super.onStop()
        // Whatever happens to the phone now is not a flick. Everyday movement can go on.
        if (!isChangingConfigurations && (app.state.value.recording?.total ?: 0) > 0) app.recorder.cancel()
    }

    /** Google Play restricts this request, but the app isn't there and can't work otherwise. */
    @SuppressLint("BatteryLife")
    private fun askForBackground() =
        startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, "package:$packageName".toUri()))
}
