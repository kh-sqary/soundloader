#!/bin/bash
# ساوند لودر — تثبيت بأمر واحد على الماك
#   curl -fsSL https://kh-sqary.github.io/soundloader/install.sh | bash
# بينزّل أحدث نسخة، ويحطها في Applications، ويفتحها — من غير تحذيرات.
set -euo pipefail

REPO="kh-sqary/soundloader"
APP="ساوند لودر.app"
DEST="/Applications"

O=$'\033[38;5;208m'; G=$'\033[32m'; R=$'\033[31m'; B=$'\033[1m'; N=$'\033[0m'
say()  { printf "%s\n" "$*"; }
fail() { printf "\n${R}✗ %s${N}\n\n" "$*" >&2; exit 1; }

say ""
say "${O}${B}  ♪  ساوند لودر${N}"
say "     تثبيت أحدث نسخة…"
say ""

[ "$(uname -s)" = "Darwin" ] || fail "الأمر ده للماك بس."

# نوع الجهاز
if [ "$(uname -m)" = "arm64" ] || [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = "1" ]; then
  KIND="apple-silicon"; KIND_AR="Apple Silicon"
else
  KIND="intel"; KIND_AR="Intel"
fi
say "  • الجهاز: ${KIND_AR}"

# رابط أحدث نسخة
API="https://api.github.com/repos/${REPO}/releases?per_page=30"
URL=$(curl -fsSL "$API" | grep -o "https://[^\"]*/mac-v[^\"]*-${KIND}\.dmg" | head -1 || true)
[ -n "$URL" ] || fail "مقدرتش ألاقي نسخة للتنزيل. اتأكد من النت وجرّب تاني."
VER=$(printf "%s" "$URL" | sed -E 's#.*/mac-v([^/]+)/.*#\1#')
say "  • النسخة: ${VER}"

TMP="$(mktemp -d)"
MNT="$TMP/mnt"
cleanup() { hdiutil detach "$MNT" -quiet >/dev/null 2>&1 || true; rm -rf "$TMP"; }
trap cleanup EXIT

say "  • بينزّل…"
curl -fL --progress-bar -o "$TMP/sl.dmg" "$URL" || fail "التنزيل وقف. اتأكد من النت وجرّب تاني."

say "  • بيثبّت في Applications…"
mkdir -p "$MNT"
hdiutil attach "$TMP/sl.dmg" -nobrowse -readonly -mountpoint "$MNT" -quiet || fail "مقدرتش أفتح ملف التطبيق."
[ -d "$MNT/$APP" ] || fail "ملف التطبيق ناقص."

# لو مفتوح، نقفله قبل ما نستبدله
osascript -e 'tell application id "com.khaled.soundloader" to quit' >/dev/null 2>&1 || true
pkill -f "Resources/app/soundloader.py" >/dev/null 2>&1 || true
sleep 1

if [ ! -w "$DEST" ]; then
  say "  • فولدر Applications محتاج صلاحية — اكتب باسورد الجهاز لو طلبه:"
  SUDO="sudo"
else
  SUDO=""
fi
$SUDO rm -rf "$DEST/$APP"
$SUDO ditto "$MNT/$APP" "$DEST/$APP" || fail "مقدرتش أنسخ التطبيق لـ Applications."
$SUDO xattr -dr com.apple.quarantine "$DEST/$APP" >/dev/null 2>&1 || true

# النسخة القديمة اللي كانت محتاجة Python (لو موجودة في ~/Applications)
if [ -d "$HOME/Applications/$APP" ] && [ ! -d "$HOME/Applications/$APP/Contents/Resources/python" ]; then
  rm -rf "$HOME/Applications/$APP" || true
fi

say ""
say "${G}${B}  ✓ اتثبّت ساوند لودر ${VER}${N}"
say "    هتلاقيه في Applications وفي Launchpad."
say ""
open "$DEST/$APP"
