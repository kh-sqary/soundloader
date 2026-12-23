#!/bin/bash
# يجمّع «ساوند لودر.app» مستقل: Python + المكتبات + ffmpeg، ويطلّع DMG
# الاستخدام: build_app.sh <arm64|x86_64> <version> <build> <ffmpeg_dir>
set -euo pipefail
ARCH="$1"; VERSION="$2"; BUILD="$3"; FFDIR="$4"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DIST="$ROOT/dist"; rm -rf "$DIST"; mkdir -p "$DIST"
APPN="ساوند لودر.app"
C="$DIST/stage/$APPN/Contents"
mkdir -p "$C/MacOS" "$C/Resources/app" "$C/Resources/ffmpeg"

echo "::group::python"
PBS_ARCH=$([ "$ARCH" = arm64 ] && echo aarch64 || echo x86_64)
URL=$(curl -fsSL -H "Authorization: Bearer ${GH_TOKEN:-}" \
  https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest \
  | python3 -c "import json,sys,re;d=json.load(sys.stdin);print(next(a['browser_download_url'] for a in d['assets'] if re.match(r'cpython-3\.12\.\d+\+\d+-$PBS_ARCH-apple-darwin-install_only_stripped\.tar\.gz$',a['name'])))")
echo "$URL"
curl -fsSL "$URL" | tar xz -C "$C/Resources"     # → Resources/python
PY="$C/Resources/python/bin/python3"
"$PY" -m pip install --no-compile --disable-pip-version-check -q \
  yt-dlp certifi curl_cffi mutagen pywebview
"$PY" -c "import yt_dlp, webview, certifi, curl_cffi, AppKit, WebKit; print('imports ok', yt_dlp.version.__version__)"
echo "::endgroup::"

echo "::group::trim"
PL="$C/Resources/python/lib/python3.12"
rm -rf "$PL"/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3,pydoc_data} "$PL"/config-3.12-darwin
rm -rf "$C/Resources/python"/{include,share} "$C/Resources/python/lib"/{tcl*,tk*,itcl*,thread*,libtcl*,libtk*,pkgconfig}
rm -f "$PL"/lib-dynload/_tkinter*.so
rm -rf "$PL"/site-packages/{pip,pip-*,setuptools,setuptools-*,_distutils_hack,pkg_resources}
find "$C/Resources/python" -name "__pycache__" -type d -prune -exec rm -rf {} +
find "$C/Resources/python" -name "tests" -path "*site-packages*" -type d -prune -exec rm -rf {} + || true
rm -f "$C/Resources/python/bin"/{idle*,pydoc*,pip*,2to3*,python3*-config}
"$PY" -c "import yt_dlp, webview, certifi, curl_cffi, mutagen; print('still ok after trim')"
du -sh "$C/Resources/python"
echo "::endgroup::"

echo "::group::assemble"
cp "$ROOT/desktop/mac/SoundLoader" "$C/MacOS/SoundLoader"; chmod +x "$C/MacOS/SoundLoader"
sed -e "s/@VERSION@/$VERSION/" -e "s/@BUILD@/$BUILD/" "$ROOT/desktop/mac/Info.plist" > "$C/Info.plist"
cp "$ROOT/desktop/soundloader.py" "$ROOT/desktop/ui.html" "$C/Resources/app/"
cp "$ROOT/assets/AppIcon.icns" "$C/Resources/AppIcon.icns"
cp "$ROOT/assets/AppIcon.icns" "$C/Resources/app/AppIcon.icns"
cp "$FFDIR/ffmpeg" "$C/Resources/ffmpeg/ffmpeg"; chmod +x "$C/Resources/ffmpeg/ffmpeg"
cp "$ROOT/desktop/mac/LICENSES.txt" "$C/Resources/LICENSES.txt"
echo "::endgroup::"

echo "::group::smoke test"
# مهم: ولا ملف يتكتب جوه التطبيق (الـ pyc كانت بتبوّظ التوقيع → «التطبيق تالف»)
PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX="$(mktemp -d)" SOUNDLOADER_BUNDLED=1 "$PY" - <<PYEOF
import os, sys, subprocess
sys.path.insert(0, "$C/Resources/app")
os.environ["SOUNDLOADER_BUNDLED"] = "1"
import importlib.util
spec = importlib.util.spec_from_file_location("sl", "$C/Resources/app/soundloader.py")
sl = importlib.util.module_from_spec(spec); spec.loader.exec_module(sl)
print("ffmpeg dir:", sl.ffmpeg_dir())
import yt_dlp
from yt_dlp.postprocessor import FFmpegPostProcessor
pp = FFmpegPostProcessor(yt_dlp.YoutubeDL({"ffmpeg_location": sl.ffmpeg_dir()}))
print("ffmpeg available to yt-dlp:", pp.available)
assert pp.available
PYEOF
echo "::endgroup::"

echo "::group::sign"
# أي ملفات مؤقتة أو إضافية تتشال قبل التوقيع
find "$DIST/stage/$APPN" -name "__pycache__" -type d -prune -exec rm -rf {} +
find "$DIST/stage/$APPN" -name ".DS_Store" -delete
xattr -cr "$DIST/stage/$APPN"
codesign --force --deep --sign - "$DIST/stage/$APPN"
codesign --verify --deep --strict --verbose=2 "$DIST/stage/$APPN"
du -sh "$DIST/stage/$APPN"
echo "::endgroup::"

echo "::group::dmg"
NAME="SoundLoader-mac-$VERSION-$([ "$ARCH" = arm64 ] && echo apple-silicon || echo intel).dmg"
# خلفية بالخطوات (عادية + Retina في ملف tiff واحد)
BG="$DIST/background.tiff"
tiffutil -cathidpicheck "$ROOT/desktop/mac/dmg/background.png" "$ROOT/desktop/mac/dmg/background@2x.png" -out "$BG"
python3 -m venv "$DIST/dmgvenv" && "$DIST/dmgvenv/bin/pip" install -q "dmgbuild==1.6.5"
# hdiutil ساعات بيقول "Resource busy" على أجهزة GitHub — نحاول كذا مرة
for i in 1 2 3 4 5 6; do
  if "$DIST/dmgvenv/bin/dmgbuild" -s "$ROOT/desktop/mac/dmg/settings.py" \
       -D app="$DIST/stage/$APPN" -D bg="$BG" "ساوند لودر" "$DIST/$NAME"; then break; fi
  echo "dmgbuild failed (try $i), retrying…"; rm -f "$DIST/$NAME"; sleep $((i*5))
  [ "$i" = 6 ] && exit 1
done
echo "--- size breakdown ---"
du -sh "$C/Resources/python/lib/python3.12/site-packages"/* 2>/dev/null | sort -rh | head -12
du -sh "$C/Resources/ffmpeg/ffmpeg"
ls -la "$DIST/$NAME"
echo "--- verify app inside the DMG ---"
MNT="$(mktemp -d)"
hdiutil attach -nobrowse -readonly -mountpoint "$MNT" "$DIST/$NAME" >/dev/null
codesign --verify --deep --strict --verbose=2 "$MNT/$APPN"
ls -la "$MNT" "$MNT/.background" 2>/dev/null || true
[ -L "$MNT/Applications" ] || { echo "Applications link missing"; exit 1; }
spctl --assess --type execute -vv "$MNT/$APPN" 2>&1 || true   # هيرفض (مش موثّق) بس المهم مايقولش "damaged"
hdiutil detach "$MNT" >/dev/null
echo "DMG=$DIST/$NAME" >> "${GITHUB_ENV:-/dev/null}"
echo "::endgroup::"
