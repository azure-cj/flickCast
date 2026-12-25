package io.github.azurecj.flickcast

import androidx.compose.material3.ColorScheme
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.graphics.vector.group
import androidx.compose.ui.unit.dp

private fun draw(width: Float, height: Float, content: ImageVector.Builder.() -> Unit) =
    ImageVector.Builder(
        defaultWidth = width.dp, defaultHeight = height.dp, viewportWidth = width, viewportHeight = height,
    ).apply(content).build()

private fun ImageVector.Builder.line(path: String, width: Float, color: Color, alpha: Float = 1f) = addPath(
    addPathNodes(path),
    stroke = SolidColor(color),
    strokeAlpha = alpha,
    strokeLineWidth = width,
    strokeLineCap = StrokeCap.Round,
    strokeLineJoin = StrokeJoin.Round,
)

private fun ImageVector.Builder.area(path: String, color: Color) = addPath(addPathNodes(path), fill = SolidColor(color))

/** One colour each. Icon() gives them the colour of the text next to them. */
object Icons {
    val start = draw(56f, 44f) {
        line("M13.5,4h29a4.5,4.5 0 0 1 4.5,4.5v19a4.5,4.5 0 0 1 -4.5,4.5h-29a4.5,4.5 0 0 1 -4.5,-4.5v-19a4.5,4.5 0 0 1 4.5,-4.5z", 3.4f, Color.Black)
        line("M4,40h48M28,26V11.5M21.5,17.5L28,11l6.5,6.5", 3.4f, Color.Black)
    }
    val stop = draw(40f, 40f) {
        area("M13,7h14a6,6 0 0 1 6,6v14a6,6 0 0 1 -6,6h-14a6,6 0 0 1 -6,-6v-14a6,6 0 0 1 6,-6z", Color.Black)
    }
    val previous = draw(24f, 24f) { line("M14.5,5.5L8,12l6.5,6.5", 2.2f, Color.Black) }
    val next = draw(24f, 24f) { line("M9.5,5.5L16,12l-6.5,6.5", 2.2f, Color.Black) }
    val back = draw(24f, 24f) { line("M20,12H4.5M11,5L4,12l7,7", 2.1f, Color.Black) }
    val alert = draw(24f, 24f) {
        line("M2.8,12a9.2,9.2 0 1 1 18.4,0a9.2,9.2 0 1 1 -18.4,0zM12,7.2v5.4", 2.1f, Color.Black)
        area("M10.65,16.4a1.35,1.35 0 1 1 2.7,0a1.35,1.35 0 1 1 -2.7,0z", Color.Black)
    }
    val tick = draw(24f, 24f) { line("M5,12.5l4.8,4.8L19.5,7.5", 2.6f, Color.Black) }
}

enum class Move { UPRIGHT, FORWARD, LEFT, RIGHT }

/** How to move the phone. [live] is for the amber screen that says to flick now. */
fun moveDrawing(move: Move, colors: ColorScheme, live: Boolean = false): ImageVector {
    val ink = if (live) colors.onTertiary else colors.onSurface
    val arrow = if (live) colors.onTertiary else colors.primary
    fun ImageVector.Builder.phone(path: String) {
        if (!live) area(path, colors.primaryContainer)
        line(path, 2.5f, ink)
    }

    fun ImageVector.Builder.toTheLeft() {
        val phone = "M29.8,18h10.4a3.8,3.8 0 0 1 3.8,3.8v25.4a3.8,3.8 0 0 1 -3.8,3.8h-10.4" +
            "a3.8,3.8 0 0 1 -3.8,-3.8v-25.4a3.8,3.8 0 0 1 3.8,-3.8z"
        line(phone, 2f, if (live) colors.onTertiary else colors.outline, alpha = 0.75f)
        group(rotate = -32f, pivotX = 35f, pivotY = 51f) {
            phone(phone)
            area("M33.65,22.8a1.35,1.35 0 1 1 2.7,0a1.35,1.35 0 1 1 -2.7,0z", ink)
            line("M31.8,46.6h6.4", 2f, ink)
        }
        line("M38.5,11.5C31,5.6 20.5,5.8 13,12M12.4,4.4v8.2h8.2", 3f, arrow)
    }
    return draw(56f, 56f) {
        when (move) {
            Move.UPRIGHT -> {
                phone(
                    "M21.8,14h12.4a3.8,3.8 0 0 1 3.8,3.8v29.4a3.8,3.8 0 0 1 -3.8,3.8h-12.4" +
                        "a3.8,3.8 0 0 1 -3.8,-3.8v-29.4a3.8,3.8 0 0 1 3.8,-3.8z",
                )
                area("M26.65,19a1.35,1.35 0 1 1 2.7,0a1.35,1.35 0 1 1 -2.7,0z", ink)
                line("M24.8,46.6h6.4", 2f, ink)
            }
            Move.FORWARD -> {
                phone(
                    "M23.4,21h9.2a3.4,3.4 0 0 1 3.35,2.8l3.9,23.4a3.6,3.6 0 0 1 -3.55,4.2H19.7" +
                        "a3.6,3.6 0 0 1 -3.55,-4.2l3.9,-23.4A3.4,3.4 0 0 1 23.4,21z",
                )
                area("M26.65,25.7a1.35,1.35 0 1 1 2.7,0a1.35,1.35 0 1 1 -2.7,0z", ink)
                line("M24.8,46.8h6.4", 2f, ink)
                line("M28,15.2V4.2M22.2,9.6L28,3.8l5.8,5.8", 3f, arrow)
            }
            Move.LEFT -> toTheLeft()
            Move.RIGHT -> group(scaleX = -1f, translationX = 56f) { toTheLeft() }
        }
    }
}

/** What the laptop shows, for the picture on the main screen. */
enum class Scene { EMPTY, ASKING, NO_WIFI, SHARING }

fun sceneDrawing(scene: Scene, colors: ColorScheme) = draw(236f, 146f) {
    val sharing = scene == Scene.SHARING
    val gray = colors.onSurfaceVariant
    if (sharing) {
        area("M43,13h138a4,4 0 0 1 4,4v84a4,4 0 0 1 -4,4h-138a4,4 0 0 1 -4,-4v-84a4,4 0 0 1 4,-4z", colors.tertiary)
        line("M99,21h26a7,7 0 0 1 7,7v62a7,7 0 0 1 -7,7h-26a7,7 0 0 1 -7,-7v-62a7,7 0 0 1 7,-7z", 4f, colors.onTertiary)
        area("M109.8,30a2.2,2.2 0 1 1 4.4,0a2.2,2.2 0 1 1 -4.4,0z", colors.onTertiary)
    }
    // The laptop
    line("M41,6h142a9,9 0 0 1 9,9v88a9,9 0 0 1 -9,9h-142a9,9 0 0 1 -9,-9v-88a9,9 0 0 1 9,-9z", 4f, gray)
    line("M13,127H211", 5f, gray)
    if (scene == Scene.ASKING) {
        for (x in listOf("89.5", "107.5", "125.5")) area("M$x,59a4.5,4.5 0 1 1 9,0a4.5,4.5 0 1 1 -9,0z", gray)
    }
    if (scene == Scene.NO_WIFI) {
        line("M85,54a38,38 0 0 1 54,0M98,67.5a19.5,19.5 0 0 1 28,0", 5f, gray)
        area("M107.8,80a4.2,4.2 0 1 1 8.4,0a4.2,4.2 0 1 1 -8.4,0z", gray)
    }
    // The phone, with a gap round it
    val phone = "M186,62h26a8,8 0 0 1 8,8v62a8,8 0 0 1 -8,8h-26a8,8 0 0 1 -8,-8v-62a8,8 0 0 1 8,-8z"
    line(phone, 16f, colors.surface)
    area(phone, if (sharing) colors.tertiary else colors.primaryContainer)
    line(phone, 4f, colors.onSurface)
    area("M196.8,72a2.2,2.2 0 1 1 4.4,0a2.2,2.2 0 1 1 -4.4,0z", if (sharing) colors.onTertiary else colors.onSurface)
}

fun cableDrawing(colors: ColorScheme) = draw(236f, 146f) {
    line("M27,6h120a9,9 0 0 1 9,9v76a9,9 0 0 1 -9,9h-120a9,9 0 0 1 -9,-9v-76a9,9 0 0 1 9,-9z", 4f, colors.onSurfaceVariant)
    line("M5,115H169", 5f, colors.onSurfaceVariant)
    val phone = "M198,22h24a8,8 0 0 1 8,8v58a8,8 0 0 1 -8,8h-24a8,8 0 0 1 -8,-8v-58a8,8 0 0 1 8,-8z"
    area(phone, colors.primaryContainer)
    line(phone, 4f, colors.onSurface)
    area("M207.8,32a2.2,2.2 0 1 1 4.4,0a2.2,2.2 0 1 1 -4.4,0z", colors.onSurface)
    line("M169,115C188,115 180,139 196,139C210,139 210,128 210,117", 4f, colors.primary)
    val plug = "M204.5,104h11v12h-11z"
    area(plug, colors.primary)
    line(plug, 2f, colors.primary)
}
