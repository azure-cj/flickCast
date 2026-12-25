package io.github.azurecj.flickcast

import android.os.SystemClock
import android.os.VibrationAttributes
import android.os.VibrationEffect
import android.os.VibratorManager
import android.widget.Toast
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Turns a flick, or a tap on the button, into one request to the laptop. */
class Caster(private val app: App) {
    private var readyAt = 0L
    private var laptop: Laptop? = null
    private var laptopIs: Pair<Pairing, Home>? = null

    fun toggle(byFlick: Boolean) {
        val now = app.state.value
        val pairing = now.pairing ?: return
        // A tap is deliberate, so only the laptop's shorter cooldown applies to it.
        if (now.sending || byFlick && SystemClock.elapsedRealtime() < readyAt) {
            app.note("Ignored: too soon after the last one")
            if (byFlick) app.addMovement("Ignored: too soon after the last one", false)
            return
        }
        val home = now.home
        if (home == null) {
            finish(Reply(false, "This phone is not on the laptop's Wi-Fi."), byFlick)
            return
        }
        app.state.update { it.copy(sending = true) }
        app.scope.launch {
            val began = SystemClock.elapsedRealtime()
            val laptop = laptopFor(pairing, home)
            val reply = withContext(Dispatchers.IO) { laptop.toggle() }
            app.note("${reply.message} (${((SystemClock.elapsedRealtime() - began) / 1000.0).show(1)} s)")
            if (laptop.trusted && pairing.gateway == null && home.gateway != null) {
                app.savePairing(pairing.copy(gateway = home.gateway))
            }
            readyAt = SystemClock.elapsedRealtime() + COOLDOWN_MS
            finish(reply, byFlick)
        }
    }

    private fun laptopFor(pairing: Pairing, home: Home): Laptop {
        val key = pairing.copy(gateway = null) to home
        if (laptop == null || laptopIs != key) {
            laptop = Laptop(pairing, home.network.socketFactory, home.myAddress)
            laptopIs = key
        }
        return laptop!!
    }

    private fun finish(reply: Reply, byFlick: Boolean) {
        app.state.update {
            it.copy(
                sending = false,
                answer = Event(System.currentTimeMillis(), reply.message, reply.ok),
                failure = reply.message.takeIf { byFlick && !reply.ok },
            )
        }
        buzz(if (reply.ok) 80 else 400)
        // The button shows the answer on the screen it is on. A toast has room for two lines, and
        // the notification has the full text.
        if (byFlick && !reply.ok) Toast.makeText(app, reply.message, Toast.LENGTH_LONG).show()
    }

    fun buzz(milliseconds: Long) {
        app.getSystemService(VibratorManager::class.java).defaultVibrator.vibrate(
            VibrationEffect.createOneShot(milliseconds, VibrationEffect.DEFAULT_AMPLITUDE),
            // Other kinds are dropped in battery saver or silent mode.
            VibrationAttributes.createForUsage(VibrationAttributes.USAGE_ALARM),
        )
    }

    private companion object {
        /** On top of the laptop's own cooldown. */
        const val COOLDOWN_MS = 4_000
    }
}
