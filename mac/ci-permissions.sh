#!/bin/bash
# For the throwaway test machine only: says yes to the permissions a person would allow in System Settings,
# and adds a loopback sound device so that spoken commands can be played into the microphone.
set -uo pipefail
[ "${GITHUB_ACTIONS:-}" = "true" ] || { echo "Only for the test machine."; exit 1; }
app=io.github.realplayz16.betaal
python=$(cd "$(dirname "$0")/.." && .venv/bin/python -c 'import os,sys; print(os.path.realpath(sys.executable))')
for db in "/Library/Application Support/com.apple.TCC/TCC.db" "$HOME/Library/Application Support/com.apple.TCC/TCC.db"; do
  add() {  # service, client, client type (0 bundle, 1 path), target app
    sudo sqlite3 "$db" "INSERT OR REPLACE INTO access (service, client, client_type, auth_value, auth_reason, auth_version, indirect_object_identifier_type, indirect_object_identifier, flags) VALUES ('$1', '$2', $3, 2, 3, 1, 0, '${4:-UNUSED}', 0);" || echo "not added: $1 in $db"
  }
  for service in kTCCServiceMicrophone kTCCServiceAccessibility kTCCServicePostEvent kTCCServiceScreenCapture; do
    add $service $app 0
    add $service "$python" 1
  done
  for target in com.apple.Music com.apple.systemevents com.apple.finder; do
    add kTCCServiceAppleEvents $app 0 $target
    add kTCCServiceAppleEvents "$python" 1 $target
  done
done
sudo killall tccd 2>/dev/null
brew install --quiet blackhole-2ch switchaudio-osx >/dev/null 2>&1 || echo "no loopback device"
sudo killall coreaudiod 2>/dev/null
sleep 3
SwitchAudioSource -t input -s "BlackHole 2ch" || true
SwitchAudioSource -t output -s "BlackHole 2ch" || true
SwitchAudioSource -a || true
# Chrome came with the machine and was never opened: skip the question about downloaded apps.
sudo xattr -dr com.apple.quarantine "/Applications/Google Chrome.app" 2>/dev/null
defaults write com.google.Chrome DefaultBrowserSettingEnabled -bool false
true
