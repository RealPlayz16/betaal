"""Downloads the voice models Betaal Small needs and checks them, like setup-voice-models.ps1 on Windows."""
import hashlib
import json
import subprocess
import zipfile
from pathlib import Path

import openwakeword

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ".venv/Lib/site-packages/openwakeword/"

for item in json.loads((ROOT / "voice-models.json").read_text()):
    if item["file"].startswith("models/pocket"):
        continue  # the Stuart voice belongs to Medium
    path = Path(openwakeword.__file__).parent / item["file"].removeprefix(PACKAGE) \
        if item["file"].startswith(PACKAGE) else ROOT / item["file"]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error", "--proto", "=https", "--retry", "3",
                        item["url"], "-o", str(path)], check=True)
    if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
        raise SystemExit(f"Hash mismatch at {path}")
    if path.suffix == ".zip":
        zipfile.ZipFile(path).extractall(path.parent)
print("Verified the voice models.")
