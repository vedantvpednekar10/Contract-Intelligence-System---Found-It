from asyncio import Task
from dataclasses import dataclass, field
from secrets import token_urlsafe
from time import monotonic
from app.services.parser import Page

TTL = 1800


@dataclass
class Session:
    expires: float
    generation: int = 0
    pages: tuple[Page, ...] = ()
    pending: int = 0
    scan: Task | None = None
    scan_progress: str = ""

    def cancel_scan(self):
        if self.scan:
            self.scan.cancel()
            self.scan = None
        self.scan_progress = ""

    pdf: bytes = b""
    version: str = ""
    filename: str = ""
    last_ranking: tuple | None = None
    index: tuple | None = None
    citations: dict[str, tuple[int, int, int]] = field(default_factory=dict)


# Accessed only by the single server event loop.
sessions: dict[str, Session] = {}


def expire():
    now = monotonic()
    for key, session in list(sessions.items()):
        if session.expires <= now:
            session.cancel_scan()
            del sessions[key]


def begin(cookie):
    expire()
    key = cookie if cookie in sessions else token_urlsafe(32)
    session = sessions.setdefault(key, Session(monotonic() + TTL))
    session.pending += 1
    return key, session, session.pending

