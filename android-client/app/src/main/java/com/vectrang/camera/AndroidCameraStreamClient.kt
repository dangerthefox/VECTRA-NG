package com.vectrang.camera

import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.io.IOException
import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong

class AndroidCameraStreamClient(
    private val host: String,
    private val port: Int,
    private val deviceId: String,
    private val deviceName: String,
    private val token: String,
    private val onError: (String) -> Unit,
) {
    private data class FramePacket(
        val sequence: Long,
        val width: Int,
        val height: Int,
        val rotationDegrees: Int,
        val mirrorHorizontal: Boolean,
        val jpeg: ByteArray,
    )

    private val running = AtomicBoolean(false)
    private val connected = AtomicBoolean(false)
    private val sequence = AtomicLong(0)
    private val queue = ArrayBlockingQueue<FramePacket>(2)

    @Volatile
    private var socket: Socket? = null

    @Volatile
    private var writerThread: Thread? = null

    val isConnected: Boolean
        get() = connected.get()

    @Throws(IOException::class)
    fun connect() {
        if (connected.get()) return
        val connection = Socket()
        try {
            connection.tcpNoDelay = true
            connection.keepAlive = true
            connection.connect(InetSocketAddress(host, port), 5000)
            connection.soTimeout = 5000

            val hello = JSONObject()
                .put("type", "hello")
                .put("protocol_version", 1)
                .put("device_id", deviceId)
                .put("name", deviceName)
            if (token.isNotBlank()) {
                hello.put("token", token)
            }

            val output = connection.getOutputStream()
            output.write((hello.toString() + "\n").toByteArray(Charsets.UTF_8))
            output.flush()

            val response = readLine(connection)
            if (JSONObject(response).optString("type") != "ready") {
                throw IOException("VECTRA camera hub did not accept the connection.")
            }

            connection.soTimeout = 0
            socket = connection
            connected.set(true)
            running.set(true)
            writerThread = Thread(::writeFrames, "vectra-camera-uplink").apply {
                isDaemon = true
                start()
            }
        } catch (error: Exception) {
            try {
                connection.close()
            } catch (_: Exception) {
                // Ignore cleanup errors while reporting the original failure.
            }
            throw error
        }
    }

    fun sendFrame(
        jpeg: ByteArray,
        width: Int,
        height: Int,
        rotationDegrees: Int,
        mirrorHorizontal: Boolean = false,
    ): Boolean {
        if (!connected.get() || jpeg.isEmpty()) return false
        val packet = FramePacket(
            sequence = sequence.incrementAndGet(),
            width = width,
            height = height,
            rotationDegrees = rotationDegrees,
            mirrorHorizontal = mirrorHorizontal,
            jpeg = jpeg,
        )
        if (queue.offer(packet)) return true
        queue.poll()
        return queue.offer(packet)
    }

    fun close() {
        running.set(false)
        connected.set(false)
        writerThread?.interrupt()
        writerThread = null
        queue.clear()
        try {
            socket?.close()
        } catch (_: Exception) {
            // Socket may already be closed by the writer thread.
        }
        socket = null
    }

    private fun writeFrames() {
        try {
            val activeSocket = socket ?: throw IOException("Camera socket is unavailable.")
            val output = DataOutputStream(activeSocket.getOutputStream())
            while (running.get()) {
                val frame = queue.take()
                val header = JSONObject()
                    .put("sequence", frame.sequence)
                    .put("payload_size", frame.jpeg.size)
                    .put("encoding", "jpeg")
                    .put("width", frame.width)
                    .put("height", frame.height)
                    .put("rotation_degrees", frame.rotationDegrees)
                    .put("mirror_horizontal", frame.mirrorHorizontal)
                    .toString()
                    .toByteArray(Charsets.UTF_8)

                output.writeInt(header.size)
                output.write(header)
                output.write(frame.jpeg)
                output.flush()
            }
        } catch (_: InterruptedException) {
            Thread.currentThread().interrupt()
        } catch (error: Exception) {
            if (running.get()) {
                onError(error.message ?: "Camera stream connection was lost.")
            }
        } finally {
            connected.set(false)
            running.set(false)
            try {
                socket?.close()
            } catch (_: Exception) {
                // Ignore socket cleanup errors.
            }
        }
    }

    private fun readLine(connection: Socket): String {
        val output = ByteArrayOutputStream()
        val input = connection.getInputStream()
        while (output.size() < 4096) {
            val value = input.read()
            if (value < 0) throw IOException("VECTRA camera hub closed the handshake.")
            if (value == 10) return output.toString(Charsets.UTF_8.name())
            output.write(value)
        }
        throw IOException("VECTRA camera hub handshake response was too long.")
    }
}
