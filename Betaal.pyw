"""Double-click launcher: starts Betaal in the tray with no console window.
Run it with the project's venv:  .venv\\Scripts\\pythonw.exe Betaal.pyw
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

from jarvis.app import main  # noqa: E402

sys.exit(main())
