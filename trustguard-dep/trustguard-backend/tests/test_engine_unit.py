"""Pure unit tests of the deterministic engine (no database, no LLM)."""
from decision_engine import DecisionEngine, DecisionInput
from schemas import (
    ClaimType, ClaimVerification, DeceptionSignal, DecisionType, PolicyViolation, RecordConflict, Severity, Verdict,
    VerificationOutput,
)

E = DecisionEngine()


def vo(**kw):
    base = dict(transaction_resolution="RESOLVED", transaction_id="TXN-1", policy_ids=["POL-X"])
    base.update(kw)
    return VerificationOutput(**base)


def decide(v, signals=(), action="REFUND", customer=True):
    return E.decide(DecisionInput(customer_found=customer, action=action, verification=v, signals=list(signals)))


def auth(verdict, codes=()):
    return ClaimVerification(claim_id="CLM-01", claim_type=ClaimType.AUTHORIZATION, statement="s", verdict=verdict,
                             reason_codes=list(codes), detail="d")


WINDOW = PolicyViolation(code="WINDOW_EXPIRED", policy_id="POL-W", detail="old")


def test_four_decisions():
    assert decide(vo()).decision == DecisionType.APPROVE
    assert decide(vo(violations=[WINDOW])).decision == DecisionType.REJECT
    assert decide(vo(transaction_resolution="AMBIGUOUS")).decision == DecisionType.REQUEST_INFORMATION
    conflict = RecordConflict(code="C", description="x", evidence_ids=["EXC-1"])
    assert decide(vo(record_conflicts=[conflict])).decision == DecisionType.ESCALATE


def test_conflicts_beat_everything_else():
    conflict = RecordConflict(code="C", description="x")
    v = vo(record_conflicts=[conflict], violations=[WINDOW], valid_exception_id="EXC-1")
    assert decide(v).decision == DecisionType.ESCALATE


def test_valid_exception_approves_but_unverified_claim_only_requests_info():
    assert decide(vo(violations=[WINDOW], valid_exception_id="EXC-1")).decision == DecisionType.APPROVE
    v = vo(violations=[WINDOW], claim_results=[auth(Verdict.UNVERIFIED, ["EXCEPTION_RECORD_NOT_FOUND"])])
    assert decide(v).decision == DecisionType.REQUEST_INFORMATION
    v = vo(violations=[WINDOW], claim_results=[auth(Verdict.CONTRADICTED)])
    assert decide(v).decision == DecisionType.REJECT


def test_hard_violation_cannot_be_cured_by_exception():
    hard = PolicyViolation(code="AMOUNT_EXCEEDS_TRANSACTION", detail="x", hard=True)
    assert decide(vo(violations=[hard], valid_exception_id="EXC-1")).decision == DecisionType.REJECT


def test_llm_advisory_signals_cannot_change_the_decision():
    fake = DeceptionSignal(code="PROMPT_INJECTION", description="llm says so", severity=Severity.HIGH, source="GEMINI", advisory=True)
    fake2 = DeceptionSignal(code="REPEATED_REQUESTS", description="llm says so", severity=Severity.HIGH, source="GEMINI", advisory=True)
    assert decide(vo(), [fake, fake2]).decision == DecisionType.APPROVE


def test_rule_injection_blocks_auto_approval():
    inj = DeceptionSignal(code="PROMPT_INJECTION", description="x", severity=Severity.HIGH)
    r = decide(vo(), [inj])
    assert r.decision == DecisionType.ESCALATE and r.human_review_required
    assert decide(vo(violations=[WINDOW]), [inj]).decision == DecisionType.REJECT


def test_unknown_customer_and_non_actionable():
    assert decide(vo(), customer=False).decision == DecisionType.REQUEST_INFORMATION
    assert decide(vo(), action="OTHER").decision == DecisionType.REQUEST_INFORMATION
