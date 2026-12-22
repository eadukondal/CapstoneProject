# FinTrust Card Dispute Handling Policy
Document-ID: POL-CARD-001 | Version: 3.2 | Owner: Payments Risk (fictional)

## Section 1 — Scope
This policy governs the handling of disputed card payments (e-commerce
online card and point-of-sale card transactions) raised by retail
customers. All figures and names are synthetic training data.

## Section 2 — Unauthorised Transaction Indicators
An unauthorized card-payment dispute should be treated as elevated risk
when two or more of the following indicators are present: (a) the device
associated with the transaction is not recognized for the customer;
(b) the transaction location materially differs from the customer's
reported or usual location; (c) strong customer authentication (OTP or
biometric) was not completed; (d) the amount exceeds three times the
customer's trailing average transaction value.

## Section 3 — Evidence Requirements
Before any routing recommendation, investigators must gather: the full
transaction record, device recognition status, the authentication event
log, and the customer's dispute history. If any evidence source is
unavailable, the case must be flagged as missing evidence and routed to
manual review rather than auto-closed.

## Section 4 — Review Routing
Cases scoring as elevated risk are routed to the fraud investigation
team (P1). Cases with partial indicators or unresolved contradictions go
to enhanced manual review (P1/P2). Cases where the customer has not yet
confirmed transaction details are routed to customer confirmation (P2).
Low-signal disputes follow the standard dispute review queue (P3).
No automated refund, account freeze, or final fraud determination is
permitted; a fraud analyst must approve every disposition.

## Section 5 — Duplicate Transactions
For duplicate-payment allegations, investigators must compare the
disputed transaction with same-merchant transactions within a 10-minute
window. If amount, merchant and currency match a sibling transaction,
route to standard dispute review for merchant refund processing pending
analyst approval.

## Section 6 — Audit and Accountability
Every evidence lookup, generated recommendation and analyst decision
must be written to the append-only audit log with the acting identity.
Recommendations must cite this policy by document, version and section.
