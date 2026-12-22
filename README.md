# Betaal

**A voice assistant for Windows that runs completely on your own PC.** Say "Hey Jarvis", then what you want. Betaal opens apps, types, controls your music, volume and windows, searches the web and answers questions out loud. Your voice and commands never leave your PC. There is no account and no fee.

It's named after the ghost in *Vikram aur Betaal* who hangs upside down from a tree and always has an answer.

**[⬇ Download Betaal 1.1 for Windows](https://github.com/RealPlayz16/betaal/releases/latest/download/BetaalSetup.exe)** (640 MB) · Made by [Ishaan](https://github.com/RealPlayz16)

![Betaal](docs/activity-window.png)

This is a **prototype**: it will sometimes mishear you or do the wrong thing. It asks before it closes or sends anything.

## What you need

- Windows 10 or 11, 64-bit
- An NVIDIA graphics card with 8 GB of memory. Without one it still runs, but each command takes 5 seconds or more
- About 9 GB of free disk space while it installs. It uses about 6 GB afterwards
- A microphone, and the internet for the first start only

## Install

1. Run `BetaalSetup.exe`. Installing takes about 3 to 5 minutes. The prototype isn't signed, so Windows may say "Windows protected your PC". If you got the file from the official page, choose **More info**, then **Run anyway**.
2. The first time it starts, Betaal downloads its AI and speech recognition (about 3.8 GB, once, plus 0.55 GB on PCs with an NVIDIA card). The pill at the bottom of the screen shows the progress. If it's interrupted, open Betaal again and it continues.
3. When it says **Betaal is ready**, say "Hey Jarvis, what time is it?"

To remove it, use Settings → Apps → Betaal. It asks if you also want to delete the downloaded AI.

The wake phrase is "Hey Jarvis" for now, because Betaal needs a specially trained model to know its own name.

## Your privacy

Speech recognition, the AI and the voice all run on your PC. Betaal has no server, no account and no tracking. It uses the internet to download its models the first time, and your browser does when you ask it to open or search a website. Microphone audio is checked in memory and never saved.

## Things to try

"Open Notepad" · "Type hello, this is a test" · "Set the volume to 30" · "Switch to Chrome" · "Search YouTube for lo-fi music" · "Take a screenshot" · "Why is the sky blue?" · "Close Calculator" · "Stop"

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
| Talk | Say **"Hey Jarvis"** and then your command, in one breath or after the chime. Or press `Ctrl+Alt+J` (or tray menu → Talk). |
| Stop whatever it's doing | `Ctrl+Alt+Backspace`, the **Stop** button, or tray menu → Stop current task |
| Type a command instead | Click the tray icon to open the **Activity** window and use the box at the bottom |
| Send a command from a script | `Betaal.exe --command "open notepad and write hello"`. Off by default, because any program could use it. Set `JARVIS_SCRIPTED_COMMANDS=1` and restart Betaal to allow it. |
| Change settings | Tray menu → Settings…, or the ⚙ button in the Activity window |
| Quit | Tray menu → Quit Betaal (or `Betaal.exe --quit`) |

**"Hey Jarvis"** uses openWakeWord on the CPU. While it's on, the microphone stream stays open (Windows shows the mic-in-use icon), but audio is only checked in memory for the wake phrase and is never saved or sent anywhere. Turn it off from the tray menu ("Listen for 'Hey Jarvis'") and the mic is only used while you hold a conversation via the hotkey. In testing it caught "Hey Jarvis" every time and had no false triggers in 3 minutes of unrelated speech, including the word "Jarvis" on its own. Adjust **Sensitivity** in Settings if it misses you or wakes up by itself.

**Status pill.** While Betaal works, a small pill at the bottom of the screen shows what it's doing: listening (green, with a level meter), thinking (amber), each action as it happens (purple, e.g. "Opening Notepad…"), then the reply (blue). It fades out a few seconds later. It never takes keyboard focus, so text still lands in the app Betaal is typing into.

![Status pill while acting](docs/overlay-acting.png)

**Confirmations** are asked out loud, and Betaal then listens for your answer. Say a plain "yes" or "no". Anything else that is clear ("yes but wait") counts as no, and it keeps listening after a cough or mumble. The **Yes / No** buttons work too. The first answer is final.

![Confirmation](docs/overlay-confirm.png)

**Tray menu:** Talk · Stop current task · Show activity · Listen for "Hey Jarvis" · Model (switch between installed Ollama models) · Start with Windows · Settings… · Open log folder · Quit.

**Follow-ups.** After a spoken answer in hands-free mode, wait for Listening. Ask a follow-up question within six seconds, or say “thanks” to finish. If it hears a desktop action in that window, it asks “Did you say …?” and listens for your yes, because the TV could have said it. Say “Hey Jarvis” first to skip that question. To interrupt a final spoken answer, say “Hey Jarvis”, wait for Listening, then give the next request. Use Settings to disable follow-ups or to add personal words like `Crow = Chrome` for spoken app commands.

**Audio recovery.** After a device switch or resume, wait for audio to reconnect and repeat the request only if you know it did not run. A missing selected mic stays offline until its name matches uniquely or you choose another in Settings. Typed requests remain available.

**Settings window:** wake word on/off and sensitivity, speech model, microphone, AI model, voice, speed and reply mode (Brief, Normal, Silent), talk/stop shortcuts, start with Windows. Saved to `%LOCALAPPDATA%\Betaal\settings.json`; an environment variable with the same name still overrides it. Changes to the speech model, microphone, or shortcuts restart Betaal automatically.

![Settings](docs/settings-window.png)

**Activity window:** every request with the steps it took, how long it took, the reply, and "Show details" for the raw tool results and any error. Closing it just hides it.

Logs go to `%LOCALAPPDATA%\Betaal\betaal.log`. Only one Betaal runs at a time; launching it again opens the Activity window.

**Text mode** for debugging: `.\.venv\Scripts\python run.py --text "open notepad and write hello"`. It runs one request through the same instant commands, AI and safety checks as the app; confirmations are declined.
Try: "Open Notepad and write a shopping list with milk and eggs", "Switch to my GitHub tab", "Open YouTube and search for lo-fi music", "What windows do I have open?", "Turn on dark mode in Settings".

## Instant commands (no AI)

Common short commands skip the AI model and run in a few milliseconds. The Activity window marks them with ⚡.

- Open, switch to or close an app: "open Spotify", "switch to Chrome", "close all my Chrome tabs". Closing always asks first.
- Well-known websites: "open YouTube", "go to Gmail".
- Volume: "volume up", "make it louder", "set volume to 30%", "mute", "unmute".
- Media keys: "pause", "next song", "go back a song".
- Window: "minimize", "maximize", "lock the screen", "take a screenshot" (saved to Pictures\Screenshots).
- Other: "what time is it", "stop" / "never mind".

Anything longer, multi-step, or not recognised with confidence goes to the AI as before. Set `JARVIS_FAST_PATH=0` to send everything to the AI.

**Interrupting.** While Betaal is thinking or acting, say "stop", "never mind", "go to sleep" or "mute the microphone". While it is talking through the laptop speakers, say "Hey Jarvis" first: that silences it without cancelling anything, and then it can hear "stop". On headphones "stop" works directly. The Stop button and the stop shortcut always work, and they are the ones to rely on in a noisy room.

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

Every action goes through one check (`jarvis/policy.py`), whether it comes from an instant command or the AI:

- **Runs straight away:** looking, opening, switching, typing into a text box, searching from the address bar, harmless shortcuts and clicks.
- **Asks first:** closing anything, pressing Enter where it could send something, buttons such as Send, Delete or Buy, clicks on something Windows can't identify, unknown shortcuts, and PowerShell commands. A yes covers only the windows named in the question; if they change, nothing happens.
- **Refused:** typing into a password box, into a document with your own text that you weren't already in, or into a window Betaal hasn't confirmed. Questions and "don't ..." can look but never act.

Stop is final: it cancels the current command, anything queued, and typing partway through. It can't undo what has already happened.

Typing is guarded: Betaal only types into the window it last opened, focused or clicked. If another window jumped in front, or Betaal's own window is in front, it refuses and tells the model instead of typing. For editors it starts a new blank document rather than typing into your existing text. Every action is logged and shown in the Activity window.

## Settings (environment variables)

| Variable | Default | |
|---|---|---|
| `JARVIS_TALK_HOTKEY` / `JARVIS_PANIC_HOTKEY` | `ctrl+alt+j` / `ctrl+alt+backspace` | |
| `JARVIS_WAKE_WORD` / `JARVIS_WAKE_WORD_THRESHOLD` | `1` / `0.5` | "Hey Jarvis" on/off; lower threshold = more sensitive |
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
- `jarvis/fastpath.py`, `system.py` — instant commands and Windows volume/media/window controls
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
