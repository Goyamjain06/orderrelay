"""Limits for the public demo. Used only in demo mode.

The counts live in memory: the demo is one API process, and a restart also
resets the demo itself.
"""

import time
from collections import Counter

from fastapi.responses import JSONResponse

MAX_BODY = 16 * 1024  # the sample message is about 3 KB
READS_PER_MINUTE = 300  # per address; one open tab needs up to about 100
WRITES_PER_MINUTE = 40  # per address
ALL_WRITES_PER_MINUTE = 200  # everyone together, whatever address they claim
WRITES_PER_RUN = 500  # until the next reset, so the small database cannot fill up
IN_USE_SECONDS = 5 * 60

last_writes: dict[str, float] = {}  # visitor -> when they last changed something
writes_since_reset = 0


def forget() -> None:
    """Call after a reset."""
    global writes_since_reset
    last_writes.clear()
    writes_since_reset = 0


def note_write(visitor: str) -> None:
    global writes_since_reset
    writes_since_reset += 1
    last_writes[visitor] = time.monotonic()


def minutes_since_someone_else(visitor: str) -> int | None:
    """Whole minutes since another visitor used the demo; None if not recently."""
    others = [at for name, at in last_writes.copy().items() if name != visitor or not name]
    age = time.monotonic() - max(others, default=float("-inf"))
    return int(age // 60) if age < IN_USE_SECONDS else None


def _header(scope, name: bytes) -> str:
    return next((v.decode("latin-1") for k, v in scope["headers"] if k == name), "")


def visitor_of(scope) -> str:
    """A random ID the browser made up. It identifies nobody."""
    return _header(scope, b"x-visitor")[:64]


def _address(scope) -> str:
    # A sender can fake these headers, so there is also a limit for everyone.
    forwarded = _header(scope, b"cf-connecting-ip") or _header(scope, b"x-forwarded-for")
    return forwarded.split(",")[0].strip() or (scope.get("client") or ["?"])[0]


class DemoGuard:
    """Refuses requests that are too many or too large, before the app sees them."""

    def __init__(self, app):
        self.app, self.minute, self.counts = app, None, Counter()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        writing = scope["method"] not in ("GET", "HEAD", "OPTIONS")
        resetting = scope["path"].endswith("/demo/reset")
        if self._too_many(_address(scope), writing):
            return await _refuse(429, "Too many requests. Please wait a minute.")(
                scope, receive, send)
        if writing and not resetting and writes_since_reset >= WRITES_PER_RUN:
            return await _refuse(429, 'This shared demo is full. Click "Reset demo".')(
                scope, receive, send)
        if writing:
            messages, size = [], 0
            while True:
                message = await receive()
                messages.append(message)
                size += len(message.get("body", b""))
                if size > MAX_BODY:
                    return await _refuse(413, f"The demo accepts at most {MAX_BODY // 1024} KB.")(
                        scope, receive, send)
                if not message.get("more_body"):
                    break
            if not resetting:
                note_write(visitor_of(scope))
            original = receive

            async def receive():
                return messages.pop(0) if messages else await original()
        await self.app(scope, receive, send)

    def _too_many(self, address: str, writing: bool) -> bool:
        minute = int(time.monotonic() // 60)
        if minute != self.minute:
            self.minute, self.counts = minute, Counter()
        self.counts[address, writing] += 1
        self.counts["all writes"] += writing
        if writing and self.counts["all writes"] > ALL_WRITES_PER_MINUTE:
            return True
        return self.counts[address, writing] > (
            WRITES_PER_MINUTE if writing else READS_PER_MINUTE)


def _refuse(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status, headers={"Retry-After": "60"})
