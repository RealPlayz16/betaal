"""Mac apps Betaal knows by a short name. The short name plays the part of the .exe name on Windows, so the safety
checks compare programs in the same way on both. Every other installed app works too, under its own name."""
import re

# bundle id -> (short name, name in the Applications folder)
KNOWN = {
    "com.google.Chrome": ("chrome", "Google Chrome"), "com.apple.Safari": ("safari", "Safari"),
    "com.microsoft.edgemac": ("msedge", "Microsoft Edge"), "org.mozilla.firefox": ("firefox", "Firefox"),
    "com.brave.Browser": ("brave", "Brave Browser"), "company.thebrowser.Browser": ("arc", "Arc"),
    "com.operasoftware.Opera": ("opera", "Opera"), "com.microsoft.VSCode": ("code", "Visual Studio Code"),
    "com.spotify.client": ("spotify", "Spotify"), "com.apple.Music": ("music", "Music"),
    "com.hnc.Discord": ("discord", "Discord"), "net.whatsapp.WhatsApp": ("whatsapp", "WhatsApp"),
    "com.microsoft.Word": ("winword", "Microsoft Word"), "com.microsoft.Excel": ("excel", "Microsoft Excel"),
    "com.microsoft.Powerpoint": ("powerpnt", "Microsoft PowerPoint"),
    "com.microsoft.Outlook": ("outlook", "Microsoft Outlook"), "com.microsoft.teams2": ("teams", "Microsoft Teams"),
    "com.apple.finder": ("finder", "Finder"), "com.apple.TextEdit": ("textedit", "TextEdit"),
    "com.apple.systempreferences": ("systemsettings", "System Settings"),
    "com.apple.Terminal": ("terminal", "Terminal"), "com.apple.mail": ("mail", "Mail"),
    "com.apple.Notes": ("notes", "Notes"), "notion.id": ("notion", "Notion"),
    "com.valvesoftware.steam": ("steam", "Steam"),
}
BROWSERS = {"safari", "arc"}  # on top of the ones policy.py already lists
NAMES = {exe: name for exe, name in KNOWN.values()}
_BY_NAME = {name.lower(): exe for exe, name in KNOWN.values()}

# Words people say -> short name. The Windows names are here for people who come from Windows.
ALIASES = {
    "chrome": "chrome", "google chrome": "chrome", "google": "chrome", "safari": "safari", "edge": "msedge",
    "microsoft edge": "msedge", "firefox": "firefox", "brave": "brave", "arc": "arc", "vs code": "code",
    "vscode": "code", "visual studio code": "code", "code": "code", "finder": "finder", "files": "finder",
    "file explorer": "finder", "explorer": "finder", "text edit": "textedit", "textedit": "textedit",
    "notepad": "textedit", "word": "winword", "microsoft word": "winword", "excel": "excel",
    "microsoft excel": "excel", "powerpoint": "powerpnt", "outlook": "outlook", "teams": "teams",
    "terminal": "terminal", "command prompt": "terminal", "settings": "systemsettings",
    "system settings": "systemsettings", "system preferences": "systemsettings", "apple music": "music",
    "music": "music", "spotify": "spotify", "discord": "discord", "whatsapp": "whatsapp",
    # Common mishearings of app names
    "this cord": "discord", "dis cord": "discord", "disc cord": "discord", "the scored": "discord",
}
# For intent.py: names that clearly mean an app wherever they are said.
CLEAR_NAMES = {
    "safari": "safari", "arc browser": "arc", "text edit": "textedit", "textedit": "textedit", "notepad": "textedit",
    "finder": "finder", "file explorer": "finder", "system settings": "systemsettings", "apple music": "music",
}


def short_name(bundle_id: str, name: str) -> str:
    """The short name for a running or installed app. `name` is its name in the Applications folder."""
    if bundle_id in KNOWN:
        return KNOWN[bundle_id][0]
    if name.lower() in _BY_NAME:
        return _BY_NAME[name.lower()]
    return re.sub(r"[^a-z0-9]", "", name.lower()) or name.lower()
