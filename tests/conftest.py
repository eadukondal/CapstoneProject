import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fintrust import audit, config, db  # noqa: E402
from fintrust.evidence import policy_rag, store  # noqa: E402
from fintrust.runtimes import adk_runtime, langgraph_runtime  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """Each test gets a fresh SQLite DB and clean caches/outages."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    audit.init_audit()
    store.reset_cache()
    store.clear_outages()
    policy_rag.reset_index()
    langgraph_runtime.reset_runtime()
    adk_runtime.reset_runtime()
    yield
    store.clear_outages()


@pytest.fixture
def api_client():
    from fastapi.testclient import TestClient

    from fintrust.api.main import create_app

    return TestClient(create_app())


CUSTOMER_KEY = "cust-key-1024"
CUSTOMER2_KEY = "cust-key-2048"
ANALYST_KEY = "analyst-key-1"
ADMIN_KEY = "admin-key"


def complaint_payload(txn="TXN-98765", customer="CUST-1024",
                      case_id="BFS-FRD-1001", text=None, alleg="unauthorized"):
    return {
        "case_id": case_id,
        "customer_id": customer,
        "transaction_id": txn,
        "allegation_type": alleg,
        "complaint_text": text or (
            "I did not make this ₹45,000 online card payment to "
            "DigiGadgets. I was in Bengaluru that evening but the "
            "transaction is associated with Mumbai on an unrecognized "
            "device. Authentication was not completed by me."
        ),
    }
