"""Read-only access to the synthetic banking evidence store.

Wraps the fictional fixture data behind a small accessor layer so tools
never touch raw files. ``simulate_outage`` lets tests and demos exercise
the missing-evidence/abstention path.
"""
from __future__ import annotations

import json
import threading
from typing import Any, Optional

from .. import config
from ..schemas import EvidenceNotFoundError, ToolUnavailableError

_LOCK = threading.Lock()
_CACHE: Optional[dict[str, Any]] = None
_OUTAGES: set[str] = set()  # dataset names currently "down"


def _load() -> dict[str, Any]:
    global _CACHE
    with _LOCK:
        if _CACHE is None:
            with open(config.SEED_FILE, encoding="utf-8") as fh:
                _CACHE = json.load(fh)
        return _CACHE


def reset_cache() -> None:
    """Test hook: drop the cached fixture data."""
    global _CACHE
    with _LOCK:
        _CACHE = None


def simulate_outage(dataset: str, down: bool = True) -> None:
    """Test/demo hook: mark a dataset unavailable (outage scenario)."""
    with _LOCK:
        (_OUTAGES.add if down else _OUTAGES.discard)(dataset)


def clear_outages() -> None:
    with _LOCK:
        _OUTAGES.clear()


def _dataset(name: str) -> dict[str, Any]:
    if name in _OUTAGES:
        raise ToolUnavailableError(f"evidence dataset '{name}' is unavailable")
    return _load().get(name, {})


def get(table: str, key: str) -> dict[str, Any]:
    row = _dataset(table).get(key)
    if row is None:
        raise EvidenceNotFoundError(f"{table}:{key} not found")
    return dict(row)


def find(table: str, **criteria: Any) -> list[dict[str, Any]]:
    rows = _dataset(table).values()
    return [
        dict(r)
        for r in rows
        if all(r.get(k) == v for k, v in criteria.items())
    ]
