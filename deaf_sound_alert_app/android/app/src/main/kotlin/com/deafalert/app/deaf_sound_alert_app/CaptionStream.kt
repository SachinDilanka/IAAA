package com.deafalert.app.deaf_sound_alert_app

import android.content.Context
import android.content.Intent
import android.media.AudioFormat
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.util.Log
import androidx.annotation.RequiresApi
import io.flutter.plugin.common.MethodChannel
import java.io.IOException
import java.util.concurrent.atomic.AtomicInteger

/**
 * Live captions from the same audio the alert models use, so both run at once with one microphone.
 * Android 13+ lets a speech recogniser read from a pipe (EXTRA_AUDIO_SOURCE). A session starts only
 * when the app hears speech and closes 4 s after it stops, so silence is not sent. The last 3 s are
 * kept so that the first words are not lost.
 */
class CaptionStream(private val context: Context, private val channel: MethodChannel) {
    private val main = Handler(Looper.getMainLooper())
    private val writerThread = HandlerThread("captions").apply { start() }
    private val writer = Handler(writerThread.looper)
    private val queued = AtomicInteger()
    private val recent = ArrayDeque<ByteArray>()
    private var recentBytes = 0
    private var recognizer: SpeechRecognizer? = null
    private var pipe: Array<ParcelFileDescriptor>? = null
    private var sink: ParcelFileDescriptor.AutoCloseOutputStream? = null
    private var session = 0
    private var notBefore = 0L
    private var failures = 0
    private var offline = false
    private var language = "si-LK"
    private var on = false
    private var active = false                             // a session is open or waiting for its last words
    private var lastSpeech = 0L
    private var unfinished = ""                           // partial words not yet confirmed

    companion object {
        fun supported(c: Context) =
            Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && SpeechRecognizer.isRecognitionAvailable(c)
    }

    fun start(lang: String) {
        stop()
        language = lang
        failures = 0
        offline = false
        notBefore = 0
        on = true
    }

    fun stop() {
        on = false
        endSession()
        unfinished = ""
        recognizer?.destroy()
        recognizer = null
        recent.clear()
        recentBytes = 0
    }

    fun release() {
        stop()
        writerThread.quitSafely()
    }

    fun feed(bytes: ByteArray) {
        if (!on) return
        val out = sink
        if (out != null) {
            write(out, bytes)
            if (SystemClock.elapsedRealtime() - lastSpeech > 4_000) closeAudio()
            return
        }
        recent.addLast(bytes)
        recentBytes += bytes.size
        while (recentBytes > 96_000) recentBytes -= recent.removeFirst().size
    }

    /** Called while someone is speaking. */
    fun wake() {
        lastSpeech = SystemClock.elapsedRealtime()
        if (on && !active && SystemClock.elapsedRealtime() >= notBefore &&
            Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) begin()
    }

    private fun write(out: ParcelFileDescriptor.AutoCloseOutputStream, b: ByteArray) {
        if (queued.get() > 320_000) return              // recogniser is not reading; never build up a backlog
        queued.addAndGet(b.size)
        writer.post {
            try {
                out.write(b)
            } catch (_: IOException) {
                // The recogniser closed its end; its listener reports why.
            } finally {
                queued.addAndGet(-b.size)
            }
        }
    }

    @RequiresApi(Build.VERSION_CODES.TIRAMISU)
    private fun begin() {
        val r = recognizer ?: SpeechRecognizer.createSpeechRecognizer(context).also { recognizer = it }
        val p = ParcelFileDescriptor.createPipe()
        val id = ++session
        active = true
        pipe = p
        val out = ParcelFileDescriptor.AutoCloseOutputStream(p[1])
        sink = out
        r.setRecognitionListener(Listener(id))
        r.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, language)
            putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, offline)
            putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE, p[0])
            putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_CHANNEL_COUNT, 1)
            putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_ENCODING, AudioFormat.ENCODING_PCM_16BIT)
            putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_SAMPLING_RATE, 16_000)
        })
        recent.forEach { write(out, it) }
        recent.clear()
        recentBytes = 0
    }

    /** Ends the audio; the recogniser then returns its last words. Gives up if it does not answer. */
    private fun closeAudio() {
        val out = sink ?: return
        val id = session
        sink = null
        writer.post { try { out.close() } catch (_: IOException) {} }
        main.postDelayed({ if (id == session) finish(SpeechRecognizer.ERROR_SPEECH_TIMEOUT, true) }, 5_000)
    }

    private fun endSession() {
        session++
        active = false
        val p = pipe
        val out = sink
        pipe = null
        sink = null
        try { p?.get(0)?.close() } catch (_: IOException) {}   // unblocks a waiting write
        if (out != null) writer.post { try { out.close() } catch (_: IOException) {} }
    }

    private fun finish(error: Int, cancel: Boolean = false) {
        endSession()
        if (unfinished.isNotEmpty()) send("text", mapOf("text" to unfinished, "final" to true))
        unfinished = ""
        if (cancel) recognizer?.cancel()
        if (error != 0) Log.i("Captions", "session ended, code $error, offline $offline")   // never the words
        var wait = 200L
        when (error) {
            0, SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> {}
            SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT, SpeechRecognizer.ERROR_SERVER -> {
                offline = !offline                             // try the phone's own language pack, then go back
                wait = 4_000
                send("status", "offline")
            }
            SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS, 12, 13 -> {   // 12, 13: language missing
                if (offline) { offline = false; wait = 4_000; send("status", "offline") }
                else return fail(if (error >= 12) "language" else "permission")
            }
            else -> {
                wait = 1_500
                if (++failures >= 5) return fail("unsupported")
            }
        }
        notBefore = SystemClock.elapsedRealtime() + wait
    }

    private fun fail(why: String) {
        stop()
        send("status", why)
    }

    private fun send(method: String, value: Any) = channel.invokeMethod(method, value)

    private inner class Listener(private val id: Int) : RecognitionListener {
        private fun text(b: Bundle?, final: Boolean) {
            val t = b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty()
            if (t.isBlank()) return
            failures = 0
            unfinished = if (final) "" else t
            send("text", mapOf("text" to t, "final" to final))
        }

        override fun onPartialResults(b: Bundle?) { if (id == session) text(b, false) }
        override fun onResults(b: Bundle?) { if (id == session) { text(b, true); finish(0) } }
        override fun onError(error: Int) { if (id == session) finish(error) }
        override fun onReadyForSpeech(params: Bundle?) {}
        override fun onBeginningOfSpeech() {}
        override fun onRmsChanged(rmsdB: Float) {}
        override fun onBufferReceived(buffer: ByteArray?) {}
        override fun onEndOfSpeech() {}
        override fun onEvent(eventType: Int, params: Bundle?) {}
    }
}
