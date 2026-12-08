package com.vectrang.camera

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.ImageFormat
import android.graphics.Rect
import android.graphics.YuvImage
import android.os.Bundle
import android.os.SystemClock
import android.text.InputType
import android.util.Size
import android.view.ViewGroup
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import java.io.ByteArrayOutputStream
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {
    private lateinit var previewView: PreviewView
    private lateinit var statusView: TextView
    private lateinit var hostInput: EditText
    private lateinit var portInput: EditText
    private lateinit var deviceIdInput: EditText
    private lateinit var tokenInput: EditText
    private lateinit var mirrorToggle: CheckBox
    private lateinit var cameraExecutor: ExecutorService
    private lateinit var networkExecutor: ExecutorService

    private var cameraProvider: ProcessCameraProvider? = null
    private var streamClient: AndroidCameraStreamClient? = null
    private var useFrontCamera = false
    private var lastFrameAtMs = 0L
    @Volatile private var mirrorHorizontal = false

    private val cameraPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            beginConnection()
        } else {
            setStatus("Camera permission is required to stream.")
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        cameraExecutor = Executors.newSingleThreadExecutor()
        networkExecutor = Executors.newSingleThreadExecutor()
        buildInterface()
    }

    private fun buildInterface() {
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(16), dp(16), dp(16))
        }

        val scroll = ScrollView(this)
        val form = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }
        val title = TextView(this).apply {
            text = "VECTRA CAMERA"
            textSize = 24f
        }
        form.addView(title)
        form.addView(TextView(this).apply {
            text = "WIRELESS TRACKING CAMERA"
            textSize = 13f
            setTextColor(0xff66c8f2.toInt())
        })
        form.addView(TextView(this).apply {
            text = "Connect to the VECTRA hub on the same Wi-Fi network."
            textSize = 14f
        })

        addSection(form, "CONNECTION")
        hostInput = addField(form, "PC address", "192.168.1.100")
        portInput = addField(form, "TCP port", "8765").apply {
            inputType = InputType.TYPE_CLASS_NUMBER
        }
        deviceIdInput = addField(form, "Device ID", "phone_left")
        tokenInput = addField(form, "Shared token (optional)", "").apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        }

        addSection(form, "LIVE CAMERA PREVIEW")
        previewView = PreviewView(this).apply {
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                dp(360),
            )
            scaleType = PreviewView.ScaleType.FILL_CENTER
        }
        form.addView(previewView)

        addSection(form, "CAMERA OPTIONS")
        val cameraOptions = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
        }
        cameraOptions.addView(Button(this).apply {
            text = "Switch camera"
            setOnClickListener {
                useFrontCamera = !useFrontCamera
                if (streamClient?.isConnected == true) startCamera()
                else {
                    val selected = if (useFrontCamera) "Front camera" else "Back camera"
                    setStatus("$selected selected.")
                }
            }
        }, LinearLayout.LayoutParams(0, dp(48), 1f))
        mirrorToggle = CheckBox(this).apply {
            text = "Mirror image"
            setTextColor(0xffdce6f4.toInt())
            setPadding(dp(8), 0, 0, 0)
        }
        cameraOptions.addView(mirrorToggle, LinearLayout.LayoutParams(0, dp(48), 1f))
        mirrorToggle.setOnCheckedChangeListener { _, checked ->
            mirrorHorizontal = checked
            previewView.scaleX = if (useFrontCamera && checked) -1f else 1f
        }
        form.addView(cameraOptions)

        addSection(form, "STREAM CONTROL")
        val buttons = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
        }
        buttons.addView(Button(this).apply {
            text = "Connect & Stream"
            setOnClickListener { requestCameraAndConnect() }
        }, LinearLayout.LayoutParams(0, dp(52), 1f))
        buttons.addView(Button(this).apply {
            text = "Disconnect"
            setOnClickListener { disconnect() }
        }, LinearLayout.LayoutParams(0, dp(52), 1f))
        form.addView(buttons)

        statusView = TextView(this).apply {
            text = "Ready. Enter your PC's LAN address."
            textSize = 14f
            setPadding(0, dp(12), 0, dp(12))
        }
        form.addView(statusView)
        scroll.addView(form)
        content.addView(
            scroll,
            LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT,
            ),
        )
        setContentView(content)
    }

    private fun addSection(parent: LinearLayout, title: String) {
        parent.addView(TextView(this).apply {
            text = title
            textSize = 12f
            setTextColor(0xff66c8f2.toInt())
            setPadding(0, dp(18), 0, dp(4))
        })
    }

    private fun addField(parent: LinearLayout, label: String, value: String): EditText {
        parent.addView(TextView(this).apply {
            text = label
            textSize = 13f
            setPadding(0, dp(10), 0, dp(3))
        })
        return EditText(this).apply {
            setSingleLine(true)
            setText(value)
            parent.addView(
                this,
                LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    dp(48),
                ),
            )
        }
    }

    private fun requestCameraAndConnect() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA)
            == PackageManager.PERMISSION_GRANTED
        ) {
            beginConnection()
        } else {
            cameraPermission.launch(Manifest.permission.CAMERA)
        }
    }

    private fun beginConnection() {
        val host = hostInput.text.toString().trim()
        val port = portInput.text.toString().toIntOrNull()
        val deviceId = deviceIdInput.text.toString().trim()
        if (host.isBlank() || port == null || port !in 1..65535 || deviceId.isBlank()) {
            setStatus("Enter a valid PC address, port, and device ID.")
            return
        }

        val client = AndroidCameraStreamClient(
            host = host,
            port = port,
            deviceId = deviceId,
            deviceName = deviceId,
            token = tokenInput.text.toString(),
        ) { message ->
            runOnUiThread {
                setStatus("Stream error: " + message)
                stopCamera()
            }
        }
        streamClient?.close()
        streamClient = client
        setStatus("Opening camera preview and connecting to $host:$port ...")
        startCamera()
        networkExecutor.execute {
            try {
                client.connect()
                runOnUiThread {
                    if (streamClient === client) {
                        setStatus("Connected. Streaming camera frames to VECTRA-NG.")
                    } else {
                        client.close()
                    }
                }
            } catch (error: Exception) {
                client.close()
                runOnUiThread {
                    setStatus("Connection failed: " + (error.message ?: "unknown error"))
                }
            }
        }
    }

    private fun startCamera() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            try {
                val provider = future.get()
                cameraProvider = provider

                val preview = Preview.Builder().build().also {
                    it.setSurfaceProvider(previewView.surfaceProvider)
                }
                val analysis = ImageAnalysis.Builder()
                    .setTargetResolution(Size(960, 540))
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()

                analysis.setAnalyzer(cameraExecutor) { image ->
                    try {
                        val client = streamClient
                        if (client?.isConnected == true) {
                            val now = SystemClock.elapsedRealtime()
                            if (now - lastFrameAtMs >= 66L) {
                                lastFrameAtMs = now
                                val jpeg = imageToJpeg(image)
                                if (jpeg != null) {
                                    client.sendFrame(
                                        jpeg,
                                        image.width,
                                        image.height,
                                        image.imageInfo.rotationDegrees,
                                        mirrorHorizontal,
                                    )
                                }
                            }
                        }
                    } catch (error: Exception) {
                        runOnUiThread {
                            setStatus("Camera error: " + (error.message ?: "unknown error"))
                        }
                    } finally {
                        image.close()
                    }
                }

                provider.unbindAll()
                val selector = if (useFrontCamera) {
                    CameraSelector.DEFAULT_FRONT_CAMERA
                } else {
                    CameraSelector.DEFAULT_BACK_CAMERA
                }
                previewView.scaleX = if (useFrontCamera && mirrorToggle.isChecked) -1f else 1f
                provider.bindToLifecycle(
                    this,
                    selector,
                    preview,
                    analysis,
                )
                window.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                setStatus("Streaming camera frames to VECTRA-NG.")
            } catch (error: Exception) {
                setStatus("Could not start camera: " + (error.message ?: "unknown error"))
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun imageToJpeg(image: ImageProxy): ByteArray? {
        val width = image.width
        val height = image.height
        val nv21 = ByteArray(width * height * 3 / 2)
        var outputIndex = 0

        val yPlane = image.planes[0]
        val yBuffer = yPlane.buffer
        val yBase = yBuffer.position()
        for (row in 0 until height) {
            for (column in 0 until width) {
                nv21[outputIndex++] = yBuffer.get(
                    yBase + row * yPlane.rowStride + column * yPlane.pixelStride,
                )
            }
        }

        val uPlane = image.planes[1]
        val vPlane = image.planes[2]
        val uBuffer = uPlane.buffer
        val vBuffer = vPlane.buffer
        val uBase = uBuffer.position()
        val vBase = vBuffer.position()
        for (row in 0 until height / 2) {
            for (column in 0 until width / 2) {
                nv21[outputIndex++] = vBuffer.get(
                    vBase + row * vPlane.rowStride + column * vPlane.pixelStride,
                )
                nv21[outputIndex++] = uBuffer.get(
                    uBase + row * uPlane.rowStride + column * uPlane.pixelStride,
                )
            }
        }

        val output = ByteArrayOutputStream()
        val yuv = YuvImage(nv21, ImageFormat.NV21, width, height, null)
        val success = yuv.compressToJpeg(Rect(0, 0, width, height), 72, output)
        return if (success) output.toByteArray() else null
    }

    private fun stopCamera() {
        cameraProvider?.unbindAll()
        cameraProvider = null
        window.clearFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }

    private fun disconnect() {
        stopCamera()
        streamClient?.close()
        streamClient = null
        setStatus("Disconnected.")
    }

    private fun setStatus(message: String) {
        if (::statusView.isInitialized) {
            statusView.text = message
        }
    }

    private fun dp(value: Int): Int =
        (value * resources.displayMetrics.density).toInt()

    override fun onDestroy() {
        disconnect()
        cameraExecutor.shutdownNow()
        networkExecutor.shutdownNow()
        super.onDestroy()
    }
}
