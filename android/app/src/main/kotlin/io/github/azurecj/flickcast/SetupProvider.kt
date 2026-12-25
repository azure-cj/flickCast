package io.github.azurecj.flickcast

import android.content.ContentProvider
import android.content.ContentValues
import android.database.Cursor
import android.net.Uri
import android.os.Binder
import android.os.ParcelFileDescriptor
import android.os.Process
import org.json.JSONObject
import java.io.FileNotFoundException
import kotlin.concurrent.thread

/**
 * The laptop's way in, over adb:
 *
 *     adb shell content write --uri content://io.github.azurecj.flickcast.setup/pairing   < settings
 *     adb shell content read  --uri content://io.github.azurecj.flickcast.setup/status
 *
 * The manifest asks for a permission that adb has and other apps can't get. The settings travel
 * through a pipe, so the token never shows up in a command line or a shared folder.
 */
class SetupProvider : ContentProvider() {
    private val app get() = context!!.applicationContext as App

    @Volatile
    private var importing: Thread? = null

    @Volatile
    private var problem: String? = null

    override fun onCreate() = true

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        // A preinstalled app could hold the permission too, but only adb may use this.
        if (Binder.getCallingUid() !in listOf(Process.SHELL_UID, Process.ROOT_UID)) throw SecurityException("adb only")
        val what = uri.lastPathSegment
        if (mode.startsWith("w") && what == "pairing") return receive()
        if (mode != "r") throw FileNotFoundException("Can't write to $uri")
        return when (what) {
            "status" -> send { status() }
            "log" -> send { app.readLog() }
            "recordings" -> send { app.recorder.export() }
            "movement" -> send { app.movement.toCsv() }
            else -> throw FileNotFoundException("Nothing at $uri")
        }
    }

    private fun receive(): ParcelFileDescriptor {
        val (input, output) = ParcelFileDescriptor.createReliablePipe()
        importing = thread(name = "pairing") {
            problem = try {
                val text = ParcelFileDescriptor.AutoCloseInputStream(input).use { it.readNBytes(MAX_BYTES) }.decodeToString()
                app.pair(Pairing.fromJson(text))
                null
            } catch (err: Exception) {
                err.message ?: "The settings could not be read."
            }
        }
        return output
    }

    private fun status(): String {
        importing?.join(3_000)
        val state = app.state.value
        return JSONObject()
            .put("paired", state.pairing != null)
            .put("proof", state.pairing?.proof("pairing"))
            .put("problem", problem)
            .put("state", state.headline)
            .toString()
    }

    private fun send(text: () -> String): ParcelFileDescriptor {
        val (input, output) = ParcelFileDescriptor.createReliablePipe()
        thread(name = "setup answer") {
            runCatching { ParcelFileDescriptor.AutoCloseOutputStream(output).use { it.write(text().toByteArray()) } }
        }
        return input
    }

    override fun getType(uri: Uri): String? = null
    override fun query(uri: Uri, columns: Array<String>?, where: String?, args: Array<String>?, order: String?): Cursor? = null
    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun update(uri: Uri, values: ContentValues?, where: String?, args: Array<String>?) = 0
    override fun delete(uri: Uri, where: String?, args: Array<String>?) = 0

    private companion object {
        const val MAX_BYTES = 64 * 1024
    }
}

