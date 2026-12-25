# Betaal Small for Mac

Commands by voice, without an AI model. Everything runs on your Mac. Needs a Mac with an Apple chip (M1 or newer) and
macOS 14 or newer.

## Install

1. Open `Betaal-Small-Mac.dmg` and drag Betaal into Applications.
2. Open Betaal from Applications. macOS says it can't check the app, because it isn't signed with a paid Apple account.
   Press Done.
3. Open System Settings, Privacy & Security, scroll down, and press **Open Anyway** next to Betaal. Then press Open.
4. Betaal asks for the **Microphone** and for **Accessibility** (to move windows and press shortcuts). Allow both.
5. The first start downloads the speech model, about 0.5 GB, once.

Then say "Hey Betaal" ("Bay-tahl"), or press Control + Option + J, and speak. Betaal lives in the menu bar at the top
of the screen. Control + Option + Delete stops whatever it is doing.

After you install a newer version, macOS forgets the Accessibility permission: in that list, remove Betaal with the
minus button and allow it again.

## Remove

Quit Betaal from its menu, drag it from Applications to the Bin, and delete the folder
`~/Library/Application Support/Betaal`.

## Build it (on a Mac, Python 3.12)

    mac/build.sh

makes `dist/Betaal-Small-Mac.dmg`. `mac/live_test.py` then uses the app on a test machine, and the tests run with

    BETAAL_TEST_WINDOWS_WORDS=1 .venv/bin/python -m unittest discover -s tests -t .
    .venv/bin/python -m unittest tests.test_mac
