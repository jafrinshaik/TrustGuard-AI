"""Gathers trusted records from the database for one request.

Only the database is trusted. The extraction result is used solely as a set of *lookup hints*
(IDs, amounts, dates) -- nothing the customer says is ever treated as evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import re
from typing import Any

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from config import REPEAT_WINDOW_DAYS
from models import Customer, CustomerRequest, ExceptionApproval, ManagerAuthorization, Policy, Transaction
from schemas import ExtractionResult


def row_to_dict(row: Any) -> dict[str, Any]:
    return {attr.key: getattr(row, attr.key) for attr in inspect(row).mapper.column_attrs}


@dataclass
class EvidenceBundle:
    as_of: datetime
    customer: dict[str, Any] | None
    transaction: dict[str, Any] | None
    resolution: str                        # RESOLVED | AMBIGUOUS | NOT_FOUND | NOT_OWNED | NOT_PROVIDED
    resolved_by: str | None
    customer_transactions: list[dict[str, Any]]
    customer_exceptions: list[dict[str, Any]]      # all exceptions of this customer (incl. simulated)
    cited_exceptions: dict[str, dict[str, Any] | None]  # EXC id -> record (any owner) or None
    foreign_txn_refs: dict[str, bool]              # cited TXN ids -> exists but belongs to someone else
    managers: dict[str, dict[str, Any]]
    policies: dict[str, dict[str, Any]]            # by rule_type (active only)
    prior_requests: list[dict[str, Any]]
    simulated_ids: set[str] = field(default_factory=set)
    request_message: str = ""

    def exceptions_for_txn(self) -> list[dict[str, Any]]:
        if not self.transaction:
            return []
        return [e for e in self.customer_exceptions if e["transaction_id"] == self.transaction["id"]]


class EvidenceService:
    def build(self, db: Session, request: CustomerRequest, extraction: ExtractionResult, as_of: datetime,
              simulated_exceptions: list[dict[str, Any]] | None = None) -> EvidenceBundle:
        customer_row = db.get(Customer, request.customer_id)
        txns = [row_to_dict(t) for t in db.scalars(
            select(Transaction).where(Transaction.customer_id == request.customer_id)
            .order_by(Transaction.transaction_date.desc()))]

        txn, resolution, resolved_by, foreign = self._resolve_transaction(db, request.customer_id, txns, extraction, request.message or "")

        exceptions = [row_to_dict(e) for e in db.scalars(
            select(ExceptionApproval).where(ExceptionApproval.customer_id == request.customer_id))]
        simulated_ids: set[str] = set()
        for sim in simulated_exceptions or []:
            exceptions.append(sim)
            simulated_ids.add(sim["id"])

        cited: dict[str, dict[str, Any] | None] = {}
        for ref in extraction.exception_refs:
            row = db.get(ExceptionApproval, ref)
            cited[ref] = row_to_dict(row) if row else None

        managers = {m.id: row_to_dict(m) for m in db.scalars(select(ManagerAuthorization))}
        policies = {p.rule_type: row_to_dict(p) for p in db.scalars(select(Policy).where(Policy.active.is_(True)))}

        window_start = request.submitted_at - timedelta(days=REPEAT_WINDOW_DAYS)
        prior = [row_to_dict(r) for r in db.scalars(
            select(CustomerRequest)
            .where(CustomerRequest.customer_id == request.customer_id, CustomerRequest.id != request.id,
                   CustomerRequest.submitted_at < request.submitted_at,
                   CustomerRequest.submitted_at >= window_start)
            .order_by(CustomerRequest.submitted_at.desc()))]

        return EvidenceBundle(
            as_of=as_of, customer=row_to_dict(customer_row) if customer_row else None, transaction=txn,
            resolution=resolution, resolved_by=resolved_by, customer_transactions=txns,
            customer_exceptions=exceptions, cited_exceptions=cited, foreign_txn_refs=foreign,
            managers=managers, policies=policies, prior_requests=prior, simulated_ids=simulated_ids,
            request_message=request.message or "")

    @staticmethod
    def _resolve_transaction(db: Session, customer_id: str, txns: list[dict[str, Any]],
                             extraction: ExtractionResult, message: str = ""):
        """Resolve a purchase only when supplied clues are consistent with trusted records.

        Transaction IDs, product names, dates and amounts are lookup hints, never
        proof of identity. Any contradictory product/date clue requires clarification.
        """
        foreign: dict[str, bool] = {}
        refs = extraction.transaction_refs
        candidates = list(txns)
        resolved_by = None

        if refs:
            owned: list[dict[str, Any]] = []
            for ref in refs:
                row = db.get(Transaction, ref)
                if row is None:
                    continue
                if row.customer_id == customer_id:
                    match = next((t for t in txns if t["id"] == ref), None)
                    if match:
                        owned.append(match)
                else:
                    foreign[ref] = True
            if len(owned) == 1:
                candidates, resolved_by = owned, "EXPLICIT_ID"
            elif len(owned) > 1:
                return None, "AMBIGUOUS", None, foreign
            elif foreign:
                return None, "NOT_OWNED", None, foreign
            else:
                return None, "NOT_FOUND", None, foreign

        if not candidates:
            return None, "NOT_FOUND", None, foreign

        amounts = [a.value for a in extraction.amounts]
        if amounts and not refs:
            matched = [t for t in candidates if any(abs(t["amount"] - a) < 0.01 for a in amounts)]
            if not matched:
                return None, "NOT_FOUND", None, foreign
            candidates, resolved_by = matched, "AMOUNT_MATCH"

        # Extract a likely product noun phrase from ordinary customer wording.
        product_match = re.search(
            r"\b(?:for|about|regarding|purchased|bought|ordered)\s+(?:(?:the|my|our|this|that)\s+)?([a-z][a-z0-9-]*)",
            message, re.I,
        )
        if product_match and len(candidates) == 1:
            claimed = re.sub(r"\s+", " ", product_match.group(1).casefold()).strip()
            # A token like TXN-123 is a reference, not a product name.
            if not re.fullmatch(r"(?:txn|order|ord)[-_]?[a-z0-9]+", claimed):
                description = candidates[0]["description"].casefold()
                if claimed not in description:
                    return candidates[0], "MISMATCH", "The product described in your message does not match the selected purchase. Please confirm which purchase you mean.", foreign

        if extraction.dates:
            dated = [t for t in candidates if any(
                abs((t["transaction_date"].date() - datetime.fromisoformat(d.resolved_date).date()).days) <= d.tolerance_days
                for d in extraction.dates)]
            if dated:
                candidates, resolved_by = dated, resolved_by or "DATE_MATCH"
            elif len(candidates) == 1 and not refs:
                return candidates[0], "MISMATCH", "The purchase date in your message does not match the selected purchase. Please confirm the approximate purchase date.", foreign

        if len(candidates) == 1:
            return candidates[0], "RESOLVED", resolved_by or ("DATE_MATCH" if extraction.dates else "ONLY_TRANSACTION"), foreign
        return None, "AMBIGUOUS", None, foreign

