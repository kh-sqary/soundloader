package com.khaled.soundloader

import android.content.ClipboardManager
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.webkit.MimeTypeMap
import androidx.core.content.ContextCompat
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.Collections
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import kotlin.math.ceil
import kotlin.math.min

/**
 * نفس الـ API بتاع نسخة الماك (soundloader.py) — الواجهة ui.html بتكلّمه عن طريق window.Android.call
 * الأحداث بتتجمع في طابور والواجهة بتسحبها بـ poll.
 */
object Backend {
    const val VERSION = "1.0"
    private const val APP_NAME = "ساوند لودر"

    lateinit var app: Context
    private var started = false

    private val evLock = Any()
    private val events = ArrayList<JSONObject>()
    private var seq = 0L

    @Volatile var busy: String? = null
    private val tracks = LinkedHashMap<String, JSONObject>()
    private var settings = JSONObject()
    private val ready = CountDownLatch(1)
    @Volatile private var initError: String? = null
    @Volatile private var stopFlag = false
    private val running: MutableSet<String> = Collections.synchronizedSet(HashSet())
    private var gid = 0

    @Volatile var listener: ((JSONObject) -> Unit)? = null
    @Volatile var dlTotal = 0
    @Volatile var pendingShare: String? = null

    private val FORMATS = listOf(
        arrayOf("mp3_320", "MP3", "320 kbps", "mp3", "320K", "الأشهر — بيشتغل على أي جهاز"),
        arrayOf("mp3_v0", "MP3", "V0 متغيرة", "mp3", "0", "جودة عالية وحجم أصغر"),
        arrayOf("m4a", "M4A", "AAC 256", "m4a", "256K", "مناسب لأجهزة أبل"),
        arrayOf("opus", "OPUS", "أصغر حجم", "opus", "0", "نفس صيغة ستريم ساوند كلاود"),
        arrayOf("flac", "FLAC", "بدون فقد", "flac", null, "للأرشفة — حجم كبير"),
        arrayOf("wav", "WAV", "بدون ضغط", "wav", null, "للمونتاج — حجم كبير جدًا"),
        arrayOf("orig", "الأصلي", "بدون تحويل", null, null, "الملف زي ما هو على ساوند كلاود"),
    )
    private val THUMB_OK = setOf("mp3", "m4a", "flac", "opus")
    private val RESERVED = setOf("discover", "search", "stream", "you", "upload", "stations", "charts",
        "pages", "terms-of-use", "settings", "messages", "notifications", "people", "tags", "mobile",
        "jobs", "imprint", "popular", "signin", "logout")
    private val SECTIONS = listOf(
        Triple("tracks", "تراكات", "التراكات"),
        Triple("albums", "ألبومات", "الألبومات"),
        Triple("sets", "بلاي ليستات", "البلاي ليستات"),
    )

    // ================================================================ lifecycle
    @Synchronized
    fun start(ctx: Context) {
        if (started) return
        started = true
        app = ctx.applicationContext
        settings = loadSettings()
        thread(name = "ytdl-init") {
            try {
                YoutubeDL.getInstance().init(app)
                FFmpeg.getInstance().init(app)
            } catch (e: Throwable) {
                initError = e.message ?: e.toString()
            }
            ready.countDown()
            // تحديث yt-dlp مرة في اليوم (ساوند كلاود بيغيّر حاجات كتير)
            val prefs = app.getSharedPreferences("sl", Context.MODE_PRIVATE)
            val last = prefs.getLong("ytdlp_update", 0)
            if (System.currentTimeMillis() - last > 24 * 3600 * 1000L) {
                try {
                    YoutubeDL.getInstance().updateYoutubeDL(app)
                    prefs.edit().putLong("ytdlp_update", System.currentTimeMillis()).apply()
                } catch (_: Throwable) {
                }
            }
        }
    }

    private fun awaitReady() {
        if (ready.count > 0) emit("fetch_progress", "label" to "بنجهّز الأداة لأول مرة…", "done" to 0, "total" to 0)
        ready.await(5, TimeUnit.MINUTES)
        initError?.let { throw IOException("مقدرتش أجهّز محرّك التنزيل: $it") }
    }

    // ================================================================ events
    fun emit(type: String, vararg kv: Pair<String, Any?>) {
        val o = JSONObject()
        for ((k, v) in kv) o.put(k, v ?: JSONObject.NULL)
        synchronized(evLock) {
            seq++
            o.put("seq", seq)
            o.put("type", type)
            events.add(o)
            if (events.size > 6000) events.subList(0, 3000).clear()
        }
        try {
            listener?.invoke(o)
        } catch (_: Throwable) {
        }
    }

    private fun ok(extra: JSONObject = JSONObject()) = extra.put("ok", true)
    private fun err(msg: String) = JSONObject().put("ok", false).put("error", msg)

    // ================================================================ bridge
    fun call(name: String, argsJson: String?): String {
        return try {
            val a = if (argsJson.isNullOrBlank()) JSONObject() else JSONObject(argsJson)
            when (name) {
                "init" -> apiInit()
                "poll" -> apiPoll(a.optLong("since", 0))
                "save_settings" -> apiSaveSettings(a.optJSONObject("settings"))
                "fetch" -> apiFetch(a.optString("url"))
                "download" -> apiDownload(a.optJSONArray("ids") ?: JSONArray(), a.optJSONObject("settings"))
                "stop" -> apiStop()
                "clipboard" -> JSONObject().put("text", readClipboard())
                "preview" -> apiPreview(a.optString("id"))
                "remove_history" -> apiRemoveHistory(a.optString("url"))
                "choose_folder" -> JSONObject().put("path", JSONObject.NULL)
                "open_path" -> err("مش متاح على الموبايل")
                "activate" -> ok()
                else -> err("unknown: $name")
            }.toString()
        } catch (e: Throwable) {
            err(e.message ?: e.toString()).toString()
        }
    }

    private fun apiInit(): JSONObject {
        val fm = JSONArray()
        for (f in FORMATS) {
            fm.put(JSONObject().put("id", f[0]).put("name", f[1]).put("q", f[2])
                .put("codec", f[3] ?: JSONObject.NULL).put("note", f[5]))
        }
        return JSONObject().put("settings", settings).put("formats", fm).put("version", VERSION)
            .put("platform", "android").put("name", APP_NAME)
    }

    private fun apiPoll(since: Long): JSONObject {
        val arr = JSONArray()
        synchronized(evLock) {
            for (e in events) if (e.optLong("seq") > since) arr.put(e)
            return JSONObject().put("events", arr).put("seq", seq).put("busy", busy ?: JSONObject.NULL)
        }
    }

    private fun apiSaveSettings(s: JSONObject?): JSONObject {
        if (s != null) {
            val hist = settings.optJSONArray("history") ?: JSONArray()
            for (k in s.keys()) settings.put(k, s.get(k))
            settings.put("history", hist)
            saveSettings()
        }
        return ok()
    }

    private fun apiRemoveHistory(url: String): JSONObject {
        val h = settings.optJSONArray("history") ?: JSONArray()
        val out = JSONArray()
        for (i in 0 until h.length()) h.optJSONObject(i)?.let { if (it.optString("url") != url) out.put(it) }
        settings.put("history", out)
        saveSettings()
        return JSONObject().put("history", out)
    }

    // ================================================================ settings
    private fun loadSettings(): JSONObject {
        val def = JSONObject()
            .put("format", "mp3_320").put("outdir", "Music/SoundLoader").put("subfolders", true)
            .put("numbering", true).put("name_style", "title").put("embed_cover", true)
            .put("skip_existing", true).put("concurrency", 2).put("history", JSONArray())
        val raw = app.getSharedPreferences("sl", Context.MODE_PRIVATE).getString("settings", null)
        if (raw != null) try {
            val s = JSONObject(raw)
            for (k in s.keys()) def.put(k, s.get(k))
        } catch (_: Throwable) {
        }
        if (FORMATS.none { it[0] == def.optString("format") }) def.put("format", "mp3_320")
        return def
    }

    private fun saveSettings() {
        app.getSharedPreferences("sl", Context.MODE_PRIVATE).edit().putString("settings", settings.toString()).apply()
    }

    private fun addHistory(url: String, data: JSONObject) {
        val h = settings.optJSONArray("history") ?: JSONArray()
        val out = JSONArray()
        out.put(JSONObject().put("url", url).put("title", data.optString("title")).put("mode", data.optString("mode"))
            .put("art", data.opt("art") ?: JSONObject.NULL).put("count", data.optInt("count"))
            .put("ts", System.currentTimeMillis() / 1000))
        for (i in 0 until h.length()) {
            val x = h.optJSONObject(i) ?: continue
            if (x.optString("url") != url && out.length() < 12) out.put(x)
        }
        settings.put("history", out)
        saveSettings()
        emit("history", "history" to out)
    }

    // ================================================================ helpers
    private fun friendly(msg: String?): String {
        val m = (msg ?: "").replace(Regex("\u001b\\[[0-9;]*m"), "")
        return when {
            m.contains("404") || m.contains("Not Found") -> "الرابط ده مش موجود، أو برايفت، أو اتمسح."
            m.contains("403") -> "ساوند كلاود رفض الطلب (403). استنى شوية وجرّب تاني."
            m.contains("Unsupported URL") -> "الرابط ده مش مدعوم. استخدم رابط تراك أو بلاي ليست أو صفحة فنان."
            m.contains("Unable to resolve host") || m.contains("timed out") || m.contains("Network is unreachable") ->
                "مشكلة في الاتصال بالإنترنت. اتأكد من النت وجرّب تاني."
            else -> m.lines().lastOrNull { it.contains("ERROR") }?.replace("ERROR: ", "")?.trim()
                ?: m.trim().take(300).ifBlank { "حصل خطأ غير معروف." }
        }
    }

    private fun resolveShortLink(url: String): String {
        if (!url.contains("on.soundcloud.com")) return url
        return try {
            var u = URL(url)
            repeat(5) {
                val c = u.openConnection() as HttpURLConnection
                c.instanceFollowRedirects = false
                c.requestMethod = "HEAD"
                c.setRequestProperty("User-Agent", "Mozilla/5.0")
                c.connectTimeout = 15000
                val loc = c.getHeaderField("Location")
                c.disconnect()
                if (loc.isNullOrBlank()) return u.toString()
                u = URL(u, loc)
            }
            u.toString()
        } catch (_: Throwable) {
            url
        }
    }

    private fun artistSlug(url: String): String? {
        val m = Regex("^https?://(?:www\\.|m\\.)?soundcloud\\.com/([^/?#]+)/?(?:(?:tracks|albums|sets|popular-tracks|reposts|likes)/?)?(?:[?#].*)?$")
            .find(url) ?: return null
        val s = m.groupValues[1]
        return if (s.lowercase() in RESERVED) null else s
    }

    private fun cleanTitle(t: String?) =
        (t ?: "").replace(Regex("\\s*\\((All|Tracks|Albums|Sets|Playlists)\\)\\s*$"), "").trim()

    private fun pickArt(info: JSONObject?, size: String): String? {
        if (info == null) return null
        val th = info.optJSONArray("thumbnails")
        if (th != null) for (i in 0 until th.length()) {
            val t = th.optJSONObject(i) ?: continue
            if (t.optString("id") == size && t.optString("url").isNotEmpty()) return t.optString("url")
        }
        var u = info.optString("thumbnail").ifEmpty {
            if (th != null && th.length() > 0) th.optJSONObject(th.length() - 1)?.optString("url") ?: "" else ""
        }
        if (u.isEmpty()) return null
        u = u.replace(Regex("-(large|original|t\\d+x\\d+|crop|small|badge|tiny|mini)\\.(jpg|png)"), "-$size.jpg")
        return u
    }

    private fun request(url: String, vararg opts: String): YoutubeDLRequest {
        val r = YoutubeDLRequest(url)
        var i = 0
        while (i < opts.size) {
            val o = opts[i]
            if (i + 1 < opts.size && !opts[i + 1].startsWith("-")) {
                r.addOption(o, opts[i + 1]); i += 2
            } else {
                r.addOption(o); i += 1
            }
        }
        return r
    }

    private fun runJson(url: String, vararg opts: String): JSONObject {
        val r = request(url, *opts, "--no-warnings")
        val out = YoutubeDL.getInstance().execute(r, null, false, null).out
        val line = out.trim().lines().lastOrNull { it.trimStart().startsWith("{") }
            ?: throw IOException("مقدرتش أقرا بيانات الرابط.")
        return JSONObject(line)
    }

    // ================================================================ fetch
    private fun apiFetch(url: String): JSONObject {
        if (busy != null) return err("فيه عملية شغالة دلوقتي، استنى لما تخلص.")
        if (!url.contains("soundcloud.com")) return err("حط رابط من soundcloud.com")
        busy = "fetch"
        thread(name = "fetch") {
            try {
                val data = doFetch(url.trim())
                emit("loaded", "data" to data)
                addHistory(url.trim(), data)
            } catch (e: Throwable) {
                emit("error", "message" to friendly(e.message))
            } finally {
                busy = null
                emit("idle")
            }
        }
        return ok()
    }

    private fun newTrack(info: JSONObject, src: String, pos: Int?, folder: List<String>, numbered: Boolean,
                         album: String?, albumArtist: String?): String {
        val id = "t${tracks.size + 1}"
        val genres = info.optJSONArray("genres")
        val t = JSONObject()
            .put("id", id)
            .put("title", info.optString("title").ifEmpty { info.optString("id", "—") })
            .put("artist", info.optString("uploader").ifEmpty { info.optString("artist") })
            .put("duration", if (info.has("duration") && !info.isNull("duration")) info.optDouble("duration") else JSONObject.NULL)
            .put("url", info.optString("webpage_url").ifEmpty { info.optString("original_url").ifEmpty { src } })
            .put("art", pickArt(info, "t300x300") ?: JSONObject.NULL)
            .put("plays", if (info.has("view_count") && !info.isNull("view_count")) info.optLong("view_count") else JSONObject.NULL)
            .put("likes", if (info.has("like_count") && !info.isNull("like_count")) info.optLong("like_count") else JSONObject.NULL)
            .put("genre", if (genres != null && genres.length() > 0) genres.optString(0) else info.optString("genre").ifEmpty { null } ?: JSONObject.NULL)
            .put("folder", JSONArray(folder))
            .put("index", pos ?: JSONObject.NULL)
            .put("numbered", numbered)
            .put("album", album ?: JSONObject.NULL)
            .put("album_artist", albumArtist ?: JSONObject.NULL)
            .put("src", src)
            .put("pos", pos ?: JSONObject.NULL)
        tracks[id] = t
        return id
    }

    /** يقرا بيانات كل تراكات قايمة (بلاي ليست/ألبوم/تراكات فنان) بالتوازي، ويرجعها حسب ترتيبها. */
    private fun resolveContainer(url: String, n: Int, label: String): Map<Int, JSONObject> {
        val out = Collections.synchronizedMap(HashMap<Int, JSONObject>())
        if (n <= 0) return out
        val done = AtomicInteger(0)
        emit("fetch_progress", "label" to label, "done" to 0, "total" to n)
        val parts = min(4, ceil(n / 5.0).toInt()).coerceAtLeast(1)
        val size = ceil(n.toDouble() / parts).toInt()
        val pool = Executors.newFixedThreadPool(parts)
        val futures = (0 until parts).mapNotNull { p ->
            val a = p * size + 1
            val b = min(n, (p + 1) * size)
            if (a > b) return@mapNotNull null
            pool.submit {
                val r = request(url, "--dump-json", "--ignore-errors", "--yes-playlist",
                    "--playlist-items", "$a-$b", "--no-warnings")
                val seen = HashSet<Int>()
                fun take(line: String) {
                    val l = line.trim()
                    if (!l.startsWith("{")) return
                    try {
                        val o = JSONObject(l)
                        val idx = o.optInt("playlist_index", 0)
                        if (idx > 0 && seen.add(idx)) {
                            out[idx] = o
                            val k = done.incrementAndGet()
                            emit("fetch_progress", "label" to label, "done" to k, "total" to n)
                        }
                    } catch (_: Throwable) {
                    }
                }
                try {
                    val resp = YoutubeDL.getInstance().execute(r, null, false) { _, _, line -> take(line) }
                    resp.out.lines().forEach { take(it) }
                } catch (e: Throwable) {
                    emit("log", "level" to "warn", "message" to "$label: ${friendly(e.message)}")
                }
            }
        }
        futures.forEach { it.get() }
        pool.shutdown()
        val missing = n - out.size
        if (missing > 0) emit("log", "level" to "warn",
            "message" to "$missing تراك مقدرتش أقرا بياناتهم في «$label» (ممكن يكونوا برايفت أو اتمسحوا).")
        return out
    }

    private fun doFetch(url0: String): JSONObject {
        awaitReady()
        tracks.clear(); gid = 0
        val url = resolveShortLink(url0)
        artistSlug(url)?.let { return fetchArtist(it) }

        emit("fetch_progress", "label" to "بيقرا الرابط", "done" to 0, "total" to 0)
        val info = runJson(url, "--flat-playlist", "-J")
        if (info.has("entries") || info.optString("_type") == "playlist") {
            val entries = info.optJSONArray("entries") ?: JSONArray()
            val n = entries.length()
            val title = info.optString("title").ifEmpty { "SoundCloud" }
            val artist = info.optString("uploader")
            val albumType = info.optString("album_type").lowercase()
            val isAlbum = albumType in setOf("album", "ep", "single", "compilation")
            val infos = resolveContainer(url, n, "التراكات")
            val items = JSONArray()
            val tmap = JSONObject()
            for (i in 1..n) infos[i]?.let {
                val id = newTrack(it, url, i, listOf(title), true, title, artist)
                items.put(JSONObject().put("type", "track").put("id", id))
                tmap.put(id, tracks[id])
            }
            val art = pickArt(info, "t500x500") ?: tracks.values.firstOrNull()?.optString("art")
            return JSONObject().put("mode", if (isAlbum) "album" else "playlist").put("title", title)
                .put("artist", artist).put("art", art ?: JSONObject.NULL).put("count", items.length())
                .put("sections", JSONArray().put(JSONObject().put("key", "main").put("label", "التراكات").put("items", items)))
                .put("tracks", tmap)
        }
        val id = newTrack(info, url, null, emptyList(), false, null, null)
        val t = tracks[id]!!
        return JSONObject().put("mode", "track").put("title", t.optString("title")).put("artist", t.optString("artist"))
            .put("art", pickArt(info, "t500x500") ?: t.opt("art")).put("count", 1)
            .put("sections", JSONArray().put(JSONObject().put("key", "main").put("label", "التراك")
                .put("items", JSONArray().put(JSONObject().put("type", "track").put("id", id)))))
            .put("tracks", JSONObject().put(id, t))
    }

    private fun fetchArtist(slug: String): JSONObject {
        val root = "https://soundcloud.com/$slug"
        var name = slug
        var firstArt: String? = null
        val sections = JSONArray()
        for ((key, folderName, label) in SECTIONS) {
            emit("fetch_progress", "label" to "بيقرا $label", "done" to 0, "total" to 0)
            val info = try {
                runJson("$root/$key", "--flat-playlist", "-J")
            } catch (e: Throwable) {
                emit("log", "level" to "warn", "message" to "$label: ${friendly(e.message)}"); continue
            }
            if (key == "tracks") name = cleanTitle(info.optString("title")).ifEmpty { slug }
            val entries = info.optJSONArray("entries") ?: continue
            if (entries.length() == 0) continue
            if (key == "tracks") {
                val infos = resolveContainer("$root/tracks", entries.length(), label)
                val items = JSONArray()
                for (i in 1..entries.length()) infos[i]?.let {
                    val id = newTrack(it, "$root/tracks", i, listOf(name, folderName), true, null, name)
                    items.put(JSONObject().put("type", "track").put("id", id))
                }
                if (items.length() > 0) {
                    firstArt = firstArt ?: tracks.values.firstOrNull()?.optString("art")
                    sections.put(JSONObject().put("key", key).put("label", label).put("items", items))
                }
            } else {
                val groups = JSONArray()
                for (j in 0 until entries.length()) {
                    val e = entries.optJSONObject(j) ?: continue
                    val setUrl = e.optString("url").ifEmpty { e.optString("webpage_url") }
                    val gname = e.optString("title").ifEmpty { "#${j + 1}" }
                    emit("fetch_progress", "label" to "$label: $gname", "done" to j, "total" to entries.length())
                    val s = try {
                        runJson(setUrl, "--flat-playlist", "-J")
                    } catch (_: Throwable) {
                        continue
                    }
                    val gtitle = s.optString("title").ifEmpty { gname }
                    val n = s.optJSONArray("entries")?.length() ?: 0
                    val infos = resolveContainer(setUrl, n, "$label: $gtitle")
                    val ids = JSONArray()
                    for (i in 1..n) infos[i]?.let {
                        ids.put(newTrack(it, setUrl, i, listOf(name, folderName, gtitle), true, gtitle, name))
                    }
                    if (ids.length() == 0) continue
                    gid++
                    groups.put(JSONObject().put("type", "group").put("id", "g$gid").put("title", gtitle)
                        .put("kind", s.optString("album_type").ifEmpty { if (key == "albums") "album" else "playlist" })
                        .put("art", pickArt(s, "t300x300") ?: tracks[ids.optString(0)]?.optString("art") ?: JSONObject.NULL)
                        .put("tracks", ids))
                }
                if (groups.length() > 0) sections.put(JSONObject().put("key", key).put("label", label).put("items", groups))
            }
        }
        if (sections.length() == 0) throw IOException("مالقيتش حاجة عامة في صفحة الفنان دي.")
        val tmap = JSONObject()
        for ((k, v) in tracks) tmap.put(k, v)
        return JSONObject().put("mode", "artist").put("title", name).put("artist", name)
            .put("art", firstArt ?: JSONObject.NULL).put("banner", JSONObject.NULL)
            .put("profile", JSONObject().put("name", name))
            .put("count", tracks.size).put("sections", sections).put("tracks", tmap)
    }

    // ================================================================ preview
    private fun apiPreview(id: String): JSONObject {
        val t = tracks[id] ?: return err("التراك مش موجود.")
        thread(name = "preview") {
            try {
                awaitReady()
                val r = request(t.optString("url"), "-g", "--no-playlist",
                    "-f", "bestaudio[ext=mp3]/bestaudio[protocol^=http]/bestaudio", "--no-warnings")
                val out = YoutubeDL.getInstance().execute(r, null, false, null).out
                val u = out.lines().firstOrNull { it.startsWith("http") }?.trim()
                if (u == null) emit("preview", "id" to id, "ok" to false, "error" to "مقدرتش أشغّل المعاينة.")
                else emit("preview", "id" to id, "ok" to true, "url" to u,
                    "protocol" to if (u.contains(".m3u8")) "m3u8_native" else "https")
            } catch (e: Throwable) {
                emit("preview", "id" to id, "ok" to false, "error" to friendly(e.message))
            }
        }
        return ok(JSONObject().put("pending", true))
    }

    // ================================================================ clipboard
    private fun readClipboard(): String {
        var text = ""
        val latch = CountDownLatch(1)
        Handler(Looper.getMainLooper()).post {
            try {
                val cm = app.getSystemService(ClipboardManager::class.java)
                text = cm?.primaryClip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(app)?.toString() ?: ""
            } catch (_: Throwable) {
            }
            latch.countDown()
        }
        latch.await(2, TimeUnit.SECONDS)
        return text.trim()
    }

    // ================================================================ download
    private fun apiStop(): JSONObject {
        stopFlag = true
        for (p in running.toList()) try {
            YoutubeDL.getInstance().destroyProcessById(p)
        } catch (_: Throwable) {
        }
        return ok()
    }

    private fun apiDownload(ids: JSONArray, s: JSONObject?): JSONObject {
        if (busy != null) return err("فيه عملية شغالة دلوقتي.")
        apiSaveSettings(s)
        val list = (0 until ids.length()).mapNotNull { tracks[ids.optString(it)] }
        if (list.isEmpty()) return err("مفيش تراكات محددة.")
        busy = "download"
        stopFlag = false
        try {
            ContextCompat.startForegroundService(app, Intent(app, DownloadService::class.java))
        } catch (_: Throwable) {
        }
        val st = JSONObject(settings.toString())
        thread(name = "download") {
            try {
                doDownload(list, st)
            } catch (e: Throwable) {
                emit("error", "message" to friendly(e.message))
            } finally {
                busy = null
                emit("idle")
            }
        }
        return ok()
    }

    private fun safeName(s: String) = s.replace(Regex("[\\\\/:*?\"<>|\\x00-\\x1f]"), "_").trim().ifEmpty { "_" }.take(120)

    private fun publish(file: File, folder: List<String>): String {
        val rel = (listOf(Environment.DIRECTORY_MUSIC, "SoundLoader") + folder.map { safeName(it) }).joinToString("/") + "/"
        val ext = file.extension.lowercase()
        val mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext) ?: when (ext) {
            "opus" -> "audio/ogg"; "m4a" -> "audio/mp4"; "flac" -> "audio/flac"; "wav" -> "audio/x-wav"
            else -> "audio/mpeg"
        }
        val values = ContentValues().apply {
            put(MediaStore.Audio.Media.DISPLAY_NAME, file.name)
            put(MediaStore.Audio.Media.MIME_TYPE, mime)
            put(MediaStore.Audio.Media.RELATIVE_PATH, rel)
            put(MediaStore.Audio.Media.IS_PENDING, 1)
        }
        val resolver = app.contentResolver
        val col = MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
        val uri = resolver.insert(col, values) ?: throw IOException("مقدرتش أحفظ الملف في فولدر الموسيقى.")
        resolver.openOutputStream(uri)!!.use { out -> file.inputStream().use { it.copyTo(out) } }
        values.clear()
        values.put(MediaStore.Audio.Media.IS_PENDING, 0)
        resolver.update(uri, values, null, null)
        file.delete()
        return rel + file.name
    }

    private class Counts {
        val done = AtomicInteger(); val failed = AtomicInteger(); val skipped = AtomicInteger(); val cancelled = AtomicInteger()
    }

    private fun doDownload(list: List<JSONObject>, st: JSONObject) {
        awaitReady()
        val fmt = FORMATS.firstOrNull { it[0] == st.optString("format") } ?: FORMATS[0]
        val conc = st.optInt("concurrency", 2).coerceIn(1, 4)
        val counts = Counts()
        dlTotal = list.size
        emit("dl_start", "total" to list.size, "ids" to JSONArray(list.map { it.optString("id") }))
        for (t in list) emit("track_state", "id" to t.optString("id"), "state" to "queued")

        // نجمّع التراكات حسب القايمة اللي جاية منها: كل قايمة بتتنزل في عملية واحدة (أسرع بكتير على الموبايل)
        val groups = LinkedHashMap<String, MutableList<JSONObject>>()
        for (t in list) groups.getOrPut(t.optString("src")) { ArrayList() }.add(t)
        val jobs = ArrayList<List<JSONObject>>()
        for ((_, g) in groups) {
            if (g[0].isNull("pos")) g.forEach { jobs.add(listOf(it)) }
            else {
                val sorted = g.sortedBy { it.optInt("pos") }
                val parts = min(conc, sorted.size)
                val size = ceil(sorted.size.toDouble() / parts).toInt()
                sorted.chunked(size).forEach { jobs.add(it) }
            }
        }
        val pool = Executors.newFixedThreadPool(conc)
        jobs.map { job -> pool.submit { runJob(job, st, fmt, counts) } }.forEach {
            try { it.get() } catch (_: Throwable) {}
        }
        pool.shutdown()
        emit("all_done", "folder" to "Music/SoundLoader", "done" to counts.done.get(), "failed" to counts.failed.get(),
            "skipped" to counts.skipped.get(), "cancelled" to counts.cancelled.get())
    }

    private fun runJob(job: List<JSONObject>, st: JSONObject, fmt: Array<out String?>, counts: Counts) {
        val finished = HashSet<String>()
        fun finish(t: JSONObject, state: String, path: String? = null, error: String? = null) {
            val id = t.optString("id")
            synchronized(finished) { if (!finished.add(id)) return }
            when (state) {
                "done" -> counts.done.incrementAndGet(); "skipped" -> counts.skipped.incrementAndGet()
                "cancelled" -> counts.cancelled.incrementAndGet(); else -> counts.failed.incrementAndGet()
            }
            emit("track_state", "id" to id, "state" to state, "path" to path, "error" to error)
        }
        if (stopFlag) { job.forEach { finish(it, "cancelled") }; return }

        val first = job[0]
        val src = first.optString("src")
        val positional = !first.isNull("pos")
        val folderArr = first.optJSONArray("folder") ?: JSONArray()
        val folder = if (st.optBoolean("subfolders", true)) (0 until folderArr.length()).map { folderArr.optString(it) } else emptyList()
        val base = app.getExternalFilesDir(null) ?: app.filesDir
        val jobDir = File(base, "tmp/" + UUID.randomUUID().toString()).apply { mkdirs() }
        val doneFile = File(jobDir, "_done.tsv")
        val codec = fmt[3]
        val quality = fmt[4]
        val embed = st.optBoolean("embed_cover", true) && codec in THUMB_OK

        var name = ""
        if (st.optBoolean("numbering", true) && first.optBoolean("numbered") && positional) name += "%(playlist_index)03d - "
        if (st.optString("name_style") == "artist_title") name += "%(uploader&{} - |)s"
        name += "%(title)s.%(ext)s"

        val r = YoutubeDLRequest(src)
        if (positional) {
            r.addOption("--yes-playlist")
            r.addOption("--playlist-items", job.joinToString(",") { it.optInt("pos").toString() })
        } else r.addOption("--no-playlist")
        r.addOption("-f", "bestaudio/best")
        if (codec != null) {
            r.addOption("-x"); r.addOption("--audio-format", codec)
            if (quality != null) r.addOption("--audio-quality", quality)
        }
        r.addOption("--embed-metadata")
        if (embed) { r.addOption("--embed-thumbnail"); r.addOption("--convert-thumbnails", "jpg") }
        val cmds = ArrayList<String>()
        if (positional && !first.isNull("album")) {
            cmds += listOf("--parse-metadata", "playlist_title:%(album)s",
                "--parse-metadata", "playlist_index:%(track_number)s",
                "--parse-metadata", "playlist_uploader:%(album_artist)s")
        }
        cmds += listOf("--print-to-file", "after_move:%(playlist_index|0)s\t%(filepath)s", doneFile.absolutePath)
        r.addCommands(cmds)
        if (st.optBoolean("skip_existing", true)) r.addOption("--download-archive", File(app.filesDir, "archive.txt").absolutePath)
        r.addOption("-o", File(jobDir, name).absolutePath)
        r.addOption("--newline"); r.addOption("--ignore-errors"); r.addOption("--no-mtime")
        r.addOption("--retries", "10"); r.addOption("--fragment-retries", "10")

        val order = if (positional) job.sortedBy { it.optInt("pos") } else job
        var cur = 0
        val skippedIds = HashSet<String>()
        val errors = HashMap<String, String>()
        var lastPct = -1
        var doneLines = 0
        val itemRe = Regex("Downloading item (\\d+) of (\\d+)")
        val pctRe = Regex("\\[download\\]\\s+(\\d+(?:\\.\\d+)?)%")

        fun drainDone() {
            if (!doneFile.exists()) return
            val lines = try { doneFile.readLines() } catch (_: Throwable) { return }
            while (doneLines < lines.size) {
                val l = lines[doneLines++]
                val parts = l.split('\t', limit = 2)
                if (parts.size < 2) continue
                val idx = parts[0].toIntOrNull() ?: 0
                val f = File(parts[1])
                val t = if (positional) order.firstOrNull { it.optInt("pos") == idx } ?: order.getOrNull(cur) else order[0]
                if (t == null) continue
                try {
                    val p = publish(f, folder)
                    finish(t, "done", p)
                } catch (e: Throwable) {
                    finish(t, "failed", null, e.message)
                }
            }
        }

        val pid = "job-" + UUID.randomUUID().toString()
        running.add(pid)
        emit("track_state", "id" to order[0].optString("id"), "state" to "downloading")
        val watcher = thread(name = "watch-$pid") {
            while (running.contains(pid)) {
                try { Thread.sleep(700) } catch (_: InterruptedException) { break }
                synchronized(this) { drainDone() }
            }
        }
        try {
            YoutubeDL.getInstance().execute(r, pid, false) { progress, _, line ->
                itemRe.find(line)?.let {
                    val n = it.groupValues[1].toInt() - 1
                    if (n in order.indices && n != cur) { cur = n; lastPct = -1 }
                    emit("track_state", "id" to order[cur].optString("id"), "state" to "downloading")
                }
                val t = order.getOrNull(cur) ?: return@execute
                val id = t.optString("id")
                val pct = if (progress >= 0) progress.toInt() else pctRe.find(line)?.groupValues?.get(1)?.toFloat()?.toInt() ?: -1
                if (pct >= 0 && pct != lastPct) {
                    lastPct = pct
                    emit("progress", "id" to id, "pct" to pct)
                    if (pct >= 100) emit("track_state", "id" to id, "state" to "converting")
                }
                if (line.contains("[ExtractAudio]") || line.contains("[EmbedThumbnail]")) emit("track_state", "id" to id, "state" to "converting")
                if (line.contains("has already been recorded in the archive")) skippedIds.add(id)
                if (line.startsWith("ERROR")) errors[id] = line.removePrefix("ERROR: ")
            }
        } catch (_: YoutubeDL.CanceledException) {
        } catch (e: Throwable) {
            if (!stopFlag) {
                val msg = friendly(e.message)
                order.getOrNull(cur)?.let { errors.putIfAbsent(it.optString("id"), msg) }
            }
        } finally {
            running.remove(pid)
            watcher.interrupt()
        }
        synchronized(this) { drainDone() }
        for (t in order) {
            val id = t.optString("id")
            when {
                id in skippedIds -> finish(t, "skipped")
                stopFlag -> finish(t, "cancelled")
                else -> finish(t, "failed", null, errors[id]?.let { friendly(it) } ?: "مقدرتش أنزّل التراك ده.")
            }
        }
        jobDir.deleteRecursively()
    }
}
