#### GEN-AI Case Study – Executive Summary Report

#### Details of Submission
- Participant: Edukondalu Gundeboina
- Case Study: AI-Powered Banking Fraud Investigation and Dispute Resolution
- Date: 2026-12-22
- Overall Score: 92 (out of 100)
- Grade: Excellent
- Status: Pass

**Submission completeness:** Complete. All Step-1 components are present and verified in code: presentation layer (`ui/streamlit_app.py`), FastAPI microservice layer (`fintrust/api/main.py`), GenAI knowledge layer (`fintrust/genai/`, `fintrust/evidence/policy_rag.py`), both orchestration runtimes (`fintrust/runtimes/langgraph_runtime.py`, `adk_runtime.py`), agent/evidence layer (`fintrust/agents/`, `fintrust/evidence/tools.py` — 6 read-only tools), review/audit layer (`fintrust/audit.py`, hash-chained `audit_events`), the reference case `BFS-FRD-1001` run end-to-end on both runtimes (`scripts/demo.py`), enforced human gate, 42-test pytest suite, documented Devin assignment (`docs/DEVIN_ASSIGNMENT.md`), and a framework comparison via shared-agent parity tests (`tests/test_runtime_parity.py`).

#### Evaluation Summary Table

| Submission Complete (Yes/No) | Business Understanding | Architecture Quality | Agent Design Quality | Workflow & Orchestration | GenAI & Policy RAG | Explainability, Audit & Human Governance | API, Security & Testing | Devin Workflow | Implementation Readiness | Score (out of 100) | Key Remarks |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Yes | 10/10 | 14/15 | 13/15 | 14/15 | 8/10 | 15/15 | 9/10 | 4/5 | 5/5 | 92 | Both runtimes verified end-to-end on the same case with parity PASS; human gate enforced at API and runtime level; citations + abstention + audit chain all evidenced. Minor gaps: heuristic (non-LLM) structured extraction, TF-IDF instead of true embeddings, merged evidence-agent responsibilities, demo API keys in code. |

**Dimension rationale (evidence-based):**

- **Business Understanding (10/10):** `README.md` precisely restates the problem (fragmented evidence, manual review effort) and the governing constraint — "No automated refunds, freezes or final fraud verdicts." Domain realism is strong (INR amounts, Indian metros, OTP/KYC artifacts in `data/seed_data.json`). All five stated objectives are addressed, including LangGraph-vs-ADK comparison and a controlled Devin workflow.
- **Architecture (14/15):** Clean six-layer separation with a common runtime interface — both runtimes call the same `fintrust/agents/core.py` pipeline, which is what makes parity meaningful. Devin is documented as strictly outside the investigation runtime. Minor deduction: runtime state (`MemorySaver`, `InMemorySessionService`) is in-process only, though the limitation is candidly documented with a production alternative (`docs/DEVIN_ASSIGNMENT.md` operational notes).
- **Agent Design (13/15):** All six expected components exist with correct outputs: intake emits category/facts/unknowns/validation flags (`fintrust/genai/intake.py`), evidence tools return stable `evidence_id`s, reconciliation emits indicators/contradictions/missing evidence with **no verdict**, policy agent cites or abstains, and the reporter always sets `requires_human_decision=True`. Design weakness (merged responsibilities): Transaction/Device and Customer History agents share a single `gather_evidence` implementation — in LangGraph they are literally one `evidence_node`; ADK models them as one `EvidenceAgent` class. The review/disposition also does not embed the audit event IDs it generates.
- **Workflow & Orchestration (14/15):** The 8-step flow is implemented and demonstrated. LangGraph uses `StateGraph` + `MemorySaver` + `interrupt_before=["human_review"]`; ADK uses a real `google.adk` `SequentialAgent` of `BaseAgent` specialists plus an application-gated `DispositionAgent`. Error handling is strong: tool outages become `missing_evidence` (never silent), runtime failure reverts the case to `CREATED` with an `investigation_failed` audit event, and missing-policy abstention forces manual review. Verified live: `scripts/demo.py` produced identical normalized reports on both runtimes (`PARITY CHECK: PASS`) and a valid audit chain. Minor deduction: ADK "pause" is two separate sessions rather than a suspended invocation — acceptable for an application-level gate but architecturally coarser than LangGraph's checkpointed interrupt.
- **GenAI & Policy RAG (8/10):** Extraction is constrained to the `ExtractedFacts` Pydantic schema; prompt-injection and SQL-injection markers are flagged in `input_validation_flags` and tested. Policy retrieval returns document/version/section/chunk citations and abstains explicitly below threshold or on an empty index. Deductions: structured extraction is regex/heuristic — the LLM (Gemini optional, deterministic stub default) is used only for the summary sentence, so "prompt-based extraction" is nominal; and the index is TF-IDF lexical cosine, not embeddings-based retrieval.
- **Explainability, Audit & Governance (15/15):** Recommendations cite evidence IDs and policy chunks with a plain-language rationale; `audit.py` is append-only and SHA-256 hash-chained with a `/audit/verify` endpoint (verified `valid: true` live). The human gate is enforced at three levels — API returns 409 unless `PENDING_REVIEW` and 422 for override-without-route; the LangGraph `human_review` node raises without an `analyst_decision`; the ADK `DispositionAgent` raises without a decision in session state. Analyst identity, rationale, timestamp and final route are persisted. No code path performs refunds, freezes, or fraud verdicts (verified by source inspection). Contradictions (Bengaluru-vs-Mumbai) and missing evidence are surfaced explicitly.
- **API, Security & Testing (9/10):** API verified live (case CRUD, investigate, review queue, audit views). RBAC is enforced at every role boundary, including a non-obvious hardening: transaction→customer ownership is checked at intake to prevent evidence leakage across customers. 42/42 pytest tests pass, covering all required scenarios — unauthorized payment, duplicate payment, missing policy, evidence outage, prompt/SQL injection, access control, cross-runtime parity, and retry-after-failure. Deduction: API keys are hardcoded demo credentials in `fintrust/config.py` (documented as synthetic, but should be env-sourced before any real deployment).
- **Devin Workflow (4/5):** `docs/DEVIN_ASSIGNMENT.md` documents the assignment scope, a changes-produced table with review notes, a hardening pass (ownership enforcement, retryable failures, restart-safe IDs, disposition guard), and test evidence. Devin is verifiably outside the decision path. Deduction: no VCS-level evidence (diffs/PR links) ships with the submission — the git history contains only unrelated commits — so "reviewed changes" rests on the document's testimony alone.
- **Implementation Readiness (5/5):** Real, current dependencies (`requirements.txt`): Python 3.12, FastAPI, Streamlit, LangGraph, `google-adk`, Pydantic, pytest — each mapped to a clear responsibility. The system runs end-to-end (API + UI verified live), supports a code walkthrough via `scripts/demo.py`, per-node traces in LangGraph state, and the audit endpoint.

**Critical-failure check:** none. Both runtimes implemented; gate enforced and non-bypassable through the API; no automated consequential action; 6 functioning evidence tools (≥3 required).

#### Final Recommendations for Participant

- **Strengths to Highlight**
  - Genuinely interchangeable runtimes: shared `fintrust/agents` core means the parity test compares real equivalence, verified end-to-end (`demo.py`, `test_runtime_parity.py`).
  - Defense-in-depth human governance: the gate is enforced in the API (409/422), the LangGraph interrupt + node guard, and the ADK disposition agent — three independent layers.
  - Honest-degradation engineering: outages and missing policy become recorded `missing_evidence`/abstention and route to manual review rather than fabricated answers.
  - Security maturity beyond the brief: transaction→customer ownership check, injection flagging, hash-chained audit with a verify endpoint, and documented hardening regressions.
  - Excellent documentation: README rubric mapping, architecture narrative, and operational notes that candidly state in-memory-state limitations.

- **Areas for Improvement**
  - Make structured complaint extraction actually LLM-driven (prompt → JSON → schema validation with the existing fallback), rather than regex heuristics plus an LLM summary.
  - Upgrade policy RAG from TF-IDF lexical scoring to real embeddings/vector search (e.g., a local embedding model or Vertex embeddings) to satisfy the "embeddings" requirement.
  - Split evidence gathering into per-responsibility agents/functions (transaction+device vs. customer history vs. location) so agent boundaries match the design doc.
  - Externalize demo API keys into environment configuration; add rate limiting and HTTPS notes for deployment realism.
  - Attach the generated audit event IDs to the recorded review/disposition for a fully linked trace; ship PR/diff links for the Devin-produced changes.

- **Learning Outcomes Demonstrated**
  - Human-governed agentic design: enforced interrupts/gates, no automated consequential actions, normalized "route-not-verdict" recommendations.
  - Cross-framework orchestration: explicit-state LangGraph checkpointing vs. ADK session/state specialists, with a measurable parity harness.
  - Evidence-grounded GenAI: constrained schemas, citation-bearing retrieval, abstention, and injection-aware intake.
  - Production-minded API engineering: RBAC, ownership checks, idempotent/retryable failure semantics, and immutable audit trails.
  - Engineering discipline with AI-assist tooling: scoped Devin assignment, review notes, and test-backed evidence.

- **Final Verdict on Solution Quality**
  - An enterprise-ready reference implementation that meets or exceeds every mandatory requirement of the case study. Both agentic frameworks run the same synthetic case end-to-end with verified output parity, the human decision gate is technically enforced at multiple layers, and auditability is cryptographically sound. The remaining deductions are refinement-level (true LLM extraction, embedding-based retrieval, agent granularity, demo credential hygiene), not architectural. Score: **92/100 — Excellent. Status: Pass.**
