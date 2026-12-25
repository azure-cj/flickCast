package io.github.azurecj.flickcast

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.compose.runtime.getValue
import androidx.core.net.toUri
import androidx.lifecycle.compose.collectAsStateWithLifecycle

class MainActivity : ComponentActivity() {
    private val app get() = application as App

    private val askToNotify = registerForActivityResult(RequestPermission()) { allowed ->
        // After two refusals Android no longer asks, and only the settings page is left.
        if (!allowed) {
            startActivity(
                Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName),
            )
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val state by app.state.collectAsStateWithLifecycle()
            FlickCastTheme {
                val recording = state.recording
                if (recording != null) {
                    RecordingScreen(recording, onCancel = app.recorder::cancel)
                } else {
                    MainScreen(
                        state,
                        app,
                        onAllowNotifications = { askToNotify.launch(Manifest.permission.POST_NOTIFICATIONS) },
                        onAllowBackground = ::askForBackground,
                        onAllowAutoStart = { app.openAutoStart(this) },
                    )
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        app.checkPermissions()
        app.startWatching()
    }

    /** Google Play restricts this request, but the app isn't there and can't work otherwise. */
    @SuppressLint("BatteryLife")
    private fun askForBackground() =
        startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, "package:$packageName".toUri()))
}
