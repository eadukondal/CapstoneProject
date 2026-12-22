# Devin Engineering Assignment — FinTrust Investigation System

## Assignment

Build, test and maintain the supporting banking API for the FinTrust
fraud-investigation case study, in a controlled development workflow:

1. Implement the FastAPI case-management service (auth, validation,
   persistence, audit) and the two interchangeable investigation
   runtimes (LangGraph graph + Google ADK agents).
2. Prove cross-runtime parity on identical synthetic cases.
3. Add automated validation and security tests (prompt injection,
   SQL-injection payloads, role-based access control, evidence outages,
   policy abstention).
4. Keep consequential decisions behind an enforced human gate.

## Changes produced

| Area | Files | Review notes |
|---|---|---|
| Schemas & config | `fintrust/schemas.py`, `config.py` | All outputs validated by Pydantic; env-overridable settings |
| Persistence | `fintrust/db.py`, `audit.py` | SQLite store; audit events are append-only and hash-chained (`verify_chain`) |
| Evidence tools | `fintrust/evidence/` | 6 read-only tools; `ToolUnavailableError`/`EvidenceNotFoundError` become `missing_evidence`, never fabricated |
| Policy RAG | `fintrust/evidence/policy_rag.py` | Section-level chunks, TF-IDF index, doc/version/section/chunk citations, threshold abstention |
| GenAI intake | `fintrust/genai/` | Pluggable provider (`FINTRUST_LLM_PROVIDER`); deterministic offline default; injection flagging |
| LangGraph runtime | `runtimes/langgraph_runtime.py` | `StateGraph`, `MemorySaver` checkpoints, `interrupt_before=["human_review"]` — graph cannot produce a disposition without a decision in state |
| ADK runtime | `runtimes/adk_runtime.py` | `SequentialAgent` of custom `BaseAgent` specialists sharing session state; disposition agent only runs after the app-level approval gate |
| REST API | `api/main.py` | API-key auth + RBAC; transaction→customer ownership checked at intake; review gate returns 409 before investigation and 422 on missing override route; failed investigations revert to CREATED (retryable) with an `investigation_failed` audit event |
| UI | `ui/streamlit_app.py` | Complaint intake, case status, analyst console |
| Tests | `tests/` | 42 tests: tools, RAG, parity, API lifecycle, scenarios, hardening regressions |
| Demo | `scripts/demo.py` | Same case through both runtimes, parity diff, human gate, audit verify |

## Test evidence

```
$ .venv/bin/python -m pytest tests/ -q
42 passed, 2 warnings
```

(2 warnings = ADK `SequentialAgent` deprecation notice; kept because it is
ADK's sanctioned pattern for deterministic specialist agents and the
replacement `google.adk.workflow.Workflow` graph API does not yet support
agent sub-agents.)

## Hardening pass (follow-up changes)

- **Transaction-ownership enforcement** — `POST /cases` now verifies the
  referenced transaction belongs to the filing customer; previously a
  customer could attach any known transaction ID and the investigation
  report would expose the real owner's device/auth/location evidence.
- **Retryable failures** — a runtime exception during investigation
  reverts the case to `CREATED` and writes an `investigation_failed`
  audit event instead of stranding the case in `INVESTIGATING`.
- **Restart-safe case IDs** — auto-generated IDs derive from the DB
  maximum rather than an in-process counter that reset on restart.
- **Disposition guard** — `POST /review` returns 502 if a runtime
  finishes without producing a disposition.
- **GenAI summary actually used** — intake now incorporates the LLM
  provider's summary text (previously the call was made and discarded).
- **Resource/test hygiene** — SQLite connections are explicitly closed;
  the missing-policy scenario test uses `tmp_path` instead of writing
  into the real policy directory.

```
$ .venv/bin/python scripts/demo.py
PARITY CHECK: PASS (normalized reports identical: True)
langgraph disposition: final_route=ESCALATE_FRAUD_TEAM decided_by=ANALYST-MEERA
adk disposition:       final_route=ESCALATE_FRAUD_TEAM decided_by=ANALYST-MEERA
Audit chain: {'valid': True, 'events_checked': 7}
```

## Human-governance guarantees verified by tests

- `POST /cases/{id}/review` returns **409** unless the case is
  `PENDING_REVIEW`; `override_route` without a route returns **422**.
- The LangGraph `human_review` node raises if resumed without an
  `analyst_decision` in checkpointed state.
- The ADK `DispositionAgent` raises if invoked without a decision in
  session state — the pipeline itself cannot reach disposition.
- Every recommendation sets `requires_human_decision=true` and carries
  a disclaimer that no automated action was taken.

## Operational notes

- LLM provider is offline-deterministic by default so CI and demos need
  no credentials; set `FINTRUST_LLM_PROVIDER=gemini` + `GOOGLE_API_KEY`
  to use Gemini for summarisation. Structured extraction is always
  schema-validated and falls back to the deterministic extractor.
- `MemorySaver`/`InMemorySessionService` keep runtime state in-process;
  case facts, reports, reviews and audit events are durably stored in
  SQLite (`data/fintrust.db`). For multi-process deployment, swap in
  `langgraph-checkpoint-sqlite` and a shared ADK session service.
