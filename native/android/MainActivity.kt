package ru.vyzhimalnya.crm

import android.graphics.Color
import android.os.Bundle
import android.view.View
import androidx.activity.enableEdgeToEdge
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat

class MainActivity : TauriActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)

        val content = findViewById<View>(android.R.id.content)
        content.setBackgroundColor(Color.rgb(25, 26, 23))
        WindowCompat.getInsetsController(window, content).isAppearanceLightStatusBars = false
        ViewCompat.setOnApplyWindowInsetsListener(content) { view, insets ->
            val safe = insets.getInsets(
                WindowInsetsCompat.Type.statusBars() or WindowInsetsCompat.Type.displayCutout()
            )
            view.setPadding(safe.left, safe.top, safe.right, 0)
            // The parent handles these edges. Leave navigation and keyboard insets to the WebView.
            insets.inset(safe.left, safe.top, safe.right, 0)
        }
        ViewCompat.requestApplyInsets(content)
    }
}
