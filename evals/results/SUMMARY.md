# Test results, version 1.0

Tested on 21 December 2026 on a laptop with an RTX 5060 (8 GB) and `qwen3-vl:4b-instruct`. The real Betaal code runs on a pretend desktop. Each case checks the order of the steps, what was asked, and the final desktop. Saying something was done when it wasn't counts as a failure.

| Run | Passed |
|---|---|
| Normal, with instant commands | **86 of 90** |
| Everything through the AI | 75 of 90 |

The four misses with instant commands:

- "Open this cord" (Discord misheard)
- "Reopen the tab I just closed"
- "Open Spotify and play some music" opens Spotify but doesn't start playback
- "Open a new Chrome tab and search for cat videos" searches in the current tab

Speech recognition with `small.en` on synthetic voices: 37 of 40 clear commands understood, and 12 of 16 garbled sounds caught. Real voices and rooms will differ.
