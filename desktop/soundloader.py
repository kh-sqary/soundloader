# -*- coding: utf-8 -*-
"""
ساوند لودر — SoundLoader
أداة تنزيل من ساوند كلاود بواجهة حديثة.
  • تراك واحد  • بلاي ليست / ألبوم  • صفحة فنان كاملة بتقسيمته

التشغيل: دبل كليك على "تشغيل الأداة.command"  أو  python3 soundcloud_playlist_downloader.py
الواجهة نفسها في ملف ui.html جنب السكربت.
"""

import os
import re
import sys
import json
import time
import shutil
import socket
import secrets
import threading
import subprocess
import importlib
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

APP_DIR = os.path.dirname(os.path.abspath(__file__))
APP_NAME = "ساوند لودر"
VERSION = "2.1"
UI_PATH = os.path.join(APP_DIR, "ui.html")


def _data_dir():
    """مكان الإعدادات والـ ffmpeg — برا التطبيق نفسه عشان مايتمسحوش مع أي تحديث."""
    if sys.platform == "darwin":
        d = os.path.expanduser("~/Library/Application Support/SoundLoader")
    elif os.name == "nt":
        d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "SoundLoader")
    else:
        d = os.path.expanduser("~/.config/soundloader")
    try:
        os.makedirs(d, exist_ok=True)
        return d
    except Exception:
        return APP_DIR


DATA_DIR = _data_dir()
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
# نقل الإعدادات من النسخة القديمة (فولدر Music) لو موجودة
for _old in (os.path.join(APP_DIR, "settings.json"),
             os.path.expanduser("~/Music/SoundCloud Downloader/settings.json")):
    if not os.path.exists(SETTINGS_PATH) and os.path.exists(_old) and _old != SETTINGS_PATH:
        try:
            shutil.copy2(_old, SETTINGS_PATH)
        except Exception:
            pass
# النسخة المستقلة (فيها Python جوه التطبيق): المكتبات جاهزة، وyt-dlp بيتحدّث لوحده في DATA_DIR/pylib
BUNDLED = os.environ.get("SOUNDLOADER_BUNDLED") == "1" or (
    os.name == "nt" and os.path.exists(os.path.join(APP_DIR, "..", "python", "python.exe")))
if os.name == "nt" and (sys.stdout is None or sys.stderr is None):
    # pythonw مافيهوش كونسول — نكتب السجل في ملف
    try:
        _logd = os.path.join(os.environ.get("LOCALAPPDATA", DATA_DIR), "SoundLoader")
        os.makedirs(_logd, exist_ok=True)
        _logf = open(os.path.join(_logd, "SoundLoader.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = _logf
        print("=====", time.strftime("%Y-%m-%d %H:%M:%S"), sys.executable)
    except Exception:
        pass
NO_WINDOW = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW: من غير ما يفتح شباك أسود
PYLIB = os.path.join(DATA_DIR, "pylib")
if BUNDLED and os.path.isdir(os.path.join(PYLIB, "yt_dlp")):
    sys.path.insert(0, PYLIB)
BUNDLED_FFMPEG = os.path.normpath(os.path.join(APP_DIR, "..", "ffmpeg"))

ICON_PATH = next((p for p in (os.path.join(APP_DIR, "AppIcon.icns"),
                              os.path.join(APP_DIR, "..", "AppIcon.icns")) if os.path.exists(p)), None)
ICO_PATH = next((p for p in (os.path.join(APP_DIR, "AppIcon.ico"),
                             os.path.join(APP_DIR, "..", "AppIcon.ico")) if os.path.exists(p)), None)

FORMATS = [
    {"id": "mp3_320", "name": "MP3", "q": "320 kbps", "codec": "mp3", "quality": "320",
     "note": "الأشهر — بيشتغل على أي جهاز"},
    {"id": "mp3_v0", "name": "MP3", "q": "V0 متغيرة", "codec": "mp3", "quality": "0",
     "note": "جودة عالية وحجم أصغر"},
    {"id": "m4a", "name": "M4A", "q": "AAC 256", "codec": "m4a", "quality": "256",
     "note": "مناسب لأجهزة أبل"},
    {"id": "opus", "name": "OPUS", "q": "أصغر حجم", "codec": "opus", "quality": "0",
     "note": "نفس صيغة ستريم ساوند كلاود"},
    {"id": "flac", "name": "FLAC", "q": "بدون فقد", "codec": "flac", "quality": None,
     "note": "للأرشفة — حجم كبير"},
    {"id": "wav", "name": "WAV", "q": "بدون ضغط", "codec": "wav", "quality": None,
     "note": "للمونتاج — حجم كبير جدًا"},
    {"id": "orig", "name": "الأصلي", "q": "بدون تحويل", "codec": None, "quality": None,
     "note": "الملف زي ما هو على ساوند كلاود"},
]
FMT = {f["id"]: f for f in FORMATS}
THUMB_OK = {"mp3", "m4a", "flac", "opus"}

DEFAULT_SETTINGS = {
    "format": "mp3_320",
    "outdir": os.path.join(os.path.expanduser("~"), "Music", "SoundCloud"),
    "subfolders": True,
    "numbering": True,
    "name_style": "title",          # title | artist_title
    "embed_cover": True,
    "skip_existing": True,
    "concurrency": 3,
    "history": [],
}

RESERVED = {"discover", "search", "stream", "you", "upload", "stations", "charts",
            "pages", "terms-of-use", "settings", "messages", "notifications", "people",
            "tags", "mobile", "jobs", "imprint", "popular", "signin", "logout"}

SECTIONS = [
    ("tracks", "تراكات", "التراكات"),
    ("albums", "ألبومات", "الألبومات"),
    ("sets", "بلاي ليستات", "البلاي ليستات"),
]

HARMLESS = ("ffprobe not found", "only available for registered users",
            "Falling back on generic", "impersonat")


# ================================================================ setup
def pip_install(*pkgs, quiet=True):
    cmd = [sys.executable, "-m", "pip", "install", "-U", *pkgs]
    if quiet:
        cmd.insert(4, "-q")
    return subprocess.call(cmd)


def notify(msg, title=APP_NAME):
    print(msg)
    if sys.platform == "darwin":
        try:
            subprocess.Popen(["osascript", "-e",
                              f'display notification "{msg}" with title "{title}"'])
        except Exception:
            pass


def ensure_packages():
    """الأساسي بيتثبت قبل ما النافذة تفتح (أول مرة بس)، والتحديثات بتحصل في الخلفية."""
    if BUNDLED:
        return
    needed = [("yt_dlp", "yt-dlp"), ("imageio_ffmpeg", "imageio-ffmpeg"), ("certifi", "certifi"),
              ("webview", "pywebview")]
    missing = [pkg for mod, pkg in needed if not _importable(mod)]
    if missing:
        notify("بنجهّز الأداة لأول مرة… ممكن تاخد دقيقة أو اتنين")
        subprocess.call([sys.executable, "-m", "pip", "install", "-U", *missing])
        importlib.invalidate_caches()


def _ver(v):
    try:
        return tuple(int(x) for x in re.findall(r"\d+", v))
    except Exception:
        return (0,)


def self_update_ytdlp():
    """تحديث yt-dlp من PyPI مباشرة (من غير pip) — للنسخة المستقلة."""
    import io
    import zipfile
    import urllib.request
    try:
        import yt_dlp.version as yv
        cur = yv.__version__
    except Exception:
        cur = "0"
    with urllib.request.urlopen("https://pypi.org/pypi/yt-dlp/json", timeout=20) as r:
        info = json.load(r)
    latest = info["info"]["version"]
    if _ver(latest) <= _ver(cur):
        return
    url = next(u["url"] for u in info["urls"] if u["filename"].endswith("py3-none-any.whl"))
    with urllib.request.urlopen(url, timeout=120) as r:
        data = r.read()
    tmp = PYLIB + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
    shutil.rmtree(PYLIB, ignore_errors=True)
    os.replace(tmp, PYLIB)
    print(f"yt-dlp اتحدّث من {cur} لـ {latest} (هيتطبّق من الفتحة الجاية)")


def background_updates():
    """تحديث yt-dlp (ساوند كلاود بيغيّر حاجات كتير) — بيتطبّق من الفتحة الجاية."""
    def run():
        time.sleep(8)
        if BUNDLED:
            try:
                self_update_ytdlp()
            except Exception as ex:
                print("تحديث yt-dlp فشل:", ex)
            return
        pip_install("yt-dlp")
        if not _importable("curl_cffi"):        # بيساعد في صفحات الفنانين
            pip_install("curl_cffi")
    threading.Thread(target=run, daemon=True).start()


def win_clipboard():
    """نص الحافظة على الويندوز (من غير PowerShell عشان مايفتحش شباك)."""
    import ctypes
    from ctypes import wintypes
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.GetClipboardData.restype = wintypes.HANDLE
    k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = [wintypes.HANDLE]
    k.GlobalUnlock.argtypes = [wintypes.HANDLE]
    if not u.OpenClipboard(None):
        return ""
    try:
        h = u.GetClipboardData(13)  # CF_UNICODETEXT
        if not h:
            return ""
        p = k.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else ""
        finally:
            k.GlobalUnlock(h)
    finally:
        u.CloseClipboard()


def win_branding():
    """أيقونة واسم التطبيق في شريط المهام بدل Python."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Khaled.SoundLoader")
    except Exception:
        pass


WINDOW = None
LOCK_PATH = os.path.join(DATA_DIR, "instance.json")


def bring_to_front():
    """يجيب نافذة التطبيق لقدّام (لما يتفتح من Finder أو Launchpad)."""
    try:
        if WINDOW is not None:
            WINDOW.restore()
            WINDOW.show()
    except Exception:
        pass
    if sys.platform == "darwin":
        try:
            from AppKit import NSApplication
            from PyObjCTools import AppHelper
            AppHelper.callAfter(lambda: NSApplication.sharedApplication().activateIgnoringOtherApps_(True))
        except Exception:
            pass


def other_instance_running():
    """لو التطبيق مفتوح بالفعل: نطلب منه ييجي لقدّام ونقفل النسخة الجديدة."""
    try:
        with open(LOCK_PATH, encoding="utf-8") as f:
            info = json.load(f)
        import urllib.request
        req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/activate", data=b"{}",
                                     headers={"X-Token": info["token"], "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def write_lock(port):
    try:
        with open(LOCK_PATH, "w", encoding="utf-8") as f:
            json.dump({"port": port, "token": TOKEN, "pid": os.getpid()}, f)
    except Exception:
        pass


def mac_branding():
    """اسم التطبيق وأيقونته في الـ Dock وشريط القوايم بدل «Python»."""
    if sys.platform != "darwin":
        return
    try:
        from Foundation import NSBundle
        b = NSBundle.mainBundle()
        info = b.localizedInfoDictionary() or b.infoDictionary()
        if info is not None:
            info["CFBundleName"] = APP_NAME
    except Exception:
        pass
    try:
        from AppKit import NSApplication, NSImage
        if ICON_PATH:
            img = NSImage.alloc().initWithContentsOfFile_(ICON_PATH)
            if img:
                NSApplication.sharedApplication().setApplicationIconImage_(img)
    except Exception:
        pass


def _importable(mod):
    try:
        importlib.import_module(mod)
        return True
    except Exception:
        return False


def fix_ssl_certs():
    try:
        import certifi
        ca = certifi.where()
        os.environ["SSL_CERT_FILE"] = ca
        os.environ["REQUESTS_CA_BUNDLE"] = ca
        import ssl
        ssl._create_default_https_context = lambda *a, **k: ssl.create_default_context(cafile=ca)
    except Exception:
        pass


def ffmpeg_dir():
    if os.path.exists(os.path.join(BUNDLED_FFMPEG, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")):
        return BUNDLED_FFMPEG
    if shutil.which("ffmpeg"):
        return None
    import imageio_ffmpeg
    src = imageio_ffmpeg.get_ffmpeg_exe()
    target_dir = os.path.join(DATA_DIR, "ffmpeg")
    os.makedirs(target_dir, exist_ok=True)
    dst = os.path.join(target_dir, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not os.path.exists(dst):
        shutil.copy2(src, dst)
        if os.name != "nt":
            os.chmod(dst, 0o755)
    return target_dir


def load_settings():
    s = dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    if s.get("format") not in FMT:
        s["format"] = DEFAULT_SETTINGS["format"]
    return s


def save_settings(s):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ================================================================ helpers
def resolve_short_link(url):
    if "on.soundcloud.com" not in url:
        return url
    try:
        import urllib.request
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.geturl()
    except Exception:
        return url


def artist_slug(url):
    m = re.match(r"https?://(?:www\.|m\.)?soundcloud\.com/([^/?#]+)/?"
                 r"(?:(?:tracks|albums|sets|popular-tracks|reposts|likes)/?)?(?:[?#].*)?$", url)
    if m and m.group(1).lower() not in RESERVED:
        return m.group(1)
    return None


def clean_title(t):
    return re.sub(r"\s*\((All|Tracks|Albums|Sets|Playlists)\)\s*$", "", t or "").strip()


def pick_art(info, size="t300x300"):
    if not info:
        return None
    thumbs = info.get("thumbnails") or []
    for th in thumbs:
        if th.get("id") == size and th.get("url"):
            return th["url"]
    url = info.get("thumbnail") or (thumbs[-1].get("url") if thumbs else None)
    if url:
        url = re.sub(r"-(large|original|t\d+x\d+|crop|small|badge|tiny|mini)\.(jpg|png)", f"-{size}.jpg", url)
    return url


def friendly_error(msg):
    m = str(msg)
    if "CERTIFICATE_VERIFY_FAILED" in m:
        return "مشكلة في شهادات الأمان (SSL). اقفل الأداة وافتحها تاني."
    if "404" in m or "Not Found" in m:
        return "الرابط ده مش موجود، أو برايفت، أو اتمسح."
    if "403" in m:
        return "ساوند كلاود رفض الطلب (403). استنى شوية وجرّب تاني."
    if "Unsupported URL" in m:
        return "الرابط ده مش مدعوم. استخدم رابط تراك أو بلاي ليست أو صفحة فنان من soundcloud.com"
    if "timed out" in m or "Connection" in m or "network" in m.lower():
        return "مشكلة في الاتصال بالإنترنت. اتأكد من النت وجرّب تاني."
    m = re.sub(r"\x1b\[[0-9;]*m", "", m)
    return m.replace("ERROR: ", "")


class QuietLogger:
    def __init__(self, app=None, track_id=None):
        self.app, self.track_id = app, track_id
        self.skipped = False
        self.last_error = None

    def debug(self, msg):
        if "has already been recorded in the archive" in msg:
            self.skipped = True

    def info(self, msg):
        self.debug(msg)

    def warning(self, msg):
        if self.app and not any(h in msg for h in HARMLESS):
            self.app.emit("log", level="warn", message=re.sub(r"\x1b\[[0-9;]*m", "", msg))

    def error(self, msg):
        self.last_error = re.sub(r"\x1b\[[0-9;]*m", "", msg)


# ================================================================ app core
class App:
    def __init__(self):
        self.lock = threading.Lock()
        self.events, self.seq = [], 0
        self.tracks = {}
        self.busy = None
        self.stop_event = threading.Event()
        self.settings = load_settings()
        self.last_poll = time.time() + 90
        self._gid = 0

    # ---------- events
    def emit(self, type_, **data):
        with self.lock:
            self.seq += 1
            self.events.append({"seq": self.seq, "type": type_, **data})
            if len(self.events) > 6000:
                self.events = self.events[-3000:]

    def _base(self, logger=None):
        return {"quiet": True, "no_warnings": False, "logger": logger or QuietLogger(self),
                "socket_timeout": 25, "retries": 5, "extractor_retries": 3}

    # ---------- api
    def api_init(self):
        return {"settings": self.settings, "formats": FORMATS, "version": VERSION,
                "platform": sys.platform, "name": APP_NAME}

    def api_activate(self):
        bring_to_front()
        return {"ok": True}

    def api_poll(self, since=0):
        self.last_poll = time.time()
        with self.lock:
            ev = [e for e in self.events if e["seq"] > since]
            return {"events": ev, "seq": self.seq, "busy": self.busy}

    def api_save_settings(self, settings):
        hist = self.settings.get("history", [])
        self.settings.update(settings or {})
        self.settings["history"] = hist
        save_settings(self.settings)
        return {"ok": True}

    def api_fetch(self, url):
        if self.busy:
            return {"ok": False, "error": "فيه عملية شغالة دلوقتي، استنى لما تخلص."}
        url = (url or "").strip()
        if "soundcloud.com" not in url:
            return {"ok": False, "error": "حط رابط من soundcloud.com"}
        self.busy = "fetch"
        threading.Thread(target=self._fetch_thread, args=(url,), daemon=True).start()
        return {"ok": True}

    def api_download(self, ids, settings=None):
        if self.busy:
            return {"ok": False, "error": "فيه عملية شغالة دلوقتي."}
        if settings:
            self.api_save_settings(settings)
        tracks = [self.tracks[i] for i in ids if i in self.tracks]
        if not tracks:
            return {"ok": False, "error": "مفيش تراكات محددة."}
        self.busy = "download"
        self.stop_event = threading.Event()
        threading.Thread(target=self._download_thread, args=(tracks, dict(self.settings)),
                         daemon=True).start()
        return {"ok": True}

    def api_stop(self):
        self.stop_event.set()
        return {"ok": True}

    def api_choose_folder(self, current=""):
        current = os.path.expanduser(current or "~")
        path = None
        try:
            if sys.platform == "darwin":
                loc = current if os.path.isdir(current) else os.path.expanduser("~")
                script = (f'POSIX path of (choose folder with prompt "اختار فولدر الحفظ" '
                          f'default location (POSIX file "{loc}"))')
                r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
                path = r.stdout.strip() or None
            elif os.name == "nt" and WINDOW is not None:
                import webview
                res = WINDOW.create_file_dialog(webview.FOLDER_DIALOG,
                                                directory=current if os.path.isdir(current) else os.path.expanduser("~"))
                path = (res[0] if isinstance(res, (list, tuple)) else res) if res else None
            else:
                code = ("import tkinter as t,tkinter.filedialog as f;r=t.Tk();r.withdraw();"
                        "r.attributes('-topmost',1);print(f.askdirectory(initialdir=%r) or '')" % current)
                r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
                path = r.stdout.strip() or None
        except Exception:
            path = None
        if path:
            path = path.rstrip("/\\") if len(path) > 3 else path
        return {"path": path}

    def api_open_path(self, path, reveal=False):
        path = os.path.expanduser(path or "")
        if not os.path.exists(path):
            return {"ok": False, "error": "الملف أو الفولدر مش موجود."}
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", path] if reveal else ["open", path])
            elif os.name == "nt":
                if reveal:
                    subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
                else:
                    os.startfile(path)
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(path) if reveal else path])
        except Exception as ex:
            return {"ok": False, "error": str(ex)}
        return {"ok": True}

    def api_clipboard(self):
        txt = ""
        try:
            if sys.platform == "darwin":
                txt = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout
            elif os.name == "nt":
                txt = win_clipboard()
            else:
                txt = subprocess.run(["xclip", "-o", "-selection", "clipboard"],
                                     capture_output=True, text=True).stdout
        except Exception:
            pass
        return {"text": (txt or "").strip()}

    def api_preview(self, id):
        t = self.tracks.get(id)
        if not t:
            return {"ok": False, "error": "التراك مش موجود."}
        import yt_dlp
        opts = {**self._base(QuietLogger()),
                "format": "bestaudio[protocol=http][ext=mp3]/bestaudio[ext=mp3]/bestaudio[ext=m4a]/bestaudio"}
        try:
            with yt_dlp.YoutubeDL(opts) as y:
                info = y.extract_info(t["url"], download=False)
            return {"ok": True, "url": info.get("url"), "protocol": info.get("protocol"),
                    "ext": info.get("ext")}
        except Exception as ex:
            return {"ok": False, "error": friendly_error(ex)}

    def api_remove_history(self, url):
        self.settings["history"] = [h for h in self.settings.get("history", []) if h.get("url") != url]
        save_settings(self.settings)
        return {"history": self.settings["history"]}

    # ---------- fetch
    def _fetch_thread(self, url):
        try:
            data = self._do_fetch(url)
            if data:
                self.emit("loaded", data=data)
                self._add_history(url, data)
        except Exception as ex:
            self.emit("error", message=friendly_error(ex))
        finally:
            self.busy = None
            self.emit("idle")

    def _add_history(self, url, data):
        h = [x for x in self.settings.get("history", []) if x.get("url") != url]
        h.insert(0, {"url": url, "title": data.get("title"), "mode": data.get("mode"),
                     "art": data.get("art"), "count": data.get("count"), "ts": int(time.time())})
        self.settings["history"] = h[:12]
        save_settings(self.settings)
        self.emit("history", history=self.settings["history"])

    def _new_track(self, info, url, folder, index, numbered=True, album=None, album_artist=None):
        tid = f"t{len(self.tracks) + 1}"
        t = {
            "id": tid,
            "title": info.get("title") or info.get("id") or "—",
            "artist": info.get("uploader") or info.get("artist") or "",
            "duration": info.get("duration"),
            "url": info.get("webpage_url") or url,
            "art": pick_art(info, "t300x300"),
            "plays": info.get("view_count"),
            "likes": info.get("like_count"),
            "genre": (info.get("genres") or [None])[0] if info.get("genres") else info.get("genre"),
            "folder": folder,
            "index": index,
            "numbered": numbered,
            "album": album,
            "album_artist": album_artist,
        }
        self.tracks[tid] = t
        return tid

    def _resolve_many(self, urls, label):
        """يجيب بيانات كل تراك (اسم، فنان، مدة، غلاف، استماعات) بالتوازي من غير تنزيل."""
        import yt_dlp
        n = len(urls)
        out = [None] * n
        done = [0]
        lk = threading.Lock()
        tl = threading.local()
        self.emit("fetch_progress", label=label, done=0, total=n)

        def work(i):
            if not hasattr(tl, "y"):
                tl.y = yt_dlp.YoutubeDL({**self._base(QuietLogger()), "ignoreerrors": True})
            try:
                out[i] = tl.y.extract_info(urls[i], download=False, process=False) if urls[i] else None
            except Exception:
                out[i] = None
            with lk:
                done[0] += 1
                k = done[0]
            if k % 2 == 0 or k == n:
                self.emit("fetch_progress", label=label, done=k, total=n)

        if n:
            with ThreadPoolExecutor(max_workers=8) as ex:
                list(ex.map(work, range(n)))
        failed = sum(1 for x in out if not x)
        if failed:
            self.emit("log", level="warn", message=f"{failed} تراك مقدرتش أقرا بياناتهم في «{label}» (ممكن يكونوا برايفت أو اتمسحوا).")
        return out

    def _do_fetch(self, url):
        import yt_dlp
        self.tracks = {}
        self._gid = 0
        url = resolve_short_link(url)
        slug = artist_slug(url)
        if slug:
            return self._fetch_artist(slug)

        self.emit("fetch_progress", label="بيقرا الرابط", done=0, total=0)
        logger = QuietLogger(self)
        with yt_dlp.YoutubeDL({**self._base(logger), "extract_flat": "in_playlist"}) as y:
            info = y.extract_info(url, download=False)
        if not info:
            raise Exception(logger.last_error or "مقدرتش أقرا الرابط.")

        if info.get("_type") == "playlist" or info.get("entries") is not None:
            entries = [e for e in (info.get("entries") or []) if e]
            urls = [e.get("url") or e.get("webpage_url") for e in entries]
            title = info.get("title") or "SoundCloud"
            artist = info.get("uploader") or ""
            is_album = (info.get("album_type") or "").lower() in ("album", "ep", "single", "compilation")
            infos = self._resolve_many(urls, "التراكات")
            tids = [self._new_track(inf, u, [title], i, True, title, artist)
                    for i, (inf, u) in enumerate(zip(infos, urls), 1) if inf]
            art = pick_art(info, "t500x500") or (self.tracks[tids[0]]["art"] if tids else None)
            return {
                "mode": "album" if is_album else "playlist",
                "title": title, "artist": artist, "art": art, "count": len(tids),
                "sections": [{"key": "main", "label": "التراكات",
                              "items": [{"type": "track", "id": t} for t in tids]}],
                "tracks": {t: self.tracks[t] for t in tids},
            }

        tid = self._new_track(info, url, [], None, False)
        t = self.tracks[tid]
        return {
            "mode": "track", "title": t["title"], "artist": t["artist"],
            "art": pick_art(info, "t500x500") or t["art"], "count": 1,
            "sections": [{"key": "main", "label": "التراك", "items": [{"type": "track", "id": tid}]}],
            "tracks": {tid: t},
        }

    def _artist_profile(self, root, slug):
        """صورة الفنان والبانر وعدد المتابعين (لو ساوند كلاود سمح)."""
        import yt_dlp
        try:
            with yt_dlp.YoutubeDL(self._base(QuietLogger())) as y:
                ie = y.get_info_extractor("Soundcloud")
                ie.initialize()
                u = ie._call_api(ie._resolv_url(root), slug, headers=getattr(ie, "_HEADERS", {}))
            visuals = ((u.get("visuals") or {}).get("visuals") or [])
            avatar = u.get("avatar_url")
            if avatar:
                avatar = re.sub(r"-large\.(jpg|png)", r"-t500x500.\1", avatar)
            return {
                "name": u.get("username") or slug,
                "avatar": avatar,
                "banner": visuals[0].get("visual_url") if visuals else None,
                "followers": u.get("followers_count"),
                "track_count": u.get("track_count"),
                "city": u.get("city"),
                "verified": u.get("verified"),
                "description": (u.get("description") or "")[:400],
            }
        except Exception:
            return {"name": None}

    def _fetch_artist(self, slug):
        import yt_dlp
        root = f"https://soundcloud.com/{slug}"
        self.emit("fetch_progress", label="بيقرا صفحة الفنان", done=0, total=0)
        profile = self._artist_profile(root, slug)
        name = profile.get("name")
        sections = []
        first_art = None

        logger = QuietLogger(self)
        with yt_dlp.YoutubeDL({**self._base(logger), "extract_flat": "in_playlist"}) as fy:
            for key, folder_name, label in SECTIONS:
                self.emit("fetch_progress", label=f"بيقرا {label}", done=0, total=0)
                try:
                    info = fy.extract_info(f"{root}/{key}", download=False)
                except Exception as ex:
                    self.emit("log", level="warn", message=f"{label}: {friendly_error(ex)}")
                    continue
                if not info:
                    continue
                if key == "tracks" and not name:
                    name = clean_title(info.get("title")) or slug
                name = name or slug
                entries = [e for e in (info.get("entries") or []) if e]
                if not entries:
                    continue

                if key == "tracks":
                    urls = [e.get("url") for e in entries]
                    infos = self._resolve_many(urls, label)
                    tids = [self._new_track(inf, u, [name, folder_name], i, True, None, name)
                            for i, (inf, u) in enumerate(zip(infos, urls), 1) if inf]
                    if tids:
                        first_art = first_art or self.tracks[tids[0]]["art"]
                        sections.append({"key": key, "label": label,
                                         "items": [{"type": "track", "id": t} for t in tids]})
                else:
                    groups = []
                    for j, e in enumerate(entries, 1):
                        gname = e.get("title") or f"#{j}"
                        self.emit("fetch_progress", label=f"{label}: {gname}", done=j - 1, total=len(entries))
                        try:
                            s = fy.extract_info(e.get("url"), download=False)
                        except Exception:
                            s = None
                        if not s:
                            continue
                        gtitle = s.get("title") or gname
                        surls = [x.get("url") for x in (s.get("entries") or []) if x]
                        sinfos = self._resolve_many(surls, f"{label}: {gtitle}")
                        tids = [self._new_track(inf, u, [name, folder_name, gtitle], i, True, gtitle, name)
                                for i, (inf, u) in enumerate(zip(sinfos, surls), 1) if inf]
                        if not tids:
                            continue
                        self._gid += 1
                        groups.append({
                            "type": "group", "id": f"g{self._gid}", "title": gtitle,
                            "kind": (s.get("album_type") or ("album" if key == "albums" else "playlist")),
                            "art": pick_art(s, "t300x300") or self.tracks[tids[0]]["art"],
                            "tracks": tids,
                        })
                    if groups:
                        sections.append({"key": key, "label": label, "items": groups})

        if not sections:
            raise Exception(logger.last_error or "مالقيتش حاجة عامة في صفحة الفنان دي.")
        art = profile.get("avatar") or first_art
        return {
            "mode": "artist", "title": name, "artist": name, "art": art,
            "banner": profile.get("banner"), "profile": profile,
            "count": len(self.tracks),
            "sections": sections, "tracks": dict(self.tracks),
        }

    # ---------- download
    def _download_thread(self, tracks, st):
        try:
            self._do_download(tracks, st)
        except Exception as ex:
            self.emit("error", message=friendly_error(ex))
        finally:
            self.busy = None
            self.emit("idle")

    def _do_download(self, tracks, st):
        import yt_dlp
        from yt_dlp.utils import sanitize_filename
        from yt_dlp.postprocessor.common import PostProcessor

        class SetMeta(PostProcessor):
            def __init__(self, ydl, meta):
                super().__init__(ydl)
                self.meta = meta

            def run(self, info):
                info.update({k: v for k, v in self.meta.items() if v})
                return [], info

        fmt = FMT.get(st.get("format")) or FMT["mp3_320"]
        codec, quality = fmt["codec"], fmt["quality"]
        outdir = os.path.expanduser(st.get("outdir") or DEFAULT_SETTINGS["outdir"])
        os.makedirs(outdir, exist_ok=True)
        loc = ffmpeg_dir()
        archive = os.path.join(outdir, ".soundloader-archive.txt") if st.get("skip_existing") else None
        embed = bool(st.get("embed_cover")) and codec in THUMB_OK
        workers = max(1, min(4, int(st.get("concurrency") or 1)))
        stop = self.stop_event
        counts = {"done": 0, "failed": 0, "skipped": 0, "cancelled": 0}
        folders = set()
        clk = threading.Lock()

        self.emit("dl_start", total=len(tracks), ids=[t["id"] for t in tracks])
        for t in tracks:
            self.emit("track_state", id=t["id"], state="queued")

        def one(t):
            tid = t["id"]
            if stop.is_set():
                with clk:
                    counts["cancelled"] += 1
                self.emit("track_state", id=tid, state="cancelled")
                return
            folder = t["folder"] if st.get("subfolders") else []
            target = os.path.join(outdir, *[sanitize_filename(f) for f in folder])
            os.makedirs(target, exist_ok=True)
            with clk:
                folders.add(target)
            name = ""
            if st.get("numbering") and t.get("numbered") and t.get("index"):
                name += f"{int(t['index']):03d} - "
            if st.get("name_style") == "artist_title":
                name += "%(uploader&{} - |)s"
            name += "%(title)s.%(ext)s"

            pps = []
            if codec:
                pp = {"key": "FFmpegExtractAudio", "preferredcodec": codec}
                if quality:
                    pp["preferredquality"] = quality
                pps.append(pp)
            pps.append({"key": "FFmpegMetadata", "add_metadata": True})
            if embed:
                pps.insert(0, {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"})
                pps.append({"key": "EmbedThumbnail"})

            last = {"pct": -1, "path": None}

            def hook(d):
                if stop.is_set():
                    raise yt_dlp.utils.DownloadCancelled()
                if d["status"] == "downloading":
                    pct = None
                    if d.get("fragment_count"):
                        pct = 100.0 * (d.get("fragment_index") or 0) / d["fragment_count"]
                    else:
                        tot = d.get("total_bytes") or d.get("total_bytes_estimate")
                        if tot:
                            pct = 100.0 * (d.get("downloaded_bytes") or 0) / tot
                    if pct is not None and int(pct) != last["pct"]:
                        last["pct"] = int(pct)
                        self.emit("progress", id=tid, pct=round(pct, 1), speed=d.get("speed"))
                elif d["status"] == "finished":
                    self.emit("track_state", id=tid, state="converting")

            def pphook(d):
                if d.get("status") == "finished":
                    fp = (d.get("info_dict") or {}).get("filepath")
                    if fp:
                        last["path"] = fp

            logger = QuietLogger(self, tid)
            opts = {
                **self._base(logger),
                "format": "bestaudio/best",
                "outtmpl": os.path.join(target, name),
                "noplaylist": True,
                "writethumbnail": embed,
                "windowsfilenames": True,
                "postprocessors": pps,
                "progress_hooks": [hook],
                "postprocessor_hooks": [pphook],
                "fragment_retries": 10,
            }
            if archive:
                opts["download_archive"] = archive
            if loc:
                opts["ffmpeg_location"] = loc

            self.emit("track_state", id=tid, state="downloading")
            state, err = "failed", None
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    meta = {"album": t.get("album"), "album_artist": t.get("album_artist"),
                            "track_number": t.get("index") if t.get("numbered") else None}
                    if any(meta.values()):
                        ydl.add_post_processor(SetMeta(ydl, meta), when="pre_process")
                    rc = ydl.download([t["url"]])
                if logger.skipped:
                    state = "skipped"
                elif rc == 0:
                    state = "done"
                else:
                    err = logger.last_error
            except yt_dlp.utils.DownloadCancelled:
                state = "cancelled"
            except Exception as ex:
                err = str(ex)
            with clk:
                counts[{"done": "done", "skipped": "skipped", "cancelled": "cancelled"}.get(state, "failed")] += 1
            self.emit("track_state", id=tid, state=state, path=last["path"],
                      error=friendly_error(err) if err else None)

        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(one, tracks))

        open_dir = os.path.commonpath(list(folders)) if folders else outdir
        self.emit("all_done", folder=open_dir, **counts)


# ================================================================ http server
APP = None
TOKEN = secrets.token_urlsafe(24)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/index.html"):
            try:
                with open(UI_PATH, encoding="utf-8") as f:
                    html = f.read().replace("__TOKEN__", TOKEN)
            except Exception as ex:
                html = f"<h1>ملف الواجهة ui.html مش موجود</h1><p>{ex}</p>"
            self._send(200, html, "text/html; charset=utf-8")
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/api/") or self.headers.get("X-Token") != TOKEN:
            self._send(403, {"error": "forbidden"})
            return
        fn = getattr(APP, "api_" + self.path[5:].split("?")[0], None)
        if not fn:
            self._send(404, {"error": "unknown"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            args = json.loads(self.rfile.read(n) or b"{}") if n else {}
            res = fn(**args)
        except Exception as ex:
            res = {"ok": False, "error": str(ex)}
        self._send(200, res)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main():
    global APP, WINDOW
    if other_instance_running():
        print("التطبيق مفتوح بالفعل — جبناه لقدّام.")
        return
    ensure_packages()
    fix_ssl_certs()
    APP = App()
    port = free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    write_lock(port)
    url = f"http://127.0.0.1:{port}/"
    print(f"{APP_NAME} شغال على {url}")

    background_updates()
    if "--browser" not in sys.argv:
        try:
            import webview
            print("pywebview", getattr(webview, "__version__", "?"))
            mac_branding()
            win_branding()
            print("branding ok")
            WINDOW = webview.create_window(APP_NAME, url, width=1340, height=880, min_size=(1040, 680),
                                           background_color="#0e0e10")
            WINDOW.events.shown += bring_to_front
            WINDOW.events.loaded += bring_to_front
            if os.name == "nt":
                try:
                    webview.start(gui="edgechromium", icon=ICO_PATH)
                except TypeError:
                    webview.start(gui="edgechromium")
            else:
                webview.start()
            os._exit(0)
        except Exception as ex:
            import traceback
            traceback.print_exc()
            print("مقدرتش أفتح النافذة، هفتح في المتصفح بدلها:", ex)

    webbrowser.open(url)
    # في وضع المتصفح: نقفل لوحدنا لو الصفحة اتقفلت
    while True:
        time.sleep(5)
        if time.time() - APP.last_poll > 60 and not APP.busy:
            print("الصفحة اتقفلت — إنهاء.")
            os._exit(0)


if __name__ == "__main__":
    main()
