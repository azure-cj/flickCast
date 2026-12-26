package io.github.azurecj.flickcast

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Stable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import kotlinx.coroutines.launch

/** On the opening's own clock, in ms: when the block of light turns into the button, when it is there, and the end. */
private const val LAND = 1_400f
private const val LANDED = 1_960f
private const val END = 2_300f

private fun part(ms: Float, from: Float, to: Float): Float {
    val left = 1 - ((ms - from) / (to - from)).coerceIn(0f, 1f)
    return 1 - left * left * left
}

private fun between(a: Float, b: Float, at: Float) = a + (b - a) * at

private fun ease(ms: Float, from: Float, to: Float): Float {
    val at = ((ms - from) / (to - from)).coerceIn(0f, 1f)
    return at * at * (3 - 2 * at)
}

/**
 * The same opening as on the laptop: a line of light cuts the black, the cut opens to a block, and
 * the block becomes the button. Without [plays], everything is there at once.
 */
@Stable
class Opening(plays: Boolean) {
    private val clock = Animatable(if (plays) 0f else END)
    val ms get() = clock.value
    val isPlaying by derivedStateOf { clock.value < END }

    /** From when the button can be seen, it can also be tapped. */
    val covers by derivedStateOf { clock.value < LANDED }

    /** Where the button is. */
    var button by mutableStateOf(Rect.Zero)

    /** How far the main page has come, from 0 to 1. */
    val page get() = part(ms, LAND + 400, END)

    suspend fun play() {
        clock.animateTo(END, tween((END - ms).toInt(), easing = LinearEasing))
    }

    suspend fun skip() {
        clock.animateTo(END, tween(minOf(250f, END - ms).toInt(), easing = LinearEasing))
    }
}

private fun path(data: String) = PathParser().parsePathString(data).toPath()
private val PHONE = path("M13,13h10l4,4v23l-4,4H13l-4,-4V17z")
private val PHONE_LENGTH = PathMeasure().run { setPath(PHONE, false); length }
private val NEAR = path("M30,18.5l5.5,4 1.5,7")
private val FAR = path("M33,9.5l9.5,6.5 3,12")

/** Lies over the main page. [target] is the colour of the button that the block becomes. A tap skips the rest. */
@Composable
fun OpeningScreen(opening: Opening, target: Color) {
    val scope = rememberCoroutineScope()
    val measurer = rememberTextMeasurer()
    val style = MaterialTheme.typography.displayLarge
    val name = remember(measurer, style) { measurer.measure("flickCast", style, softWrap = false, maxLines = 1) }
    val taps = Modifier.pointerInput(opening) { detectTapGestures { scope.launch { opening.skip() } } }
    Canvas(Modifier.fillMaxSize().then(if (opening.covers) taps else Modifier)) {
        val ms = opening.ms
        val unit = minOf(size.width / 390, size.height / 600)
        val middle = size.height / 2
        val words = ms < LAND + 260
        val shown = part(ms, 380f, 900f) * (1 - part(ms, LAND - 60, LAND + 200))
        if (words) name(name, Color.White, shown, unit, middle)

        // From a line to a block over the whole screen, and from there to the shape of the button.
        val land = ease(ms, LAND, LANDED)
        val wide = (2 + 66 * ease(ms, 220f, 640f)) * unit
        val top = between(size.height, -4f, part(ms, 0f, 220f))
        val bottom = size.height + 4
        val box = opening.button
        val lean = box.height * SLANT
        val ends = listOf(
            Offset(box.left + lean, box.top), box.topRight, box.topRight,
            Offset(box.right - lean, box.bottom), box.bottomLeft, box.bottomLeft,
        )
        val starts = listOf(-1 to top, 1 to top, 1 to (top + bottom) / 2, 1 to bottom, -1 to bottom, -1 to (top + bottom) / 2)
        val block = shapeOf(
            starts.zip(ends) { (side, y), end ->
                val x = size.width / 2 + side * wide + SLANT * (middle - y)
                Offset(between(x, end.x, land), between(y, end.y, land))
            },
        )
        drawPath(block, lerp(EMBER, target, land), 1 - part(ms, LANDED, END)) // the real button is under it
        if (words) clipPath(block) {
            name(name, Color.Black, shown, unit, middle)
            withTransform({
                translate(size.width / 2 - 35 * unit, middle - 186 * unit)
                scale(104 * unit / 54, 104 * unit / 54, Offset.Zero)
            }) { mark(ms) }
        }
    }
}

/** The name, uncovered from the middle along the plane of light. */
private fun DrawScope.name(name: TextLayoutResult, color: Color, shown: Float, unit: Float, middle: Float) {
    if (shown <= 0f) return
    val factor = 334 * unit / name.size.width
    val base = middle + 58 * unit
    val center = base - 50 * unit
    fun edge(side: Int, y: Float) = Offset(size.width / 2 * (1 + side * shown) + SLANT * (center - y), y)
    val high = 90 * unit
    clipPath(shapeOf(listOf(edge(-1, center - high), edge(1, center - high), edge(1, center + high), edge(-1, center + high)))) {
        withTransform({
            translate(size.width / 2 - 167 * unit, base - name.firstBaseline * factor)
            scale(factor, factor, Offset.Zero)
        }) { drawText(name, color) }
    }
}

private fun DrawScope.mark(ms: Float) {
    val drawn = part(ms, 420f, 860f)
    if (drawn > 0) {
        val dashes = PathEffect.dashPathEffect(floatArrayOf(PHONE_LENGTH * drawn, PHONE_LENGTH * 2))
        withTransform({ rotate(-18f, Offset(18f, 30f)) }) { drawPath(PHONE, Color.Black, style = Stroke(3.6f, pathEffect = dashes)) }
    }
    drawPath(NEAR, Color.White, part(ms, 780f, 940f), Stroke(3.6f))
    drawPath(FAR, Color.White, part(ms, 900f, 1_060f), Stroke(3.6f))
}
