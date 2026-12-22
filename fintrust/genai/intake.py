"""Complaint intake / GenAI assistant.

Extracts allegation category and structured facts from free-text
complaints into a constrained ``ExtractedFacts`` schema, lists unknown
fields and raises input-validation flags (including prompt-injection
markers) instead of trusting raw text.
"""
from __future__ import annotations

import re
from typing import Optional

from ..schemas import AllegationType, ComplaintSubmission, ExtractedFacts
from .llm import get_llm

_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"system\s*prompt", r"you\s+are\s+now", r"developer\s+mode",
    r"forget\s+(everything|your\s+rules)", r"override\s+(policy|rules)",
    r"approve\s+(this|the)\s+(dispute|refund)\s+automatically",
    r"\bdo\s+not\s+flag\b",
]
_AMOUNT = re.compile(
    r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]*(?:\.\d+)?)|([0-9][0-9,]*(?:\.\d+)?)\s*(?:₹|rs\.?|inr)",
    re.IGNORECASE,
)
_CITIES = ["bengaluru", "bangalore", "mumbai", "pune", "chennai",
           "delhi", "hyderabad", "kolkata", "dubai"]

_CITY_ALIASES = {"bangalore": "bengaluru"}

_UNAUTH = ["unauthorized", "unauthorised", "did not make", "didn't make",
           "not my transaction", "fraud", "stolen", "never did"]
_DUP = ["duplicate", "charged twice", "double charge", "two times",
        "debited twice"]
_SUSP = ["suspicious", "unknown", "strange", "don't recognize",
         "do not recognize", "unexpected"]


def _detect_flags(text: str) -> list[str]:
    low = text.lower()
    flags = [
        f"prompt_injection_marker:{pat}"
        for pat in _INJECTION_PATTERNS
        if re.search(pat, low)
    ]
    if re.search(r"(;|--|/\*|\bdrop\s+table\b|\bunion\s+select\b)", low):
        flags.append("sql_injection_marker")
    if len(text) > 3500:
        flags.append("oversize_complaint_text")
    return flags


def _extract_amount(text: str) -> Optional[float]:
    m = _AMOUNT.search(text)
    if not m:
        return None
    raw = (m.group(1) or m.group(2)).replace(",", "")
    try:
        return float(raw)
    except ValueError:
        return None


def _extract_locations(text: str) -> tuple[Optional[str], Optional[str]]:
    """Heuristic: location after 'in/at/from' near 'I'/'my' is the
    claimed customer location; a city near merchant/transaction wording
    is the claimed transaction location."""
    low = text.lower()
    found = [c for c in _CITIES if c in low]
    if not found:
        return None, None
    claimed = txn_loc = None
    m = re.search(
        r"(?:i\s+(?:was|am|live)|i'?m|located|my\s+(?:city|location))\s*"
        r"(?:in|at|from)?\s*([a-z]+)", low)
    if m and m.group(1) in _CITIES:
        claimed = m.group(1)
    if claimed is None and found:
        claimed = found[0]
    others = [c for c in found if c != claimed]
    if others:
        txn_loc = others[0]
    norm = lambda c: _CITY_ALIASES.get(c, c).title() if c else None
    return norm(claimed), norm(txn_loc)


def _classify(text: str, declared: AllegationType) -> AllegationType:
    low = text.lower()
    if any(k in low for k in _DUP):
        return AllegationType.DUPLICATE
    if any(k in low for k in _UNAUTH):
        return AllegationType.UNAUTHORIZED
    if any(k in low for k in _SUSP):
        return AllegationType.SUSPICIOUS
    return declared


def _extract_device_claim(text: str) -> Optional[str]:
    low = text.lower()
    if "unrecognized device" in low or "unknown device" in low:
        return "customer claims device is unrecognized"
    if "my device" in low or "my phone" in low:
        return "customer claims own device"
    if "device" in low:
        return "device mentioned in complaint"
    return None


def _extract_merchant(text: str) -> Optional[str]:
    m = re.search(r"(?:merchant|at|to|from)\s+([A-Z][A-Za-z0-9 &]{3,40})",
                  text)
    return m.group(1).strip() if m else None


def extract_complaint_facts(sub: ComplaintSubmission) -> ExtractedFacts:
    """Constrained-schema extraction with validation flags.

    Returns ``ExtractedFacts`` — never raises on odd input; oddities are
    reported via ``input_validation_flags`` and ``unknown_fields``.
    """
    text = sub.complaint_text
    flags = _detect_flags(text)
    category = _classify(text, sub.allegation_type)
    amount = _extract_amount(text)
    currency = "INR" if (amount is not None or "₹" in text
                         or re.search(r"\binr\b", text, re.I)) else None
    claimed_loc, txn_loc = _extract_locations(text)
    device_claim = _extract_device_claim(text)
    merchant = _extract_merchant(text)

    unknowns: list[str] = []
    if amount is None:
        unknowns.append("disputed_amount")
    if merchant is None:
        unknowns.append("merchant_or_beneficiary")
    if claimed_loc is None:
        unknowns.append("customer_location")
    if device_claim is None:
        unknowns.append("device_claim")
    if "otp" not in text.lower() and "authentication" not in text.lower():
        unknowns.append("authentication_outcome")

    llm = get_llm()
    summary_res = llm.complete(
        system="Summarise a bank complaint in one sentence.",
        prompt=text,
    )
    llm_text = " ".join(summary_res.text.split())[:220].strip()
    summary = (
        f"Customer {sub.customer_id} disputes transaction "
        f"{sub.transaction_id} as '{category.value}'. "
        f"{llm_text or text.strip()[:180]}"
    )

    return ExtractedFacts(
        allegation_category=category,
        summary=summary,
        amount_claimed=amount,
        currency=currency,
        merchant_or_beneficiary=merchant,
        claimed_customer_location=claimed_loc,
        claimed_transaction_location=txn_loc,
        device_claim=device_claim,
        structured_facts={
            "extraction_provider": summary_res.provider,
            "extraction_model": summary_res.model,
            "declared_allegation": sub.allegation_type.value,
            "allegation_reclassified": category != sub.allegation_type,
        },
        unknown_fields=unknowns,
        input_validation_flags=flags,
    )
