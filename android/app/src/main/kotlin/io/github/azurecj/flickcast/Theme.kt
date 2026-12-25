package io.github.azurecj.flickcast

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

/** The tertiary colour, amber, means "live": sharing, or flick now. Nothing else uses it. */
private val DARK = darkColorScheme(
    primary = Color(0xFFA6DCEC),
    onPrimary = Color(0xFF04303D),
    primaryContainer = Color(0xFF1B5264),
    onPrimaryContainer = Color(0xFFD2F0F8),
    inversePrimary = Color(0xFF0B4B5E),
    secondary = Color(0xFFA9C3CB),
    onSecondary = Color(0xFF0C2D39),
    secondaryContainer = Color(0xFF1B5264),
    onSecondaryContainer = Color(0xFFD2F0F8),
    tertiary = Color(0xFFFFC65A),
    onTertiary = Color(0xFF2A1B00),
    tertiaryContainer = Color(0xFF5A4110),
    onTertiaryContainer = Color(0xFFFFE3AE),
    background = Color(0xFF071F28),
    onBackground = Color(0xFFE5F1F4),
    surface = Color(0xFF071F28),
    onSurface = Color(0xFFE5F1F4),
    surfaceVariant = Color(0xFF1A4757),
    onSurfaceVariant = Color(0xFFA9C3CB),
    surfaceTint = Color(0xFF071F28),
    inverseSurface = Color(0xFFE5F1F4),
    inverseOnSurface = Color(0xFF0A242D),
    error = Color(0xFFFFB4A8),
    onError = Color(0xFF5A130B),
    errorContainer = Color(0xFF6B1A20),
    onErrorContainer = Color(0xFFFFDEDA),
    outline = Color(0xFF6F909B),
    outlineVariant = Color(0xFF285060),
    surfaceBright = Color(0xFF1F4F60),
    surfaceDim = Color(0xFF071F28),
    surfaceContainerLowest = Color(0xFF041820),
    surfaceContainerLow = Color(0xFF0C2D39),
    surfaceContainer = Color(0xFF113847),
    surfaceContainerHigh = Color(0xFF1A4757),
    surfaceContainerHighest = Color(0xFF235363),
)

private val LIGHT = lightColorScheme(
    primary = Color(0xFF0B4B5E),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFBFE3EE),
    onPrimaryContainer = Color(0xFF06303D),
    inversePrimary = Color(0xFFA6DCEC),
    secondary = Color(0xFF3D5862),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFBFE3EE),
    onSecondaryContainer = Color(0xFF06303D),
    tertiary = Color(0xFFFFC24A),
    onTertiary = Color(0xFF2A1B00),
    tertiaryContainer = Color(0xFFFFE3AE),
    onTertiaryContainer = Color(0xFF3B2700),
    background = Color(0xFFF3F8FA),
    onBackground = Color(0xFF0A242D),
    surface = Color(0xFFF3F8FA),
    onSurface = Color(0xFF0A242D),
    surfaceVariant = Color(0xFFCBDDE3),
    onSurfaceVariant = Color(0xFF3D5862),
    surfaceTint = Color(0xFFF3F8FA),
    inverseSurface = Color(0xFF0C2D39),
    inverseOnSurface = Color(0xFFE5F1F4),
    error = Color(0xFFA5281B),
    onError = Color(0xFFFFFFFF),
    errorContainer = Color(0xFFFFDAD3),
    onErrorContainer = Color(0xFF5A130B),
    outline = Color(0xFF647F89),
    outlineVariant = Color(0xFFB7CBD2),
    surfaceBright = Color(0xFFFFFFFF),
    surfaceDim = Color(0xFFCBDDE3),
    surfaceContainerLowest = Color(0xFFFFFFFF),
    surfaceContainerLow = Color(0xFFE3EEF2),
    surfaceContainer = Color(0xFFD8E6EB),
    surfaceContainerHigh = Color(0xFFCBDDE3),
    surfaceContainerHighest = Color(0xFFBED3DA),
)

/** Medium at least, because some phones draw the normal weight as hairlines. */
private val TYPOGRAPHY = Typography().run {
    fun TextStyle.with(size: Int, line: Int, weight: FontWeight) =
        copy(fontSize = size.sp, lineHeight = line.sp, fontWeight = weight, letterSpacing = 0.sp)
    copy(
        displayLarge = displayLarge.copy(fontWeight = FontWeight.Bold, letterSpacing = 0.sp),
        displayMedium = displayMedium.with(72, 80, FontWeight.Bold).copy(fontFeatureSettings = "tnum"),
        displaySmall = displaySmall.with(44, 50, FontWeight.Bold),
        headlineLarge = headlineLarge.copy(fontWeight = FontWeight.Bold, letterSpacing = 0.sp),
        headlineMedium = headlineMedium.with(28, 34, FontWeight.Bold),
        headlineSmall = headlineSmall.copy(fontWeight = FontWeight.Bold, letterSpacing = 0.sp),
        titleLarge = titleLarge.with(22, 28, FontWeight.Bold),
        titleMedium = titleMedium.with(16, 22, FontWeight.Bold),
        titleSmall = titleSmall.with(14, 20, FontWeight.Bold),
        bodyLarge = bodyLarge.with(16, 22, FontWeight.Medium),
        bodyMedium = bodyMedium.with(14, 20, FontWeight.Medium),
        bodySmall = bodySmall.with(12, 16, FontWeight.Medium),
        labelLarge = labelLarge.with(14, 20, FontWeight.Bold),
        labelMedium = labelMedium.with(12, 16, FontWeight.Bold),
        labelSmall = labelSmall.with(11, 16, FontWeight.Bold),
    )
}

@Composable
fun FlickCastTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) DARK else LIGHT, typography = TYPOGRAPHY) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface, content = content)
    }
}
