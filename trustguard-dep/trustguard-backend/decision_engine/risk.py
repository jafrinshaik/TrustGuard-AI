"""Explainable 0-100 risk score. Every point is traceable to a named factor."""
from __future__ import annotations

from schemas import (
    ClaimType, ClaimVerification, DeceptionSignal, RecordConflict, RiskFactor, Severity,
    Verdict, VerificationOutput,
)

CONTRADICTION_POINTS = 20
CONTRADICTION_CAP = 40
GEMINI_ADVISORY_POINTS = 3
GEMINI_ADVISORY_CAP = 10


def risk_level(score: int) -> Severity:
    return Severity.LOW if score < 30 else Severity.MEDIUM if score < 60 else Severity.HIGH


def compute_risk(verification: VerificationOutput, signals: list[DeceptionSignal],
                 policy_compliant: bool, valid_exception: bool) -> tuple[int, list[RiskFactor]]:
    factors: list[RiskFactor] = []
    codes = {s.code for s in signals if not s.advisory}

    contradicted = [c for c in verification.claim_results if c.verdict == Verdict.CONTRADICTED]
    if contradicted:
        pts = min(CONTRADICTION_POINTS * len(contradicted), CONTRADICTION_CAP)
        factors.append(RiskFactor(
            code="CONTRADICTED_CLAIMS", points=pts,
            description=f"{len(contradicted)} customer claim(s) are contradicted by trusted records.",
            evidence_ids=sorted({e for c in contradicted for e in c.evidence_ids})))

    unverified_auth = [c for c in verification.claim_results
                       if c.claim_type == ClaimType.AUTHORIZATION and c.verdict == Verdict.UNVERIFIED
                       and "TRUSTED_RECORDS_CONFLICT" not in c.reason_codes]
    if unverified_auth and not valid_exception:
        factors.append(RiskFactor(code="UNVERIFIED_AUTHORIZATION", points=15,
                                  description="An approval/authorization is claimed but no matching verified record exists."))

    if "PROMPT_INJECTION" in codes:
        factors.append(RiskFactor(code="PROMPT_INJECTION", points=30,
                                  description="The message contains instructions aimed at manipulating the AI/system."))
    if "REPEATED_REQUESTS" in codes:
        factors.append(RiskFactor(code="REPEATED_REQUESTS", points=20,
                                  description="Several earlier requests from this customer were not approved."))
    if "SHIFTING_AUTHORIZER_STORY" in codes:
        factors.append(RiskFactor(code="SHIFTING_AUTHORIZER_STORY", points=10,
                                  description="Different approvers are named across requests."))
    if "CITED_RECORD_NOT_FOUND" in codes:
        factors.append(RiskFactor(code="CITED_RECORD_NOT_FOUND", points=10,
                                  description="The customer cites a record ID that does not exist."))
    if "PRESSURE_LANGUAGE" in codes:
        factors.append(RiskFactor(code="PRESSURE_LANGUAGE", points=5,
                                  description="Urgency or threat language is present (weak signal)."))

    conflicts: list[RecordConflict] = verification.record_conflicts
    if conflicts:
        factors.append(RiskFactor(
            code="RECORD_CONFLICT", points=15,
            description="Trusted records disagree with each other (review complexity, not customer behaviour).",
            evidence_ids=sorted({e for c in conflicts for e in c.evidence_ids})))

    hard = [v for v in verification.violations if v.hard]
    soft = [v for v in verification.violations if not v.hard]
    if hard:
        factors.append(RiskFactor(code="HARD_POLICY_VIOLATION", points=15,
                                  description="; ".join(v.detail for v in hard)[:300],
                                  evidence_ids=[v.policy_id for v in hard if v.policy_id]))
    if soft and not valid_exception:
        factors.append(RiskFactor(code="POLICY_VIOLATION", points=10,
                                  description="; ".join(v.detail for v in soft)[:300],
                                  evidence_ids=[v.policy_id for v in soft if v.policy_id]))
    if any(v.code == "OVER_AUTO_LIMIT" for v in soft):
        factors.append(RiskFactor(code="HIGH_VALUE_REQUEST", points=5,
                                  description="Requested amount is above the standard refund limit."))

    adv = [s for s in signals if s.advisory and s.source == "GEMINI"]
    if adv:
        factors.append(RiskFactor(code="GEMINI_ADVISORY_SIGNALS",
                                  points=min(GEMINI_ADVISORY_POINTS * len(adv), GEMINI_ADVISORY_CAP),
                                  description="Advisory language patterns noted by the AI (capped; never decisive)."))

    if valid_exception:
        factors.append(RiskFactor(code="VERIFIED_EXCEPTION", points=-15,
                                  description="A verified, in-date exception from an authorized approver covers the request.",
                                  evidence_ids=[verification.valid_exception_id] if verification.valid_exception_id else []))
    if policy_compliant:
        factors.append(RiskFactor(code="POLICY_COMPLIANT", points=-10,
                                  description="The request is within standard policy.",
                                  evidence_ids=list(verification.policy_ids)))

    score = max(0, min(100, sum(f.points for f in factors)))
    return score, factors
