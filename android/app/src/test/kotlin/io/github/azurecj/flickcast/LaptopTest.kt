package io.github.azurecj.flickcast

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.util.Collections
import javax.net.SocketFactory
import kotlin.concurrent.thread

class LaptopTest {
    private val server = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    private val pairing = Pairing("test-token-0123456789", "127.0.0.1", "192.0.2.50", server.localPort)
    private val seen: MutableList<String> = Collections.synchronizedList(mutableListOf())

    @After
    fun close() = server.close()

    /** Answers every request like the listener on the laptop does. */
    private fun serve(token: String = pairing.token, answer: String = """{"ok": true, "message": "Now showing on LG TV."}""") {
        thread(isDaemon = true) {
            while (true) {
                val socket = runCatching { server.accept() }.getOrNull() ?: break
                socket.use {
                    val lines = generateSequence(it.getInputStream().bufferedReader()::readLine).takeWhile(String::isNotEmpty).toList()
                    seen += lines.joinToString("\n")
                    val nonce = lines[0].substringAfter("nonce=", "").substringBefore(" ")
                    val body = if (nonce.isEmpty()) answer
                    else """{"ok": true, "proof": "${pairing.copy(token = token).proof(nonce)}"}"""
                    it.getOutputStream().write("HTTP/1.0 200 OK\r\nContent-Length: ${body.length}\r\n\r\n$body".toByteArray())
                }
            }
        }
    }

    private fun laptop(myAddress: String? = pairing.phoneIp) = Laptop(pairing, SocketFactory.getDefault(), myAddress)

    @Test
    fun `proves the laptop once, then toggles`() {
        serve()
        val laptop = laptop()
        repeat(2) { assertEquals(Reply(true, "Now showing on LG TV."), laptop.send(Ask.TOGGLE)) }
        assertTrue(laptop.trusted)
        assertEquals(listOf("GET /hello", "POST /toggle", "POST /toggle"), seen.map { it.substringBefore("?").substringBefore(" HTTP") })
        assertFalse("the first request must not carry the token", pairing.token in seen[0])
        assertTrue("Authorization: Bearer ${pairing.token}" in seen[1])
    }

    @Test
    fun `never sends the token to another device`() {
        serve(token = "some-other-token-123")
        val reply = laptop().send(Ask.TOGGLE)
        assertFalse(reply.ok)
        assertTrue(reply.message, "did not prove" in reply.message)
        assertTrue(seen.none { pairing.token in it })
        assertEquals(1, seen.size)
    }

    @Test
    fun `says what a flick opens only if it is not the usual`() {
        assertEquals("", Wish().query)
        assertEquals("?opens=phone", Wish(ring = false, windows = false).query)
        assertEquals("?windows=no&facts=no", Wish(windows = false, facts = false).query)
        serve(answer = """{"ok": true, "message": "Fine.", "state": "playing"}""")
        laptop().send(Ask.TOGGLE, Wish(ring = false).query)
        assertEquals("POST /toggle?opens=phone", seen.last().substringBefore(" HTTP"))
    }

    @Test
    fun `says so if the laptop does not know the choice yet`() {
        serve(answer = """{"ok": false, "message": "Unknown address. Use /toggle or /stop."}""")
        assertTrue("too old" in laptop().send(Ask.TOGGLE, Wish(windows = false).query).message)
        assertFalse("too old" in laptop().send(Ask.TOGGLE).message)
    }

    @Test
    fun `passes on why the laptop refused`() {
        serve(answer = """{"ok": false, "message": "The TV is not connected."}""")
        assertEquals(Reply(false, "The TV is not connected."), laptop().send(Ask.TOGGLE))
    }

    @Test
    fun `asks for each thing in its own way and reads whether the phone is showing`() {
        serve(answer = """{"ok": true, "message": "Fine.", "state": "playing"}""")
        val laptop = laptop()
        for (ask in Ask.entries) assertEquals(Reply(true, "Fine.", Showing.PHONE), laptop.send(ask))
        assertEquals(
            listOf("POST /toggle", "POST /start", "POST /stop", "POST /next", "POST /previous", "GET /status", "GET /check"),
            seen.drop(1).map { it.substringBefore(" HTTP") },
        )
    }

    @Test
    fun `knows when the laptop stopped showing the phone`() {
        serve(answer = """{"ok": false, "message": "The phone is not showing on the laptop.", "state": "stopped"}""")
        assertEquals(Showing.NOTHING, laptop().send(Ask.NEXT_WINDOW).showing)
    }

    @Test
    fun `knows that the ring is open`() {
        serve(answer = """{"ok": true, "message": "Fine.", "state": "playing", "ring": "open"}""")
        assertEquals(Showing.RING, laptop().send(Ask.TOGGLE).showing)
    }

    @Test
    fun `knows that the phone could not be shown from the ring`() {
        serve(answer = """{"ok": false, "message": "No.", "state": "playing", "ring": "open", "phone": false}""")
        assertEquals(Reply(false, "No.", Showing.RING, aboutPhone = true), laptop().send(Ask.TOGGLE))
    }

    @Test
    fun `knows that something in the ring was chosen`() {
        serve(answer = """{"ok": true, "message": "Fine.", "state": "playing", "ring": "chosen"}""")
        assertEquals(Showing.CHOSEN, laptop().send(Ask.TOGGLE).showing)
    }

    @Test
    fun `explains a laptop without the listener`() {
        server.close()
        val off = laptop().send(Ask.TOGGLE)
        assertTrue(off.message, "flickCast is not running there" in off.message)
        assertFalse("starting it on the laptop helps", off.onPhone)
        val moved = laptop("192.0.2.77").send(Ask.TOGGLE)
        assertTrue(moved.message, "changed from 192.0.2.50 to 192.0.2.77" in moved.message)
        assertTrue("nothing on the laptop helps", moved.onPhone)
    }

    @Test
    fun `explains a VPN that is in the way`() {
        val blocked = object : SocketFactory() {
            override fun createSocket(): Socket =
                throw SocketException("Binding socket to network 101 failed: EPERM (Operation not permitted)")
            override fun createSocket(host: String, port: Int) = createSocket()
            override fun createSocket(host: String, port: Int, from: InetAddress, fromPort: Int) = createSocket()
            override fun createSocket(host: InetAddress, port: Int) = createSocket()
            override fun createSocket(host: InetAddress, port: Int, from: InetAddress, fromPort: Int) = createSocket()
        }
        val reply = Laptop(pairing, blocked, pairing.phoneIp).send(Ask.TOGGLE)
        assertTrue(reply.message, "VPN" in reply.message)
        assertTrue(reply.onPhone)
    }

    @Test
    fun `explains an answer that is not from flickCast`() {
        serve(answer = "<html>")
        assertTrue("makes no sense" in laptop().send(Ask.TOGGLE).message)
    }

    @Test
    fun `the proof matches the one in listener_py`() {
        // tests/test_laptop.py checks the same value.
        assertEquals(PROOF, Pairing("test-token-0123456789", "", "", 1).proof("00ff"))
    }

    @Test
    fun `pairing survives being saved and is checked`() {
        val full = pairing.copy(gateway = "192.0.2.1")
        assertEquals(full, Pairing.fromJson(full.toJson()))
        assertNull(Pairing.fromJson(pairing.toJson()).gateway)
        assertFalse(pairing.token in pairing.toString())
        val bad = listOf(
            "", "{}", pairing.copy(token = "short").toJson(), pairing.copy(laptopIp = "laptop.example").toJson(),
            pairing.copy(phoneIp = "1.2.3").toJson(), pairing.copy(port = 0).toJson(),
        )
        for (text in bad) assertThrows(text, IllegalArgumentException::class.java) { Pairing.fromJson(text) }
    }

    @Test
    fun `knows which addresses share a network`() {
        assertTrue(sameSubnet("192.168.1.20", "192.168.1.10", 24))
        assertFalse(sameSubnet("192.168.1.20", "192.168.2.10", 24))
        assertTrue(sameSubnet("192.168.1.20", "192.168.2.10", 16))
        assertFalse(sameSubnet("192.168.1.20", "not an address", 24))
        assertNull(ipv4("1.2.3.256"))
    }

    private companion object {
        const val PROOF = "4a34f1a7cd315340ac59f69b2d04be45a52c04685e789b6d8f6425cfffd23437"
    }
}
