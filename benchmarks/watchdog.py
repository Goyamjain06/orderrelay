"""Stops a benchmark that hangs, and shows that a slow one is still working."""

import os
import sys
import threading
import time

_step = "starting"


def step(name: str) -> None:
    """Say what is happening now. Repeated in every progress line."""
    global _step
    _step = name


def watch(limit: float, clean_up=lambda: None, every: float = 20) -> None:
    """Print progress every few seconds, and end the program after `limit`."""
    def loop():
        start = time.monotonic()
        while (passed := time.monotonic() - start) < limit:
            time.sleep(min(every, limit - passed))
            print(f"[{time.monotonic() - start:4.0f}s of {limit:.0f}s] {_step}",
                  file=sys.stderr, flush=True)
        print(f"TIME LIMIT: stopped after {limit:.0f}s while: {_step}. "
              "Nothing from this run was saved.", file=sys.stderr, flush=True)
        try:
            clean_up()
        finally:
            os._exit(1)  # works even if the main thread is stuck

    threading.Thread(target=loop, daemon=True).start()
