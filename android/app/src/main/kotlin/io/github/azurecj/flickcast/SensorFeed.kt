package io.github.azurecj.flickcast

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Handler
import android.os.HandlerThread

/** Reads both motion sensors about 50 times a second, from creation until [stop]. */
class SensorFeed(context: Context, private val onSample: (Sample) -> Unit) : SensorEventListener {
    private val manager = context.getSystemService(SensorManager::class.java)
    private val thread = HandlerThread("motion").apply { start() }
    private var accel: Vec? = null
    private var last = 0L

    init {
        val handler = Handler(thread.looper)
        for (type in listOf(Sensor.TYPE_ACCELEROMETER, Sensor.TYPE_GYROSCOPE)) {
            manager.getDefaultSensor(type)?.let { manager.registerListener(this, it, EVERY_US, handler) }
        }
    }

    fun stop() {
        manager.unregisterListener(this)
        thread.quit()
    }

    override fun onSensorChanged(event: SensorEvent) {
        val value = Vec(event.values[0].toDouble(), event.values[1].toDouble(), event.values[2].toDouble())
        if (event.sensor.type == Sensor.TYPE_ACCELEROMETER) {
            accel = value
            return
        }
        // Another app can make the sensors run faster than asked for.
        if (event.timestamp - last < MIN_GAP_NS) return
        last = event.timestamp
        onSample(Sample(event.timestamp / 1e9, value, accel ?: return))
    }

    override fun onAccuracyChanged(sensor: Sensor, accuracy: Int) = Unit

    private companion object {
        const val EVERY_US = 20_000
        const val MIN_GAP_NS = 12_000_000L
    }
}
