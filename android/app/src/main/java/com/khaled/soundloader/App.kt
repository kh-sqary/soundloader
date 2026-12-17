package com.khaled.soundloader

import android.app.Application

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Backend.start(this)
    }
}
