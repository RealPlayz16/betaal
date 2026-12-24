# Betaal

**A voice assistant for Windows that runs completely on your own PC.** Say "Hey Betaal", then what you want. Betaal opens apps, types, controls your music, volume and windows, searches the web and answers questions out loud. Your voice and commands never leave your PC. There is no account and no fee.

It's named after the ghost in *Vikram aur Betaal* who hangs upside down from a tree and always has an answer.

Betaal comes in two sizes. Pick one; you can switch later and keep your notes and settings.

**[⬇ Betaal Medium](https://github.com/RealPlayz16/betaal/releases/latest/download/BetaalSetup-Medium.exe)** (640 MB) · for PCs with an NVIDIA graphics card<br>
**[⬇ Betaal Small](https://github.com/RealPlayz16/betaal/releases/latest/download/BetaalSetup-Small.exe)** (232 MB) · for most other Windows 10 and 11 PCs

Made by [Ishaan](https://github.com/RealPlayz16)

![Betaal](docs/activity-window.png)

This is a **prototype**: it will sometimes mishear you or do the wrong thing. It asks before it closes or sends anything. So far Betaal has been tested on one PC: Windows 11 with an NVIDIA RTX 5060 Laptop GPU (8 GB), as Medium and as Small. Other PCs are new ground, and 6 GB graphics cards are untested. Please report what you find.

## Which size do I need?

| | **Small** | **Medium** |
|---|---|---|
| Best for | Most Windows 10 and 11 PCs, including laptops without a graphics card | PCs with an NVIDIA graphics card. Made for 8 GB of graphics memory; 6 GB cards are untested |
| What it does | Quick commands: open and switch apps, search the web, volume and music, windows, screenshots, time, timers, reminders and notes | Everything Small does, plus a local AI that answers questions, types for you and handles longer requests |
| Not in this size | Questions, typing into apps, and requests that need the AI. Betaal tells you when something needs Medium | — |
| Voice | The Windows voice | The more natural Stuart voice |
| Installer | 232 MB | 640 MB |
| First-start download | 0.5 GB (speech recognition) | 4.4 GB (AI and speech recognition; 3.8 GB without an NVIDIA card) |
| Disk space afterwards | about 1 GB | about 6 GB |
| Graphics card memory | none | about 4.4 GB while the AI is loaded |
| Speed | About 1.5 s to understand a command on a fast laptop processor, longer on older PCs | About 0.1 s to understand a command, about a second for most AI answers |

Not sure? Install Small. When it first starts, Betaal checks your PC and tells you if Medium would suit it better.

## What you need

- Windows 10 (version 2004 or newer) or Windows 11, 64-bit
- A microphone, and the internet for the first start only
- **Medium:** an NVIDIA graphics card, ideally with 8 GB of memory (6 GB cards are untested). Without one, the AI runs on the processor and questions take 10 seconds or more

## Install

1. Run the installer you downloaded. Installing takes a few minutes. Windows will warn you that the publisher is unknown, because the prototype isn't signed: it says "Windows protected your PC". If you got the file from this page, choose **More info**, then **Run anyway**.
2. The first time it starts, Betaal checks your PC, then downloads what it needs once (see the table above). The pill at the bottom of the screen shows the progress. If it's interrupted, open Betaal again and it continues.
3. When it says **Betaal is ready**, say "Hey Betaal, what time is it?" A short guide shows you the rest.

To change size, install the other one over it: your notes, reminders and settings stay. To remove Betaal, use Settings → Apps → Betaal. It asks if you also want to delete the downloads and your settings.

Say it "bay-taal" (बेताल). If it doesn't hear you well, Settings also offers "Hey Jarvis" as the wake phrase.

## Your privacy

Speech recognition, the AI and the voice all run on your PC. Betaal has no server, no account and no tracking. It uses the internet to download its models the first time, and your browser does when you ask it to open or search a website. Microphone audio is checked in memory and never saved.

## Things to try

"Open Notepad" · "Set the volume to 30" · "Switch to Chrome" · "Search YouTube for lo-fi music" · "Snap this window to the left" · "Take a screenshot" · "Remind me in 10 minutes to stretch" · "Close Calculator" · "Stop" · "What can I say?"

Medium also: "Type hello, this is a test" · "Why is the sky blue?"

## If something goes wrong

| Problem | Try this |
|---|---|
| It doesn't wake up | Check that Windows uses the right microphone, or raise **Sensitivity** in Settings. `Ctrl+Alt+J` always works |
| It mishears you | Speak normally and close to the mic. You can also pick `large-v3-turbo` in Settings, another 1.6 GB |
| The download stops | Check your internet and free space, then open Betaal again |
| It's slow | Close games and other apps that use the graphics card |

---

The rest of this page is for people who want the details.

```
hotkey / wake word -> mic + VAD (stops when you stop talking) -> faster-whisper (kept loaded)
   -> local vision model in Ollama decides what to do -> generic Windows tools (UI Automation, keyboard, mouse, screenshots)
   -> checks the result -> spoken reply
```

## Build it yourself (Python 3.12)

You need [Ollama](https://ollama.com/download) and Inno Setup 6. Ollama's small parts are copied into the app, which runs them on its own port (11535) through Vulkan, apart from any Ollama you use yourself. If your own Ollama already has the model, Betaal reuses that copy.

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
powershell -ExecutionPolicy Bypass -File build-voice.ps1 -Installer
```

This makes `dist\BetaalSetup.exe`. To run from source instead: `ollama pull qwen3-vl:4b-instruct`, then `.\.venv\Scripts\pythonw Betaal.pyw`. A bigger model can be picked with `JARVIS_OLLAMA_MODEL` when running from source.

Whisper runs on the GPU with NVIDIA's cuBLAS and falls back to the CPU by itself. The default `small.en` did as well as `large-v3-turbo` on our synthetic test voices, and better with a lot of noise. Turbo is better at noticing sound that isn't speech.

The AI is unloaded after 10 idle minutes (`JARVIS_KEEP_ALIVE`), so the graphics card is free when you're not using it. The next command then takes a few seconds longer.

Betaal is made by Ishaan and is free for non-commercial use: [LICENSE.txt](LICENSE.txt). Credits for the parts it builds on: [THIRD-PARTY.md](THIRD-PARTY.md).

## Using it

Betaal starts with Windows (or double-click the **Betaal** shortcut). There is no console window: it lives in the system tray (the coloured orb; it may be under the `^` overflow arrow).

| Action | How |
|---|---|
| Talk | Say **"Hey Betaal"** and then your command, in one breath or after the chime. Or press `Ctrl+Alt+J` (or tray menu → Talk). |
| Stop whatever it's doing | `Ctrl+Alt+Backspace`, the **Stop** button, or tray menu → Stop current task |
| Type a command instead | Click the tray icon to open the **Activity** window and use the box at the bottom |
| Send a command from a script | `Betaal.exe --command "open notepad and write hello"`. Off by default, because any program could use it. Set `JARVIS_SCRIPTED_COMMANDS=1` and restart Betaal to allow it. |
| Change settings | Tray menu → Settings…, or the ⚙ button in the Activity window |
| Quit | Tray menu → Quit Betaal (or `Betaal.exe --quit`) |

**"Hey Betaal"** uses openWakeWord on the CPU. While it's on, the microphone stream stays open (Windows shows the mic-in-use icon), but audio is only checked in memory for the wake phrase and is never saved or sent anywhere. Turn it off from the tray menu ("Listen for 'Hey Betaal'") and the mic is only used while you hold a conversation via the hotkey. The model was trained for Betaal on computer-made voices. With voices it had not heard before it caught about 97 in 100 in a quiet room and about 90 in 100 with noise (81 for Hindi voices), and it woke by mistake about once per hour of non-stop speech (10 times in 12 hours of English, Hindi, Marathi, Urdu, Punjabi and Gujarati recordings). "Hey beta" is the most likely phrase to confuse it. Adjust **Sensitivity** in Settings if it misses you or wakes up by itself.

**Status pill.** While Betaal works, a small pill at the bottom of the screen shows what it's doing: listening (green, with a level meter), thinking (amber), each action as it happens (purple, e.g. "Opening Notepad…"), then the reply (blue). It fades out a few seconds later. It never takes keyboard focus, so text still lands in the app Betaal is typing into.

![Status pill while acting](docs/overlay-acting.png)

**Confirmations** are asked out loud, and Betaal then listens for your answer. Say a plain "yes" or "no". Anything else that is clear ("yes but wait") counts as no, and it keeps listening after a cough or mumble. The **Yes / No** buttons work too. The first answer is final.

![Confirmation](docs/overlay-confirm.png)

**Tray menu:** Talk · Stop current task · Show activity · Listen for "Hey Betaal" · Model (switch between installed Ollama models) · Start with Windows · Settings… · Open log folder · Quit.

**Follow-ups.** After a spoken answer in hands-free mode, wait for Listening. Ask a follow-up question within six seconds, or say “thanks” to finish. If it hears a desktop action in that window, it asks “Did you say …?” and listens for your yes, because the TV could have said it. Say “Hey Betaal” first to skip that question. To interrupt a final spoken answer, say “Hey Betaal”, wait for Listening, then give the next request. Use Settings to disable follow-ups or to add personal words like `Crow = Chrome` for spoken app commands.

**Audio recovery.** After a device switch or resume, wait for audio to reconnect and repeat the request only if you know it did not run. A missing selected mic stays offline until its name matches uniquely or you choose another in Settings. Typed requests remain available.

**Settings window:** wake word on/off and sensitivity, speech model, microphone, AI model, voice, speed and reply mode (Brief, Normal, Silent), talk/stop shortcuts, start with Windows. Saved to `%LOCALAPPDATA%\Betaal\settings.json`; an environment variable with the same name still overrides it. Changes to the speech model, microphone, or shortcuts restart Betaal automatically.

![Settings](docs/settings-window.png)

**Activity window:** every request with the steps it took, how long it took, the reply, and "Show details" for the raw tool results and any error. Closing it just hides it.

Logs go to `%LOCALAPPDATA%\Betaal\betaal.log`. Only one Betaal runs at a time; launching it again opens the Activity window.

**Text mode** for debugging: `.\.venv\Scripts\python run.py --text "open notepad and write hello"`. It runs one request through the same quick commands, AI and safety checks as the app; confirmations are declined.
Try: "Open Notepad and write a shopping list with milk and eggs", "Switch to my GitHub tab", "Open YouTube and search for lo-fi music", "What windows do I have open?", "Turn on dark mode in Settings".

## Quick commands (no AI)

Common short commands skip the AI model and run in a few milliseconds. The Activity window marks them with ⚡.

- Open, switch to or close an app: "open Spotify", "switch to Chrome", "close all my Chrome tabs". Closing always asks first.
- Well-known websites: "open YouTube", "go to Gmail".
- Volume: "volume up", "make it louder", "set volume to 30%", "mute", "unmute".
- Media keys: "pause", "next song", "go back a song".
- Window: "minimize", "maximize", "lock the screen", "take a screenshot" (saved to Pictures\Screenshots).
- Browser tabs: "reopen the tab I just closed in Chrome", "open a new Chrome tab and search for cat videos".
- Music in an app: "open Spotify and play some music". It only says it's playing once Windows reports that music really started.
- Arranging windows: "snap this window to the left", "move Chrome to the right", "put Notepad in the top left corner", "move this window to the other screen".
- Numbers: "show numbers" puts a number on each button and link of the window in front; then say "click 5". The numbers disappear after 45 seconds or when the window changes. A button such as Send still asks first.
- Mouse grid, for places without a button name: "show grid" puts 9 numbered boxes over the screen. Say a number to zoom into that box, then "click 4" (or "double click 4", "right click 4") clicks the middle of it. Clicking something Betaal can't identify, or a button such as Send, asks first.
- Memory: "remember that my sister's birthday is on March 3rd", then ask "when is my sister's birthday?". "What do you remember?", "forget that", "forget about the dentist", "forget everything" (asks first), "private mode on/off". Betaal only remembers what you ask it to, keeps it on this PC, and uses it only to answer questions; it never acts on it. It refuses passwords, codes and card or account numbers.
- Timers and reminders: "set a timer for 10 minutes", "remind me at 5 PM to call mom", "remind me in 20 minutes to stretch", "what reminders do I have?", "cancel the timer", "cancel all reminders" (asks first). They survive a restart; if one came due while the PC was off or asleep, Betaal tells you it was missed.
- Routines: "create a routine called coding setup: open VS Code, open Chrome, snap it to the right". Betaal reads it back and asks before saving. Then "start coding setup". Each step runs like a spoken command, so closing or sending still asks every time, and if a step fails Betaal stops and says how far it got. "What routines do I have?", "add mute to my coding setup routine", "delete the coding setup routine". All three can also be viewed and edited in Settings.
- Other: "what time is it", "stop" / "never mind".
- Up to four of these in a row: "set the volume to 30 and pause the music". Each step is checked before the next. If one fails, Betaal says what worked and stops there. Closing something is never part of a row; it's always asked about on its own.

Anything longer, multi-step, or not recognised with confidence goes to the AI as before. Set `JARVIS_FAST_PATH=0` to send everything to the AI.

**Interrupting.** While Betaal is thinking or acting, say "stop", "never mind", "go to sleep" or "mute the microphone". While it is talking through the laptop speakers, say "Hey Betaal" first: that silences it without cancelling anything, and then it can hear "stop". On headphones "stop" works directly. The Stop button and the stop shortcut always work, and they are the ones to rely on in a noisy room.

**Unclear speech.** If Whisper isn't sure what it heard (for example, noise or mumbling turned into random words), Betaal says "Sorry, say that again?" instead of acting. The threshold is `JARVIS_STT_MIN_LOGPROB` (default -0.8; lower it, e.g. -1.0, if Betaal asks again too often). Each voice command's confidence is written to the log while **Log private details** is on.

## Tests

`evals/` runs 90 realistic commands through the real local model and the real Betaal code on a pretend desktop. Nothing on your screen is touched. Each case checks the order of the steps, what was asked, and what the pretend desktop looks like afterwards; questions are answered "No" unless the case says yes.

`tests/` holds the safety tests, which need no AI model or microphone: `.\.venv\Scripts\python -m unittest discover -s tests -t .`

```powershell
.\.venv\Scripts\python -m evals.run_evals                 # all cases, fast path on
.\.venv\Scripts\python -m evals.run_evals --no-fast       # AI only
.\.venv\Scripts\python -m evals.run_evals --model qwen3-vl:8b-instruct --filter close
.\.venv\Scripts\python -m evals.speech_filter              # "say that again" filter on synthetic speech
```

Reports go to `evals/results/`. The latest numbers are in [evals/results/SUMMARY.md](evals/results/SUMMARY.md).
## Safety

Every action goes through one check (`jarvis/policy.py`), whether it comes from a quick command or the AI:

- **Runs straight away:** looking, opening, switching, typing into a text box, searching from the address bar, harmless shortcuts and clicks.
- **Asks first:** closing anything, pressing Enter where it could send something, buttons such as Send, Delete or Buy, clicks on something Windows can't identify, unknown shortcuts, and PowerShell commands. A yes covers only the windows named in the question; if they change, nothing happens.
- **Refused:** typing into a password box, into a document with your own text that you weren't already in, or into a window Betaal hasn't confirmed. Questions and "don't ..." can look but never act.

Stop is final: it cancels the current command, anything queued, and typing partway through. It can't undo what has already happened.

Typing is guarded: Betaal only types into the window it last opened, focused or clicked. If another window jumped in front, or Betaal's own window is in front, it refuses and tells the model instead of typing. For editors it starts a new blank document rather than typing into your existing text. Every action is logged and shown in the Activity window.

## Settings (environment variables)

| Variable | Default | |
|---|---|---|
| `JARVIS_TALK_HOTKEY` / `JARVIS_PANIC_HOTKEY` | `ctrl+alt+j` / `ctrl+alt+backspace` | |
| `JARVIS_WAKE_WORD` / `JARVIS_WAKE_WORD_THRESHOLD` | `1` / `0.5` | Wake phrase on/off; lower threshold = more sensitive |
| `JARVIS_WAKE_WORD_MODEL` | `hey_betaal` | Wake phrase: `hey_betaal` or `hey_jarvis` |
| `JARVIS_STT_MODEL` | `small.en` | `large-v3-turbo`, `distil-large-v3.5` (bigger), `base.en` (CPU) |
| `JARVIS_MIC_DEVICE` | (Windows default) | exact unique microphone name (reselect in Settings if you used a partial name) |
| `JARVIS_VOICE` | `1` | `0` turns spoken replies off |
| `JARVIS_OLLAMA_MODEL` | `qwen3-vl:4b-instruct` | any Ollama model with tools + vision |
| `JARVIS_OLLAMA_TIMEOUT_S` / `JARVIS_NUM_PREDICT` | `90` / `1024` | give up on a model step after this long / this many tokens |
| `JARVIS_NUM_CTX` | `12288` | context window; raise if it forgets mid-task and you have VRAM to spare |
| `JARVIS_KEEP_ALIVE` | `10m` | how long the model stays in VRAM after a command (`-1` = forever) |
| `JARVIS_STT_DEVICE` / `JARVIS_STT_GPU_COMPUTE` | `auto` / `int8_float16` | `cpu` keeps Whisper off the GPU entirely |
| `JARVIS_THINK` | `0` | `1` lets the model think first: smarter, slower |
| `JARVIS_COORDINATES` | `norm1000` for Qwen, else `pixels` | how the model gives click positions on screenshots |
| `JARVIS_END_SILENCE_MS` | `800` | how long a pause ends your sentence |

## Layout

- `Betaal.pyw` — no-console launcher for the tray app (`jarvis/app.py`); `Betaal.spec` builds it into `Betaal.exe`
- `Betaal.iss` — the installer and uninstaller; `build-voice.ps1` builds everything
- `jarvis/local_ai.py` — the built-in AI server and the first-start download
- `jarvis/fastpath.py`, `system.py` — quick commands and Windows volume/media/window controls
- `evals/` — test suite on a fake desktop
- `jarvis/settings.py`, `ui_settings.py` — saved settings and the Settings window
- `jarvis/app.py` — tray icon, single instance, hotkeys, wiring
- `jarvis/engine.py` — background worker: listen → transcribe → act → speak, Qt signals to the UI
- `jarvis/ui_overlay.py`, `ui_activity.py`, `ui_common.py` — status pill, Activity window, colours and icon
- `jarvis/install.py` — desktop / Start menu / Start-with-Windows shortcuts
- `jarvis/logs.py` — rotating log file
- `jarvis/policy.py`, `intent.py`, `approval.py`, `router.py` — the safety gate, what the request allows, yes/no questions, and the one route every request takes
- The code folder is called `jarvis` after the wake phrase
- `run.py` — text mode (`--text`)
- `tests/` — safety tests
- `jarvis/agent_ollama.py` — how the AI uses the tools
- `jarvis/prompts.py` — what the AI is told
- `jarvis/tools.py` — Windows actions and their risk levels (add new abilities here)
- `jarvis/audio.py`, `stt.py`, `tts.py`, `wake.py` — mic/VAD, speech-to-text, voice, wake word
