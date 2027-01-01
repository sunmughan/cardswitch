package tech.codeair.wirelessgpu

import android.app.Activity
import android.content.Context
import android.content.SharedPreferences
import android.content.res.ColorStateList
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Outline
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.media.MediaCodec
import android.media.MediaFormat
import android.os.Build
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
import android.view.Surface
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.ViewGroup
import android.view.ViewOutlineProvider
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.TextView
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.DataInputStream
import java.io.EOFException
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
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
    private lateinit var incomingText: TextView
    private lateinit var shownCountText: TextView
    private lateinit var lagText: TextView
    private lateinit var renderText: TextView
    private lateinit var frameBox: FrameBox
    private lateinit var frameView: FrameView
    private lateinit var surfaceView: SurfaceView
    private lateinit var zoomSlider: SeekBar

    @Volatile private var yaw = 0.6
    @Volatile private var pitch = 0.35
    @Volatile private var zoom = 1.0
    @Volatile private var pcMode = true
    @Volatile private var cableMode = false
    private lateinit var prefs: SharedPreferences
    private var savedWirelessAddress = ""

    private val running = AtomicBoolean(false)
    private var worker: Thread? = null
    private val mainHandler = Handler(Looper.getMainLooper())
    private val controlExecutor = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable).apply { isDaemon = true }
    }

    private val statsLock = Any()
    // Sach wala counter: shownFrameTimes me sirf wahi frame aata hai jo
    // asal me screen par dikha (present hua). Decode hue frame nahi gine jate.
    private val shownFrameTimes = ArrayDeque<Long>()
    // PC se aaye packet alag gine jate hain, alag chhoti line me dikhte hain.
    private val incomingFrameTimes = ArrayDeque<Long>()
    @Volatile private var fpsValue = 0.0
    @Volatile private var incomingFpsValue = 0.0
    @Volatile private var lagMs = 0L
    // Ping asal naapa hua round trip hai. Naapa na ho to dash dikhta hai, zero nahi.
    @Volatile private var pingMs = -1L
    // Render time PC ke packet se asal aata hai. Na aaya ho to dash, zero nahi.
    @Volatile private var renderMs = -1.0
    @Volatile private var totalShownFrames = 0L
    @Volatile private var liveGpuNote = ""
    @Volatile private var lastPacketType = 0
    @Volatile private var lastReceivedAtMs = 0L
    @Volatile private var lastStatsPostMs = 0L
    private var cachedRefreshCap = 60.0
    private var cachedRefreshAtMs = 0L
    private val frameSizes = intArrayOf(480, 720, 960)
    @Volatile private var frameSizeIndex = 1
    private val lagSamples = ArrayDeque<Long>()
    @Volatile private var lastSizeChangeMs = 0L
    @Volatile private var streamStartedAtMs = 0L

    @Volatile private var currentSession: Session? = null
    @Volatile private var connectingSocket: Socket? = null
    @Volatile private var rttHalfMs = 0.0
    @Volatile private var hasPong = false
    @Volatile private var lastControlSentMs = 0L
    @Volatile private var controlPending = false

    private val codecLock = Any()
    @Volatile private var codecRef: MediaCodec? = null
    private var codecWidth = 0
    private var codecHeight = 0
    @Volatile private var videoSurface: Surface? = null
    @Volatile private var needKeyframe = true
    @Volatile private var h264Mode = true
    @Volatile private var h264Active = false
    @Volatile private var lastVideoWidth = 0
    @Volatile private var lastVideoHeight = 0
    @Volatile private var lastRenderMs = 0.0
    private val pendingMeta = ConcurrentHashMap<Long, FrameMeta>()

    private data class FrameMeta(val enqueueMs: Long, val renderMs: Double)

    private class Session(val socket: Socket, private val out: OutputStream) {
        private val writeLock = Any()
        @Volatile var alive = true

        fun sendLine(line: String) {
            synchronized(writeLock) {
                out.write((line + "\n").toByteArray(Charsets.UTF_8))
                out.flush()
            }
        }

        fun close() {
            alive = false
            try {
                socket.close()
            } catch (_: Exception) {
            }
        }
    }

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
        prefs = getSharedPreferences("cardswitch", Context.MODE_PRIVATE)
        savedWirelessAddress = prefs.getString("wireless_address", "") ?: ""
        window.statusBarColor = bg
        window.navigationBarColor = bg

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(16), dp(16), dp(16))
            setBackgroundColor(bg)
        }

        root.addView(label("CardSwitch", 20f, textColor, true))
        root.addView(verticalSpacer(12))

        val connCard = card()
        connCard.addView(label("PC address", 13f, secondary, true))
        connCard.addView(verticalSpacer(6))
        addressInput = makeInput("192.168.1.10:8766", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI)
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

        val frameCard = card()
        frameBox = FrameBox(this)
        surfaceView = SurfaceView(this)
        frameView = FrameView(this)
        frameBox.addView(
            surfaceView,
            FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        )
        frameBox.addView(
            frameView,
            FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        )
        frameBox.layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        )
        frameCard.addView(frameBox)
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
        val fpsCard = statCard("Shown FPS")
        val lagCard = statCard("Ping")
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
        incomingText = label("From PC: 0 fps", 12f, secondary).apply {
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(12) }
        }
        root.addView(incomingText)

        val testCard = card()
        testCard.addView(label("Real Test", 13f, secondary, true))
        testCard.addView(verticalSpacer(8))
        val flowRow = row()
        fun flowBox(text: String): TextView = label(text, 11f, textColor, true).apply {
            gravity = Gravity.CENTER
            setPadding(dp(4), dp(8), dp(4), dp(8))
            background = rounded(bg, 8)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        fun flowArrow(): TextView = label("\u2192", 14f, accent, true).apply {
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(dp(20), ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        flowRow.addView(flowBox("You drag"))
        flowRow.addView(flowArrow())
        flowRow.addView(flowBox("PC card renders"))
        flowRow.addView(flowArrow())
        flowRow.addView(flowBox("Frame returns"))
        testCard.addView(flowRow)
        testCard.addView(verticalSpacer(10))
        testCard.addView(label("1. Tap Test PC. Drag the scene. It turns. That turn was rendered on the PC card.", 12f, secondary))
        testCard.addView(verticalSpacer(6))
        testCard.addView(label("2. Tap Test Phone. Drag again. This scene is made on the phone. See the difference.", 12f, secondary))
        testCard.addView(verticalSpacer(6))
        testCard.addView(label("3. On the PC, tap Stop. The phone frame freezes and Shown FPS falls to 0.", 12f, secondary))
        testCard.addView(verticalSpacer(6))
        testCard.addView(label("4. On the PC, tap Start. The frame moves again. Only real PC frames can do that.", 12f, secondary))
        testCard.addView(verticalSpacer(10))
        val testRow = row()
        val testPcButton = makeButton("Test PC", 40)
        val testPhoneButton = makeButton("Test Phone", 40)
        testPcButton.setOnClickListener {
            setPcMode(true)
            if (!running.get()) startLoop()
        }
        testPhoneButton.setOnClickListener {
            setPcMode(false)
            if (!running.get()) startLoop()
        }
        testRow.addView(testPcButton)
        testRow.addView(spacer(8))
        testRow.addView(testPhoneButton)
        testCard.addView(testRow)
        testCard.addView(verticalSpacer(8))
        shownCountText = label("Frames shown: 0", 12f, secondary).apply {
            gravity = Gravity.CENTER
        }
        testCard.addView(shownCountText)
        root.addView(testCard)
        root.addView(connCard)
        root.addView(gpuCard)

        root.addView(label("Drag to rotate, pinch to zoom", 12f, secondary).apply {
            gravity = Gravity.CENTER
        })

        val scroll = ScrollView(this).apply {
            setBackgroundColor(bg)
            isFillViewport = true
            addView(root)
        }
        setContentView(scroll)

        surfaceView.holder.addCallback(object : SurfaceHolder.Callback {
            override fun surfaceCreated(holder: SurfaceHolder) {
                videoSurface = holder.surface
                if (pcMode && running.get() && h264Mode && lastVideoWidth > 0 && lastVideoHeight > 0) {
                    needKeyframe = true
                    configureDecoder(lastVideoWidth, lastVideoHeight, force = true)
                }
            }

            override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
                videoSurface = holder.surface
            }

            override fun surfaceDestroyed(holder: SurfaceHolder) {
                videoSurface = null
                needKeyframe = true
                h264Active = false
                synchronized(codecLock) { releaseDecoderLocked() }
                frameView.invalidate()
            }
        })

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
                    frameView.zoom = zoom
                    frameView.invalidate()
                    notifyControlChanged()
                }
            }
            override fun onStartTrackingTouch(seekBar: SeekBar?) {}
            override fun onStopTrackingTouch(seekBar: SeekBar?) {
                sendControlNow()
            }
        })

        addressInput.setText(savedWirelessAddress)
        pairInput.setText(prefs.getString("pair_code", "") ?: "")
        setCable(prefs.getBoolean("cable_mode", false))
        setPcMode(prefs.getBoolean("pc_mode", true))
        styleConnect(false)
        updateStats()
        val savedCode = pairInput.text.toString().trim()
        if (pcMode && savedWirelessAddress.isNotBlank() && savedCode.isNotBlank()) {
            statusText.text = "Saved PC, connecting"
            startLoop()
        } else if (pcMode && cableMode && savedCode.isNotBlank()) {
            statusText.text = "Saved PC, connecting"
            startLoop()
        }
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
        if (cable && !cableMode) {
            val current = addressInput.text.toString().trim()
            if (current.isNotBlank() && !current.startsWith("127.0.0.1")) {
                savedWirelessAddress = current
            }
        }
        cableMode = cable
        if (::prefs.isInitialized) {
            prefs.edit().putBoolean("cable_mode", cable)
                .putString("wireless_address", savedWirelessAddress).apply()
        }
        styleToggle(wirelessChip, !cable, 8)
        styleToggle(cableChip, cable, 8)
        if (cable) {
            addressInput.setText("127.0.0.1:8766")
            addressInput.isEnabled = false
            addressInput.alpha = 0.7f
        } else {
            addressInput.isEnabled = true
            addressInput.alpha = 1f
            addressInput.setText(savedWirelessAddress)
        }
    }

    private fun setPcMode(pc: Boolean) {
        val wasRunning = running.get()
        if (wasRunning) stopLoop("Ready")
        pcMode = pc
        if (::prefs.isInitialized) prefs.edit().putBoolean("pc_mode", pc).apply()
        styleToggle(phoneButton, !pc)
        styleToggle(pcButton, pc)
        frameView.pcMode = pc
        if (!pc) {
            frameView.bitmap = null
            h264Active = false
            synchronized(codecLock) { releaseDecoderLocked() }
        }
        pingMs = -1L
        renderMs = -1.0
        if (::incomingText.isInitialized) {
            incomingText.visibility = if (pc) View.VISIBLE else View.GONE
        }
        frameView.yaw = yaw
        frameView.pitch = pitch
        frameView.zoom = zoom
        frameView.invalidate()
        statusText.text = if (pc) "PC GPU ready" else "Phone GPU ready"
        if (wasRunning) startLoop()
    }

    private fun parseHost(): String {
        if (cableMode) return "127.0.0.1"
        var raw = addressInput.text.toString().trim()
        if (raw.startsWith("http://", ignoreCase = true)) raw = raw.substring(7)
        if (raw.startsWith("https://", ignoreCase = true)) raw = raw.substring(8)
        raw = raw.substringBefore("/").trim()
        if (raw.startsWith("[")) {
            val end = raw.indexOf(']')
            if (end > 1) return raw.substring(1, end)
        }
        return raw.substringBefore(":").trim()
    }

    private fun startLoop() {
        if (running.get()) return
        val host = if (pcMode) parseHost() else ""
        if (pcMode && host.isEmpty()) {
            statusText.text = "Enter PC address"
            return
        }
        running.set(true)
        frameSizeIndex = 1
        synchronized(statsLock) {
            lagSamples.clear()
            shownFrameTimes.clear()
            incomingFrameTimes.clear()
        }
        lastSizeChangeMs = SystemClock.elapsedRealtime()
        streamStartedAtMs = 0L
        fpsValue = 0.0
        incomingFpsValue = 0.0
        lagMs = 0
        pingMs = -1L
        renderMs = -1.0
        totalShownFrames = 0L
        lastPacketType = 0
        hasPong = false
        rttHalfMs = 0.0
        needKeyframe = true
        if (pcMode) {
            h264Active = false
            frameView.bitmap = null
            frameView.invalidate()
        }
        connectButton.text = "Stop"
        styleConnect(true)
        statusText.text = "Connecting"
        updateStats()
        val code = pairInput.text.toString().trim()
        if (!cableMode) {
            val typed = addressInput.text.toString().trim()
            if (typed.isNotBlank()) savedWirelessAddress = typed
        }
        prefs.edit()
            .putString("wireless_address", savedWirelessAddress)
            .putString("pair_code", code)
            .putBoolean("cable_mode", cableMode)
            .putBoolean("pc_mode", pcMode)
            .apply()
        val usePc = pcMode
        worker = Thread {
            if (usePc) {
                pcStreamLoop(host, code)
            } else {
                postStatus("Phone GPU running")
                phoneFrameLoop()
            }
        }.apply {
            isDaemon = true
            start()
        }
    }

    private fun stopLoop(message: String) {
        running.set(false)
        needKeyframe = true
        currentSession?.close()
        currentSession = null
        try {
            connectingSocket?.close()
        } catch (_: Exception) {
        }
        connectingSocket = null
        worker?.interrupt()
        worker = null
        connectButton.text = "Connect"
        styleConnect(false)
        statusText.text = message
        synchronized(statsLock) {
            shownFrameTimes.clear()
            incomingFrameTimes.clear()
        }
        fpsValue = 0.0
        incomingFpsValue = 0.0
        pingMs = -1L
        renderMs = -1.0
        updateStats()
    }

    private fun postStatus(message: String) {
        mainHandler.post { statusText.text = message }
    }

    private fun displayRefreshRate(): Double {
        val rate = try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                display?.mode?.refreshRate?.toDouble() ?: 60.0
            } else {
                @Suppress("DEPRECATION")
                windowManager.defaultDisplay.refreshRate.toDouble()
            }
        } catch (_: Exception) {
            60.0
        }
        return if (rate in 1.0..1000.0) rate else 60.0
    }

    // Ek second ki saaf ginati: pichhle 1000 ms me kitne frame, bas utna.
    // Guchhe me frame aane par bhi number ek second ke kul se upar nahi uchhalta.
    private fun pruneWindow(times: ArrayDeque<Long>, now: Long) {
        while (times.isNotEmpty() && times.first() <= now - 1000L) {
            times.removeFirst()
        }
    }

    private fun refreshFpsValuesLocked(now: Long) {
        pruneWindow(shownFrameTimes, now)
        pruneWindow(incomingFrameTimes, now)
        // Seema: screen jitni baar refresh hoti hai, dikhne wala FPS
        // usse upar kabhi nahi dikhega. 120Hz screen par zyada se zyada 120.
        if (now - cachedRefreshAtMs >= 1000L) {
            cachedRefreshCap = displayRefreshRate().roundToInt().toDouble()
            cachedRefreshAtMs = now
        }
        val cap = cachedRefreshCap
        fpsValue = min(shownFrameTimes.size.toDouble(), cap)
        incomingFpsValue = incomingFrameTimes.size.toDouble()
    }

    private fun postStatsThrottled(now: Long) {
        if (now - lastStatsPostMs >= 250L) {
            lastStatsPostMs = now
            mainHandler.post { updateStats() }
        }
    }

    // Sirf screen par asal me dikha (present hua) frame yahan gina jata hai.
    private fun onFrameShown() {
        val now = SystemClock.elapsedRealtime()
        synchronized(statsLock) {
            totalShownFrames++
            shownFrameTimes.addLast(now)
            refreshFpsValuesLocked(now)
        }
        postStatsThrottled(now)
    }

    // PC se aaya har frame packet yahan gina jata hai, alag line ke liye.
    private fun onFrameReceived() {
        val now = SystemClock.elapsedRealtime()
        synchronized(statsLock) {
            incomingFrameTimes.addLast(now)
            lastReceivedAtMs = now
            refreshFpsValuesLocked(now)
        }
        postStatsThrottled(now)
    }

    // Lag aur render sirf number update karte hain, FPS nahi ginte.
    private fun onFrameMeta(lag: Long, render: Double) {
        synchronized(statsLock) {
            lagMs = lag
            renderMs = render
            if (pcMode) {
                lagSamples.addLast(lag)
                while (lagSamples.size > 30) lagSamples.removeFirst()
            }
        }
    }

    private fun updateStats() {
        synchronized(statsLock) {
            refreshFpsValuesLocked(SystemClock.elapsedRealtime())
        }
        setStat(fpsText, String.format(Locale.US, "%.0f", fpsValue), "")
        if (::incomingText.isInitialized) {
            incomingText.text =
                "From PC: ${String.format(Locale.US, "%.0f", incomingFpsValue)} fps"
        }
        if (pingMs >= 0) {
            setStat(lagText, pingMs.toString(), "ms")
        } else {
            setStat(lagText, "\u2013", "")
        }
        if (renderMs >= 0) {
            setStat(renderText, String.format(Locale.US, "%.0f", renderMs), "ms")
        } else {
            setStat(renderText, "\u2013", "")
        }
        if (::shownCountText.isInitialized) {
            shownCountText.text = "Frames shown: $totalShownFrames"
        }
    }

    private fun estimateLag(decodeMs: Long): Long {
        val half = if (hasPong) rttHalfMs else 0.0
        return (half + decodeMs.toDouble()).toLong()
    }

    private fun evaluateAdaptive(session: Session) {
        if (!running.get() || !pcMode) return
        val now = SystemClock.elapsedRealtime()
        if (streamStartedAtMs == 0L || now - streamStartedAtMs < 2500) return
        if (now - lastSizeChangeMs < 3000) return
        val averageLag: Double
        synchronized(statsLock) {
            averageLag = if (lagSamples.size >= 10) lagSamples.average() else -1.0
        }
        val effectiveFps = if (now - lastReceivedAtMs > 1000) 0.0 else incomingFpsValue
        val next = when {
            frameSizeIndex > 0 && (averageLag > 40.0 || effectiveFps < 50.0) -> frameSizeIndex - 1
            frameSizeIndex < frameSizes.lastIndex && averageLag in 0.0..25.0 && effectiveFps >= 100.0 -> frameSizeIndex + 1
            else -> frameSizeIndex
        }
        if (next != frameSizeIndex) {
            frameSizeIndex = next
            lastSizeChangeMs = now
            synchronized(statsLock) { lagSamples.clear() }
            try {
                writeControl(session)
            } catch (_: Exception) {
                session.close()
                return
            }
            postStatus("Live, size ${frameSizes[next]}")
        }
    }

    private fun writeControl(session: Session) {
        val json = JSONObject()
            .put("yaw", yaw)
            .put("pitch", pitch)
            .put("zoom", zoom)
            .put("w", frameSizes[frameSizeIndex])
            .put("fps", TARGET_FPS)
        session.sendLine(json.toString())
    }

    private fun sendControlNow() {
        if (!pcMode || !running.get()) return
        lastControlSentMs = SystemClock.elapsedRealtime()
        controlExecutor.execute {
            val session = currentSession ?: return@execute
            if (!running.get() || !pcMode) return@execute
            try {
                writeControl(session)
            } catch (_: Exception) {
                session.close()
            }
        }
    }

    private fun notifyControlChanged() {
        if (!pcMode || !running.get()) return
        val now = SystemClock.elapsedRealtime()
        if (now - lastControlSentMs >= 16) {
            sendControlNow()
        } else if (!controlPending) {
            controlPending = true
            mainHandler.postDelayed({
                controlPending = false
                sendControlNow()
            }, 16)
        }
    }

    private fun startPingThread(session: Session) {
        Thread {
            while (running.get() && session.alive && currentSession === session) {
                try {
                    Thread.sleep(1000)
                } catch (_: InterruptedException) {
                    break
                }
                if (!running.get() || !session.alive || currentSession !== session) break
                try {
                    val json = JSONObject().put("ping", SystemClock.elapsedRealtime())
                    session.sendLine(json.toString())
                } catch (_: Exception) {
                    session.close()
                    break
                }
                evaluateAdaptive(session)
                mainHandler.post { updateStats() }
            }
        }.apply {
            isDaemon = true
            start()
        }
    }

    private fun readLine(input: InputStream): String? {
        val bytes = ArrayList<Byte>(256)
        while (true) {
            val value = input.read()
            if (value < 0) {
                if (bytes.isEmpty()) return null
                throw EOFException("Jawab adhoora")
            }
            if (value == '\n'.code) break
            bytes.add(value.toByte())
            if (bytes.size > 8192) throw IOException("Jawab bahut bada")
        }
        val array = ByteArray(bytes.size) { bytes[it] }
        return String(array, Charsets.UTF_8).trimEnd('\r')
    }

    private fun pcStreamLoop(host: String, code: String) {
        var backoffMs = 300L
        var firstAttempt = true
        while (running.get()) {
            var session: Session? = null
            try {
                if (!firstAttempt) {
                    postStatus("Reconnecting to saved PC")
                }
                firstAttempt = false
                val socket = Socket()
                connectingSocket = socket
                socket.tcpNoDelay = true
                socket.receiveBufferSize = 256 * 1024
                socket.connect(InetSocketAddress(host, STREAM_PORT), 3000)
                connectingSocket = null
                if (!running.get()) {
                    socket.close()
                    break
                }
                socket.soTimeout = 5000
                val input = BufferedInputStream(socket.getInputStream(), 64 * 1024)
                val active = Session(socket, socket.getOutputStream())
                session = active
                val hello = JSONObject()
                    .put("code", code)
                    .put("w", frameSizes[frameSizeIndex])
                    .put("fps", TARGET_FPS)
                active.sendLine(hello.toString())
                val replyLine = readLine(input) ?: throw EOFException("PC jawab nahi")
                val reply = JSONObject(replyLine)
                if (!reply.optBoolean("ok", false)) {
                    running.set(false)
                    active.close()
                    mainHandler.post {
                        connectButton.text = "Connect"
                        styleConnect(false)
                        statusText.text = "Wrong pair code. Edit and connect again"
                    }
                    return
                }
                backoffMs = 300L
                streamStartedAtMs = SystemClock.elapsedRealtime()
                lastSizeChangeMs = streamStartedAtMs
                hasPong = false
                rttHalfMs = 0.0
                needKeyframe = true
                pendingMeta.clear()
                val codecName = reply.optString("codec", "h264")
                val encoder = reply.optString("encoder", "")
                val gpu = reply.optString("gpu", "PC")
                val gpuReal = reply.optBoolean("gpu_real", true)
                val replyWidth = reply.optInt("w", 0)
                val replyHeight = reply.optInt("h", 0)
                if (replyWidth > 0 && replyHeight > 0) {
                    lastVideoWidth = replyWidth
                    lastVideoHeight = replyHeight
                    updateFrameAspect(replyWidth, replyHeight)
                }
                h264Mode = codecName.equals("h264", ignoreCase = true)
                currentSession = active
                if (h264Mode) {
                    if (replyWidth > 0 && replyHeight > 0) {
                        configureDecoder(replyWidth, replyHeight, force = true)
                    }
                } else {
                    h264Active = false
                    synchronized(codecLock) { releaseDecoderLocked() }
                }
                val gpuNote = if (gpuReal) gpu else "$gpu, CPU fallback"
                liveGpuNote = gpuNote
                postStatus(
                    if (encoder.isEmpty()) "Live: $gpuNote" else "Live: $gpuNote, $encoder"
                )
                writeControl(active)
                startPingThread(active)
                readPackets(active, input)
                if (running.get()) throw EOFException("Stream band")
            } catch (_: Exception) {
                if (!running.get()) break
            } finally {
                if (currentSession === session) currentSession = null
                session?.close()
                connectingSocket = null
            }
            if (!running.get()) break
            postStatus("Connection lost. Retrying, tap Stop to edit")
            try {
                Thread.sleep(backoffMs)
            } catch (_: InterruptedException) {
                break
            }
            backoffMs = min(backoffMs * 2, 3000L)
        }
        mainHandler.post {
            if (!running.get()) {
                connectButton.text = "Connect"
                styleConnect(false)
            }
        }
    }

    private fun readPackets(session: Session, input: InputStream) {
        val data = DataInputStream(input)
        val header = ByteArray(22)
        while (running.get() && session.alive) {
            data.readFully(header)
            val buffer = ByteBuffer.wrap(header).order(ByteOrder.BIG_ENDIAN)
            val payloadLength = buffer.int
            if (payloadLength < 0 || payloadLength > MAX_PAYLOAD_BYTES) {
                throw IOException("Packet size galat")
            }
            val type = buffer.get().toInt() and 0xff
            val keyframe = (buffer.get().toInt() and 0xff) != 0
            val width = buffer.short.toInt() and 0xffff
            val height = buffer.short.toInt() and 0xffff
            buffer.int
            val render = buffer.float.toDouble()
            buffer.int
            val payload = ByteArray(payloadLength)
            if (payloadLength > 0) data.readFully(payload)
            lastRenderMs = render
            if (type == 1 || type == 2) {
                onFrameReceived()
                if (type != lastPacketType && liveGpuNote.isNotEmpty()) {
                    lastPacketType = type
                    postStatus(
                        if (type == 2) "Live: $liveGpuNote, jpeg"
                        else "Live: $liveGpuNote, h264"
                    )
                }
            }
            when (type) {
                1 -> handleH264(payload, keyframe, width, height, render)
                2 -> handleJpeg(payload, render)
                4 -> handlePong(payload)
                else -> {
                }
            }
        }
    }

    private fun handlePong(payload: ByteArray) {
        if (payload.size < 8) return
        val sentAt = ByteBuffer.wrap(payload).order(ByteOrder.BIG_ENDIAN).long
        val rtt = SystemClock.elapsedRealtime() - sentAt
        if (rtt in 0..10000) {
            rttHalfMs = rtt / 2.0
            pingMs = rtt
            hasPong = true
        }
    }

    private fun handleJpeg(payload: ByteArray, render: Double) {
        val decodeStart = SystemClock.elapsedRealtime()
        val bitmap = BitmapFactory.decodeByteArray(payload, 0, payload.size) ?: return
        val decodeMs = SystemClock.elapsedRealtime() - decodeStart
        h264Mode = false
        h264Active = false
        mainHandler.post {
            frameView.bitmap = bitmap
            frameView.pcMode = true
            frameView.invalidate()
        }
        onFrameMeta(estimateLag(decodeMs), render)
    }

    private fun updateFrameAspect(width: Int, height: Int) {
        if (width <= 0 || height <= 0) return
        val aspect = width.toFloat() / height.toFloat()
        mainHandler.post {
            if (frameBox.videoAspect != aspect) {
                frameBox.videoAspect = aspect
                frameBox.requestLayout()
            }
        }
    }

    private fun configureDecoder(width: Int, height: Int, force: Boolean): Boolean {
        synchronized(codecLock) {
            if (!force && codecRef != null && codecWidth == width && codecHeight == height) {
                return true
            }
            return configureDecoderLocked(width, height)
        }
    }

    private fun configureDecoderLocked(width: Int, height: Int): Boolean {
        releaseDecoderLocked()
        val targetSurface = videoSurface ?: return false
        if (!targetSurface.isValid) return false
        var created: MediaCodec? = null
        return try {
            val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height)
            format.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 2 * 1024 * 1024)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                format.setInteger(MediaFormat.KEY_LOW_LATENCY, 1)
            }
            format.setInteger(MediaFormat.KEY_PRIORITY, 0)
            created = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
            // Frame asal me screen par render hone par hi ye callback aata hai.
            // Bina dikhe gir gaya frame yahan kabhi nahi gina jayega.
            created.setOnFrameRenderedListener(
                { _, _, _ -> onFrameShown() },
                mainHandler
            )
            created.configure(format, targetSurface, null, 0)
            created.start()
            codecRef = created
            codecWidth = width
            codecHeight = height
            lastVideoWidth = width
            lastVideoHeight = height
            startDecoderOutputThread(created)
            true
        } catch (_: Exception) {
            try {
                created?.release()
            } catch (_: Exception) {
            }
            codecRef = null
            codecWidth = 0
            codecHeight = 0
            postStatus("H264 decoder missing")
            false
        }
    }

    private fun releaseDecoderLocked() {
        val old = codecRef
        codecRef = null
        codecWidth = 0
        codecHeight = 0
        pendingMeta.clear()
        if (old != null) {
            try {
                old.stop()
            } catch (_: Exception) {
            }
            try {
                old.release()
            } catch (_: Exception) {
            }
        }
    }

    private fun handleH264(
        payload: ByteArray,
        keyframe: Boolean,
        width: Int,
        height: Int,
        render: Double
    ) {
        if (width <= 0 || height <= 0 || payload.isEmpty()) return
        h264Mode = true
        if (width != lastVideoWidth || height != lastVideoHeight) {
            lastVideoWidth = width
            lastVideoHeight = height
            updateFrameAspect(width, height)
        }
        synchronized(codecLock) {
            if (videoSurface == null) {
                needKeyframe = true
                return
            }
            if (codecRef == null || codecWidth != width || codecHeight != height) {
                if (!configureDecoderLocked(width, height)) {
                    needKeyframe = true
                    return
                }
                if (!keyframe) {
                    needKeyframe = true
                    return
                }
            }
            if (needKeyframe && !keyframe) return
            val codec = codecRef ?: return
            try {
                val inputIndex = codec.dequeueInputBuffer(2000)
                if (inputIndex < 0) {
                    needKeyframe = true
                    return
                }
                val inputBuffer = codec.getInputBuffer(inputIndex)
                if (inputBuffer == null || payload.size > inputBuffer.capacity()) {
                    codec.queueInputBuffer(inputIndex, 0, 0, 0L, 0)
                    needKeyframe = true
                    return
                }
                inputBuffer.clear()
                inputBuffer.put(payload)
                val presentationTimeUs = System.nanoTime() / 1000L
                pendingMeta[presentationTimeUs] = FrameMeta(
                    SystemClock.elapsedRealtime(),
                    render
                )
                val flags = if (keyframe) MediaCodec.BUFFER_FLAG_KEY_FRAME else 0
                codec.queueInputBuffer(
                    inputIndex,
                    0,
                    payload.size,
                    presentationTimeUs,
                    flags
                )
                needKeyframe = false
                if (!h264Active) {
                    h264Active = true
                    mainHandler.post {
                        frameView.bitmap = null
                        frameView.invalidate()
                    }
                }
            } catch (_: Exception) {
                releaseDecoderLocked()
                h264Active = false
                needKeyframe = true
                mainHandler.post { frameView.invalidate() }
            }
        }
    }

    private fun startDecoderOutputThread(codec: MediaCodec) {
        Thread {
            val info = MediaCodec.BufferInfo()
            while (codecRef === codec) {
                try {
                    var outputIndex = codec.dequeueOutputBuffer(info, 10000)
                    if (outputIndex >= 0) {
                        var renderPts = info.presentationTimeUs
                        while (true) {
                            val nextInfo = MediaCodec.BufferInfo()
                            val nextIndex = try {
                                codec.dequeueOutputBuffer(nextInfo, 0)
                            } catch (_: Exception) {
                                -1
                            }
                            if (nextIndex >= 0) {
                                try {
                                    codec.releaseOutputBuffer(outputIndex, false)
                                } catch (_: Exception) {
                                }
                                outputIndex = nextIndex
                                renderPts = nextInfo.presentationTimeUs
                            } else {
                                break
                            }
                        }
                        val meta = pendingMeta.remove(renderPts)
                        pendingMeta.keys.removeAll { it < renderPts }
                        val decodeMs = if (meta != null) {
                            max(0L, SystemClock.elapsedRealtime() - meta.enqueueMs)
                        } else {
                            0L
                        }
                        val lag = estimateLag(decodeMs)
                        try {
                            codec.releaseOutputBuffer(outputIndex, true)
                        } catch (_: Exception) {
                        }
                        h264Active = true
                        onFrameMeta(lag, meta?.renderMs ?: lastRenderMs)
                    }
                } catch (_: IllegalStateException) {
                    break
                } catch (_: Exception) {
                    if (codecRef !== codec) break
                    try {
                        Thread.sleep(2)
                    } catch (_: InterruptedException) {
                        break
                    }
                }
            }
        }.apply {
            isDaemon = true
            start()
        }
    }

    private fun phoneFrameLoop() {
        while (running.get()) {
            mainHandler.post {
                frameView.pcMode = false
                frameView.yaw = yaw
                frameView.pitch = pitch
                frameView.zoom = zoom
                frameView.invalidate()
            }
            try {
                Thread.sleep(16)
            } catch (_: InterruptedException) {
                break
            }
        }
        mainHandler.post {
            if (!running.get()) {
                connectButton.text = "Connect"
                styleConnect(false)
            }
        }
    }


    override fun onDestroy() {
        running.set(false)
        currentSession?.close()
        try {
            connectingSocket?.close()
        } catch (_: Exception) {
        }
        worker?.interrupt()
        synchronized(codecLock) { releaseDecoderLocked() }
        controlExecutor.shutdownNow()
        super.onDestroy()
    }

    inner class FrameBox(context: Context) : FrameLayout(context) {
        var videoAspect: Float = 4f / 3f

        init {
            setBackgroundColor(Color.parseColor("#000000"))
            outlineProvider = object : ViewOutlineProvider() {
                override fun getOutline(view: View, outline: Outline) {
                    outline.setRoundRect(0, 0, view.width, view.height, dp(12).toFloat())
                }
            }
            clipToOutline = true
        }

        override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
            val width = MeasureSpec.getSize(widthMeasureSpec)
            val height = width * 9 / 16
            setMeasuredDimension(width, height)
            val surface = getChildAt(0)
            val overlay = getChildAt(1)
            var surfaceWidth = width
            var surfaceHeight = (width / videoAspect).toInt()
            if (surfaceHeight > height) {
                surfaceHeight = height
                surfaceWidth = (height * videoAspect).toInt()
            }
            surface.measure(
                MeasureSpec.makeMeasureSpec(surfaceWidth, MeasureSpec.EXACTLY),
                MeasureSpec.makeMeasureSpec(surfaceHeight, MeasureSpec.EXACTLY)
            )
            overlay.measure(
                MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY),
                MeasureSpec.makeMeasureSpec(height, MeasureSpec.EXACTLY)
            )
        }

        override fun onLayout(changed: Boolean, left: Int, top: Int, right: Int, bottom: Int) {
            val surface = getChildAt(0)
            val overlay = getChildAt(1)
            val width = right - left
            val height = bottom - top
            val surfaceLeft = (width - surface.measuredWidth) / 2
            val surfaceTop = (height - surface.measuredHeight) / 2
            surface.layout(
                surfaceLeft,
                surfaceTop,
                surfaceLeft + surface.measuredWidth,
                surfaceTop + surface.measuredHeight
            )
            overlay.layout(0, 0, width, height)
        }
    }

    inner class FrameView(context: Context) : View(context) {
        @Volatile var bitmap: Bitmap? = null
        @Volatile var pcMode: Boolean = true
        @Volatile var yaw: Double = 0.6
        @Volatile var pitch: Double = 0.35
        @Volatile var zoom: Double = 1.0

        private val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#000000")
        }
        private val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = border
            strokeWidth = dp(1).toFloat()
            style = Paint.Style.STROKE
        }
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

        private var lastCountedBitmap: Bitmap? = null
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
                    notifyControlChanged()
                    invalidate()
                    return true
                }

                override fun onScaleEnd(detector: ScaleGestureDetector) {
                    sendControlNow()
                }
            })

        init {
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
                        notifyControlChanged()
                        invalidate()
                    }
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    dragging = false
                    parent?.requestDisallowInterceptTouchEvent(false)
                    sendControlNow()
                }
            }
            return true
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            val rect = RectF(0f, 0f, width.toFloat(), height.toFloat())
            if (pcMode && h264Active) {
                canvas.drawRoundRect(rect, dp(12).toFloat(), dp(12).toFloat(), borderPaint)
                return
            }
            canvas.drawRoundRect(rect, dp(12).toFloat(), dp(12).toFloat(), bgPaint)
            val bmp = bitmap
            if (pcMode && bmp != null) {
                val scale = min(width.toFloat() / bmp.width, height.toFloat() / bmp.height)
                val dw = bmp.width * scale
                val dh = bmp.height * scale
                val left = (width - dw) / 2f
                val top = (height - dh) / 2f
                canvas.drawBitmap(bmp, null, RectF(left, top, left + dw, top + dh), bitmapPaint)
                if (bmp !== lastCountedBitmap) {
                    lastCountedBitmap = bmp
                    onFrameShown()
                }
                canvas.drawRoundRect(rect, dp(12).toFloat(), dp(12).toFloat(), borderPaint)
                return
            }
            if (!pcMode) {
                val drawStart = System.nanoTime()
                drawCube(canvas)
                renderMs = (System.nanoTime() - drawStart) / 1000000.0
                onFrameShown()
                canvas.drawRoundRect(rect, dp(12).toFloat(), dp(12).toFloat(), borderPaint)
                return
            }
            val metrics = textPaint.fontMetrics
            canvas.drawText(
                "Frame will show here",
                width / 2f,
                height / 2f - (metrics.ascent + metrics.descent) / 2f,
                textPaint
            )
            canvas.drawRoundRect(rect, dp(12).toFloat(), dp(12).toFloat(), borderPaint)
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

    companion object {
        private const val STREAM_PORT = 8766
        private const val TARGET_FPS = 120
        private const val MAX_PAYLOAD_BYTES = 8 * 1024 * 1024
    }
}
