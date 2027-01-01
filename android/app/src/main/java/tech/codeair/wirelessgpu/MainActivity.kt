package tech.codeair.wirelessgpu

import android.app.Activity
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.text.InputType
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.TextView
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

class MainActivity : Activity() {

    private val bg = Color.parseColor("#1b1b1b")
    private val surface = Color.parseColor("#262626")
    private val textColor = Color.parseColor("#ffffff")
    private val secondary = Color.parseColor("#9e9e9e")
    private val border = Color.parseColor("#1AFFFFFF")
    private val accent = Color.parseColor("#6d9cfe")

    private lateinit var addressInput: EditText
    private lateinit var pairInput: EditText
    private lateinit var connectButton: Button
    private lateinit var phoneButton: Button
    private lateinit var pcButton: Button
    private lateinit var wirelessChip: Button
    private lateinit var cableChip: Button
    private lateinit var statusText: TextView
    private lateinit var statsText: TextView
    private lateinit var frameView: FrameView
    private lateinit var zoomSlider: SeekBar

    @Volatile private var yaw = 0.6
    @Volatile private var pitch = 0.35
    @Volatile private var zoom = 1.0
    @Volatile private var pcMode = true
    @Volatile private var cableMode = false

    private val running = AtomicBoolean(false)
    private var worker: Thread? = null
    private val mainHandler = Handler(Looper.getMainLooper())

    private var frameCountWindow = 0
    private var windowStartMs = SystemClock.elapsedRealtime()
    @Volatile private var fpsValue = 0.0
    @Volatile private var lagMs = 0L
    @Volatile private var renderMs = 0.0
    private var startSeconds = SystemClock.elapsedRealtime() / 1000.0

    private fun dp(value: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value.toFloat(), resources.displayMetrics).toInt()

    private fun rounded(fill: Int, radiusDp: Int = 12, stroke: Int = border): GradientDrawable {
        return GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dp(radiusDp).toFloat()
            setColor(fill)
            setStroke(dp(1), stroke)
        }
    }

    private fun label(text: String, sizeSp: Float = 13f, color: Int = secondary, bold: Boolean = false): TextView {
        return TextView(this).apply {
            this.text = text
            setTextColor(color)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
            gravity = Gravity.CENTER_VERTICAL
            typeface = if (bold) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
            includeFontPadding = false
        }
    }

    private fun makeButton(text: String, heightDp: Int = 48): Button {
        return Button(this).apply {
            this.text = text
            setTextColor(textColor)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
            gravity = Gravity.CENTER
            typeface = Typeface.DEFAULT_BOLD
            isAllCaps = false
            includeFontPadding = false
            minHeight = 0
            minimumHeight = 0
            setPadding(dp(8), 0, dp(8), 0)
            background = rounded(surface)
            layoutParams = LinearLayout.LayoutParams(0, dp(heightDp), 1f)
        }
    }

    private fun makeInput(hint: String, inputType: Int): EditText {
        return EditText(this).apply {
            this.hint = hint
            setHintTextColor(secondary)
            setTextColor(textColor)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
            gravity = Gravity.CENTER_VERTICAL
            this.inputType = inputType
            isSingleLine = true
            includeFontPadding = false
            setPadding(dp(12), 0, dp(12), 0)
            background = rounded(surface)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(40))
        }
    }

    private fun card(): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(12), dp(12), dp(12), dp(12))
            background = rounded(surface)
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(12) }
        }
    }

    private fun row(): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
        }
    }

    private fun spacer(widthDp: Int): View {
        return View(this).apply {
            layoutParams = LinearLayout.LayoutParams(dp(widthDp), dp(1))
        }
    }

    private fun verticalSpacer(heightDp: Int): View {
        return View(this).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(heightDp))
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = bg
        window.navigationBarColor = bg

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(16), dp(16), dp(16))
            setBackgroundColor(bg)
        }

        val title = label("Wireless GPU", 24f, textColor, true)
        root.addView(title)
        root.addView(verticalSpacer(4))
        root.addView(label("PC graphics phone par, cable ya wireless", 13f, secondary))
        root.addView(verticalSpacer(16))

        // Connection card
        val connCard = card()
        connCard.addView(label("PC address", 13f, secondary, true))
        connCard.addView(verticalSpacer(6))
        addressInput = makeInput("192.168.1.10:8765", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI)
        addressInput.setText("192.168.1.10:8765")
        connCard.addView(addressInput)
        connCard.addView(verticalSpacer(10))
        connCard.addView(label("Pair code", 13f, secondary, true))
        connCard.addView(verticalSpacer(6))
        pairInput = makeInput("6 digit code", InputType.TYPE_CLASS_NUMBER)
        connCard.addView(pairInput)
        connCard.addView(verticalSpacer(12))

        val chipRow = row()
        wirelessChip = makeButton("Wireless", 32)
        cableChip = makeButton("Cable", 32)
        chipRow.addView(wirelessChip)
        chipRow.addView(spacer(8))
        chipRow.addView(cableChip)
        connCard.addView(chipRow)
        connCard.addView(verticalSpacer(12))

        connectButton = makeButton("Connect", 48)
        connectButton.layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, dp(48)
        )
        connCard.addView(connectButton)
        connCard.addView(verticalSpacer(8))
        statusText = label("Ready", 13f, secondary)
        statusText.gravity = Gravity.CENTER
        connCard.addView(statusText)
        root.addView(connCard)

        // Graphics card
        val gpuCard = card()
        gpuCard.addView(label("Graphics", 13f, secondary, true))
        gpuCard.addView(verticalSpacer(8))
        val gpuRow = row()
        phoneButton = makeButton("Phone GPU", 48)
        pcButton = makeButton("PC GPU", 48)
        gpuRow.addView(phoneButton)
        gpuRow.addView(spacer(8))
        gpuRow.addView(pcButton)
        gpuCard.addView(gpuRow)
        root.addView(gpuCard)

        // Frame card
        val frameCard = card()
        frameView = FrameView(this)
        frameView.layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, dp(320)
        )
        frameCard.addView(frameView)
        frameCard.addView(verticalSpacer(10))
        frameCard.addView(label("Zoom", 13f, secondary, true))
        zoomSlider = SeekBar(this).apply {
            max = 300
            progress = 100
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(36)
            )
        }
        frameCard.addView(zoomSlider)
        frameCard.addView(verticalSpacer(6))
        statsText = label("FPS 0   Lag 0 ms   Render 0 ms", 15f, textColor, true)
        statsText.gravity = Gravity.CENTER
        frameCard.addView(statsText)
        root.addView(frameCard)

        root.addView(label("Drag ghumao, pinch zoom karo", 12f, secondary).apply {
            gravity = Gravity.CENTER
        })

        val scroll = ScrollView(this).apply {
            setBackgroundColor(bg)
            isFillViewport = true
            addView(root)
        }
        setContentView(scroll)

        wirelessChip.setOnClickListener { setCable(false) }
        cableChip.setOnClickListener { setCable(true) }
        phoneButton.setOnClickListener { setPcMode(false) }
        pcButton.setOnClickListener { setPcMode(true) }
        connectButton.setOnClickListener {
            if (running.get()) stopLoop("Stopped") else startLoop()
        }
        zoomSlider.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                if (fromUser) {
                    zoom = max(0.3, progress / 100.0)
                    frameView.invalidate()
                }
            }
            override fun onStartTrackingTouch(seekBar: SeekBar?) {}
            override fun onStopTrackingTouch(seekBar: SeekBar?) {}
        })

        setCable(false)
        setPcMode(true)
        updateStats()
    }

    private fun styleToggle(button: Button, selected: Boolean) {
        button.background = if (selected) rounded(accent, 12, accent) else rounded(surface)
        button.setTextColor(if (selected) Color.WHITE else textColor)
    }

    private fun setCable(cable: Boolean) {
        cableMode = cable
        styleToggle(wirelessChip, !cable)
        styleToggle(cableChip, cable)
        if (cable) {
            addressInput.setText("127.0.0.1:8765")
            addressInput.isEnabled = false
            addressInput.alpha = 0.7f
        } else {
            addressInput.isEnabled = true
            addressInput.alpha = 1f
            if (addressInput.text.toString() == "127.0.0.1:8765") {
                addressInput.setText("192.168.1.10:8765")
            }
        }
    }

    private fun setPcMode(pc: Boolean) {
        val wasRunning = running.get()
        if (wasRunning) stopLoop("Ready")
        pcMode = pc
        styleToggle(phoneButton, !pc)
        styleToggle(pcButton, pc)
        frameView.pcMode = pc
        if (!pc) {
            frameView.bitmap = null
        }
        frameView.yaw = yaw
        frameView.pitch = pitch
        frameView.zoom = zoom
        frameView.invalidate()
        statusText.text = if (pc) "PC GPU ready" else "Phone GPU ready"
        if (wasRunning) startLoop()
    }

    private fun baseUrl(): String {
        var raw = addressInput.text.toString().trim()
        if (raw.startsWith("http://")) raw = raw.removePrefix("http://")
        if (raw.startsWith("https://")) raw = raw.removePrefix("https://")
        raw = raw.trimEnd('/')
        if (!raw.contains(":")) raw = "$raw:8765"
        return "http://$raw"
    }

    private fun startLoop() {
        if (running.get()) return
        running.set(true)
        startSeconds = SystemClock.elapsedRealtime() / 1000.0
        frameCountWindow = 0
        windowStartMs = SystemClock.elapsedRealtime()
        fpsValue = 0.0
        lagMs = 0
        renderMs = 0.0
        connectButton.text = "Stop"
        statusText.text = "Connecting"
        val base = baseUrl()
        val code = pairInput.text.toString().trim()
        val usePc = pcMode
        worker = Thread {
            if (usePc) {
                val health = fetchHealth(base)
                if (health != null) {
                    postStatus(health)
                }
                pcFrameLoop(base, code)
            } else {
                postStatus("Phone GPU chal raha hai")
                phoneFrameLoop()
            }
        }.apply {
            isDaemon = true
            start()
        }
    }

    private fun stopLoop(message: String) {
        running.set(false)
        worker?.interrupt()
        worker = null
        connectButton.text = "Connect"
        statusText.text = message
    }

    private fun postStatus(message: String) {
        mainHandler.post { statusText.text = message }
    }

    private fun fetchHealth(base: String): String? {
        return try {
            val conn = (URL("$base/health").openConnection() as HttpURLConnection).apply {
                connectTimeout = 3000
                readTimeout = 3000
                requestMethod = "GET"
            }
            val code = conn.responseCode
            val body = BufferedReader(InputStreamReader(
                if (code in 200..299) conn.inputStream else conn.errorStream
            )).readText()
            conn.disconnect()
            if (code == 200) {
                val gpu = extractJsonString(body, "gpu") ?: "PC"
                "PC mila: $gpu"
            } else {
                "Health jawab $code"
            }
        } catch (e: Exception) {
            "PC nahi mila, address check karo"
        }
    }

    private fun extractJsonString(json: String, key: String): String? {
        val pattern = "\"$key\"\\s*:\\s*\"([^\"]*)\"".toRegex()
        return pattern.find(json)?.groupValues?.get(1)
    }

    private fun onFrameShown(lag: Long, render: Double) {
        lagMs = lag
        renderMs = render
        frameCountWindow++
        val now = SystemClock.elapsedRealtime()
        val elapsed = now - windowStartMs
        if (elapsed >= 500) {
            fpsValue = frameCountWindow * 1000.0 / elapsed.toDouble()
            frameCountWindow = 0
            windowStartMs = now
            mainHandler.post { updateStats() }
        }
    }

    private fun updateStats() {
        statsText.text = String.format(
            Locale.US,
            "FPS %.0f   Lag %d ms   Render %.0f ms",
            fpsValue, lagMs, renderMs
        )
    }

    private fun pcFrameLoop(base: String, code: String) {
        while (running.get()) {
            val requestStart = SystemClock.elapsedRealtime()
            var conn: HttpURLConnection? = null
            try {
                val t = SystemClock.elapsedRealtime() / 1000.0 - startSeconds
                val url = String.format(
                    Locale.US,
                    "%s/frame?yaw=%.5f&pitch=%.5f&zoom=%.3f&w=720&t=%.3f",
                    base, yaw, pitch, zoom, t
                )
                conn = (URL(url).openConnection() as HttpURLConnection).apply {
                    connectTimeout = 3000
                    readTimeout = 5000
                    requestMethod = "GET"
                    setRequestProperty("X-Pair-Code", code)
                    useCaches = false
                }
                val responseCode = conn.responseCode
                if (responseCode == 403) {
                    postStatus("Pair code galat hai")
                    mainHandler.post { stopLoop("Pair code galat hai") }
                    break
                }
                if (responseCode != 200) {
                    postStatus("Frame jawab $responseCode")
                    Thread.sleep(300)
                    continue
                }
                val renderHeader = conn.getHeaderField("X-Render-Ms")?.toDoubleOrNull() ?: 0.0
                val bytes = conn.inputStream.readBytes()
                val bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                if (bitmap != null) {
                    mainHandler.post {
                        frameView.bitmap = bitmap
                        frameView.pcMode = true
                        frameView.invalidate()
                        val lag = SystemClock.elapsedRealtime() - requestStart
                        onFrameShown(lag, renderHeader)
                    }
                }
            } catch (e: InterruptedException) {
                break
            } catch (e: Exception) {
                if (!running.get()) break
                postStatus("Connection toota, phir try")
                try { Thread.sleep(400) } catch (_: InterruptedException) { break }
            } finally {
                conn?.disconnect()
            }
            // Protocol: ek frame aate hi agla, beech me intezaar nahi.
        }
        mainHandler.post {
            if (!running.get()) {
                connectButton.text = "Connect"
            }
        }
    }

    private fun phoneFrameLoop() {
        while (running.get()) {
            val frameStart = SystemClock.elapsedRealtime()
            mainHandler.post {
                frameView.pcMode = false
                frameView.yaw = yaw
                frameView.pitch = pitch
                frameView.zoom = zoom
                frameView.invalidate()
                val render = (SystemClock.elapsedRealtime() - frameStart).toDouble()
                onFrameShown(render.toLong(), render)
            }
            try {
                Thread.sleep(16)
            } catch (_: InterruptedException) {
                break
            }
        }
    }

    override fun onDestroy() {
        running.set(false)
        worker?.interrupt()
        super.onDestroy()
    }

    inner class FrameView(context: Context) : View(context) {
        @Volatile var bitmap: Bitmap? = null
        @Volatile var pcMode: Boolean = true
        @Volatile var yaw: Double = 0.6
        @Volatile var pitch: Double = 0.35
        @Volatile var zoom: Double = 1.0

        private val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#111111") }
        private val linePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = accent
            strokeWidth = 4f
            style = Paint.Style.STROKE
        }
        private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#2a3a55")
            style = Paint.Style.FILL
        }
        private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = secondary
            textSize = 42f
            textAlign = Paint.Align.CENTER
        }
        private val bitmapPaint = Paint(Paint.FILTER_BITMAP_FLAG)

        private var lastX = 0f
        private var lastY = 0f
        private var dragging = false

        private val scaleDetector = ScaleGestureDetector(context,
            object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
                override fun onScale(detector: ScaleGestureDetector): Boolean {
                    val newZoom = min(3.0, max(0.3, this@MainActivity.zoom * detector.scaleFactor))
                    this@MainActivity.zoom = newZoom
                    this@FrameView.zoom = newZoom
                    zoomSlider.progress = (newZoom * 100).toInt()
                    invalidate()
                    return true
                }
            })

        init {
            background = rounded(Color.parseColor("#111111"))
            isClickable = true
        }

        override fun onTouchEvent(event: MotionEvent): Boolean {
            scaleDetector.onTouchEvent(event)
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    lastX = event.x
                    lastY = event.y
                    dragging = true
                    parent?.requestDisallowInterceptTouchEvent(true)
                }
                MotionEvent.ACTION_MOVE -> {
                    if (dragging && event.pointerCount == 1) {
                        val dx = event.x - lastX
                        val dy = event.y - lastY
                        lastX = event.x
                        lastY = event.y
                        this@MainActivity.yaw += dx * 0.01
                        this@MainActivity.pitch = min(1.4, max(-1.4, this@MainActivity.pitch + dy * 0.01))
                        this.yaw = this@MainActivity.yaw
                        this.pitch = this@MainActivity.pitch
                        invalidate()
                    }
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    dragging = false
                    parent?.requestDisallowInterceptTouchEvent(false)
                }
            }
            return true
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            val rect = RectF(0f, 0f, width.toFloat(), height.toFloat())
            canvas.drawRoundRect(rect, dp(12).toFloat(), dp(12).toFloat(), bgPaint)
            val bmp = bitmap
            if (pcMode && bmp != null) {
                val scale = min(width.toFloat() / bmp.width, height.toFloat() / bmp.height)
                val dw = bmp.width * scale
                val dh = bmp.height * scale
                val left = (width - dw) / 2f
                val top = (height - dh) / 2f
                canvas.drawBitmap(bmp, null, RectF(left, top, left + dw, top + dh), bitmapPaint)
                return
            }
            if (!pcMode) {
                drawCube(canvas)
                return
            }
            canvas.drawText("Frame yahan dikhega", width / 2f, height / 2f, textPaint)
        }

        private fun drawCube(canvas: Canvas) {
            val vertices = arrayOf(
                doubleArrayOf(-1.0, -1.0, -1.0), doubleArrayOf(1.0, -1.0, -1.0),
                doubleArrayOf(1.0, 1.0, -1.0), doubleArrayOf(-1.0, 1.0, -1.0),
                doubleArrayOf(-1.0, -1.0, 1.0), doubleArrayOf(1.0, -1.0, 1.0),
                doubleArrayOf(1.0, 1.0, 1.0), doubleArrayOf(-1.0, 1.0, 1.0)
            )
            val edges = arrayOf(
                intArrayOf(0, 1), intArrayOf(1, 2), intArrayOf(2, 3), intArrayOf(3, 0),
                intArrayOf(4, 5), intArrayOf(5, 6), intArrayOf(6, 7), intArrayOf(7, 4),
                intArrayOf(0, 4), intArrayOf(1, 5), intArrayOf(2, 6), intArrayOf(3, 7)
            )
            val cy = cos(yaw); val sy = sin(yaw)
            val cp = cos(pitch); val sp = sin(pitch)
            val projected = Array(vertices.size) { FloatArray(2) }
            val baseScale = min(width, height) * 0.28 * zoom
            for (i in vertices.indices) {
                val x = vertices[i][0]; val y = vertices[i][1]; val z = vertices[i][2]
                val x1 = x * cy + z * sy
                val z1 = -x * sy + z * cy
                val y2 = y * cp - z1 * sp
                val z2 = y * sp + z1 * cp
                val perspective = 3.0 / (3.0 + z2)
                projected[i][0] = (width / 2.0 + x1 * baseScale * perspective).toFloat()
                projected[i][1] = (height / 2.0 + y2 * baseScale * perspective).toFloat()
            }
            for (edge in edges) {
                val a = projected[edge[0]]
                val b = projected[edge[1]]
                canvas.drawLine(a[0], a[1], b[0], b[1], linePaint)
            }
            for (p in projected) {
                canvas.drawCircle(p[0], p[1], 7f, fillPaint)
                canvas.drawCircle(p[0], p[1], 7f, linePaint)
            }
        }
    }
}
