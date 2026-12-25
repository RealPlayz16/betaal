#!/bin/bash
# Builds dist/Betaal.app and dist/Betaal-Small-Mac.dmg on a Mac with Apple silicon. Needs uv (or Python 3.12).
#   mac/build.sh
set -euo pipefail
cd "$(dirname "$0")/.."

python3.12 -m venv .venv
.venv/bin/python -m pip install --quiet --require-hashes --only-binary :all: --no-binary srt -r mac/requirements.lock
.venv/bin/python mac/models.py          # the wake word parts and the "stop" listener, checked against voice-models.json

rm -rf build dist
mkdir -p build/licenses dist
cp licenses/* build/licenses/
# Licence texts of the packages in the app, one file per package.
for info in .venv/lib/python3.12/site-packages/*.dist-info; do
  name=$(basename "$info" .dist-info)
  case "$name" in altgraph*|macholib*|pyinstaller*|pip-*|ollama*) continue ;; esac
  find "$info" -type f \( -iname 'LICEN[CS]E*' -o -iname 'COPYING*' -o -iname 'NOTICE*' \) | while read -r file; do
    cp "$file" "build/licenses/$name-$(basename "$file")"
  done
done

QT_QPA_PLATFORM=offscreen .venv/bin/python mac/icon.py build/betaal.iconset
iconutil -c icns build/betaal.iconset -o build/betaal.icns
.venv/bin/python -m PyInstaller --noconfirm --distpath dist --workpath build/work mac/Betaal.spec
codesign --verify --deep --strict dist/Betaal.app

rm -rf build/dmg && mkdir build/dmg
cp -R dist/Betaal.app build/dmg/
ln -s /Applications build/dmg/Applications
for attempt in 1 2 3; do  # "Resource busy" now and then
  hdiutil create -quiet -volname Betaal -srcfolder build/dmg -ov -format ULFO dist/Betaal-Small-Mac.dmg && break
  sleep 5
done
ls -lh dist/*.dmg
du -sh dist/Betaal.app
