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
 * Android sender for the VECTRA-NG v1 stream protocol.
 *
 * All methods perform blocking network I/O. Call them from a background executor,
 * never from the Android UI thread.
 */
class VectraStreamClient(
    private val host: String,
    private val tcpPort: Int = 8765,
    private val udpPort: Int = 5005,
    private val deviceId: String,
) : Closeable {
    companion object {
        private const val MAX_HEADER_BYTES = 16 * 1024
        private const val MAX_FRAME_BYTES = 32 * 1024 * 1024
    }

    private var socket: Socket? = null
    private var output: DataOutputStream? = null
    private var telemetrySocket: DatagramSocket? = null
    private val address: InetAddress by lazy { InetAddress.getByName(host) }

    init {
        require(host.isNotBlank()) { "Host cannot be blank" }
        require(tcpPort in 1..65535) { "TCP port must be between 1 and 65535" }
        require(udpPort in 1..65535) { "UDP port must be between 1 and 65535" }
        require(deviceId.isNotBlank() && deviceId.length <= 128) {
            "Device ID must contain 1-128 characters"
        }
    }

    @Synchronized
    @Throws(IOException::class)
    fun connect(timeoutMs: Int = 5000) {
        require(timeoutMs > 0) { "Connection timeout must be positive" }
        if (socket?.isConnected == true && socket?.isClosed == false && output != null) return
        closeVideo()

        val next = Socket()
        try {
            next.tcpNoDelay = true
            next.keepAlive = true
            next.connect(InetSocketAddress(address, tcpPort), timeoutMs)
            val nextOutput = DataOutputStream(BufferedOutputStream(next.getOutputStream()))
            if (telemetrySocket == null || telemetrySocket?.isClosed == true) {
                telemetrySocket = DatagramSocket()
            }
            socket = next
            output = nextOutput
        } catch (error: IOException) {
            try { next.close() } catch (_: IOException) { }
            throw error
        }
    }

    @Synchronized
    @Throws(IOException::class)
    fun sendJpeg(jpeg: ByteArray, width: Int, height: Int) {
        require(jpeg.isNotEmpty()) { "JPEG payload cannot be empty" }
        require(jpeg.size <= MAX_FRAME_BYTES) { "JPEG payload exceeds the 32 MiB receiver limit" }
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
            if (header.size > MAX_HEADER_BYTES) throw IOException("Frame header is too large")
            stream.write(byteArrayOf(
                'V'.code.toByte(), 'T'.code.toByte(), 'R'.code.toByte(), 'F'.code.toByte()
            ))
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
        require(state.isNotBlank()) { "Telemetry state cannot be blank" }
        require(fps.isFinite() && fps >= 0.0) { "FPS must be a finite non-negative number" }
        require(batteryPercent == null || batteryPercent in 0..100) {
            "Battery percentage must be between 0 and 100"
        }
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
