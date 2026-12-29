#!/bin/bash
# Tries the finished .dmg on a real Mac: opens it, checks the signature, reads a test image with the bundled
# Python and models offline, then starts the app and asks its backend a question.
# Used by the cloud build (a GitHub macOS runner is a real Apple Silicon Mac), and works on your own Mac too.
#
#   build/smoke_test_mac.sh [path/to/WiWiPhotography-x.y.z-arm64.dmg]
set -u
cd "$(dirname "$0")/.."
OUT="${FASTDOCS_WORK:-$HOME/fdbuild}/out"
DMG="${1:-$(ls "$OUT"/WiWiPhotography-*-arm64.dmg 2>/dev/null | head -1)}"
[ -f "$DMG" ] || { echo "No .dmg found in $OUT"; exit 1; }
fail=0
check() { if [ "$1" -eq 0 ]; then echo "PASS $2"; else echo "FAIL $2"; fail=1; fi; }

WORKDIR=$(mktemp -d)
MNT="$WORKDIR/mnt"; mkdir -p "$MNT"
hdiutil attach "$DMG" -mountpoint "$MNT" -nobrowse -quiet; check $? "the .dmg opens"
[ -d "$MNT/WiWiPhotography.app" ]; check $? "it contains WiWiPhotography.app"
[ -e "$MNT/Applications" ]; check $? "...and the Applications shortcut for drag-and-drop"
cp -R "$MNT/WiWiPhotography.app" "$WORKDIR/"
hdiutil detach "$MNT" -quiet
APP="$WORKDIR/WiWiPhotography.app"
RES="$APP/Contents/Resources"
STAMP="$WORKDIR/.stamp"; touch "$STAMP"   # anything inside the app modified after this moment was changed by us or by the app

# A signed app must stay exactly as it was built. If the signature breaks, say which files changed.
signature_still_valid() {
  if codesign --verify --deep --strict "$APP" 2> "$WORKDIR/verify.err"; then
    check 0 "$1"
  else
    check 1 "$1"
    echo "    codesign says: $(head -2 "$WORKDIR/verify.err" | tr '\n' ' ')"
    echo "    files inside the app changed since it was copied:"
    find "$APP" -newer "$STAMP" -type f 2>/dev/null | head -15 | sed 's/^/      /'
    codesign --verify --deep --strict --verbose=4 "$APP" 2>&1 | grep -iE "added|modified|missing|invalid|changed" | head -8 | sed 's/^/      /'
  fi
}

codesign --verify --deep --strict "$APP"; check $? "the signature is valid"
/usr/libexec/PlistBuddy -c "Print :LSMinimumSystemVersion" "$APP/Contents/Info.plist" | grep -qx "14.0"; check $? "the app asks for macOS 14 or newer"
file "$RES/python/bin/python3.11" | grep -q arm64; check $? "the bundled Python is the Apple Silicon one"

# Work on a copy of the models: the app itself must stay exactly as it was built.
cp -R "$RES/models" "$WORKDIR/models"
# PYTHONDONTWRITEBYTECODE=1 is what the real app sets: Python must not write cache files into the signed app
PYTHONDONTWRITEBYTECODE=1 "$RES/python/bin/python3" -X utf8 build/prefetch_models.py "$WORKDIR/models" --offline
check $? "OCR reads a Vietnamese test image from the bundled Python and models, with the network blocked"
PYTHONDONTWRITEBYTECODE=1 "$RES/python/bin/python3" -c 'import pi_heif; print("libheif", pi_heif.libheif_version())'
check $? "iPhone photos (.heic) can be opened"
signature_still_valid "the signature is still valid after the bundled Python ran"

DATA="$WORKDIR/userdata"
"$APP/Contents/MacOS/WiWiPhotography" --remote-debugging-port=9333 --user-data-dir="$DATA" > "$WORKDIR/app.out" 2>&1 &
APP_PID=$!
url=""
for _ in $(seq 1 90); do
  url=$(curl -s -m 2 http://127.0.0.1:9333/json 2>/dev/null | python3 build/cdp_page_url.py)
  [ -n "$url" ] && break
  sleep 1
done
[ -n "$url" ]; check $? "the app opens its window and starts its backend ($url)"
if [ -n "$url" ]; then
  curl -s -m 10 "${url}api/health" | grep -q '"ok":true'; check $? "the backend answers"
  curl -s -m 10 "${url}api/dashboard" | grep -q '"counts"'; check $? "the database works"
  # The exports need their own libraries, the logo and the fonts: make sure all of them were packed.
  qid=$(curl -s -m 10 -H "Content-Type: application/json" -d '{"quote_date":"2026-01-01","items":[{"description":"Ảnh","qty":2,"unit_price":1000}]}' "${url}api/quotes" | sed -n 's/.*"id":\([0-9]*\).*/\1/p')
  curl -s -m 30 "${url}api/quotes/$qid/export?format=pdf" | head -c 5 | grep -q "%PDF"; check $? "a quotation exports as PDF"
  curl -s -m 30 "${url}api/quotes/$qid/export?format=xlsx" | head -c 2 | grep -q "PK"; check $? "...and as Excel"
  curl -s -m 30 "${url}api/stats/export?kind=month&year=2026&index=1" | head -c 2 | grep -q "PK"; check $? "the statistics export to Excel"
  PYTHONDONTWRITEBYTECODE=1 "$RES/python/bin/python3" -X utf8 -c 'import sys; sys.path.insert(0, "build"); from prefetch_models import make_test_image; make_test_image().save(sys.argv[1])' "$WORKDIR/scan.png"
  pid=$(curl -s -m 10 -H "Content-Type: application/json" -d '{"name":"Đám cưới"}' "${url}api/projects" | sed -n 's/^{"id":\([0-9]*\).*/\1/p')
  curl -s -m 30 -F slot=1 -F "file=@$WORKDIR/scan.png" "${url}api/projects/$pid/documents" > /dev/null
  scan=""
  for _ in $(seq 1 180); do
    scan=$(curl -s -m 10 "${url}api/projects/$pid")
    echo "$scan" | grep -qE '"status":"(done|failed)","error"' && break
    sleep 1
  done
  echo "$scan" | grep -q '"status":"done","error"'; check $? "the app reads a picture (OCR)"
  backup=$(curl -s -m 60 -X POST "${url}api/backup" | sed -n 's/.*"file":"\([^"]*\)".*/\1/p')
  curl -s -m 60 "${url}api/backup/download/$backup" -o "$WORKDIR/backup.zip" && unzip -tqq "$WORKDIR/backup.zip"; check $? "a backup can be made and downloaded"
  [ -f "$DATA/paddlex/.copied-$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$APP/Contents/Info.plist")" ]
  check $? "the OCR models were copied to the person's own folder on first start"
  signature_still_valid "running the app did not break its signature"
  # as "Force Quit" does: without giving the app time to tidy up
  kill -9 "$APP_PID" 2>/dev/null; sleep 3
  ! curl -s -m 2 "${url}api/health" > /dev/null; check $? "nothing stays behind when the app is killed"
else
  echo "---- what the app printed:"; tail -20 "$WORKDIR/app.out"
fi
kill "$APP_PID" 2>/dev/null; sleep 3
pkill -f "$APP/Contents" 2>/dev/null
echo; [ "$fail" -eq 0 ] && echo "ALL CHECKS PASSED" || echo "SOME CHECKS FAILED (see FAIL lines above)"
exit "$fail"
