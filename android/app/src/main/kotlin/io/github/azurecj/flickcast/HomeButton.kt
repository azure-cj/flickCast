package io.github.azurecj.flickcast

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.content.Intent
import android.widget.RemoteViews

/**
 * The button on the home screen. It only opens the app, but having it there keeps flicks working:
 * Infinix, Tecno and itel phones freeze an app seconds after it leaves the screen, even one with a
 * foreground service, and don't let it start again by itself. They leave apps with a widget alone.
 */
class HomeButton : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        val open = PendingIntent.getActivity(
            context, 0, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
        )
        val button = RemoteViews(context.packageName, R.layout.home_button)
        button.setOnClickPendingIntent(R.id.home_button, open)
        manager.updateAppWidget(ids, button)
        val app = context.applicationContext as App
        app.checkSettings()
        app.keepWatching()
    }
}
