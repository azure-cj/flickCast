package io.github.azurecj.flickcast

import android.app.ForegroundServiceStartNotAllowedException
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/**
 * Watches for flicks while the screen is on and the phone is on the home Wi-Fi. The sensors are
 * off otherwise, so it needs no wake lock.
 */
class FlickService : Service() {
    private val app get() = application as App
    private val scope = MainScope()
    private var feed: SensorFeed? = null

    private val screen = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) =
            app.state.update { it.copy(screenOn = intent.action == Intent.ACTION_SCREEN_ON) }
    }

    override fun onCreate() {
        super.onCreate()
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL, "Watching for flicks", NotificationManager.IMPORTANCE_LOW)
                .apply { setShowBadge(false) },
        )
        app.note("Service started")
        registerReceiver(
            screen,
            IntentFilter(Intent.ACTION_SCREEN_ON).apply { addAction(Intent.ACTION_SCREEN_OFF) },
            RECEIVER_NOT_EXPORTED,
        )
        app.state.update { it.copy(screenOn = getSystemService(PowerManager::class.java).isInteractive) }
        scope.launch {
            app.state.map { if (it.listening) it.thresholds else null }.distinctUntilChanged().collect(::listen)
        }
        scope.launch {
            app.state.map { it.headline to it.failure }.distinctUntilChanged()
                .collect { manager.notify(ID, notification()) }
        }
    }

    /** Switches the sensors on with these limits, or off. */
    private fun listen(limits: Thresholds?) {
        feed?.stop()
        feed = null
        if (limits == null) return
        val detector = Detector(limits)
        feed = SensorFeed(this) { sample ->
            val flick = detector.feed(sample)
            val reason = detector.lastReason
            detector.lastReason = ""
            if (flick != null) {
                scope.launch { onFlick(flick) }
            } else if (reason.isNotEmpty()) {
                scope.launch { app.addMovement("Not a flick: $reason", false) }
            }
        }
    }

    private fun onFlick(burst: Burst) {
        val text = "Flick: ${burst.peak.show(1)} rad/s, ${burst.angle.show()}° in ${burst.durationMs.show()} ms"
        app.note(text)
        app.addMovement(text, true)
        if (app.state.value.listening) app.caster.toggle(byFlick = true)
    }

    private fun notification(): Notification {
        val state = app.state.value
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(state.headline)
            .setContentText(state.failure)
            .setStyle(state.failure?.let { Notification.BigTextStyle().bigText(it) })
            .setContentIntent(
                PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE),
            )
            .setOngoing(true)
            .build()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        try {
            val notification = notification()
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                startForeground(ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
            } else {
                startForeground(ID, notification)
            }
        } catch (err: ForegroundServiceStartNotAllowedException) {
            app.note("Android did not allow the service to run: ${err.message}")
            stopSelf()
        }
        return START_STICKY
    }

    override fun onDestroy() {
        scope.cancel()
        // An update of the text can arrive after Android has already taken the notification away.
        getSystemService(NotificationManager::class.java).cancel(ID)
        feed?.stop()
        unregisterReceiver(screen)
        app.note("Service stopped")
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private companion object {
        const val CHANNEL = "watching"
        const val ID = 1
    }
}

/** Starts the service again after the phone restarts and after an update of the app. */
class StartReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action !in listOf(Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED)) return
        (context.applicationContext as App).startWatching()
    }
}
