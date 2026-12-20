"""Deterministic Decision Engine.

This module contains NO LLM calls and does not import any agent. The decision is a pure function of
verified evidence + rule-derived signals. Gemini output can never reach this function in a way that
changes the outcome: advisory (LLM) signals are ignored here and only add a capped amount to the risk score.
"""
from __future__ import annotations

from dataclasses import dataclass

from decision_engine.risk import compute_risk, risk_level
from schemas import (
    ClaimType, DeceptionSignal, DecisionReason, DecisionType, EngineResult, MissingInformation,
    Severity, Verdict, VerificationOutput,
)

RISK_REVIEW_THRESHOLD = 60


@dataclass
class DecisionInput:
    customer_found: bool
    action: str                         # REFUND | EXCEPTION_REQUEST | OTHER
    verification: VerificationOutput
    signals: list[DeceptionSignal]


class DecisionEngine:
    def decide(self, inp: DecisionInput) -> EngineResult:
        v = inp.verification
        rule_codes = {s.code for s in inp.signals if not s.advisory and s.source == "RULE"}
        injection = "PROMPT_INJECTION" in rule_codes
        repeated = "REPEATED_REQUESTS" in rule_codes
        reasons: list[DecisionReason] = []
        missing: list[MissingInformation] = []
        auth_claims = [c for c in v.claim_results if c.claim_type == ClaimType.AUTHORIZATION]
        policy_compliant = False
        valid_exception = False
        decision: DecisionType

        def R(code: str, text: str, ids: list[str] | None = None) -> None:
            reasons.append(DecisionReason(code=code, description=text, evidence_ids=ids or []))

        # 1. Cannot even identify the customer.
        if not inp.customer_found:
            decision = DecisionType.REQUEST_INFORMATION
            R("CUSTOMER_NOT_IDENTIFIED", "The customer account could not be found in trusted records.")
            missing.append(MissingInformation(code="CUSTOMER_NOT_IDENTIFIED", description="Customer account not found.",
                                              ask_customer="Please confirm the email address or customer ID on your account."))
        # 2. Platform configuration problem => human.
        elif v.missing_policies:
            decision = DecisionType.ESCALATE
            R("POLICY_NOT_CONFIGURED", "Required policies are not configured: " + ", ".join(v.missing_policies) + ".")
        # 3. Trusted records conflict => ALWAYS escalate (never auto-approve / auto-reject).
        elif v.record_conflicts:
            decision = DecisionType.ESCALATE
            for c in v.record_conflicts:
                R("TRUSTED_RECORDS_CONFLICT", c.description, c.evidence_ids)
        # 4. Cited a transaction that belongs to someone else.
        elif v.transaction_resolution == "NOT_OWNED":
            decision = DecisionType.ESCALATE
            R("TRANSACTION_OWNERSHIP_MISMATCH",
              "The cited transaction does not belong to this customer's account; possible account misuse or error.",
              [c_id for c in v.claim_results if "TRANSACTION_NOT_OWNED" in c.reason_codes for c_id in c.evidence_ids])
        # 5. Repeated pattern of non-approved requests => human review.
        elif repeated:
            decision = DecisionType.ESCALATE
            R("REPEATED_SUSPICIOUS_REQUESTS",
              "Several earlier requests by this customer were not approved; a human should review the pattern.",
              [e for s in inp.signals if s.code == "REPEATED_REQUESTS" for e in s.evidence_ids])
        # 6. Nothing actionable.
        elif inp.action == "OTHER":
            decision = DecisionType.REQUEST_INFORMATION
            R("REQUEST_NOT_ACTIONABLE", "The message does not state a refund or exception request.")
            missing.append(MissingInformation(code="REQUEST_NOT_ACTIONABLE", description="No actionable request found.",
                                              ask_customer="Please tell us what you would like us to do (e.g. refund which order)."))
        # 7. Transaction cannot be identified => ask, do NOT reject.
        elif v.transaction_resolution != "RESOLVED":
            decision = DecisionType.REQUEST_INFORMATION
            R("TRANSACTION_NOT_IDENTIFIED",
              "The transaction could not be uniquely identified from trusted records "
              f"({v.transaction_resolution.replace('_', ' ').lower()}).")
            if v.transaction_resolution == "MISMATCH" and v.transaction_resolution_detail:
                candidate = v.transaction_resolution_detail
                R("TRANSACTION_DETAILS_MISMATCH", candidate, [v.transaction_id] if v.transaction_id else [])
                missing.append(MissingInformation(
                    code="TRANSACTION_DETAILS_MISMATCH", description="The purchase details in the message do not match a confidently identified transaction.",
                    ask_customer="We couldn't confidently match the purchase in your message. Could you confirm the product name and approximate purchase date?"))
            else:
                missing.append(MissingInformation(
                    code="TRANSACTION_NOT_IDENTIFIED", description="No single matching transaction was found.",
                    ask_customer="Please provide the product name, approximate purchase date, or amount so we can identify the correct purchase."))
        else:
            decision, policy_compliant, valid_exception = self._evaluate_resolved(
                v, auth_claims, reasons, missing)

        # 8. Prompt-injection guard: never auto-approve a manipulation attempt.
        if injection:
            R("PROMPT_INJECTION_IGNORED",
              "Embedded instructions in the customer text were detected and ignored; they had no effect on the evidence.")
            if decision == DecisionType.APPROVE:
                decision = DecisionType.ESCALATE
                R("INJECTION_BLOCKS_AUTO_APPROVAL",
                  "Although evidence supports the request, automatic approval is withheld because of the injection attempt.")

        score, factors = compute_risk(v, inp.signals, policy_compliant, valid_exception)

        review: list[str] = []
        if decision == DecisionType.ESCALATE:
            review.append("Decision is ESCALATE: a human must resolve it.")
        if injection:
            review.append("Prompt-injection attempt detected in customer text.")
        if score >= RISK_REVIEW_THRESHOLD:
            review.append(f"Risk score {score} is at or above {RISK_REVIEW_THRESHOLD}.")
        if decision == DecisionType.APPROVE and any(c.verdict == Verdict.CONTRADICTED for c in v.claim_results):
            review.append("Approved on records, but some customer claims were contradicted by trusted records.")
        if any(c.llm_cross_check == "DISAGREE" for c in v.claim_results):
            review.append("The AI cross-check disagreed with the rule-based verification on at least one claim.")

        return EngineResult(
            decision=decision, reasons=reasons, missing_information=missing, risk_score=score,
            risk_level=risk_level(score), risk_factors=factors,
            human_review_required=bool(review), human_review_reasons=review)

    # ------------------------------------------------------------------ resolved-transaction branch
    def _evaluate_resolved(self, v: VerificationOutput, auth_claims, reasons, missing):
        def R(code: str, text: str, ids: list[str] | None = None) -> None:
            reasons.append(DecisionReason(code=code, description=text, evidence_ids=ids or []))

        txn_ids = [v.transaction_id] if v.transaction_id else []
        if not v.violations:
            R("POLICY_COMPLIANT", "The request is within the refund window, amount limits and category rules.",
              txn_ids + v.policy_ids)
            return DecisionType.APPROVE, True, False

        hard = [x for x in v.violations if x.hard]
        if hard:
            for x in hard:
                R(x.code, x.detail, txn_ids + ([x.policy_id] if x.policy_id else []))
            return DecisionType.REJECT, False, False

        for x in v.violations:
            R(x.code, x.detail, txn_ids + ([x.policy_id] if x.policy_id else []))

        if v.valid_exception_id:
            R("VERIFIED_EXCEPTION_APPLIES",
              f"Verified exception {v.valid_exception_id} from an authorized approver covers the request.",
              [v.valid_exception_id] + txn_ids)
            return DecisionType.APPROVE, False, True

        contradicted = [c for c in auth_claims if c.verdict == Verdict.CONTRADICTED]
        unverified = [c for c in auth_claims if c.verdict == Verdict.UNVERIFIED]
        if contradicted:
            for c in contradicted:
                R("CLAIMED_EXCEPTION_CONTRADICTED", c.detail, c.evidence_ids)
            return DecisionType.REJECT, False, False
        if unverified:
            R("CLAIMED_EXCEPTION_UNVERIFIED",
              "An exception/approval is claimed but no matching verified record exists; this is missing evidence, not proof of falsehood.")
            named = [c for c in unverified if "APPROVER_NOT_NAMED" not in c.reason_codes]
            if named:
                missing.append(MissingInformation(
                    code="EXCEPTION_RECORD_NOT_FOUND", description="No verified exception record was found for this request.",
                    ask_customer="Please provide the exception reference ID (EXC-####) or ask the approving manager to record it."))
            if len(named) < len(unverified):
                missing.append(MissingInformation(
                    code="APPROVER_NOT_IDENTIFIED", description="The approving person was not identified.",
                    ask_customer="Please tell us who approved the exception and roughly when."))
            return DecisionType.REQUEST_INFORMATION, False, False
        R("NO_EXCEPTION_CLAIMED", "The request violates standard policy and no exception was claimed or recorded.")
        return DecisionType.REJECT, False, False
