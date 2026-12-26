package io.github.azurecj.flickcast

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.sp

/** The colours of the ring on the laptop. Ice blue is the laptop and what can be tapped. */
val ICE = Color(0xFF9BE4FF)

/** This phone, or "now": start, flick, or something is wrong. */
val EMBER = Color(0xFFFF3A0D)
val SOFT = Color(0xFFA3AEB3)
val LINE = Color(0xFF5E676B)
val PANEL = Color(0xFF0E1112)
val RAISED = Color(0xFF1D2224)
val OFF = Color(0xFF343B3E)

/** Black in the light theme too, like the ring that it belongs to. */
private val COLORS = darkColorScheme(
    primary = ICE,
    onPrimary = Color.Black,
    primaryContainer = RAISED,
    onPrimaryContainer = Color.White,
    inversePrimary = Color.Black,
    secondary = SOFT,
    onSecondary = Color.Black,
    secondaryContainer = RAISED,
    onSecondaryContainer = ICE,
    tertiary = EMBER,
    onTertiary = Color.Black,
    tertiaryContainer = RAISED,
    onTertiaryContainer = Color.White,
    background = Color.Black,
    onBackground = Color.White,
    surface = Color.Black,
    onSurface = Color.White,
    surfaceVariant = RAISED,
    onSurfaceVariant = SOFT,
    surfaceTint = Color.Black,
    inverseSurface = Color.White,
    inverseOnSurface = Color.Black,
    error = EMBER,
    onError = Color.Black,
    errorContainer = RAISED,
    onErrorContainer = Color.White,
    outline = LINE,
    outlineVariant = OFF,
    surfaceBright = RAISED,
    surfaceDim = Color.Black,
    surfaceContainerLowest = Color.Black,
    surfaceContainerLow = PANEL,
    surfaceContainer = RAISED,
    surfaceContainerHigh = RAISED,
    surfaceContainerHighest = OFF,
)

/** The lettering of the ring, at its narrowest and heaviest. */
@OptIn(ExperimentalTextApi::class)
private val SAIRA = FontFamily(
    Font(
        R.font.saira,
        FontWeight.Black,
        variationSettings = FontVariation.Settings(FontVariation.weight(900), FontVariation.width(50f)),
    ),
)

/** Medium at least, because some phones draw the normal weight as hairlines. */
private val TYPOGRAPHY = Typography().run {
    fun TextStyle.big(size: Int, line: Int) = copy(
        fontFamily = SAIRA, fontWeight = FontWeight.Black, fontSize = size.sp, lineHeight = line.sp, letterSpacing = 0.sp,
    )

    fun TextStyle.with(size: Int, line: Int, weight: FontWeight) =
        copy(fontSize = size.sp, lineHeight = line.sp, fontWeight = weight, letterSpacing = 0.sp)
    copy(
        displayLarge = displayLarge.big(152, 150),
        displayMedium = displayMedium.big(128, 116).copy(fontFeatureSettings = "tnum"),
        displaySmall = displaySmall.big(84, 80),
        headlineLarge = headlineLarge.big(50, 50),
        headlineMedium = headlineMedium.big(38, 40),
        headlineSmall = headlineSmall.big(38, 36),
        titleLarge = titleLarge.big(30, 32),
        titleMedium = titleMedium.with(16, 22, FontWeight.Bold),
        titleSmall = titleSmall.with(14, 20, FontWeight.Bold),
        bodyLarge = bodyLarge.with(16, 23, FontWeight.Medium),
        bodyMedium = bodyMedium.with(14, 20, FontWeight.Medium),
        bodySmall = bodySmall.with(12, 16, FontWeight.Medium),
        labelLarge = labelLarge.with(15, 20, FontWeight.Bold),
        labelMedium = labelMedium.with(12, 16, FontWeight.Bold),
        labelSmall = labelSmall.with(11, 16, FontWeight.Bold),
    )
}

@Composable
fun FlickCastTheme(content: @Composable () -> Unit) {
    // The app speaks only English, which phones set to Arabic or Hebrew would show from right to left.
    CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Ltr) {
        MaterialTheme(colorScheme = COLORS, typography = TYPOGRAPHY) {
            Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface, content = content)
        }
    }
}
