"""Creation of trusted records. Only reachable through the authenticated admin endpoint."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import utcnow
from models import AuditLog, Customer, ExceptionApproval, ManagerAuthorization, Policy, Transaction
from schemas import (
    AdminCustomerRecord, AdminExceptionRecord, AdminManagerRecord, AdminPolicyRecord, AdminRecordResponse,
    AdminTransactionRecord,
)
from services.evidence_service import row_to_dict


def _naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _next_id(db: Session, model, prefix: str, start: int, width: int) -> str:
    nums = [int(m.group(1)) for (i,) in db.execute(select(model.id).where(model.id.like(f"{prefix}-%")))
            if (m := re.fullmatch(rf"{prefix}-(\d+)", i))]
    return f"{prefix}-{(max(nums) + 1 if nums else start):0{width}d}"


def _ensure_new(db: Session, model, rid: str) -> None:
    if db.get(model, rid) is not None:
        raise HTTPException(409, f"{rid} already exists; records are append-only.")


def _validate_policy_params(rule: str, params: dict[str, Any]) -> None:
    ok = {
        "REFUND_WINDOW_DAYS": lambda p: isinstance(p.get("days"), int) and p["days"] > 0,
        "REFUND_AUTO_LIMIT": lambda p: isinstance(p.get("max_amount"), (int, float)) and p["max_amount"] > 0,
        "NON_REFUNDABLE_CATEGORIES": lambda p: isinstance(p.get("categories"), list) and all(isinstance(c, str) for c in p["categories"]),
        "SINGLE_REFUND": lambda p: True,
        "EXCEPTION_AUTHORITY": lambda p: True,
    }[rule]
    if not ok(params):
        raise HTTPException(422, f"Invalid params for rule_type {rule}.")


def create_record(db: Session, payload, actor: str = "admin") -> AdminRecordResponse:
    try:
        row: Any
        if isinstance(payload, AdminCustomerRecord):
            d = payload.data
            rid = d.id or _next_id(db, Customer, "CUST", 2001, 4)
            _ensure_new(db, Customer, rid)
            row = Customer(id=rid, name=d.name, email=d.email, tier=d.tier, account_status=d.account_status)
        elif isinstance(payload, AdminTransactionRecord):
            d = payload.data
            if db.get(Customer, d.customer_id) is None:
                raise HTTPException(404, f"Customer {d.customer_id} not found")
            if d.refunded_amount > d.amount:
                raise HTTPException(422, "refunded_amount cannot exceed amount")
            rid = d.id or _next_id(db, Transaction, "TXN", 6001, 4)
            _ensure_new(db, Transaction, rid)
            row = Transaction(id=rid, customer_id=d.customer_id, amount=d.amount, currency=d.currency.upper(),
                              category=d.category.upper(), description=d.description, status=d.status,
                              refunded_amount=d.refunded_amount, transaction_date=_naive_utc(d.transaction_date))
        elif isinstance(payload, AdminPolicyRecord):
            d = payload.data
            _validate_policy_params(d.rule_type, d.params)
            _ensure_new(db, Policy, d.id)
            if d.active:  # engine expects exactly one active policy per rule_type
                clash = db.scalar(select(Policy).where(Policy.rule_type == d.rule_type, Policy.active.is_(True)))
                if clash:
                    raise HTTPException(409, f"An active {d.rule_type} policy already exists ({clash.id}); deactivate it first.")
            rid = d.id
            row = Policy(id=rid, title=d.title, rule_type=d.rule_type, description=d.description, params=d.params, active=d.active)
        elif isinstance(payload, AdminManagerRecord):
            d = payload.data
            rid = d.id or _next_id(db, ManagerAuthorization, "MGR", 6, 3)
            _ensure_new(db, ManagerAuthorization, rid)
            row = ManagerAuthorization(id=rid, manager_name=d.manager_name, role=d.role,
                                       can_approve_exceptions=d.can_approve_exceptions,
                                       max_approval_amount=d.max_approval_amount, active=d.active,
                                       deactivated_at=None if d.active else utcnow())
        elif isinstance(payload, AdminExceptionRecord):
            d = payload.data
            txn = db.get(Transaction, d.transaction_id)
            if db.get(Customer, d.customer_id) is None:
                raise HTTPException(404, f"Customer {d.customer_id} not found")
            if txn is None:
                raise HTTPException(404, f"Transaction {d.transaction_id} not found")
            if txn.customer_id != d.customer_id:
                raise HTTPException(422, "Transaction does not belong to the given customer.")
            expires = _naive_utc(d.expires_at)
            if expires <= utcnow():
                raise HTTPException(422, "expires_at must be in the future.")
            rid = d.id or _next_id(db, ExceptionApproval, "EXC", 3100, 4)
            _ensure_new(db, ExceptionApproval, rid)
            # verified=True is set here, server-side, because only an authenticated admin can reach this code.
            row = ExceptionApproval(id=rid, customer_id=d.customer_id, transaction_id=d.transaction_id,
                                    manager_id=d.manager_id, exception_type=d.exception_type,
                                    approved_amount=d.approved_amount, status="ACTIVE", verified=True,
                                    reason=d.reason, expires_at=expires)
        else:  # pragma: no cover - union is exhaustive
            raise HTTPException(422, "Unsupported record_type")

        audit_id = f"AUD-{uuid.uuid4().hex[:12].upper()}"
        db.add(row)
        db.add(AuditLog(id=audit_id, case_id=None, event_type="ADMIN_RECORD_CREATED", actor=actor,
                        details={"record_type": payload.record_type, "record_id": rid}))
        db.commit()
        db.refresh(row)
        record = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in row_to_dict(row).items()}
        return AdminRecordResponse(record_type=payload.record_type, id=rid, record=record, audit_id=audit_id)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
