#!/bin/bash
# يجمّع ساوند لودر للويندوز: Python مدمج + المكتبات + ffmpeg.exe، ويطلّع ملف تثبيت (Inno Setup)
# بيشتغل على GitHub (windows) في Git Bash.  الاستخدام: build_app.sh <version> <ffmpeg_dir>
set -euo pipefail
VERSION="$1"; FFDIR="$2"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DIST="$ROOT/dist"; rm -rf "$DIST"; mkdir -p "$DIST"
S="$DIST/stage"; mkdir -p "$S/app" "$S/ffmpeg"

echo "::group::python"
URL=$(curl -fsSL -H "Authorization: Bearer ${GH_TOKEN:-}" \
  https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest \
  | python -c "import json,sys,re;d=json.load(sys.stdin);print(next(a['browser_download_url'] for a in d['assets'] if re.match(r'cpython-3\.12\.\d+\+\d+-x86_64-pc-windows-msvc-install_only_stripped\.tar\.gz$',a['name'])))")
echo "$URL"
curl -fsSL -o "$DIST/py.tgz" "$URL"
tar xzf "$DIST/py.tgz" -C "$S"          # → stage/python
PY="$S/python/python.exe"
"$PY" -m pip install --no-compile --disable-pip-version-check -q yt-dlp certifi curl_cffi mutagen pywebview
"$PY" -c "import yt_dlp, webview, certifi, curl_cffi, mutagen, clr; print('imports ok', yt_dlp.version.__version__)"
echo "::endgroup::"

echo "::group::trim"
L="$S/python/Lib"
rm -rf "$L"/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3,pydoc_data} "$S/python"/{include,tcl,Scripts}
rm -f "$S/python/DLLs"/{_tkinter.pyd,tcl86t.dll,tk86t.dll}
rm -rf "$L"/site-packages/{pip,pip-*,setuptools,setuptools-*,_distutils_hack,pkg_resources}
find "$S/python" -name "__pycache__" -type d -prune -exec rm -rf {} +
"$PY" -c "import yt_dlp, webview, certifi, curl_cffi, mutagen; print('still ok after trim')"
du -sh "$S/python"
echo "::endgroup::"

echo "::group::assemble"
cp "$S/python/pythonw.exe" "$S/python/SoundLoader.exe"
curl -fsSL -o "$DIST/rcedit.exe" https://github.com/electron/rcedit/releases/download/v2.0.0/rcedit-x64.exe
"$DIST/rcedit.exe" "$S/python/SoundLoader.exe" --set-icon "$ROOT/assets/AppIcon.ico" \
  --set-version-string FileDescription "SoundLoader" --set-version-string ProductName "SoundLoader" \
  --set-version-string CompanyName "Khaled Shaaban" --set-file-version "$VERSION" --set-product-version "$VERSION"
cp "$ROOT/desktop/soundloader.py" "$ROOT/desktop/ui.html" "$ROOT/assets/AppIcon.ico" "$S/app/"
cp "$ROOT/assets/AppIcon.ico" "$S/AppIcon.ico"
cp "$FFDIR/ffmpeg.exe" "$S/ffmpeg/ffmpeg.exe"
cp "$ROOT/desktop/mac/LICENSES.txt" "$S/LICENSES.txt"
"$S/ffmpeg/ffmpeg.exe" -hide_banner -version | head -1
echo "::endgroup::"

echo "::group::smoke test (قبل التثبيت)"
PYTHONDONTWRITEBYTECODE=1 "$PY" - "$S/app/soundloader.py" <<'PYEOF'
import sys, importlib.util
spec = importlib.util.spec_from_file_location("sl", sys.argv[1])
sl = importlib.util.module_from_spec(spec); spec.loader.exec_module(sl)
print("bundled:", sl.BUNDLED, "ffmpeg dir:", sl.ffmpeg_dir())
assert sl.BUNDLED
import yt_dlp
from yt_dlp.postprocessor import FFmpegPostProcessor
pp = FFmpegPostProcessor(yt_dlp.YoutubeDL({"ffmpeg_location": sl.ffmpeg_dir()}))
print("ffmpeg available to yt-dlp:", pp.available); assert pp.available
PYEOF
echo "::endgroup::"

echo "::group::installer"
ISCC="/c/Program Files (x86)/Inno Setup 6/ISCC.exe"
[ -x "$ISCC" ] || { choco install innosetup -y --no-progress >/dev/null; }
MSYS2_ARG_CONV_EXCL="*" "$ISCC" -Q "-DAppVer=$VERSION" "-DSrc=$(cygpath -w "$S")" "-DOut=$(cygpath -w "$DIST")" "$(cygpath -w "$ROOT/desktop/windows/SoundLoader.iss")"
rm -f "$DIST/rcedit.exe"
SETUP="$(ls "$DIST"/SoundLoader-windows-*-setup.exe)"; ls -la "$SETUP"
echo "SETUP=$(cygpath -w "$SETUP")" >> "${GITHUB_ENV:-/dev/null}"
echo "::endgroup::"
