"""FinTrust dispute portal — Streamlit UI over the REST API.

Tabs:
  1. Submit Complaint (customer role)
  2. Case Status (customer / analyst)
  3. Analyst Console (investigate, view report, approve/reject route)
"""
from __future__ import annotations

import os

import requests
import streamlit as st

API = os.getenv("FINTRUST_API_URL", "http://localhost:8000")

KEYS = {
    "Customer Asha (CUST-1024)": "cust-key-1024",
    "Customer Rohan (CUST-2048)": "cust-key-2048",
    "Analyst Meera": "analyst-key-1",
    "Analyst Rahul": "analyst-key-2",
    "Admin": "admin-key",
}

st.set_page_config(page_title="FinTrust Dispute Portal", layout="wide")
st.title("FinTrust Bank — Fraud Investigation & Dispute Resolution")

persona = st.sidebar.selectbox("Acting as", list(KEYS))
HEADERS = {"X-API-Key": KEYS[persona]}


def req(method: str, path: str, **kw):
    r = requests.request(method, f"{API}{path}", headers=HEADERS,
                         timeout=30, **kw)
    if r.status_code >= 400:
        st.error(f"{r.status_code}: {r.json().get('detail', r.text)}")
        return None
    return r.json()


tab_file, tab_status, tab_analyst = st.tabs(
    ["Submit Complaint", "Case Status", "Analyst Console"]
)

# ------------------------------------------------------ submit complaint
with tab_file:
    st.subheader("File a dispute")
    txn = st.text_input("Transaction ID", value="TXN-98765")
    alleg = st.selectbox(
        "Allegation type", ["unauthorized", "duplicate", "suspicious"]
    )
    text = st.text_area(
        "Describe the issue",
        value=(
            "I did not make this ₹45,000 online card payment. I was in "
            "Bengaluru that evening but the transaction is associated "
            "with Mumbai on an unrecognized device. Authentication was "
            "not completed by me."
        ),
        height=140,
    )
    if st.button("Submit complaint"):
        customer_id = {
            "cust-key-1024": "CUST-1024",
            "cust-key-2048": "CUST-2048",
        }.get(KEYS[persona])
        if not customer_id:
            st.warning("Select a customer persona to file a complaint.")
        else:
            res = req(
                "POST", "/cases",
                json={
                    "customer_id": customer_id,
                    "transaction_id": txn,
                    "complaint_text": text,
                    "allegation_type": alleg,
                },
            )
            if res:
                st.success(f"Case {res['case_id']} created "
                           f"({res['status']})")
                st.json(res)

# ----------------------------------------------------------- case status
with tab_status:
    st.subheader("My cases")
    cases = req("GET", "/cases")
    if cases:
        for c in cases:
            st.write(
                f"**{c['case_id']}** — {c['allegation_type']} — "
                f"`{c['status']}` — txn {c['transaction_id']}"
            )
    sel = st.text_input("View case detail", value="")
    if sel and st.button("Load case"):
        detail = req("GET", f"/cases/{sel}")
        if detail:
            st.json(detail)

# -------------------------------------------------------- analyst console
with tab_analyst:
    st.subheader("Analyst console")
    if "analyst" not in persona.lower() and persona != "Admin":
        st.info("Select an analyst persona to investigate or review.")
    else:
        queue = req("GET", "/review-queue")
        st.write("**Pending review queue**")
        for c in queue or []:
            st.write(f"- {c['case_id']} ({c['allegation_type']})")

        cid = st.text_input("Case ID", value="BFS-FRD-1001",
                            key="analyst_case")
        runtime = st.radio("Runtime", ["langgraph", "adk"],
                           horizontal=True)
        col1, col2 = st.columns(2)
        if col1.button("Run investigation"):
            rep = req("POST",
                      f"/cases/{cid}/investigate?runtime={runtime}")
            if rep:
                st.success("Investigation complete — pending review")
                st.json(rep)
        if col2.button("Load report"):
            rep = req("GET", f"/cases/{cid}/report")
            if rep:
                st.json(rep)

        st.divider()
        st.write("**Record disposition** (mandatory human decision)")
        decision = st.selectbox(
            "Decision",
            ["approve_route", "reject_route", "override_route"],
        )
        override = st.selectbox(
            "Override route (only for override_route)",
            ["", "ESCALATE_FRAUD_TEAM", "ENHANCED_MANUAL_REVIEW",
             "CUSTOMER_CONFIRMATION_REQUIRED", "STANDARD_DISPUTE_REVIEW",
             "INSUFFICIENT_EVIDENCE_MANUAL_REVIEW"],
        )
        rationale = st.text_area(
            "Rationale (required, min 10 chars)",
            value="Evidence reviewed; routing decision recorded.",
        )
        if st.button("Submit review"):
            body = {"decision": decision, "rationale": rationale}
            if override:
                body["route_override"] = override
            res = req("POST", f"/cases/{cid}/review", json=body)
            if res:
                st.success(f"Review recorded — status {res['status']}")
                st.json(res.get("review"))

        st.divider()
        if st.button("View audit trail"):
            ev = req("GET", f"/cases/{cid}/audit")
            if ev:
                st.json(ev)
        if st.button("Verify audit chain"):
            res = req("GET", "/audit/verify")
            if res:
                st.json(res)
