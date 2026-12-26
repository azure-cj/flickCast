package io.github.azurecj.flickcast

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

/** What a flick should open on the laptop, and what the ring there shows. */
data class Wish(val ring: Boolean = true, val windows: Boolean = true, val facts: Boolean = true) {
    /** For the address of a request that opens something. Empty for the usual, which every laptop knows. */
    val query: String
        get() {
            val parts = if (ring) listOfNotNull("windows=no".takeIf { !windows }, "facts=no".takeIf { !facts }) else listOf("opens=phone")
            return if (parts.isEmpty()) "" else parts.joinToString("&", "?")
        }
}

@Composable
fun ChoiceScreen(wish: Wish, onChange: (Wish) -> Unit, onBack: () -> Unit) {
    BackHandler(onBack = onBack)
    ScrollingColumn(topPadding = 0.dp) {
        TopBar(WHAT_OPENS, onBack)
        Column(Modifier.padding(top = 4.dp).selectableGroup(), Arrangement.spacedBy(12.dp)) {
            Choice(
                "Choose first",
                if (wish.windows) {
                    "All laptop windows and this phone appear. Flick left or right to pick, forward to open."
                } else {
                    "Only this phone and Close appear. Flick forward to open the phone."
                },
                remember(wish) { choiceDrawing(ring = true, wish.ring, wish.windows, wish.facts) },
                wish.ring,
            ) { onChange(wish.copy(ring = true)) }
            Choice(
                "This phone",
                "Its screen opens right away.",
                remember(wish.ring) { choiceDrawing(ring = false, !wish.ring) },
                !wish.ring,
            ) { onChange(wish.copy(ring = false)) }
        }
        Heading("Also show", Modifier.padding(top = 26.dp))
        Note(if (wish.ring) "On the laptop, while you choose. A ring that is already open stays as it is." else "Only used with Choose first.", Modifier.padding(top = 2.dp, bottom = 10.dp))
        Column(Modifier.alpha(if (wish.ring) 1f else 0.5f), Arrangement.spacedBy(6.dp)) {
            SwitchRow("Laptop windows", wish.windows, wish.ring) { onChange(wish.copy(windows = it)) }
            SwitchRow("Time, batteries, Wi-Fi and what is playing", wish.facts, wish.ring) { onChange(wish.copy(facts = it)) }
        }
        if (wish.ring && wish.windows) {
            Note("Window titles and pictures can be seen by anyone who can see the laptop's screen.", Modifier.padding(top = 14.dp))
        }
    }
}

const val WHAT_OPENS = "What a flick opens"

@Composable
private fun Choice(name: String, text: String, drawing: ImageVector, chosen: Boolean, onClick: () -> Unit) = Surface(
    chosen,
    onClick,
    Modifier.fillMaxWidth().semantics { role = Role.RadioButton },
    shape = CARD,
    color = if (chosen) RAISED else PANEL,
) {
    Column(Modifier.padding(horizontal = 18.dp, vertical = 16.dp)) {
        Image(drawing, null, Modifier.align(Alignment.CenterHorizontally).height(118.dp))
        Row(Modifier.fillMaxWidth().padding(top = 12.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(name, Modifier.weight(1f), style = MaterialTheme.typography.titleLarge)
            Canvas(Modifier.size(20.dp)) {
                val edge = 2.dp.toPx()
                drawRect(if (chosen) EMBER else SOFT, Offset(edge / 2, edge / 2), Size(size.width - edge, size.height - edge), style = Stroke(edge))
                if (chosen) drawRect(EMBER, Offset(5.dp.toPx(), 5.dp.toPx()), Size(10.dp.toPx(), 10.dp.toPx()))
            }
        }
        Note(text)
    }
}

@Composable
private fun SwitchRow(name: String, on: Boolean, enabled: Boolean, onChange: (Boolean) -> Unit) = Surface(
    on,
    onChange,
    Modifier.fillMaxWidth().semantics { role = Role.Switch },
    enabled = enabled,
    shape = ROW,
    color = PANEL,
) {
    Row(
        Modifier.heightIn(min = 56.dp).padding(horizontal = 18.dp, vertical = 8.dp),
        Arrangement.spacedBy(12.dp),
        Alignment.CenterVertically,
    ) {
        Text(name, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
        SwitchDrawing(on)
    }
}
