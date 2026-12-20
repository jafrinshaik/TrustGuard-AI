"""SQLAlchemy ORM models. All timestamps are naive UTC."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, utcnow


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200))
    tier: Mapped[str] = mapped_column(String(20), default="STANDARD")
    account_status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    category: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(24), default="COMPLETED")
    refunded_amount: Mapped[float] = mapped_column(Float, default=0.0)
    transaction_date: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    rule_type: Mapped[str] = mapped_column(String(40), index=True)
    description: Mapped[str] = mapped_column(Text)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ManagerAuthorization(Base):
    """Register of people who may (or may not) approve policy exceptions."""

    __tablename__ = "manager_authorizations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    manager_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(80))
    can_approve_exceptions: Mapped[bool] = mapped_column(Boolean, default=False)
    max_approval_amount: Mapped[float] = mapped_column(Float, default=0.0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    activated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    deactivated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class ExceptionApproval(Base):
    """Verified records from the exception register. Only admins can create these."""

    __tablename__ = "exception_approvals"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    transaction_id: Mapped[str] = mapped_column(ForeignKey("transactions.id"), index=True)
    manager_id: Mapped[str] = mapped_column(String(32))  # intentionally no FK: unknown approvers must be detectable
    exception_type: Mapped[str] = mapped_column(String(32))  # REFUND_WINDOW | REFUND_LIMIT | ANY_REFUND_POLICY
    approved_amount: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")  # ACTIVE | REVOKED | EXPIRED
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class CustomerRequest(Base):
    __tablename__ = "customer_requests"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="DEMO_CASE")  # DEMO_CASE | PRIOR_REQUEST | ADHOC
    scenario_tag: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    title: Mapped[str] = mapped_column(String(160), default="")
    message: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(String(20), default="CHAT")
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # Demo label used ONLY by tests / UI to show what the demo author expects. The engine never reads it.
    demo_expected_decision: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    last_decision: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Decision(Base):
    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("customer_requests.id"), index=True)
    decision: Mapped[str] = mapped_column(String(24))
    risk_score: Mapped[int] = mapped_column(Integer)
    human_review_required: Mapped[bool] = mapped_column(Boolean)
    analysis_mode: Mapped[str] = mapped_column(String(32))
    audit_id: Mapped[str] = mapped_column(String(32), index=True)
    response_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    case_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(48), index=True)
    actor: Mapped[str] = mapped_column(String(48))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


Index("ix_requests_customer_submitted", CustomerRequest.customer_id, CustomerRequest.submitted_at)
