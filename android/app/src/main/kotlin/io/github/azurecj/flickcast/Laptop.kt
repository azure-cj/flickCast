package io.github.azurecj.flickcast

import org.json.JSONException
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.net.InetSocketAddress
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import javax.net.SocketFactory

/** What "listener.py pair" sends to the phone. */
data class Pairing(
    val token: String,
    val laptopIp: String,
    val phoneIp: String,
    val port: Int,
    /** The router of the network where the laptop first proved itself. */
    val gateway: String? = null,
) {
    fun toJson(): String = JSONObject()
        .put("token", token).put("laptop_ip", laptopIp).put("phone_ip", phoneIp).put("port", port)
        .put("gateway", gateway).toString()

    /** Shows that both sides know the token, without sending it. */
    fun proof(nonce: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(token.toByteArray(), "HmacSHA256"))
        return mac.doFinal("flickcast:$nonce".toByteArray()).toHex()
    }

    /** Without the token, so that it can't end up in a log. */
    override fun toString() = "Pairing($laptopIp:$port, $phoneIp)"

    companion object {
        /** Throws IllegalArgumentException with a message for the user. */
        fun fromJson(text: String): Pairing {
            val json = try {
                JSONObject(text)
            } catch (err: JSONException) {
                throw IllegalArgumentException("The settings from the laptop can't be read.", err)
            }
            val pairing = Pairing(
                token = json.optString("token"),
                laptopIp = json.optString("laptop_ip"),
                phoneIp = json.optString("phone_ip"),
                port = json.optInt("port"),
                gateway = json.optString("gateway").ifEmpty { null },
            )
            require(pairing.token.length >= 16) { "The token from the laptop is too short." }
            for (ip in listOf(pairing.laptopIp, pairing.phoneIp)) {
                requireNotNull(ipv4(ip)) { "The laptop sent something that is not an IP address: '$ip'" }
            }
            require(pairing.port in 1..65535) { "The laptop sent port ${pairing.port}." }
            return pairing
        }
    }
}

/** What the laptop has on its screen for this phone. */
enum class Showing {
    NOTHING,

    /** The ring, to choose from with flicks. */
    RING,

    /** Something that was chosen in the ring, and that a flick forward leads back from. */
    CHOSEN,

    /** This phone, without a ring around it. */
    PHONE,
}

/**
 * [showing] is null when the laptop did not say. [onPhone]: the reason is here, not on the laptop.
 * [aboutPhone]: with the ring open, this one says whether the laptop could show the phone.
 */
data class Reply(
    val ok: Boolean,
    val message: String,
    val showing: Showing? = null,
    val onPhone: Boolean = false,
    val aboutPhone: Boolean = false,
)

/** What the phone can ask of the laptop. Windows are the ones Alt+Tab shows, or the cards of the ring. */
enum class Ask(val method: String, val path: String) {
    TOGGLE("POST", "/toggle"),
    START("POST", "/start"),
    STOP("POST", "/stop"),
    NEXT_WINDOW("POST", "/next"),
    PREVIOUS_WINDOW("POST", "/previous"),
    STATUS("GET", "/status"),

    /** Whether it could show the phone now. */
    CHECK("GET", "/check"),
}

fun ByteArray.toHex() = joinToString("") { "%02x".format(it) }

/** An IPv4 address as a number, or null if the text isn't one. */
fun ipv4(text: String): Int? {
    val parts = text.split(".").map { p -> p.toIntOrNull()?.takeIf { it in 0..255 && p.length <= 3 } }
    if (parts.size != 4 || null in parts) return null
    return parts.fold(0) { all, part -> (all shl 8) or part!! }
}

/** Whether two addresses are on the same local network. */
fun sameSubnet(a: String, b: String, prefixLength: Int): Boolean {
    val first = ipv4(a) ?: return false
    val second = ipv4(b) ?: return false
    return prefixLength in 1..32 && (first xor second) ushr (32 - prefixLength) == 0
}

/**
 * Talks to the listener on the laptop. Plain sockets instead of an HTTP library, because those
 * may quietly send a request again, and a second toggle undoes the first.
 */
class Laptop(
    private val pairing: Pairing,
    private val sockets: SocketFactory,
    private val myAddress: String?,
) {
    /** True once the laptop has shown that it knows the token. Until then it isn't sent. */
    @Volatile
    var trusted = false
        private set

    /** [query] goes behind the path, for what a flick should open. See Wish. */
    fun send(ask: Ask, query: String = ""): Reply = try {
        if (!trusted && !provesItself()) {
            Reply(
                false,
                addressChanged() ?: "The device at ${pairing.laptopIp} did not prove that it is your laptop. If it is, run install.ps1 there again.",
                onPhone = addressChanged() != null,
            )
        } else {
            val answer = request(ask.method, ask.path + query, withToken = true)
            val message = answer.optString("message").ifEmpty { "The laptop gave no reason." }
            Reply(
                answer.optBoolean("ok"),
                if (query.isNotEmpty() && message.startsWith("Unknown address")) TOO_OLD else message,
                showing = when (answer.optString("state")) {
                    "playing" -> when (answer.optString("ring")) {
                        "open" -> Showing.RING
                        "chosen" -> Showing.CHOSEN
                        else -> Showing.PHONE
                    }
                    "stopped" -> Showing.NOTHING
                    else -> null
                },
                aboutPhone = answer.has("phone"),
            )
        }
    } catch (err: IOException) {
        Reply(false, explain(err), onPhone = addressChanged() != null || isBlocked(err))
    } catch (err: JSONException) {
        Reply(false, "The laptop at ${pairing.laptopIp} sent an answer that makes no sense.")
    }

    private fun provesItself(): Boolean {
        val nonce = ByteArray(16).also { SecureRandom().nextBytes(it) }.toHex()
        val answer = request("GET", "/hello?nonce=$nonce", withToken = false)
        trusted = MessageDigest.isEqual(answer.optString("proof").toByteArray(), pairing.proof(nonce).toByteArray())
        return trusted
    }

    private fun request(method: String, path: String, withToken: Boolean): JSONObject {
        sockets.createSocket().use { socket ->
            socket.connect(InetSocketAddress(pairing.laptopIp, pairing.port), CONNECT_MS)
            socket.soTimeout = ANSWER_MS
            val head = buildString {
                append("$method $path HTTP/1.0\r\nHost: ${pairing.laptopIp}\r\nContent-Length: 0\r\n")
                if (withToken) append("Authorization: Bearer ${pairing.token}\r\n")
                append("\r\n")
            }
            socket.getOutputStream().apply { write(head.toByteArray()) }.flush()
            val answer = socket.getInputStream().readSome(MAX_ANSWER).decodeToString()
            return JSONObject(answer.substringAfter("\r\n\r\n"))
        }
    }

    private fun isBlocked(err: IOException) = "EPERM" in err.message.orEmpty()

    private fun explain(err: IOException): String {
        val reason = err.message.orEmpty()
        return addressChanged() ?: when {
            isBlocked(err) -> "A VPN on this phone blocks the way to the laptop. Turn it off, or exclude flickCast in the VPN app."
            "refused" in reason.lowercase() -> "The laptop is on, but flickCast is not running there."
            // Windows doesn't refuse connections, so a listener that isn't running looks the same.
            else -> "No answer from the laptop at ${pairing.laptopIp}. Is it awake, and is flickCast running there?"
        }
    }

    /** The laptop's firewall only lets the paired address in, so it may never see the request. */
    private fun addressChanged(): String? {
        if (myAddress == null || myAddress == pairing.phoneIp) return null
        return "This phone's address changed from ${pairing.phoneIp} to $myAddress. Turn Wi-Fi off and on. If that doesn't help, pair it with the laptop again."
    }

    private fun InputStream.readSome(limit: Int): ByteArray {
        val all = ByteArrayOutputStream()
        val part = ByteArray(4096)
        while (all.size() < limit) {
            val count = read(part)
            if (count < 0) break
            all.write(part, 0, count)
        }
        return all.toByteArray()
    }

    private companion object {
        const val CONNECT_MS = 4_000

        /** The laptop may need a while to reconnect to the phone first. */
        const val ANSWER_MS = 30_000
        const val MAX_ANSWER = 64 * 1024
        const val TOO_OLD =
            "flickCast on the laptop is too old for your choice under What a flick opens. Run git pull there, then install.ps1."
    }
}
