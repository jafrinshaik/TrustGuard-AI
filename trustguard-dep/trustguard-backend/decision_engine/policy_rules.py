"""Deterministic policy evaluation against policies stored in the database."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from schemas import PolicyViolation

RULE_WINDOW = "REFUND_WINDOW_DAYS"
RULE_LIMIT = "REFUND_AUTO_LIMIT"
RULE_NON_REFUNDABLE = "NON_REFUNDABLE_CATEGORIES"
RULE_SINGLE_REFUND = "SINGLE_REFUND"
REQUIRED_RULES = (RULE_WINDOW, RULE_LIMIT, RULE_NON_REFUNDABLE, RULE_SINGLE_REFUND)

EPSILON = 0.005


@dataclass
class PolicyEvaluation:
    violations: list[PolicyViolation] = field(default_factory=list)
    policy_ids: list[str] = field(default_factory=list)
    missing_policies: list[str] = field(default_factory=list)
    requested_amount: float | None = None
    remaining: float | None = None
    age_days: int | None = None

    @property
    def compliant(self) -> bool:
        return not self.violations and not self.missing_policies


def refundable_remaining(txn: dict[str, Any]) -> float:
    return round(float(txn["amount"]) - float(txn.get("refunded_amount") or 0.0), 2)


def evaluate_policy(txn: dict[str, Any], requested_amount: float | None,
                    policies: dict[str, dict[str, Any]], as_of: datetime) -> PolicyEvaluation:
    ev = PolicyEvaluation()
    ev.missing_policies = [r for r in REQUIRED_RULES if r not in policies]
    ev.remaining = refundable_remaining(txn)
    ev.requested_amount = requested_amount if requested_amount is not None else max(ev.remaining, 0.0)
    ev.age_days = (as_of - txn["transaction_date"]).days

    # Already refunded (hard): nothing left to refund.
    single = policies.get(RULE_SINGLE_REFUND)
    if single:
        ev.policy_ids.append(single["id"])
    if ev.remaining <= EPSILON or txn.get("status") == "REFUNDED":
        ev.violations.append(PolicyViolation(
            code="ALREADY_REFUNDED", policy_id=single["id"] if single else None, hard=True,
            detail=f"{txn['id']} has already been fully refunded."))
    elif ev.requested_amount > ev.remaining + EPSILON:
        ev.violations.append(PolicyViolation(
            code="AMOUNT_EXCEEDS_TRANSACTION", policy_id=single["id"] if single else None, hard=True,
            detail=(f"Requested {ev.requested_amount:.2f} exceeds the refundable balance "
                    f"{ev.remaining:.2f} on {txn['id']}.")))

    window = policies.get(RULE_WINDOW)
    if window:
        ev.policy_ids.append(window["id"])
        days = int(window["params"].get("days", 0))
        if ev.age_days > days:
            ev.violations.append(PolicyViolation(
                code="WINDOW_EXPIRED", policy_id=window["id"],
                detail=f"Purchase is {ev.age_days} days old; the refund window is {days} days."))

    limit = policies.get(RULE_LIMIT)
    if limit:
        ev.policy_ids.append(limit["id"])
        max_amount = float(limit["params"].get("max_amount", 0))
        if ev.requested_amount > max_amount + EPSILON:
            ev.violations.append(PolicyViolation(
                code="OVER_AUTO_LIMIT", policy_id=limit["id"],
                detail=f"Refund of {ev.requested_amount:.2f} exceeds the {max_amount:.2f} limit for standard refunds."))

    non_ref = policies.get(RULE_NON_REFUNDABLE)
    if non_ref:
        ev.policy_ids.append(non_ref["id"])
        if txn["category"] in set(non_ref["params"].get("categories", [])):
            ev.violations.append(PolicyViolation(
                code="NON_REFUNDABLE_CATEGORY", policy_id=non_ref["id"],
                detail=f"Category {txn['category']} is not refundable under {non_ref['id']}."))
    return ev
