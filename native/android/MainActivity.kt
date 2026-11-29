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
        val decor = window.decorView
        ViewCompat.setOnApplyWindowInsetsListener(decor) { _, insets ->
            val safe = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            )
            decor.setPadding(safe.left, safe.top, safe.right, safe.bottom)
            // Only pass the remaining insets (including the keyboard) down to the WebView.
            insets.inset(safe.left, safe.top, safe.right, safe.bottom)
        }
        ViewCompat.requestApplyInsets(decor)
    }
}
