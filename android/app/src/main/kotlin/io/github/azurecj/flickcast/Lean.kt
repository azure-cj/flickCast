package io.github.azurecj.flickcast

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.GenericShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Outline
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp

/** The angle of the ring's plane of light, which cuts everything: this far to the right for every step up. */
const val SLANT = 0.22f

/** A straight line through these points and back to the first one. */
fun shapeOf(points: List<Offset>) = Path().apply {
    moveTo(points[0].x, points[0].y)
    for (point in points.drop(1)) lineTo(point.x, point.y)
    close()
}

/** A box whose upper left and lower right corners are cut off, [cut] wide. */
fun lean(size: Size, cut: Float): Path {
    val wide = cut.coerceAtMost(size.height * SLANT)
    val high = wide / SLANT
    return shapeOf(
        listOf(
            Offset(wide, 0f), Offset(size.width, 0f), Offset(size.width, size.height - high),
            Offset(size.width - wide, size.height), Offset(0f, size.height), Offset(0f, high),
        ),
    )
}

class Lean(private val cut: Dp) : Shape {
    override fun createOutline(size: Size, layoutDirection: LayoutDirection, density: Density) =
        Outline.Generic(lean(size, with(density) { cut.toPx() }))
}

/** Cut from corner to corner, like everything that can be tapped. */
val BLOCK = Lean(1000.dp)
val CARD = Lean(20.dp)
val ROW = Lean(12.dp)

/** The lower part of the main screen. It goes on to the edges of the screen. */
val SHEET = GenericShape { size, _ ->
    moveTo(size.height * SLANT, 0f)
    lineTo(size.width, 0f)
    lineTo(size.width, size.height)
    lineTo(0f, size.height)
    close()
}

private fun DrawScope.block(left: Dp, top: Dp, width: Dp, height: Dp, cut: Dp, color: Color) =
    translate(left.toPx(), top.toPx()) { drawPath(lean(Size(width.toPx(), height.toPx()), cut.toPx()), color) }

/** Only draws a switch. What can be tapped is the row or the box around it. */
@Composable
fun SwitchDrawing(on: Boolean, modifier: Modifier = Modifier) {
    val at by animateFloatAsState(if (on) 1f else 0f, tween(150), label = "switch")
    Canvas(modifier.size(52.dp, 32.dp)) {
        block(0.dp, 0.dp, 52.dp, 32.dp, 7.dp, lerp(OFF, ICE, at))
        block(4.dp + 20.dp * at, 4.dp, 24.dp, 24.dp, 5.3.dp, lerp(SOFT, Color.Black, at))
    }
}

/** For a small thing that is being tried. */
@Composable
fun Pulse(modifier: Modifier = Modifier) {
    val at by rememberInfiniteTransition(label = "pulse")
        .animateFloat(0.25f, 1f, infiniteRepeatable(tween(600), RepeatMode.Reverse), label = "pulse")
    Canvas(modifier.size(14.dp)) { drawPath(lean(size, size.width), ICE, at) }
}

/** A plane of light that runs over whatever it lies on, for as long as the laptop is busy. */
@Composable
fun Sweep(color: Color, modifier: Modifier = Modifier) {
    val at by rememberInfiniteTransition(label = "sweep")
        .animateFloat(0f, 1f, infiniteRepeatable(tween(1_000, easing = LinearEasing)), label = "sweep")
    Canvas(modifier.fillMaxSize()) {
        val lean = size.height * SLANT
        val tail = 56.dp.toPx()
        val x = -lean + (size.width + lean + tail) * at
        fun strip(from: Float, to: Float, alpha: Float) = drawPath(
            shapeOf(listOf(Offset(from + lean, 0f), Offset(to + lean, 0f), Offset(to, size.height), Offset(from, size.height))),
            color,
            alpha,
        )
        strip(x - tail, x, 0.18f)
        strip(x - 14.dp.toPx(), x, 0.35f)
        strip(x - 3.dp.toPx(), x, 1f)
    }
}
