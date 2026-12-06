package id.local.kuramadl.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private val LightColors = lightColorScheme(
    primary = Color(0xFFB4471F),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFFFDBCB),
    onPrimaryContainer = Color(0xFF3B0A00),
    secondary = Color(0xFF6E5A50),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFF8DED2),
    onSecondaryContainer = Color(0xFF271812),
    tertiary = Color(0xFF41634F),
    onTertiary = Color(0xFFFFFFFF),
    tertiaryContainer = Color(0xFFC3EBD5),
    onTertiaryContainer = Color(0xFF002113),
    background = Color(0xFFFFF8F4),
    onBackground = Color(0xFF241A16),
    surface = Color(0xFFFFF8F4),
    onSurface = Color(0xFF241A16),
    surfaceVariant = Color(0xFFF2DED4),
    onSurfaceVariant = Color(0xFF56433B),
    surfaceContainerLowest = Color(0xFFFFFFFF),
    surfaceContainerLow = Color(0xFFFFF1EA),
    surfaceContainer = Color(0xFFFCEAE1),
    surfaceContainerHigh = Color(0xFFF6E4DB),
    surfaceContainerHighest = Color(0xFFF0DED5),
    outline = Color(0xFF89746B),
    outlineVariant = Color(0xFFDCC5BB),
    error = Color(0xFFBA1A1A),
    onError = Color(0xFFFFFFFF),
    errorContainer = Color(0xFFFFDAD6),
    onErrorContainer = Color(0xFF410002),
    inverseSurface = Color(0xFF3A2F2B),
    inverseOnSurface = Color(0xFFFFEDE6),
    inversePrimary = Color(0xFFFFB59A),
    scrim = Color(0xFF000000),
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFFFFB59A),
    onPrimary = Color(0xFF5C1A00),
    primaryContainer = Color(0xFF822C0D),
    onPrimaryContainer = Color(0xFFFFDBCB),
    secondary = Color(0xFFDBC2B7),
    onSecondary = Color(0xFF3E2D26),
    secondaryContainer = Color(0xFF56433B),
    onSecondaryContainer = Color(0xFFF8DED2),
    tertiary = Color(0xFFA7D0BA),
    onTertiary = Color(0xFF113728),
    tertiaryContainer = Color(0xFF294F3E),
    onTertiaryContainer = Color(0xFFC3EBD5),
    background = Color(0xFF191110),
    onBackground = Color(0xFFF2DFD7),
    surface = Color(0xFF191110),
    onSurface = Color(0xFFF2DFD7),
    surfaceVariant = Color(0xFF56433B),
    onSurfaceVariant = Color(0xFFDBC2B7),
    surfaceContainerLowest = Color(0xFF120C0B),
    surfaceContainerLow = Color(0xFF221817),
    surfaceContainer = Color(0xFF271C19),
    surfaceContainerHigh = Color(0xFF322622),
    surfaceContainerHighest = Color(0xFF3E302C),
    outline = Color(0xFFA38D83),
    outlineVariant = Color(0xFF56433B),
    error = Color(0xFFFFB4AB),
    onError = Color(0xFF690005),
    errorContainer = Color(0xFF93000A),
    onErrorContainer = Color(0xFFFFDAD6),
    inverseSurface = Color(0xFFF2DFD7),
    inverseOnSurface = Color(0xFF3A2F2B),
    inversePrimary = Color(0xFFB4471F),
    scrim = Color(0xFF000000),
)

private val KuramaTypography = Typography().let { base ->
    base.copy(
        headlineSmall = base.headlineSmall.copy(
            fontFamily = FontFamily.SansSerif,
            fontWeight = FontWeight.SemiBold,
            fontSize = 24.sp,
            lineHeight = 30.sp,
        ),
        titleLarge = base.titleLarge.copy(
            fontWeight = FontWeight.SemiBold,
            fontSize = 20.sp,
            lineHeight = 26.sp,
        ),
        titleMedium = base.titleMedium.copy(
            fontWeight = FontWeight.SemiBold,
            fontSize = 16.sp,
            lineHeight = 22.sp,
        ),
        titleSmall = base.titleSmall.copy(
            fontWeight = FontWeight.SemiBold,
            fontSize = 14.sp,
            lineHeight = 20.sp,
        ),
        bodyLarge = base.bodyLarge.copy(
            fontSize = 15.sp,
            lineHeight = 22.sp,
        ),
        bodyMedium = base.bodyMedium.copy(
            fontSize = 14.sp,
            lineHeight = 20.sp,
        ),
        bodySmall = base.bodySmall.copy(
            fontSize = 12.sp,
            lineHeight = 17.sp,
        ),
        labelLarge = base.labelLarge.copy(
            fontWeight = FontWeight.Medium,
            fontSize = 13.sp,
            lineHeight = 18.sp,
        ),
        labelMedium = base.labelMedium.copy(
            fontWeight = FontWeight.Medium,
            fontSize = 11.sp,
            lineHeight = 16.sp,
        ),
        labelSmall = base.labelSmall.copy(
            fontSize = 10.sp,
            lineHeight = 14.sp,
        ),
    )
}

private val KuramaShapes = Shapes(
    extraSmall = RoundedCornerShape(6.dp),
    small = RoundedCornerShape(10.dp),
    medium = RoundedCornerShape(14.dp),
    large = RoundedCornerShape(20.dp),
    extraLarge = RoundedCornerShape(28.dp),
)

@Composable
fun KuramaTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit,
) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkColors else LightColors,
        typography = KuramaTypography,
        shapes = KuramaShapes,
        content = content,
    )
}
