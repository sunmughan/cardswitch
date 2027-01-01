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
import android.content.res.ColorStateList
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.text.InputType
import android.text.SpannableString
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.text.style.RelativeSizeSpan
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
    private lateinit var fpsText: TextView
    private lateinit var lagText: TextView
    private lateinit var renderText: TextView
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
    private val frameSizes = intArrayOf(480, 720, 960)
    @Volatile private var frameSizeIndex = 1
    private val lagSamples = ArrayDeque<Long>()
    private var lastSizeChangeMs = 0L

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

    private fun makeButton(text: String, heightDp: Int = 48, radiusDp: Int = 12): Button {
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
            background = rounded(surface, radiusDp)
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
            background = rounded(surface, 8)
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

    private fun statCard(name: String): Pair<LinearLayout, TextView> {
        val number = label("0", 16f, textColor, true).apply {
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            )
        }
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(dp(12), dp(12), dp(12), dp(12))
            background = rounded(surface)
            layoutParams = LinearLayout.LayoutParams(0, dp(64), 1f)
            addView(label(name, 12f, secondary).apply {
                gravity = Gravity.CENTER
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
                )
            })
            addView(number)
        }
        return box to number
    }

    private fun setStat(view: TextView, value: String, unit: String) {
        if (unit.isEmpty()) {
            view.text = value
            return
        }
        val full = "$value $unit"
        view.text = SpannableString(full).apply {
            setSpan(RelativeSizeSpan(0.75f), value.length + 1, full.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            setSpan(ForegroundColorSpan(secondary), value.length + 1, full.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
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

        val title = label("Wireless GPU", 20f, textColor, true)
        root.addView(title)
        root.addView(verticalSpacer(12))

        // Connection card
        val connCard = card()
        connCard.addView(label("PC address", 13f, secondary, true))
        connCard.addView(verticalSpacer(6))
        addressInput = makeInput("192.168.1.10:8765", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI)
        connCard.addView(addressInput)
        connCard.addView(verticalSpacer(10))
        connCard.addView(label("Pair code", 13f, secondary, true))
        connCard.addView(verticalSpacer(6))
        pairInput = makeInput("6 digit code", InputType.TYPE_CLASS_NUMBER)
        connCard.addView(pairInput)
        connCard.addView(verticalSpacer(12))

        val chipRow = row()
        wirelessChip = makeButton("Wireless", 32, 8)
        cableChip = makeButton("Cable", 32, 8)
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

        // Frame card
        val frameCard = card()
        frameView = FrameView(this)
        frameView.layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        )
        frameCard.addView(frameView)
        frameCard.addView(verticalSpacer(10))
        frameCard.addView(label("Zoom", 13f, secondary, true))
        zoomSlider = SeekBar(this).apply {
            max = 300
            progress = 100
            progressTintList = ColorStateList.valueOf(accent)
            progressBackgroundTintList = ColorStateList.valueOf(secondary)
            thumbTintList = ColorStateList.valueOf(accent)
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(36)
            )
        }
        frameCard.addView(zoomSlider)
        root.addView(frameCard)

        val statsRow = row().apply {
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(12) }
        }
        val fpsCard = statCard("FPS")
        val lagCard = statCard("Lag")
        val renderCard = statCard("Render")
        fpsText = fpsCard.second
        lagText = lagCard.second
        renderText = renderCard.second
        statsRow.addView(fpsCard.first)
        statsRow.addView(spacer(12))
        statsRow.addView(lagCard.first)
        statsRow.addView(spacer(12))
        statsRow.addView(renderCard.first)
        root.addView(statsRow)
        root.addView(connCard)
        root.addView(gpuCard)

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
        styleConnect(false)
        updateStats()
    }

    private fun styleToggle(button: Button, selected: Boolean, radiusDp: Int = 12) {
        button.background = if (selected) rounded(surface, radiusDp, accent) else rounded(surface, radiusDp)
        button.setTextColor(if (selected) accent else textColor)
    }

    private fun styleConnect(isRunning: Boolean) {
        if (isRunning) {
            connectButton.background = rounded(surface, 12, border)
            connectButton.setTextColor(textColor)
        } else {
            connectButton.background = rounded(accent, 12, accent)
            connectButton.setTextColor(textColor)
        }
    }

    private fun setCable(cable: Boolean) {
        cableMode = cable
        styleToggle(wirelessChip, !cable, 8)
        styleToggle(cableChip, cable, 8)
        if (cable) {
            addressInput.setText("127.0.0.1:8765")
            addressInput.isEnabled = false
            addressInput.alpha = 0.7f
        } else {
            addressInput.isEnabled = true
            addressInput.alpha = 1f
            if (addressInput.text.toString() == "127.0.0.1:8765") {
                addressInput.setText("")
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
        if (pcMode && addressInput.text.toString().trim().isEmpty()) {
            statusText.text = "PC address likho"
            return
        }
        running.set(true)
        frameSizeIndex = 1
        lagSamples.clear()
        lastSizeChangeMs = SystemClock.elapsedRealtime()
        startSeconds = SystemClock.elapsedRealtime() / 1000.0
        frameCountWindow = 0
        windowStartMs = SystemClock.elapsedRealtime()
        fpsValue = 0.0
        lagMs = 0
        renderMs = 0.0
        connectButton.text = "Stop"
        styleConnect(true)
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
        styleConnect(false)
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
        if (pcMode) adaptFrameSize(lag)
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
        setStat(fpsText, String.format(Locale.US, "%.0f", fpsValue), "")
        setStat(lagText, lagMs.toString(), "ms")
        setStat(renderText, String.format(Locale.US, "%.0f", renderMs), "ms")
    }

    private fun adaptFrameSize(lag: Long) {
        lagSamples.addLast(lag)
        while (lagSamples.size > 10) lagSamples.removeFirst()
        if (lagSamples.size < 10) return
        val now = SystemClock.elapsedRealtime()
        if (now - lastSizeChangeMs < 3000) return
        val average = lagSamples.average()
        val next = when {
            average > 90.0 && frameSizeIndex > 0 -> frameSizeIndex - 1
            average < 45.0 && frameSizeIndex < frameSizes.lastIndex -> frameSizeIndex + 1
            else -> frameSizeIndex
        }
        if (next != frameSizeIndex) {
            frameSizeIndex = next
            lastSizeChangeMs = now
            lagSamples.clear()
        }
    }

    private fun pcFrameLoop(base: String, code: String) {
        while (running.get()) {
            val requestStart = SystemClock.elapsedRealtime()
            var conn: HttpURLConnection? = null
            try {
                val t = SystemClock.elapsedRealtime() / 1000.0 - startSeconds
                val url = String.format(
                    Locale.US,
                    "%s/frame?yaw=%.5f&pitch=%.5f&zoom=%.3f&w=%d&t=%.3f",
                    base, yaw, pitch, zoom, frameSizes[frameSizeIndex], t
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
                styleConnect(false)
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

        private val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#000000") }
        private val linePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = accent
            strokeWidth = 4f
            style = Paint.Style.STROKE
        }
        private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = surface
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
            background = rounded(Color.parseColor("#000000"))
            isClickable = true
        }

        override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
            val width = MeasureSpec.getSize(widthMeasureSpec)
            setMeasuredDimension(width, width * 9 / 16)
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
            val metrics = textPaint.fontMetrics
            canvas.drawText(
                "Frame yahan dikhega",
                width / 2f,
                height / 2f - (metrics.ascent + metrics.descent) / 2f,
                textPaint
            )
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
