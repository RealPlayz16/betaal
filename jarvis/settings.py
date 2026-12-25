"""User settings saved in %LOCALAPPDATA%\\Betaal\\settings.json, or on a Mac in
~/Library/Application Support/Betaal. Keys are the JARVIS_* names used in config.py;
an environment variable with the same name still wins."""
import json
import os

from .plat import data_dir

DIR = data_dir()
FILE = DIR / "settings.json"


def load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(values: dict) -> dict:
    """Merge values into the saved settings (None removes a key) and write them atomically."""
    data = load()
    for key, value in values.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, FILE)
    return data
