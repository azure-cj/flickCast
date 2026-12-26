package io.github.azurecj.flickcast

import android.os.SystemClock
import android.os.VibrationAttributes
import android.os.VibrationEffect
import android.os.VibratorManager
import android.widget.Toast
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

/** Turns flicks and taps into requests to the laptop. */
class Caster(private val app: App) {
    private var readyAt = 0L
    private var laptop: Laptop? = null
    private var laptopIs: Pair<Pairing, Home>? = null
    private val oneByOne = Mutex()

    /** Requests in a row that only asked something and got no answer. */
    private var unanswered = 0
    private var checking: Job? = null

    /** Starts or stops sharing. */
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
        // A button must do what is on it, even if the mirror was closed on the laptop just now.
        val ask = when {
            byFlick || now.showing == Showing.RING || now.showing == Showing.CHOSEN -> Ask.TOGGLE
            now.sharing -> Ask.STOP
            else -> Ask.START
        }
        app.state.update { it.copy(sending = true) }
        app.scope.launch {
            val began = SystemClock.elapsedRealtime()
            // Someone may have used the laptop's keyboard since, and then "Open" would mean something else.
            if (ask == Ask.TOGGLE && !byFlick) {
                val asked = send(Ask.STATUS, pairing, home)
                if (asked.showing != now.showing) {
                    app.state.update { it.copy(sending = false, showing = asked.showing ?: Showing.NOTHING) }
                    if (asked.showing == null) finish(asked, byFlick = false)
                    return@launch
                }
            }
            val reply = send(ask, pairing, home)
            app.note("${reply.message} (${((SystemClock.elapsedRealtime() - began) / 1000.0).show(1)} s)")
            val choosing = reply.showing == Showing.RING || reply.showing == Showing.CHOSEN
            readyAt = SystemClock.elapsedRealtime() + if (choosing) CHOOSING_MS else COOLDOWN_MS
            app.state.update {
                // On the connection page this tells more than the test did. Stopping tells nothing, and
                // the ring opens even if the laptop can't show the phone.
                val tells = it.check?.running == false &&
                    if (choosing) reply.aboutPhone else !reply.ok || reply.showing == Showing.PHONE
                it.copy(sending = false, check = if (tells) reply.toCheck(pairing) else it.check)
            }
            finish(reply, byFlick)
        }
    }

    /** Moves through the laptop's windows. */
    fun move(forward: Boolean, byFlick: Boolean) {
        val now = app.state.value
        if (now.sending || !now.canMove) return
        val pairing = now.pairing ?: return
        val home = now.home ?: return
        app.scope.launch {
            val reply = oneByOne.withLock {
                // An earlier one in the queue may have found out that the laptop is gone.
                if (!app.state.value.canMove) return@launch
                exchange(if (forward) Ask.NEXT_WINDOW else Ask.PREVIOUS_WINDOW, pairing, home)
            }
            app.note(reply.message)
            if (!reply.ok) {
                finish(reply, byFlick)
                return@launch
            }
            app.state.update { if (it.answer?.good == false) it.copy(answer = null, failure = null) else it }
            buzz(30)
        }
    }

    /** Tests the connection for its page, without showing anything. */
    fun check() {
        val now = app.state.value
        val pairing = now.pairing ?: return
        val home = now.home ?: return
        checking?.cancel()
        app.state.update { it.copy(check = Check(running = true)) }
        checking = app.scope.launch {
            val reply = send(Ask.CHECK, pairing, home)
            app.note("Connection check: ${reply.message}")
            app.state.update { it.copy(check = reply.toCheck(pairing)) }
        }
    }

    private fun Reply.toCheck(pairing: Pairing) = Check(
        answered = showing != null,
        problem = message.takeIf { !ok },
        // The router is saved when the laptop first answers after pairing.
        waiting = pairing.gateway == null && showing == null && !onPhone,
    )

    fun forgetCheck() {
        checking?.cancel()
        app.state.update { it.copy(check = null) }
    }

    /**
     * Keeps State.showing right until it is cancelled, asking every so many milliseconds. The
     * laptop doesn't tell the phone when the mirror is closed there.
     */
    suspend fun follow(every: Long) = app.state.map { it.home }.distinctUntilChanged().collectLatest {
        sync()
        while (true) {
            delay(every)
            if (!app.state.value.sharing && !checkGotNoAnswer()) continue
            val reply = sync()
            // The connection page notices by itself when flickCast starts on the laptop.
            if (reply?.showing != null && checkGotNoAnswer()) check()
        }
    }

    private fun checkGotNoAnswer() = app.state.value.check?.let { !it.running && !it.answered } == true

    private suspend fun sync(): Reply? {
        val now = app.state.value
        val pairing = now.pairing ?: return null
        val home = now.home ?: return null
        // Never more than one ahead of a flick: each takes seconds when the laptop doesn't answer.
        return if (oneByOne.isLocked) null else send(Ask.STATUS, pairing, home)
    }

    private suspend fun send(ask: Ask, pairing: Pairing, home: Home) =
        oneByOne.withLock { exchange(ask, pairing, home) }

    private suspend fun exchange(ask: Ask, pairing: Pairing, home: Home): Reply {
        val laptop = laptopFor(pairing, home)
        val query = if (ask == Ask.TOGGLE || ask == Ask.START) app.state.value.wish.query else ""
        val reply = withContext(Dispatchers.IO) { laptop.send(ask, query) }
        if (laptop.trusted && pairing.gateway == null && home.gateway != null) {
            app.savePairing(pairing.copy(gateway = home.gateway))
        }
        // No answer means that the laptop is gone, and the mirror with it. But a single request
        // can also get lost, and those that only ask are sent without anyone having flicked.
        unanswered = if (reply.showing == null && ask.method == "GET") unanswered + 1 else 0
        if (unanswered == 1) return reply
        val showing = reply.showing ?: Showing.NOTHING
        app.state.update {
            // What the laptop said before is no longer true then.
            if (it.showing == showing) it else it.copy(showing = showing, answer = null, failure = null)
        }
        return reply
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
        /** Between starting and stopping, counted from the laptop's answer. */
        const val COOLDOWN_MS = 2_500

        /** The same while choosing in the ring, where one flick soon follows another. */
        const val CHOOSING_MS = 900
    }
}
