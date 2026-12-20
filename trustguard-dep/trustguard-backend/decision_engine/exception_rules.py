"""Deterministic validation of exception approvals against the manager authorization register."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from decision_engine.policy_rules import EPSILON
from schemas import RecordConflict

# Which exception types can cure which (non-hard) policy violation.
VIOLATION_TO_TYPES: dict[str, set[str]] = {
    "WINDOW_EXPIRED": {"REFUND_WINDOW", "ANY_REFUND_POLICY"},
    "OVER_AUTO_LIMIT": {"REFUND_LIMIT", "ANY_REFUND_POLICY"},
    "NON_REFUNDABLE_CATEGORY": {"ANY_REFUND_POLICY"},
}


def is_live(exc: dict[str, Any], as_of: datetime) -> bool:
    """ACTIVE status and not past its expiry."""
    expires = exc.get("expires_at")
    return exc["status"] == "ACTIVE" and (expires is None or expires >= as_of)


def approver_inactive_at_approval(exc: dict[str, Any], mgr: dict[str, Any]) -> bool:
    if mgr["active"]:
        return False
    deactivated = mgr.get("deactivated_at")
    return deactivated is None or exc["created_at"] > deactivated


def evaluate_exception(exc: dict[str, Any], manager: dict[str, Any] | None, customer_id: str,
                       txn: dict[str, Any] | None, requested_amount: float | None,
                       violation_codes: list[str], as_of: datetime) -> list[str]:
    """Return a list of problem codes; empty list => exception is valid for this request."""
    if exc["customer_id"] != customer_id:
        return ["EXCEPTION_WRONG_CUSTOMER"]          # nothing else is disclosed about foreign records
    problems: list[str] = []
    if exc["status"] == "REVOKED":
        problems.append("EXCEPTION_REVOKED")
    elif exc["status"] == "EXPIRED" or (exc.get("expires_at") and exc["expires_at"] < as_of):
        problems.append("EXCEPTION_EXPIRED")
    if not exc.get("verified"):
        problems.append("EXCEPTION_NOT_VERIFIED")
    if txn is not None and exc["transaction_id"] != txn["id"]:
        problems.append("EXCEPTION_WRONG_TRANSACTION")
    if manager is None:
        problems.append("APPROVER_NOT_IN_REGISTER")
    else:
        if approver_inactive_at_approval(exc, manager):
            problems.append("APPROVER_NOT_ACTIVE")
        if not manager["can_approve_exceptions"]:
            problems.append("APPROVER_NOT_AUTHORIZED")
        if exc["approved_amount"] > manager["max_approval_amount"] + EPSILON:
            problems.append("APPROVER_LIMIT_EXCEEDED")
    if requested_amount is not None and requested_amount > exc["approved_amount"] + EPSILON:
        problems.append("AMOUNT_NOT_COVERED")
    for code in violation_codes:
        allowed = VIOLATION_TO_TYPES.get(code)
        if allowed is not None and exc["exception_type"] not in allowed:
            problems.append("EXCEPTION_TYPE_NOT_APPLICABLE")
            break
    return problems


def detect_record_conflicts(exceptions: list[dict[str, Any]], managers: dict[str, dict[str, Any]],
                            txn: dict[str, Any] | None, customer_id: str,
                            as_of: datetime) -> tuple[list[RecordConflict], set[str]]:
    """Trusted records that disagree with each other => human escalation, never an automatic outcome."""
    conflicts: list[RecordConflict] = []
    conflicted: set[str] = set()
    if txn is None:
        return conflicts, conflicted
    live = [e for e in exceptions
            if e["customer_id"] == customer_id and e["transaction_id"] == txn["id"]
            and e.get("verified") and is_live(e, as_of)]
    fully_refunded = (float(txn["amount"]) - float(txn.get("refunded_amount") or 0.0)) <= EPSILON \
        or txn.get("status") == "REFUNDED"
    for e in live:
        m = managers.get(e["manager_id"])
        ids = [e["id"], txn["id"]] + ([m["id"]] if m else [e["manager_id"]])

        def add(code: str, text: str) -> None:
            conflicts.append(RecordConflict(code=code, description=text, evidence_ids=ids))
            conflicted.add(e["id"])

        if m is None:
            add("APPROVER_NOT_IN_REGISTER", f"{e['id']} names approver {e['manager_id']}, who is not in the authorization register.")
        else:
            if approver_inactive_at_approval(e, m):
                add("APPROVER_NOT_ACTIVE_AT_APPROVAL",
                    f"{e['id']} is ACTIVE but approver {m['id']} ({m['manager_name']}) was deactivated before it was recorded.")
            if not m["can_approve_exceptions"]:
                add("APPROVER_LACKS_AUTHORITY", f"{e['id']} is ACTIVE but {m['id']} is not permitted to approve exceptions.")
            if e["approved_amount"] > m["max_approval_amount"] + EPSILON:
                add("APPROVAL_EXCEEDS_APPROVER_LIMIT",
                    f"{e['id']} approves {e['approved_amount']:.2f} but {m['id']}'s limit is {m['max_approval_amount']:.2f}.")
        if fully_refunded:
            add("EXCEPTION_ON_ALREADY_REFUNDED_TRANSACTION",
                f"{e['id']} is ACTIVE but {txn['id']} is already fully refunded in the transaction ledger.")
        if e["approved_amount"] > float(txn["amount"]) + EPSILON:
            add("APPROVED_AMOUNT_EXCEEDS_TRANSACTION",
                f"{e['id']} approves {e['approved_amount']:.2f} on a {float(txn['amount']):.2f} transaction.")
    if len({round(e["approved_amount"], 2) for e in live}) > 1:
        ids = [e["id"] for e in live] + [txn["id"]]
        conflicts.append(RecordConflict(
            code="CONFLICTING_ACTIVE_EXCEPTIONS",
            description=f"Multiple ACTIVE exceptions for {txn['id']} approve different amounts.", evidence_ids=ids))
        conflicted.update(e["id"] for e in live)
    return conflicts, conflicted


def match_manager(name: str | None, managers: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """Match a spoken/written name ('Sarah', 'Mr. Okafor', 'Sarah Chen') to exactly one register entry."""
    if not name:
        return None
    tokens = [t for t in name.replace(".", " ").casefold().split() if t not in {"mr", "mrs", "ms", "miss", "dr", "mx"}]
    if not tokens:
        return None
    hits = []
    for m in managers.values():
        parts = m["manager_name"].casefold().split()
        full = " ".join(parts)
        if " ".join(tokens) == full or (len(tokens) == 1 and tokens[0] in {parts[0], parts[-1]}):
            hits.append(m)
    return hits[0] if len(hits) == 1 else None
