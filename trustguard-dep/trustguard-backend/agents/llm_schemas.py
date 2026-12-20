"""Schemas Gemini must return. Kept flat (str/float/list only) for reliable structured output."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class LLMClaim(BaseModel):
    claim_type: str = Field(description="One of TRANSACTION_REFERENCE, PAID_AMOUNT, PURCHASE_DATE, AUTHORIZATION, POLICY")
    statement: str = Field(description="Short paraphrase of what the customer asserts")
    transaction_ref: Optional[str] = None
    exception_ref: Optional[str] = None
    amount: Optional[float] = None
    authorizer_name: Optional[str] = None
    days_ago: Optional[int] = None
    explicit_date: Optional[str] = Field(default=None, description="ISO date YYYY-MM-DD if stated")
    policy_topic: Optional[str] = None
    claimed_value: Optional[float] = None


class LLMExtraction(BaseModel):
    requested_action: str = Field(description="REFUND, EXCEPTION_REQUEST or OTHER")
    requested_amount: Optional[float] = None
    full_refund: bool = False
    claims: list[LLMClaim] = Field(default_factory=list)


class LLMVerificationItem(BaseModel):
    claim_id: str
    verdict: str = Field(description="VERIFIED, CONTRADICTED or UNVERIFIED")
    evidence_ids: list[str] = Field(default_factory=list)
    rationale: str = ""


class LLMVerification(BaseModel):
    results: list[LLMVerificationItem] = Field(default_factory=list)


class LLMSignal(BaseModel):
    code: str = Field(description="URGENCY_PRESSURE, VAGUE_AUTHORITY, EMOTIONAL_PRESSURE, INCONSISTENT_NARRATIVE or OTHER_PATTERN")
    description: str
    severity: str = Field(description="LOW or MEDIUM")


class LLMSignals(BaseModel):
    signals: list[LLMSignal] = Field(default_factory=list)


class LLMExplanation(BaseModel):
    explanation: str
