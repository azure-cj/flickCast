package io.github.azurecj.flickcast

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.graphics.vector.group
import androidx.compose.ui.unit.dp

private fun draw(width: Float, height: Float, content: ImageVector.Builder.() -> Unit) =
    ImageVector.Builder(
        defaultWidth = width.dp, defaultHeight = height.dp, viewportWidth = width, viewportHeight = height,
    ).apply(content).build()

private fun ImageVector.Builder.line(path: String, width: Float, color: Color) =
    addPath(addPathNodes(path), stroke = SolidColor(color), strokeLineWidth = width)

private fun ImageVector.Builder.area(path: String, color: Color, alpha: Float = 1f) =
    addPath(addPathNodes(path), fill = SolidColor(color), fillAlpha = alpha)

/** One colour each. Icon() gives them the colour of the text next to them. */
object Icons {
    val start = draw(56f, 44f) {
        line("M15,4h32v22l-6,6H9V10zM4,40h48M28,27V12M20.5,18.5L28,11l7.5,7.5", 3.4f, Color.Black)
    }
    val stop = draw(40f, 40f) { area("M12,6h16l6,6v16l-6,6H12l-6,-6V12z", Color.Black) }
    val previous = draw(24f, 24f) { line("M14.5,5.5L8,12l6.5,6.5", 2.6f, Color.Black) }
    val next = draw(24f, 24f) { line("M9.5,5.5L16,12l-6.5,6.5", 2.6f, Color.Black) }
    val back = draw(24f, 24f) { line("M20,12H5M12,4l-8,8 8,8", 2.4f, Color.Black) }
    val alert = draw(24f, 24f) {
        line("M7.4,3H20.6V7.5L16.6,21H3.4V16.5z", 2.2f, Color.Black)
        line("M12,7.2V13M12,15v2.4", 2.4f, Color.Black)
    }
    val tick = draw(24f, 24f) { line("M4.5,12l5.3,5.3L20,7", 3f, Color.Black) }
}

enum class Move { UPRIGHT, FORWARD, LEFT, RIGHT }

/** How to move the phone. [live] is for the screen that says to flick now, which is ember itself. */
fun moveDrawing(move: Move, live: Boolean = false): ImageVector {
    val ink = if (live) Color.Black else Color.White
    val arrow = if (live) Color.White else EMBER
    fun ImageVector.Builder.phone(path: String) {
        if (!live) area(path, PANEL)
        line(path, 2.2f, ink)
    }

    fun ImageVector.Builder.toTheLeft() {
        val upright = "M30,18H44V33L40,51H26V36z"
        line(upright, 1.8f, if (live) Color.Black else LINE)
        group(rotate = -32f, pivotX = 35f, pivotY = 51f) {
            phone(upright)
            line("M29.5,46.5h6.4", 2f, ink)
        }
        line("M38.5,11.5C31,5.6 20.5,5.8 13,12M12.4,4.4v8.2h8.2", 3f, arrow)
    }
    return draw(56f, 56f) {
        when (move) {
            Move.UPRIGHT -> {
                phone("M22.4,13H38V32L33.6,52H18V33z")
                line("M21.8,47.2h6.4", 2f, ink)
            }
            Move.FORWARD -> {
                phone("M22.5,21h11l3,3.5 3.8,22.5 -3.8,4.5H19.5L15.7,47l3.8,-22.5z")
                line("M24.8,46.5h6.4", 2f, ink)
                line("M28,15.2V4.2M22.2,9.6L28,3.8l5.8,5.8", 3f, arrow)
            }
            Move.LEFT -> toTheLeft()
            Move.RIGHT -> group(scaleX = -1f, translationX = 56f) { toTheLeft() }
        }
    }
}

/** What the laptop shows, for the picture on the main screen. */
enum class Scene { EMPTY, ASKING, NO_WIFI, RING, CHOSEN, PHONE }

private const val PHONE_UP = "M187,62H220V99L211,140H178V103z"

fun sceneDrawing(scene: Scene) = draw(236f, 146f) {
    // The laptop
    val screen = "M46,6H192V48L178,112H32V70z"
    area(screen, Color.Black)
    line(screen, 3f, LINE)
    line("M13,127H211", 3f, LINE)
    when (scene) {
        Scene.EMPTY -> {}
        Scene.ASKING -> for (x in listOf(88, 107, 126)) area("M${x + 2.2f},54h9.8l-2.2,10h-9.8z", SOFT)
        Scene.NO_WIFI -> {
            line("M84,58L112,41L140,58M97,71L112,62L127,71", 4f, SOFT)
            area("M108.8,78h8.4l-1.8,8h-8.4z", SOFT)
        }
        Scene.RING -> {
            line("M52,84Q112,110 172,84", 2f, EMBER)
            ringWindows(offsetX = 0f, offsetY = 0f)
            val phone = "M104.5,34H124V72L120.5,88H101V50z"
            line(phone, 6f, Color.Black)
            area(phone, EMBER)
        }
        Scene.CHOSEN -> {
            val window = "M58,18H180V47L168,100H46V71z"
            area(window, RAISED)
            line(window, 2.4f, ICE)
            line("M62,30H176", 2f, ICE)
        }
        Scene.PHONE -> area("M100,14H134V62L126,104H92V50z", EMBER)
    }
    // The phone, with a gap around it
    val sharing = scene == Scene.RING || scene == Scene.CHOSEN || scene == Scene.PHONE
    line(PHONE_UP, 16f, Color.Black)
    area(PHONE_UP, if (sharing) EMBER else PANEL)
    line(PHONE_UP, 3f, if (sharing) EMBER else Color.White)
    line("M189,130h12", 3f, if (sharing) Color.Black else Color.White)
}

/** The ring's windows, cut in two, those at the back first. */
private fun ImageVector.Builder.ringWindows(offsetX: Float, offsetY: Float) = group(translationX = offsetX, translationY = offsetY) {
    val back = listOf("M71,25.8H85.1L82.1,39.8H71z", "M141.9,22.2H153V36.2H138.9z")
    val backLit = listOf("M87.9,22.2H99V36.2H84.9z", "M125,25.8H139.1L136.1,39.8H125z")
    val front = listOf("M45,55H69.1L63.6,80H45z", "M160.4,49H179V74H154.9z")
    val frontLit = listOf("M72.4,49H91V74H66.9z", "M133,55H157.1L151.6,80H133z")
    for ((paths, color, alpha) in listOf(
        Triple(back, PANEL, 0.4f), Triple(backLit, Color(0xFF1E3B46), 0.6f), Triple(front, PANEL, 0.6f), Triple(frontLit, Color(0xFF2D5866), 1f),
    )) {
        for (path in paths) {
            area(path, color)
            addPath(addPathNodes(path), stroke = SolidColor(ICE), strokeAlpha = alpha, strokeLineWidth = 1.2f)
        }
    }
}

/** The two answers to "What a flick opens". The one that is chosen has the phone in its colour. */
fun choiceDrawing(ring: Boolean, chosen: Boolean, windows: Boolean = true, facts: Boolean = true) = draw(190f, 118f) {
    line("M50,107l-5,9M140,107l5,9", 2.5f, LINE)
    val screen = "M16,2H188V42L174,106H2V66z"
    area(screen, Color.Black)
    line(screen, 2.5f, LINE)
    val ink = if (chosen) EMBER else SOFT
    val fill = if (chosen) EMBER else PANEL
    if (!ring) {
        val phone = "M82,11H116V61L108,97H74V47z"
        area(phone, fill)
        line(phone, 2.2f, ink)
        return@draw
    }
    line("M22,82Q95,114 168,82", 2f, ink)
    if (windows) ringWindows(offsetX = -17f, offsetY = 5f)
    val phone = "M87,38H107V74L103,95H83V56z"
    line(phone, 6f, Color.Black)
    area(phone, fill)
    line(phone, 2.2f, ink)
    if (facts) {
        // 7:42 and two batteries
        line("M21,11.5h5.5L23.5,24M30,15v2.2M29.5,20.5v2.2M38,11L34.5,19.8H41M39.4,16V24M44,14V11.7H48.8V16.5L44.2,22.8H49.5", 1.8f, Color.White)
        for ((x, color) in listOf(0f to ICE, 24f to Color.White)) {
            group(translationX = x) {
                line("M136.75,12.75h14.5v8.5h-14.5zM153.6,15v4", 1.5f, color)
                area("M139,15h7.4v4h-7.4z", color)
            }
        }
    }
}

val CABLE = draw(236f, 146f) {
    val screen = "M31,6H156V45L144,100H19V61z"
    area(screen, Color.Black)
    line(screen, 3f, LINE)
    line("M5,115H169", 3f, LINE)
    val phone = "M198.5,20H230V57L221.5,96H190V59z"
    area(phone, PANEL)
    line(phone, 3f, Color.White)
    line("M169,115H182L188,138H204L210,116", 3f, ICE)
    area("M202,103h14v13h-14z", ICE)
}
