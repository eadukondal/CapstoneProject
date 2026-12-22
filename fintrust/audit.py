"""Append-only, hash-chained audit log.

Every evidence retrieval, agent action and human decision is recorded as an
immutable event. Each event hash covers the previous event's hash, so any
tampering breaks the chain and is detected by ``verify_chain``.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import closing
from typing import Any, Optional

from . import config
from .schemas import AuditEvent, utcnow

_LOCK = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

GENESIS_HASH = "GENESIS"


def _connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_audit() -> None:
    with _LOCK, closing(_connect()) as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def _hash(seq: int, case_id: str, event_type: str, actor: str,
          payload_json: str, prev_hash: str, created_at: str) -> str:
    blob = "|".join(
        [str(seq), case_id, event_type, actor, payload_json, prev_hash, created_at]
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def log_event(case_id: str, event_type: str, actor: str,
              payload: dict[str, Any]) -> AuditEvent:
    payload_json = json.dumps(payload, sort_keys=True, default=str)
    with _LOCK, closing(_connect()) as conn:
        row = conn.execute(
            "SELECT seq, event_hash FROM audit_events ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        prev_hash = row["event_hash"] if row else GENESIS_HASH
        next_seq = (row["seq"] + 1) if row else 1
        created_at = utcnow()
        event_hash = _hash(next_seq, case_id, event_type, actor,
                           payload_json, prev_hash, created_at)
        conn.execute(
            """INSERT INTO audit_events
               (case_id, event_type, actor, payload_json, prev_hash,
                event_hash, created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (case_id, event_type, actor, payload_json, prev_hash,
             event_hash, created_at),
        )
        conn.commit()
    return AuditEvent(
        seq=next_seq, case_id=case_id, event_type=event_type, actor=actor,
        payload=payload, prev_hash=prev_hash, event_hash=event_hash,
        created_at=created_at,
    )


def get_events(case_id: Optional[str] = None) -> list[AuditEvent]:
    with closing(_connect()) as conn:
        if case_id:
            rows = conn.execute(
                "SELECT * FROM audit_events WHERE case_id=? ORDER BY seq",
                (case_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM audit_events ORDER BY seq"
            ).fetchall()
    return [
        AuditEvent(
            seq=r["seq"], case_id=r["case_id"], event_type=r["event_type"],
            actor=r["actor"], payload=json.loads(r["payload_json"]),
            prev_hash=r["prev_hash"], event_hash=r["event_hash"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


def verify_chain() -> dict[str, Any]:
    """Recompute every hash; return validity and first broken link if any."""
    events = get_events()
    prev_hash = GENESIS_HASH
    for ev in events:
        expected = _hash(ev.seq, ev.case_id, ev.event_type, ev.actor,
                         json.dumps(ev.payload, sort_keys=True, default=str),
                         prev_hash, ev.created_at)
        if ev.prev_hash != prev_hash or ev.event_hash != expected:
            return {"valid": False, "broken_at_seq": ev.seq,
                    "events_checked": ev.seq}
        prev_hash = ev.event_hash
    return {"valid": True, "events_checked": len(events)}
