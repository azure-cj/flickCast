package io.github.azurecj.flickcast

import android.app.Activity
import android.app.AlarmManager
import android.app.Application
import android.app.ForegroundServiceStartNotAllowedException
import android.app.NotificationManager
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Network
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import android.widget.Toast
import androidx.core.content.edit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

/** The Wi-Fi the laptop is on, while the phone is connected to it. */
data class Home(val network: Network, val myAddress: String, val gateway: String?)

/** Something the detector saw, or what the laptop answered. */
data class Event(val at: Long, val text: String, val good: Boolean)

/**
 * The connection page's test: whether the laptop [answered], and what is wrong, if anything.
 * [waiting]: nothing is, the phone has just been paired and flickCast still has to start there.
 */
data class Check(
    val running: Boolean = false,
    val answered: Boolean = false,
    val problem: String? = null,
    val waiting: Boolean = false,
)

/** Progress of a recording. Cue 0 is the wait before the first one. */
data class Cue(val number: Int, val total: Int, val now: Boolean = false, val secondsLeft: Int = 0)

data class State(
    val pairing: Pairing? = null,
    val enabled: Boolean = true,
    val thresholds: Thresholds = Thresholds(),
    val wish: Wish = Wish(),
    val home: Home? = null,
    /** On any Wi-Fi, the laptop's or not. */
    val onWifi: Boolean = false,
    val check: Check? = null,
    val screenOn: Boolean = true,
    val sending: Boolean = false,
    /** As far as the laptop last said. */
    val showing: Showing = Showing.NOTHING,
    val answer: Event? = null,
    /** Why the latest flick failed, for the notification. A tap shows its answer on the screen. */
    val failure: String? = null,
    val movements: List<Event> = emptyList(),
    val recording: Cue? = null,
    val recordedFlicks: Int = 0,
    val recordedHandlingSeconds: Int = 0,
    val suggestion: Suggestion? = null,
    /** Why the last recording gave no suggestion. */
    val recordingProblem: String? = null,
    val canNotify: Boolean = true,
    val canRunInBackground: Boolean = true,
    /** Some phones have their own list of apps that may start by themselves. */
    val suggestAutoStart: Boolean = false,
    /** They also stop apps that have nothing on the home screen. See HomeButton. */
    val suggestButton: Boolean = false,
    val developerOptions: Boolean = true,
    val usbDebugging: Boolean = true,
) {
    val sharing get() = showing != Showing.NOTHING

    /** Whether there is something to go through with flicks to the left and right. */
    val canMove get() = showing == Showing.RING || showing == Showing.PHONE

    /** Whether the motion sensors should be on. */
    val listening get() = pairing != null && enabled && screenOn && home != null && recording == null

    val headline
        get() = when {
            pairing == null -> "Connect your laptop"
            sending -> "Asking the laptop"
            home == null -> "Waiting for Wi-Fi"
            showing == Showing.RING -> "Choose on the laptop"
            showing == Showing.CHOSEN -> "Open on the laptop"
            sharing -> "Sharing now"
            !enabled -> "Flicks are off"
            else -> "Ready to share"
        }
}

class App : Application() {
    val scope = MainScope()
    val state by lazy { MutableStateFlow(load()) }
    val caster by lazy { Caster(this) }
    val recorder by lazy { Recorder(this) }
    val movement = RecentMovement()

    /** Whether the service runs. */
    var watching = false

    private val prefs by lazy { getSharedPreferences("flickcast", Context.MODE_PRIVATE) }
    private val logFile by lazy { File(filesDir, "flicks.log") }

    override fun onCreate() {
        super.onCreate()
        HomeNetwork(this).watch()
        scope.launch { recorder.refresh() }
    }

    fun pair(pairing: Pairing) {
        savePairing(pairing)
        state.update { it.copy(answer = null, failure = null, check = null) }
        note("Paired with the laptop at ${pairing.laptopIp}")
        startWatching()
    }

    fun savePairing(pairing: Pairing) {
        prefs.edit { putString("pairing", pairing.toJson()) }
        state.update { it.copy(pairing = pairing) }
    }

    fun setEnabled(on: Boolean) {
        prefs.edit { putBoolean("enabled", on) }
        state.update { it.copy(enabled = on) }
        if (on) startWatching() else stopService(Intent(this, FlickService::class.java))
    }

    fun setThresholds(limits: Thresholds) {
        prefs.edit { putString("thresholds", limits.toJson()) }
        state.update { it.copy(thresholds = limits, suggestion = null) }
        note("New settings: ${limits.toJson()}")
    }

    fun setWish(wish: Wish) {
        prefs.edit {
            putBoolean("opens_ring", wish.ring)
            putBoolean("ring_windows", wish.windows)
            putBoolean("ring_facts", wish.facts)
        }
        state.update { it.copy(wish = wish) }
    }

    /** When the app was last on the screen, for its opening. */
    var lastSeen: Long
        get() = prefs.getLong("last_seen", 0)
        set(at) = prefs.edit { putLong("last_seen", at) }

    /** Starts the service if the phone is paired and flicks are switched on. */
    fun startWatching() {
        val now = state.value
        val alarms = getSystemService(AlarmManager::class.java)
        val check = Intent(StartReceiver.CHECK, null, this, StartReceiver::class.java)
            .let { PendingIntent.getBroadcast(this, 0, it, PendingIntent.FLAG_IMMUTABLE) }
        if (now.pairing == null || !now.enabled) {
            alarms.cancel(check)
            return
        }
        // Some phones close the service to free memory and don't let Android start it again. A phone
        // that sleeps isn't woken for this: the alarm then waits until the screen is on.
        alarms.setInexactRepeating(
            AlarmManager.ELAPSED_REALTIME, SystemClock.elapsedRealtime() + CHECK_EVERY_MS, CHECK_EVERY_MS, check,
        )
        try {
            startForegroundService(Intent(this, FlickService::class.java))
        } catch (err: ForegroundServiceStartNotAllowedException) {
            note("Android did not allow a start in the background: ${err.message}")
        }
    }

    /** Starts the service again if the phone has closed it. */
    fun keepWatching() {
        checkScreen()
        if (!watching) startWatching()
    }

    /** A phone that freezes apps could also keep the news from them that the screen went on. */
    fun checkScreen() {
        val on = getSystemService(PowerManager::class.java).isInteractive
        state.update { it.copy(screenOn = on) }
    }

    /** What the user may have changed in the settings. */
    fun checkSettings() = state.update {
        it.copy(
            canNotify = getSystemService(NotificationManager::class.java).areNotificationsEnabled(),
            canRunInBackground = getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName),
            suggestAutoStart = stopsApps && !prefs.getBoolean("auto_start_seen", false),
            suggestButton = stopsApps && widgets.getAppWidgetIds(homeButton).isEmpty(),
            developerOptions = isOn(Settings.Global.DEVELOPMENT_SETTINGS_ENABLED),
            usbDebugging = isOn(Settings.Global.ADB_ENABLED),
        )
    }

    /** Infinix, Tecno and itel phones do. */
    private val stopsApps by lazy {
        packageManager.resolveActivity(AUTO_START, PackageManager.ResolveInfoFlags.of(0)) != null
    }
    private val widgets by lazy { AppWidgetManager.getInstance(this) }
    private val homeButton by lazy { ComponentName(this, HomeButton::class.java) }

    /** Asks to put the button on the home screen. */
    fun addButton() {
        if (widgets.requestPinAppWidget(homeButton, null, null)) return
        val how = "Press and hold an empty place on the home screen, tap Widgets, and add flickCast."
        Toast.makeText(this, how, Toast.LENGTH_LONG).show()
    }

    private fun isOn(setting: String) = Settings.Global.getInt(contentResolver, setting, 0) == 1

    /** Android has no way to tell whether flickCast is allowed in that list, so this asks only once. */
    fun openAutoStart(from: Activity) {
        prefs.edit { putBoolean("auto_start_seen", true) }
        try {
            from.startActivity(AUTO_START)
        } catch (err: Exception) { // missing, or not open to other apps
            note("The auto-start list did not open: ${err.message}")
            packageManager.getLaunchIntentForPackage(AUTO_START.component!!.packageName)?.let(from::startActivity)
            Toast.makeText(this, "In Phone Master, find Auto-start and switch flickCast on.", Toast.LENGTH_LONG).show()
        }
    }

    fun addMovement(text: String, flick: Boolean) = state.update {
        val now = System.currentTimeMillis()
        // One movement can fail as a flick one way and then count as one the other way.
        val before = if (flick) it.movements.dropWhile { last -> !last.good && now - last.at < 1_000 } else it.movements
        it.copy(movements = (listOf(Event(now, text, flick)) + before).take(8))
    }

    /** Yesterday's error should not be today's headline. */
    fun dropOldAnswer() = state.update {
        val age = System.currentTimeMillis() - (it.answer?.at ?: return@update it)
        if (age > 10 * 60_000) it.copy(answer = null, failure = null) else it
    }

    /** Writes a line to the log that "listener.py phone-log" shows. Never pass it the token. */
    fun note(text: String) {
        Log.i("flickCast", text)
        val line = "${LocalDateTime.now().truncatedTo(ChronoUnit.SECONDS)} $text\n"
        scope.launch {
            withContext(logThread) {
                if (logFile.length() > MAX_LOG) logFile.writeText(logFile.readText().takeLast(MAX_LOG / 2))
                logFile.appendText(line)
            }
        }
    }

    fun readLog(): String = if (logFile.exists()) logFile.readText() else ""

    private fun load() = State(
        pairing = prefs.getString("pairing", null)?.let { runCatching { Pairing.fromJson(it) }.getOrNull() },
        enabled = prefs.getBoolean("enabled", true),
        thresholds = prefs.getString("thresholds", null)?.let { runCatching { thresholdsFromJson(it) }.getOrNull() }
            ?: Thresholds(),
        wish = Wish(
            ring = prefs.getBoolean("opens_ring", true),
            windows = prefs.getBoolean("ring_windows", true),
            facts = prefs.getBoolean("ring_facts", true),
        ),
    )

    private companion object {
        const val MAX_LOG = 200_000
        const val CHECK_EVERY_MS = 5 * 60_000L

        /** Infinix, Tecno and itel. */
        val AUTO_START: Intent = Intent()
            .setClassName("com.transsion.phonemaster", "com.cyin.himgr.autostart.AutoStartActivity")
        val logThread = Dispatchers.IO.limitedParallelism(1)
    }
}

fun Thresholds.toJson(): String = JSONObject()
    .put("axis", axis).put("peak_rotation", peakRotation).put("start_rotation", startRotation)
    .put("max_duration_ms", maxDurationMs).put("min_angle", minAngle).put("max_angle", maxAngle)
    .put("axis_share", axisShare).put("min_jolt", minJolt).put("calm_rotation", calmRotation)
    .put("after_ms", afterMs).toString()

fun thresholdsFromJson(text: String) = JSONObject(text).run {
    Thresholds(
        axis = getString("axis"), peakRotation = getDouble("peak_rotation"), startRotation = getDouble("start_rotation"),
        maxDurationMs = getDouble("max_duration_ms"), minAngle = getDouble("min_angle"), maxAngle = getDouble("max_angle"),
        axisShare = getDouble("axis_share"), minJolt = getDouble("min_jolt"), calmRotation = getDouble("calm_rotation"),
        afterMs = getDouble("after_ms"),
    )
}
