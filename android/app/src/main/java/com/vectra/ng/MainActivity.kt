package com.vectra.ng

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.BatteryManager
import android.os.Bundle
import android.os.Looper
import android.util.Size
import android.view.Gravity
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.vectra.ng.streaming.VectraStreamClient
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

class MainActivity : ComponentActivity() {
    private data class StreamConfig(
        val host: String,
        val tcpPort: Int,
        val udpPort: Int,
        val deviceId: String,
    )

    private lateinit var previewView: PreviewView
    private lateinit var hostInput: EditText
    private lateinit var tcpInput: EditText
    private lateinit var udpInput: EditText
    private lateinit var deviceInput: EditText
    private lateinit var statusText: TextView
    private lateinit var statsText: TextView
    private lateinit var streamButton: Button

    @Volatile private var imageCapture: ImageCapture? = null
    private var cameraProvider: ProcessCameraProvider? = null
    private var frontCamera = false
    @Volatile private var streaming = false
    @Volatile private var streamConfig: StreamConfig? = null

    // Camera capture, network I/O, and scheduling are isolated so a slow PC or Wi-Fi
    // connection cannot block CameraX callbacks or create an unbounded frame backlog.
    private val cameraExecutor = Executors.newSingleThreadExecutor()
    private val networkExecutor = Executors.newSingleThreadExecutor()
    private val scheduler: ScheduledExecutorService = Executors.newSingleThreadScheduledExecutor()
    private val frameSendPending = AtomicBoolean(false)

    // These fields are only read/written on networkExecutor.
    private var client: VectraStreamClient? = null
    private var frameCount = 0
    private var lastFpsTimeNs = System.nanoTime()
    private var currentFps = 0.0
    private var retryAfterMs = 0L
    private var reconnectDelayMs = 1000L
    @Volatile private var captureStartedAtNs = 0L

    private val cameraPermission =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) startCamera() else showStatus("Camera permission is required")
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        restoreSettings()
        buildInterface()
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) ==
            PackageManager.PERMISSION_GRANTED
        ) {
            startCamera()
        } else {
            cameraPermission.launch(Manifest.permission.CAMERA)
        }

        scheduler.scheduleAtFixedRate({
            if (streaming) {
                networkExecutor.execute {
                    if (!streaming) return@execute
                    try {
                        client?.sendTelemetry("streaming", currentFps, batteryLevel())
                    } catch (error: Exception) {
                        handleNetworkFailure(error)
                    }
                }
            }
        }, 1, 1, TimeUnit.SECONDS)
    }

    private fun buildInterface() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(12), dp(16), dp(12))
            setBackgroundColor(0xFF101820.toInt())
        }
        root.addView(TextView(this).apply {
            text = "VECTRA CAMERA"
            textSize = 23f
            setTextColor(0xFF54D6C8.toInt())
            gravity = Gravity.CENTER_VERTICAL
        }, matchWrap())
        root.addView(TextView(this).apply {
            text = "PHONE TRACKING CAMERA  •  STREAM CLIENT"
            textSize = 11f
            setTextColor(0xFF9BAAB5.toInt())
        }, matchWrap())

        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            setBackgroundColor(0xFF05090D.toInt())
        }
        root.addView(previewView, LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, dp(230)
        ).apply {
            topMargin = dp(12)
            bottomMargin = dp(10)
        })

        statusText = TextView(this).apply {
            text = "● CAMERA STARTING"
            textSize = 14f
            setTextColor(0xFFFFC857.toInt())
        }
        root.addView(statusText, matchWrap())
        statsText = TextView(this).apply {
            text = "0 FPS  •  Battery --"
            textSize = 12f
            setTextColor(0xFFB8C6CE.toInt())
        }
        root.addView(statsText, matchWrap())

        root.addView(section("CONNECTION"))
        hostInput = field("PC IP address", savedHost)
        tcpInput = field("TCP video port", savedTcp)
        udpInput = field("UDP telemetry port", savedUdp)
        deviceInput = field("Camera / device ID", savedDevice)
        root.addView(hostInput, matchWrap())

        val ports = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        ports.addView(tcpInput, LinearLayout.LayoutParams(0, dp(52), 1f).apply {
            rightMargin = dp(5)
        })
        ports.addView(udpInput, LinearLayout.LayoutParams(0, dp(52), 1f).apply {
            leftMargin = dp(5)
        })
        root.addView(ports, matchWrap())
        root.addView(deviceInput, matchWrap())

        val cameraRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        cameraRow.addView(button("SWITCH CAMERA") {
            frontCamera = !frontCamera
            bindCamera()
        }, LinearLayout.LayoutParams(0, dp(48), 1f).apply { rightMargin = dp(5) })
        cameraRow.addView(button("SAVE SETTINGS") {
            saveSettings()
            showStatus("Settings saved")
        }, LinearLayout.LayoutParams(0, dp(48), 1f).apply { leftMargin = dp(5) })
        root.addView(cameraRow, matchWrap())

        streamButton = button("START STREAM") {
            if (streaming) stopStreaming() else startStreaming()
        }
        root.addView(streamButton, LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, dp(54)
        ).apply { topMargin = dp(8) })

        setContentView(ScrollView(this).apply {
            isFillViewport = true
            addView(root)
        })
    }

    private fun section(label: String) = TextView(this).apply {
        text = label
        textSize = 12f
        setTextColor(0xFF54D6C8.toInt())
        setPadding(0, dp(14), 0, dp(6))
    }

    private fun field(hintText: String, default: String) = EditText(this).apply {
        hint = hintText
        setSingleLine(true)
        setText(default)
        textSize = 14f
        setTextColor(0xFFFFFFFF.toInt())
        setHintTextColor(0xFF83939E.toInt())
        setPadding(dp(10), 0, dp(10), 0)
        setBackgroundColor(0xFF24313B.toInt())
    }

    private fun button(label: String, action: () -> Unit) = Button(this).apply {
        text = label
        textSize = 12f
        setOnClickListener { action() }
    }

    private fun matchWrap() = LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
    )

    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()

    private fun restoreSettings() {
        val prefs = getSharedPreferences("vectra_camera", Context.MODE_PRIVATE)
        savedHost = prefs.getString("host", "192.168.1.100") ?: "192.168.1.100"
        savedTcp = prefs.getInt("tcp", 8765).toString()
        savedUdp = prefs.getInt("udp", 5005).toString()
        savedDevice = prefs.getString("device", "phone_left") ?: "phone_left"
    }

    private var savedHost = "192.168.1.100"
    private var savedTcp = "8765"
    private var savedUdp = "5005"
    private var savedDevice = "phone_left"

    private fun saveSettings() {
        val tcp = tcpInput.text.toString().trim().toIntOrNull()?.takeIf { it in 1..65535 } ?: 8765
        val udp = udpInput.text.toString().trim().toIntOrNull()?.takeIf { it in 1..65535 } ?: 5005
        getSharedPreferences("vectra_camera", Context.MODE_PRIVATE).edit()
            .putString("host", hostInput.text.toString().trim())
            .putInt("tcp", tcp)
            .putInt("udp", udp)
            .putString("device", deviceInput.text.toString().trim())
            .apply()
    }

    private fun startCamera() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            try {
                cameraProvider = future.get()
                bindCamera()
            } catch (error: Exception) {
                showStatus("Camera startup failed: ${error.localizedMessage}")
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun bindCamera() {
        val provider = cameraProvider ?: return
        val selector = if (frontCamera) {
            CameraSelector.DEFAULT_FRONT_CAMERA
        } else {
            CameraSelector.DEFAULT_BACK_CAMERA
        }
        try {
            val preview = Preview.Builder().build().also {
                it.setSurfaceProvider(previewView.surfaceProvider)
            }
            val capture = ImageCapture.Builder()
                .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
                .setTargetResolution(Size(960, 540))
                .setJpegQuality(72)
                .build()
            provider.unbindAll()
            provider.bindToLifecycle(this, selector, preview, capture)
            imageCapture = capture
            showStatus(if (frontCamera) "● FRONT CAMERA READY" else "● REAR CAMERA READY")
        } catch (error: Exception) {
            imageCapture = null
            showStatus("Camera unavailable: ${error.localizedMessage}")
        }
    }

    private fun startStreaming() {
        val host = hostInput.text.toString().trim()
        val device = deviceInput.text.toString().trim()
        val tcp = tcpInput.text.toString().trim().toIntOrNull()
        val udp = udpInput.text.toString().trim().toIntOrNull()
        if (host.isBlank() || device.isBlank() || device.length > 128 ||
            tcp == null || udp == null || tcp !in 1..65535 || udp !in 1..65535
        ) {
            showStatus("Enter a valid PC address, device ID (max 128) and ports")
            return
        }
        if (imageCapture == null) {
            showStatus("Camera is not ready. Grant camera permission and try again.")
            return
        }

        saveSettings()
        streamConfig = StreamConfig(host, tcp, udp, device)
        frameCount = 0
        currentFps = 0.0
        lastFpsTimeNs = System.nanoTime()
        retryAfterMs = 0L
        reconnectDelayMs = 1000L
        streaming = true
        streamButton.text = "STOP STREAM"
        setConnectionFieldsEnabled(false)
        showStatus("● CONNECTING TO $host")

        networkExecutor.execute {
            if (!streaming) return@execute
            try {
                connectIfNeeded(streamConfig ?: return@execute)
            } catch (error: Exception) {
                handleNetworkFailure(error)
            }
        }
        scheduleNextFrame(0)
    }

    private fun scheduleNextFrame(delayMs: Long) {
        if (!streaming) return
        scheduler.schedule({
            if (streaming) captureNextFrame()
        }, delayMs, TimeUnit.MILLISECONDS)
    }

    private fun captureNextFrame() {
        val capture = imageCapture
        if (!streaming) return
        if (capture == null) {
            showStatus("Camera is not ready")
            runOnUiThread { if (streaming) stopStreaming() }
            return
        }
        captureStartedAtNs = System.nanoTime()
        try {
            capture.takePicture(cameraExecutor, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                var jpeg: ByteArray? = null
                var width = 0
                var height = 0
                try {
                    if (streaming) {
                        val buffer = image.planes.firstOrNull()?.buffer
                        if (buffer != null) {
                            val bytes = ByteArray(buffer.remaining())
                            buffer.get(bytes)
                            jpeg = bytes
                            width = image.width
                            height = image.height
                        }
                    }
                } catch (error: Exception) {
                    showStatus("Frame read failed: ${error.localizedMessage}")
                } finally {
                    image.close()
                    scheduleNextFrameAfterCapture()
                }
                if (jpeg != null && streaming) enqueueFrame(jpeg, width, height)
            }

            override fun onError(exception: ImageCaptureException) {
                showStatus("Capture error: ${exception.message}")
                scheduleNextFrameAfterCapture()
            }
            })
        } catch (error: Exception) {
            showStatus("Capture request failed: ${error.localizedMessage}")
            scheduleNextFrameAfterCapture()
        }
    }

    private fun scheduleNextFrameAfterCapture() {
        val elapsedMs = (System.nanoTime() - captureStartedAtNs) / 1_000_000L
        val delayMs = (66L - elapsedMs).coerceAtLeast(0L)
        scheduleNextFrame(delayMs)
    }

    private fun enqueueFrame(jpeg: ByteArray, width: Int, height: Int) {
        // Keep at most one unsent frame. Dropping stale images is better than
        // growing latency indefinitely when Wi-Fi or the PC is slower than capture.
        if (!frameSendPending.compareAndSet(false, true)) return
        networkExecutor.execute {
            try {
                if (!streaming) return@execute
                val config = streamConfig ?: return@execute
                if (System.currentTimeMillis() < retryAfterMs) return@execute

                connectIfNeeded(config)
                client?.sendJpeg(jpeg, width, height)
                frameCount++
                val now = System.nanoTime()
                val elapsed = now - lastFpsTimeNs
                if (elapsed >= 1_000_000_000L) {
                    currentFps = frameCount * 1_000_000_000.0 / elapsed
                    frameCount = 0
                    lastFpsTimeNs = now
                    val battery = batteryLevel()
                    runOnUiThread {
                        statsText.text = String.format(
                            java.util.Locale.US, "%.1f FPS  •  Battery %d%%", currentFps, battery
                        )
                        showStatus("● STREAMING TO ${config.host}")
                    }
                    client?.sendTelemetry("streaming", currentFps, battery)
                }
            } catch (error: Exception) {
                handleNetworkFailure(error)
            } finally {
                frameSendPending.set(false)
            }
        }
    }

    private fun connectIfNeeded(config: StreamConfig) {
        if (client != null) return
        val next = VectraStreamClient(
            host = config.host,
            tcpPort = config.tcpPort,
            udpPort = config.udpPort,
            deviceId = config.deviceId,
        )
        try {
            next.connect()
            next.sendTelemetry("connected", 0.0, batteryLevel())
            client = next
            retryAfterMs = 0L
            reconnectDelayMs = 1000L
        } catch (error: Exception) {
            next.close()
            throw error
        }
    }

    private fun handleNetworkFailure(error: Exception) {
        try {
            client?.close()
        } catch (_: Exception) {
            // Preserve the original connection error.
        }
        client = null
        val now = System.currentTimeMillis()
        retryAfterMs = now + reconnectDelayMs
        reconnectDelayMs = (reconnectDelayMs * 2).coerceAtMost(10_000L)
        showStatus("Connection lost: ${error.localizedMessage}. Retrying...")
    }

    private fun batteryLevel(): Int {
        val manager = getSystemService(BATTERY_SERVICE) as BatteryManager
        return manager.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY).coerceIn(0, 100)
    }

    private fun setConnectionFieldsEnabled(enabled: Boolean) {
        hostInput.isEnabled = enabled
        tcpInput.isEnabled = enabled
        udpInput.isEnabled = enabled
        deviceInput.isEnabled = enabled
    }

    private fun stopStreaming() {
        if (!streaming) return
        streaming = false
        streamConfig = null
        networkExecutor.execute {
            try {
                client?.sendTelemetry("stopped", currentFps, batteryLevel())
            } catch (_: Exception) {
                // The connection may already be gone.
            } finally {
                client?.close()
                client = null
            }
        }
        streamButton.text = "START STREAM"
        setConnectionFieldsEnabled(true)
        showStatus("○ STREAM STOPPED")
    }

    private fun showStatus(message: String) {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            if (::statusText.isInitialized) statusText.text = message
        } else {
            runOnUiThread {
                if (::statusText.isInitialized) statusText.text = message
            }
        }
    }

    override fun onDestroy() {
        if (streaming) {
            stopStreaming()
        } else {
            networkExecutor.execute {
                client?.close()
                client = null
            }
        }
        streaming = false
        scheduler.shutdownNow()
        cameraExecutor.shutdown()
        networkExecutor.shutdown()
        cameraProvider?.unbindAll()
        super.onDestroy()
    }
}
