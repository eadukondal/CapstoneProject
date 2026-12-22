"""SQLite-backed case store. Single-file demo persistence."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import closing
from typing import Optional

from . import config
from .schemas import (
    AllegationType,
    AnalystReview,
    CaseRecord,
    CaseReport,
    CaseStatus,
    ExtractedFacts,
    RuntimeName,
    utcnow,
)

_LOCK = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    transaction_id TEXT NOT NULL,
    allegation_type TEXT NOT NULL,
    complaint_text TEXT NOT NULL,
    status TEXT NOT NULL,
    intake_json TEXT,
    report_json TEXT,
    review_json TEXT,
    runtime TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def _connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _LOCK, closing(_connect()) as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def _to_record(row: sqlite3.Row) -> CaseRecord:
    return CaseRecord(
        case_id=row["case_id"],
        customer_id=row["customer_id"],
        transaction_id=row["transaction_id"],
        allegation_type=AllegationType(row["allegation_type"]),
        complaint_text=row["complaint_text"],
        status=CaseStatus(row["status"]),
        intake=ExtractedFacts(**json.loads(row["intake_json"]))
        if row["intake_json"]
        else None,
        report=CaseReport(**json.loads(row["report_json"]))
        if row["report_json"]
        else None,
        review=AnalystReview(**json.loads(row["review_json"]))
        if row["review_json"]
        else None,
        runtime=RuntimeName(row["runtime"]) if row["runtime"] else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def create_case(
    case_id: str,
    customer_id: str,
    transaction_id: str,
    allegation_type: AllegationType,
    complaint_text: str,
) -> CaseRecord:
    now = utcnow()
    with _LOCK, closing(_connect()) as conn:
        conn.execute(
            """INSERT INTO cases
               (case_id, customer_id, transaction_id, allegation_type,
                complaint_text, status, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                case_id,
                customer_id,
                transaction_id,
                allegation_type.value,
                complaint_text,
                CaseStatus.CREATED.value,
                now,
                now,
            ),
        )
        conn.commit()
        return _to_record(
            conn.execute(
                "SELECT * FROM cases WHERE case_id=?", (case_id,)
            ).fetchone()
        )


def next_case_id(prefix: str = "BFS-FRD-") -> str:
    """Smallest unused ID after the current DB maximum — restart-safe,
    unlike an in-process counter."""
    with _LOCK, closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT case_id FROM cases WHERE case_id LIKE ?",
            (f"{prefix}%",),
        ).fetchall()
    highest = 1000
    for r in rows:
        suffix = r["case_id"].removeprefix(prefix)
        if suffix.isdigit():
            highest = max(highest, int(suffix))
    return f"{prefix}{highest + 1}"


def get_case(case_id: str) -> Optional[CaseRecord]:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM cases WHERE case_id=?", (case_id,)
        ).fetchone()
    return _to_record(row) if row else None


def list_cases(customer_id: Optional[str] = None) -> list[CaseRecord]:
    with closing(_connect()) as conn:
        if customer_id:
            rows = conn.execute(
                "SELECT * FROM cases WHERE customer_id=? ORDER BY created_at",
                (customer_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM cases ORDER BY created_at"
            ).fetchall()
    return [_to_record(r) for r in rows]


def update_case(
    case_id: str,
    *,
    status: Optional[CaseStatus] = None,
    intake: Optional[ExtractedFacts] = None,
    report: Optional[CaseReport] = None,
    review: Optional[AnalystReview] = None,
    runtime: Optional[RuntimeName] = None,
) -> CaseRecord:
    sets, params = [], []
    if status is not None:
        sets.append("status=?")
        params.append(status.value)
    if intake is not None:
        sets.append("intake_json=?")
        params.append(intake.model_dump_json())
    if report is not None:
        sets.append("report_json=?")
        params.append(report.model_dump_json())
    if review is not None:
        sets.append("review_json=?")
        params.append(review.model_dump_json())
    if runtime is not None:
        sets.append("runtime=?")
        params.append(runtime.value)
    sets.append("updated_at=?")
    params.append(utcnow())
    params.append(case_id)
    with _LOCK, closing(_connect()) as conn:
        conn.execute(f"UPDATE cases SET {', '.join(sets)} WHERE case_id=?", params)
        conn.commit()
        return _to_record(
            conn.execute(
                "SELECT * FROM cases WHERE case_id=?", (case_id,)
            ).fetchone()
        )
