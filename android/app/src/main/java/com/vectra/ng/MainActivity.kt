package com.vectra.ng

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.BatteryManager
import android.os.Bundle
import android.view.Gravity
import android.util.Size
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.ScrollView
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

class MainActivity : ComponentActivity() {
    private lateinit var previewView: PreviewView
    private lateinit var hostInput: EditText
    private lateinit var tcpInput: EditText
    private lateinit var udpInput: EditText
    private lateinit var deviceInput: EditText
    private lateinit var statusText: TextView
    private lateinit var statsText: TextView
    private lateinit var streamButton: Button
    private var imageCapture: ImageCapture? = null
    private var cameraProvider: ProcessCameraProvider? = null
    private var frontCamera = false
    private var streaming = false
    private var client: VectraStreamClient? = null
    private var frameCount = 0
    private var lastFpsTime = System.nanoTime()
    private var currentFps = 0.0
    private var reconnectAt = 0L
    private val worker: ScheduledExecutorService = Executors.newSingleThreadScheduledExecutor()
    private val cameraPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) startCamera() else setStatus("Camera permission is required")
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        restoreSettings()
        buildInterface()
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            startCamera()
        } else {
            cameraPermission.launch(Manifest.permission.CAMERA)
        }
        worker.scheduleAtFixedRate({ sendHeartbeat() }, 0, 1, TimeUnit.SECONDS)
    }

    private fun buildInterface() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(12), dp(16), dp(12))
            setBackgroundColor(0xFF101820.toInt())
        }
        val title = TextView(this).apply {
            text = "VECTRA CAMERA"
            textSize = 23f
            setTextColor(0xFF54D6C8.toInt())
            gravity = Gravity.CENTER_VERTICAL
        }
        root.addView(title, matchWrap())
        root.addView(TextView(this).apply {
            text = "PHONE TRACKING CAMERA  •  STREAM CLIENT"
            textSize = 11f
            setTextColor(0xFF9BAAB5.toInt())
        }, matchWrap())

        previewView = PreviewView(this).apply {
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            setBackgroundColor(0xFF05090D.toInt())
        }
        root.addView(previewView, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(230)).apply {
            topMargin = dp(12); bottomMargin = dp(10)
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
        ports.addView(tcpInput, LinearLayout.LayoutParams(0, dp(52), 1f).apply { rightMargin = dp(5) })
        ports.addView(udpInput, LinearLayout.LayoutParams(0, dp(52), 1f).apply { leftMargin = dp(5) })
        root.addView(ports, matchWrap())
        root.addView(deviceInput, matchWrap())

        val cameraRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val switchButton = button("SWITCH CAMERA") { frontCamera = !frontCamera; bindCamera() }
        cameraRow.addView(switchButton, LinearLayout.LayoutParams(0, dp(48), 1f).apply { rightMargin = dp(5) })
        val testButton = button("SAVE SETTINGS") { saveSettings(); setStatus("Settings saved") }
        cameraRow.addView(testButton, LinearLayout.LayoutParams(0, dp(48), 1f).apply { leftMargin = dp(5) })
        root.addView(cameraRow, matchWrap())

        streamButton = button("START STREAM") { if (streaming) stopStreaming() else startStreaming() }
        root.addView(streamButton, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(54)).apply { topMargin = dp(8) })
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

    private fun matchWrap() = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()

    private fun restoreSettings() {
        val prefs = getSharedPreferences("vectra_camera", Context.MODE_PRIVATE)
        // Values are applied after the connection fields are created.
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
        getSharedPreferences("vectra_camera", Context.MODE_PRIVATE).edit()
            .putString("host", hostInput.text.toString().trim())
            .putInt("tcp", tcpInput.text.toString().toIntOrNull() ?: 8765)
            .putInt("udp", udpInput.text.toString().toIntOrNull() ?: 5005)
            .putString("device", deviceInput.text.toString().trim())
            .apply()
    }

    private fun startCamera() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            cameraProvider = future.get()
            bindCamera()
        }, ContextCompat.getMainExecutor(this))
    }

    private fun bindCamera() {
        val provider = cameraProvider ?: return
        val selector = if (frontCamera) CameraSelector.DEFAULT_FRONT_CAMERA else CameraSelector.DEFAULT_BACK_CAMERA
        try {
            val preview = Preview.Builder().build().also { it.setSurfaceProvider(previewView.surfaceProvider) }
            val capture = ImageCapture.Builder()
                .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
                .setTargetResolution(Size(960, 540))
                .setJpegQuality(72)
                .build()
            imageCapture = capture
            provider.unbindAll()
            provider.bindToLifecycle(this, selector, preview, capture)
            setStatus(if (frontCamera) "● FRONT CAMERA READY" else "● REAR CAMERA READY")
        } catch (error: Exception) {
            setStatus("Camera unavailable: ${error.localizedMessage}")
        }
    }

    private fun startStreaming() {
        val host = hostInput.text.toString().trim()
        val device = deviceInput.text.toString().trim()
        val tcp = tcpInput.text.toString().toIntOrNull()
        val udp = udpInput.text.toString().toIntOrNull()
        if (host.isBlank() || device.isBlank() || tcp == null || udp == null || tcp !in 1..65535 || udp !in 1..65535) {
            setStatus("Enter a valid PC address, device ID and ports")
            return
        }
        saveSettings()
        streaming = true
        streamButton.text = "STOP STREAM"
        frameCount = 0
        lastFpsTime = System.nanoTime()
        reconnectAt = 0L
        setStatus("● CONNECTING TO $host")
        worker.execute { connectIfNeeded(host, tcp!!, udp!!, device) }
        scheduleFrame()
    }

    private fun scheduleFrame() {
        if (!streaming) return
        val capture = imageCapture ?: run { setStatus("Camera is not ready"); stopStreaming(); return }
        capture.takePicture(worker, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                try {
                    if (!streaming) return
                    val buffer = image.planes.firstOrNull()?.buffer ?: return
                    val jpeg = ByteArray(buffer.remaining())
                    buffer.get(jpeg)
                    val host = hostInput.text.toString().trim()
                    val device = deviceInput.text.toString().trim()
                    val tcp = tcpInput.text.toString().toIntOrNull() ?: 8765
                    val udp = udpInput.text.toString().toIntOrNull() ?: 5005
                    try {
                        connectIfNeeded(host, tcp, udp, device)
                        client?.sendJpeg(jpeg, image.width, image.height)
                        frameCount++
                        val now = System.nanoTime()
                        if (now - lastFpsTime >= 1_000_000_000L) {
                            currentFps = frameCount * 1_000_000_000.0 / (now - lastFpsTime)
                            frameCount = 0
                            lastFpsTime = now
                            runOnUiThread { statsText.text = String.format("%.1f FPS  •  Battery %d%%", currentFps, batteryLevel()) }
                            client?.sendTelemetry("streaming", currentFps, batteryLevel())
                            runOnUiThread { setStatus("● STREAMING TO $host") }
                        }
                    } catch (error: Exception) {
                        client?.close()
                        client = null
                        val now = System.currentTimeMillis()
                        if (now >= reconnectAt) {
                            reconnectAt = now + 2000
                            runOnUiThread { setStatus("Reconnecting: ${error.localizedMessage}") }
                        }
                    }
                } finally {
                    image.close()
                    if (streaming) worker.schedule({ scheduleFrame() }, 66, TimeUnit.MILLISECONDS)
                }
            }
            override fun onError(exception: ImageCaptureException) {
                runOnUiThread { setStatus("Capture error: ${exception.message}") }
                if (streaming) worker.schedule({ scheduleFrame() }, 150, TimeUnit.MILLISECONDS)
            }
        })
    }

    private fun connectIfNeeded(host: String, tcp: Int, udp: Int, device: String) {
        if (client != null) return
        val next = VectraStreamClient(host, tcp, udp, device)
        next.connect()
        client = next
        next.sendTelemetry("connected", 0.0, batteryLevel())
    }

    private fun sendHeartbeat() {
        if (!streaming) return
        try {
            client?.sendTelemetry("streaming", currentFps, batteryLevel())
        } catch (_: Exception) {
            client?.close()
            client = null
        }
    }

    private fun batteryLevel(): Int {
        val manager = getSystemService(BATTERY_SERVICE) as BatteryManager
        return manager.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY).coerceIn(0, 100)
    }

    private fun stopStreaming() {
        streaming = false
        worker.execute {
            try { client?.sendTelemetry("stopped", currentFps, batteryLevel()) } catch (_: Exception) { }
            client?.close()
            client = null
        }
        streamButton.text = "START STREAM"
        setStatus("○ STREAM STOPPED")
    }

    private fun setStatus(message: String) {
        if (::statusText.isInitialized) statusText.text = message
    }

    override fun onDestroy() {
        streaming = false
        worker.execute { client?.close(); client = null }
        worker.shutdown()
        cameraProvider?.unbindAll()
        super.onDestroy()
    }
}
