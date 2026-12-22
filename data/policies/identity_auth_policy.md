# FinTrust Identity & Authentication Evidence Standard
Document-ID: POL-AUTH-003 | Version: 2.0 | Owner: Security Architecture (fictional)

## Section 1 — Authentication Evidence Grades
Authentication evidence is graded as: CONFIRMED (at least two factors or
biometric completed), PARTIAL (password or single factor only) and
UNCONFIRMED (challenge issued but not completed, or no successful
factor). Grade UNCONFIRMED always raises an investigation indicator.

## Section 2 — Device Recognition
A device is recognized when its fingerprint has been observed for the
customer for more than 30 days and was used in a previously verified
session. First-seen devices and devices without a verified session are
treated as unrecognized.

## Section 3 — Location Signals
A material geo-mismatch exists when the transaction-associated location
differs from the customer-reported location and no travel confirmation
exists. Geo-mismatch alone is not proof of fraud; it must be reconciled
with device and authentication evidence.

## Section 4 — Abstention Duty
When evidence required by this standard is unavailable or contradictory,
the reviewing system or analyst must explicitly record the gap and must
not assume a favourable or unfavourable value. Unverifiable claims are
listed as unknown fields in the case file.

## Section 5 — Regulatory Note (synthetic)
For training purposes only: this standard mirrors the general principle
that disputed electronic transactions require documented evidence and a
named accountable reviewer prior to any consequential action.
