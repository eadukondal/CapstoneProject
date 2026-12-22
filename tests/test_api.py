"""REST API: auth, lifecycle, review gate and audit endpoints."""
from fintrust.runtimes import langgraph_runtime
from tests.conftest import (
    ADMIN_KEY,
    ANALYST_KEY,
    CUSTOMER_KEY,
    complaint_payload,
)


def _create(api_client, key=CUSTOMER_KEY, **kw):
    return api_client.post(
        "/cases", json=complaint_payload(**kw),
        headers={"X-API-Key": key},
    )


def test_health(api_client):
    assert api_client.get("/health").status_code == 200


def test_unauthenticated_rejected(api_client):
    assert api_client.get("/cases").status_code == 401
    r = api_client.post("/cases", json=complaint_payload())
    assert r.status_code in (401, 403)


def test_customer_cannot_review(api_client):
    _create(api_client)
    r = api_client.post(
        "/cases/BFS-FRD-1001/review",
        json={"decision": "approve_route",
              "rationale": "trying to self-approve"},
        headers={"X-API-Key": CUSTOMER_KEY},
    )
    assert r.status_code == 403


def test_customer_cannot_file_for_someone_else(api_client):
    r = _create(api_client, customer="CUST-2048")
    assert r.status_code == 403


def test_customer_cannot_read_others_case(api_client):
    _create(api_client, key="cust-key-2048", customer="CUST-2048",
            case_id="BFS-FRD-2001", txn="TXN-55001",
            text="duplicate charge of ₹1,200 at CityFuel in Pune",
            alleg="duplicate")
    r = api_client.get("/cases/BFS-FRD-2001",
                       headers={"X-API-Key": CUSTOMER_KEY})
    assert r.status_code == 403


def test_full_lifecycle_langgraph(api_client):
    r = _create(api_client)
    assert r.status_code == 201
    assert r.json()["status"] == "CREATED"

    r = api_client.post(
        "/cases/BFS-FRD-1001/investigate?runtime=langgraph",
        headers={"X-API-Key": ANALYST_KEY},
    )
    assert r.status_code == 200
    report = r.json()
    assert report["runtime"] == "langgraph"
    assert report["recommendation"]["requires_human_decision"] is True
    assert report["recommendation"]["route"] == "ESCALATE_FRAUD_TEAM"
    assert report["policy"]["citations"], "expected policy citations"
    assert len(report["evidence"]) >= 3  # >=3 functioning tools used

    case = api_client.get("/cases/BFS-FRD-1001",
                          headers={"X-API-Key": ANALYST_KEY}).json()
    assert case["status"] == "PENDING_REVIEW"

    r = api_client.post(
        "/cases/BFS-FRD-1001/review",
        json={"decision": "approve_route",
              "rationale": "Evidence supports fraud-team escalation."},
        headers={"X-API-Key": ANALYST_KEY},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "REVIEW_COMPLETE"
    assert r.json()["review"]["analyst_id"] == "ANALYST-MEERA"


def test_full_lifecycle_adk(api_client):
    _create(api_client, case_id="BFS-FRD-3003")
    r = api_client.post(
        "/cases/BFS-FRD-3003/investigate?runtime=adk",
        headers={"X-API-Key": ANALYST_KEY},
    )
    assert r.status_code == 200
    assert r.json()["runtime"] == "adk"
    assert r.json()["recommendation"]["route"] == "ESCALATE_FRAUD_TEAM"

    r = api_client.post(
        "/cases/BFS-FRD-3003/review",
        json={"decision": "override_route",
              "route_override": "ENHANCED_MANUAL_REVIEW",
              "rationale": "Escalation warranted but keep manual review "
                           "for extra evidence."},
        headers={"X-API-Key": ANALYST_KEY},
    )
    assert r.status_code == 200
    assert r.json()["review"]["route_override"] == \
        "ENHANCED_MANUAL_REVIEW"


def test_review_gate_blocks_premature_review(api_client):
    _create(api_client)
    r = api_client.post(
        "/cases/BFS-FRD-1001/review",
        json={"decision": "approve_route",
              "rationale": "premature approval attempt"},
        headers={"X-API-Key": ANALYST_KEY},
    )
    assert r.status_code == 409


def test_cannot_investigate_twice(api_client):
    _create(api_client)
    api_client.post("/cases/BFS-FRD-1001/investigate",
                    headers={"X-API-Key": ANALYST_KEY})
    r = api_client.post("/cases/BFS-FRD-1001/investigate",
                        headers={"X-API-Key": ANALYST_KEY})
    assert r.status_code == 409


def test_override_requires_route(api_client):
    _create(api_client)
    api_client.post("/cases/BFS-FRD-1001/investigate",
                    headers={"X-API-Key": ANALYST_KEY})
    r = api_client.post(
        "/cases/BFS-FRD-1001/review",
        json={"decision": "override_route",
              "rationale": "override without specifying a route"},
        headers={"X-API-Key": ANALYST_KEY},
    )
    assert r.status_code == 422


def test_audit_trail_and_chain(api_client):
    _create(api_client)
    api_client.post("/cases/BFS-FRD-1001/investigate",
                    headers={"X-API-Key": ANALYST_KEY})
    events = api_client.get(
        "/cases/BFS-FRD-1001/audit",
        headers={"X-API-Key": ANALYST_KEY},
    ).json()
    types = {e["event_type"] for e in events}
    assert "case_created" in types
    assert "evidence_retrieved" in types
    assert "recommendation_generated" in types

    res = api_client.get("/audit/verify",
                         headers={"X-API-Key": ADMIN_KEY})
    assert res.json()["valid"] is True


def test_customer_cannot_view_audit(api_client):
    _create(api_client)
    r = api_client.get("/cases/BFS-FRD-1001/audit",
                       headers={"X-API-Key": CUSTOMER_KEY})
    assert r.status_code == 403


# -------------------------------------------------- hardening regressions

def test_customer_cannot_reference_other_customers_transaction(api_client):
    # TXN-77001 belongs to CUST-3072; CUST-1024 must not attach it to a
    # case, or the investigation report would leak CUST-3072's evidence.
    r = _create(api_client, txn="TXN-77001", case_id="BFS-FRD-8008")
    assert r.status_code == 403


def test_unknown_transaction_still_filed(api_client):
    # Unknown transaction IDs are allowed — the gap is recorded as
    # missing_evidence during investigation, not rejected at intake.
    r = _create(api_client, txn="TXN-UNKNOWN-1", case_id="BFS-FRD-8009")
    assert r.status_code == 201


def test_auto_case_id_derived_from_db(api_client):
    _create(api_client, case_id="BFS-FRD-5000")
    payload = complaint_payload()
    payload.pop("case_id")
    r = api_client.post("/cases", json=payload,
                        headers={"X-API-Key": CUSTOMER_KEY})
    assert r.status_code == 201
    assert r.json()["case_id"] == "BFS-FRD-5001"


def test_investigation_failure_reverts_status_and_allows_retry(
        api_client, monkeypatch):
    _create(api_client)
    original = langgraph_runtime.run_investigation

    def boom(case):
        raise RuntimeError("synthetic runtime failure")

    monkeypatch.setattr(langgraph_runtime, "run_investigation", boom)
    r = api_client.post("/cases/BFS-FRD-1001/investigate",
                        headers={"X-API-Key": ANALYST_KEY})
    assert r.status_code == 502
    case = api_client.get("/cases/BFS-FRD-1001",
                          headers={"X-API-Key": ANALYST_KEY}).json()
    assert case["status"] == "CREATED"

    monkeypatch.setattr(langgraph_runtime, "run_investigation", original)
    r = api_client.post("/cases/BFS-FRD-1001/investigate",
                        headers={"X-API-Key": ANALYST_KEY})
    assert r.status_code == 200
