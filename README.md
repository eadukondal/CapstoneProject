# FinTrust — Fraud Investigation & Dispute Resolution

An explainable, human-governed investigation system for a fictional
retail bank. GenAI organizes complaint evidence, agentic runtimes
recommend a review route with policy citations, and a fraud analyst
makes every consequential decision. **No automated refunds, freezes or
final fraud verdicts.**

All data is synthetic/fictional.

## Architecture

```
ui/streamlit_app.py           Banking portal (complaint intake, status,
                              analyst console)
fintrust/api/main.py          FastAPI REST: auth, cases, investigate,
                              review gate, audit views
fintrust/genai/               Complaint extraction -> constrained JSON
                              schema (Gemini if GOOGLE_API_KEY is set,
                              deterministic heuristic otherwise)
fintrust/evidence/            Approved read-only tools:
                              transactions, devices, auth, history,
                              locations + policy RAG (TF-IDF index with
                              doc/version/section/chunk citations and
                              explicit abstention)
fintrust/agents/              Shared specialist-agent logic + normalized
                              recommendation engine (both runtimes call
                              these — that's what parity tests compare)
fintrust/runtimes/
  langgraph_runtime.py        StateGraph + MemorySaver checkpoint +
                              interrupt_before=[human_review]
  adk_runtime.py              google.adk SequentialAgent of custom
                              BaseAgent specialists + app-level
                              approval gate
fintrust/db.py, audit.py      SQLite case store + append-only
                              hash-chained audit log
data/                         Synthetic fixtures + policy documents
```

## Workflow

1. Customer files a dispute → `POST /cases` (validated, role-checked,
   transaction→customer ownership enforced).
2. Analyst triggers investigation → `POST /cases/{id}/investigate?runtime=langgraph|adk`.
3. Intake agent extracts allegation category, facts, unknowns and
   input-validation flags (prompt/SQL injection markers).
4. Evidence agents call approved read-only tools; gaps are recorded as
   `missing_evidence`, never guessed.
5. Policy agent retrieves cited passages or **abstains**.
6. Reporting agent emits route + priority + evidence IDs — never a
   verdict — and the case pauses in `PENDING_REVIEW`.
7. Analyst approves/rejects/overrides via `POST /cases/{id}/review`
   (enforced gate: 409 before investigation, node refuses without a
   decision, override requires a route).
8. Every step writes hash-chained audit events; `GET /audit/verify`
   verifies integrity.

## Quick start

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# tests (42 passing: tools, RAG, parity, API, security/scenarios)
.venv/bin/python -m pytest tests/ -q

# end-to-end demo: same case through BOTH runtimes + parity check
.venv/bin/python scripts/demo.py

# API
.venv/bin/uvicorn fintrust.api.main:app --port 8000

# UI
.venv/bin/streamlit run ui/streamlit_app.py
```

## API keys (demo credentials)

| Key              | Role     | Identity       |
|------------------|----------|----------------|
| `cust-key-1024`  | customer | CUST-1024      |
| `cust-key-2048`  | customer | CUST-2048      |
| `analyst-key-1`  | analyst  | ANALYST-MEERA  |
| `analyst-key-2`  | analyst  | ANALYST-RAHUL  |
| `admin-key`      | admin    | ADMIN          |

Send as `X-API-Key`. Customers see only their own cases; only analysts
can investigate/review; audit views are analyst/admin.

## Example

```bash
curl -X POST localhost:8000/cases -H "X-API-Key: cust-key-1024" \
  -H "Content-Type: application/json" -d '{
    "case_id": "BFS-FRD-1001", "customer_id": "CUST-1024",
    "transaction_id": "TXN-98765", "allegation_type": "unauthorized",
    "complaint_text": "I did not make this ₹45,000 online card payment.
      I was in Bengaluru but the transaction is associated with Mumbai
      on an unrecognized device."}'

curl -X POST "localhost:8000/cases/BFS-FRD-1001/investigate?runtime=langgraph" \
  -H "X-API-Key: analyst-key-1"
# -> recommendation: ESCALATE_FRAUD_TEAM / P1, cited policy passages,
#    status PENDING_REVIEW

curl -X POST localhost:8000/cases/BFS-FRD-1001/review \
  -H "X-API-Key: analyst-key-1" -H "Content-Type: application/json" -d '{
    "decision": "approve_route",
    "rationale": "Evidence supports fraud-team escalation."}'
```

## Scenarios covered by tests

- Unauthorized payment (geo-mismatch + unrecognized device + unconfirmed
  auth) → ESCALATE_FRAUD_TEAM/P1 on both runtimes (parity-tested).
- Duplicate payment on recognized device → lower-priority route.
- Missing policy corpus → explicit abstention + INSUFFICIENT_EVIDENCE
  manual review.
- Evidence outages → missing-evidence routing, no silent failure.
- Prompt injection / SQL-injection text → flagged, human gate intact.
- Access control → 401/403 enforcement at every role boundary, plus
  transaction→customer ownership at intake.
- Runtime failure mid-investigation → case reverts to CREATED (retryable)
  with an `investigation_failed` audit event.

## Rubric mapping

| Requirement | Where |
|---|---|
| End-to-end both runtimes | `scripts/demo.py`, `tests/test_runtime_parity.py` |
| ≥3 evidence tools | 6 tools in `fintrust/evidence/tools.py` + `policy_rag.py` |
| Policy citations / abstention | `PolicyCitation` chunks, threshold abstain |
| Enforced human gate | `interrupt_before` (LangGraph), `DispositionAgent` gate (ADK), API 409/422 |
| REST API + validation/security tests | `fintrust/api/main.py`, `tests/test_api.py`, `test_scenarios.py` |
| Auditable history | hash-chained `audit_events`, `/audit/verify` |
| Devin engineering evidence | `docs/DEVIN_ASSIGNMENT.md` |
