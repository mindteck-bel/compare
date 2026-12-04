"""In-memory compare sessions (demo scale). Keeps upload *copies* for annotation."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.compare.models import CompareResult


@dataclass
class CompareSession:
    result: CompareResult
    left_bytes: bytes
    right_bytes: bytes
    left_name: str
    right_name: str
    left_suffix: str
    right_suffix: str
    text_only: bool = False
    meta: dict = field(default_factory=dict)


_SESSIONS: dict[str, CompareSession] = {}


def put_session(session_id: str, session: CompareSession) -> None:
    _SESSIONS[session_id] = session


def get_session(session_id: str) -> CompareSession | None:
    return _SESSIONS.get(session_id)


def clear_sessions_for_tests() -> None:
    _SESSIONS.clear()
