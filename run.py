"""Text mode, for trying one request from a console:

    python run.py --text "open notepad and write hello"

It goes through the same instant commands, AI and safety checks as the app. Anything that needs your yes is declined.
For voice, use the app (Betaal.pyw or Betaal.exe).
"""
import argparse
import os
import time

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def main() -> None:
    parser = argparse.ArgumentParser(description="Betaal text mode")
    parser.add_argument("--text", required=True, help="the request to run")
    text = parser.parse_args().text

    from jarvis import logs, router
    logs.setup(console=True)
    from jarvis.agent_ollama import OllamaAgent
    agent = OllamaAgent()
    agent.warm_up()

    def confirm(action: str) -> bool:
        print(f"  [confirm] Should I {action}? -> declined (text mode)")
        return False

    def on_event(kind: str, data: dict) -> None:
        if kind == "tool":
            print(f"  -> {data['name']} {data['args']}")
        elif kind == "tool_result":
            print(f"     = [{data['status']}] {data['result'][:300]}")

    started = time.monotonic()
    reply = router.handle(text, agent, confirm, on_event=on_event)
    print(f"Betaal [{reply.status}]: {reply}   ({time.monotonic() - started:.1f}s)")


if __name__ == "__main__":
    main()
