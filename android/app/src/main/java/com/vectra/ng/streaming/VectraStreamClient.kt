package com.vectra.ng.streaming

import android.os.SystemClock
import org.json.JSONObject
import java.io.BufferedOutputStream
import java.io.Closeable
import java.io.DataOutputStream
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket

/**
 * Minimal Android sender for the VECTRA-NG v1 stream protocol.
 *
 * Call connect() from a background thread, then sendJpeg() for each captured
 * JPEG image and sendTelemetry() periodically. Never call these methods on
 * Android's main/UI thread.
 */
class VectraStreamClient(
    private val host: String,
    private val tcpPort: Int = 8765,
    private val udpPort: Int = 5005,
    private val deviceId: String,
) : Closeable {
    private var socket: Socket? = null
    private var output: DataOutputStream? = null
    private var telemetrySocket: DatagramSocket? = null
    private val address: InetAddress by lazy { InetAddress.getByName(host) }

    @Synchronized
    @Throws(IOException::class)
    fun connect(timeoutMs: Int = 5000) {
        if (socket?.isConnected == true && socket?.isClosed == false) return
        closeVideo()
        val next = Socket()
        next.tcpNoDelay = true
        next.keepAlive = true
        next.connect(InetSocketAddress(address, tcpPort), timeoutMs)
        socket = next
        output = DataOutputStream(BufferedOutputStream(next.getOutputStream()))
        if (telemetrySocket == null || telemetrySocket?.isClosed == true) {
            telemetrySocket = DatagramSocket()
        }
    }

    @Synchronized
    @Throws(IOException::class)
    fun sendJpeg(jpeg: ByteArray, width: Int, height: Int) {
        require(jpeg.isNotEmpty()) { "JPEG payload cannot be empty" }
        require(width in 1..16384 && height in 1..16384) { "Invalid image dimensions" }
        val stream = output ?: throw IOException("Call connect() before sendJpeg()")
        try {
            val header = JSONObject()
                .put("device_id", deviceId)
                .put("timestamp_ns", SystemClock.elapsedRealtimeNanos())
                .put("width", width)
                .put("height", height)
                .put("encoding", "jpeg")
                .put("payload_size", jpeg.size)
                .toString()
                .toByteArray(Charsets.UTF_8)
            if (header.size > 16 * 1024) throw IOException("Frame header is too large")
            stream.write(byteArrayOf('V'.code.toByte(), 'T'.code.toByte(), 'R'.code.toByte(), 'F'.code.toByte()))
            stream.writeInt(header.size)
            stream.write(header)
            stream.write(jpeg)
            stream.flush()
        } catch (error: IOException) {
            closeVideo()
            throw error
        }
    }

    @Synchronized
    @Throws(IOException::class)
    fun sendTelemetry(state: String, fps: Double, batteryPercent: Int? = null) {
        val udp = telemetrySocket ?: DatagramSocket().also { telemetrySocket = it }
        val message = JSONObject()
            .put("device_id", deviceId)
            .put("state", state)
            .put("fps", fps)
            .put("timestamp_ns", SystemClock.elapsedRealtimeNanos())
        if (batteryPercent != null) message.put("battery", batteryPercent)
        val bytes = message.toString().toByteArray(Charsets.UTF_8)
        udp.send(DatagramPacket(bytes, bytes.size, address, udpPort))
    }

    @Synchronized
    private fun closeVideo() {
        try { output?.close() } catch (_: IOException) { }
        try { socket?.close() } catch (_: IOException) { }
        output = null
        socket = null
    }

    @Synchronized
    override fun close() {
        closeVideo()
        telemetrySocket?.close()
        telemetrySocket = null
    }
}
