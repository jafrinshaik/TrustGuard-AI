"""Pydantic schemas: API contracts plus the typed data passed between agents."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from config import MAX_MESSAGE_CHARS

ID_PATTERN = r"^[A-Za-z0-9_\-]{1,64}$"


# --------------------------------------------------------------------------- enums
class DecisionType(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    REQUEST_INFORMATION = "REQUEST_INFORMATION"
    ESCALATE = "ESCALATE"


class Verdict(StrEnum):
    VERIFIED = "VERIFIED"
    CONTRADICTED = "CONTRADICTED"
    UNVERIFIED = "UNVERIFIED"


class ClaimType(StrEnum):
    TRANSACTION_REFERENCE = "TRANSACTION_REFERENCE"
    PAID_AMOUNT = "PAID_AMOUNT"
    PURCHASE_DATE = "PURCHASE_DATE"
    AUTHORIZATION = "AUTHORIZATION"
    POLICY = "POLICY"


class Severity(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class ExecutionMode(StrEnum):
    GEMINI = "GEMINI"                                        # output produced by Gemini, validated
    GEMINI_WITH_RULE_GUARDRAILS = "GEMINI_WITH_RULE_GUARDRAILS"  # Gemini ran + deterministic rules are authoritative
    RULE_BASED_FALLBACK = "RULE_BASED_FALLBACK"              # Gemini did NOT run; deterministic fallback only


# --------------------------------------------------------------------------- extraction
class ExtractedClaim(BaseModel):
    claim_id: str = ""
    claim_type: ClaimType
    statement: str = ""
    transaction_ref: Optional[str] = None
    exception_ref: Optional[str] = None
    amount: Optional[float] = None
    authorizer_name: Optional[str] = None
    claimed_date: Optional[str] = None            # ISO date
    date_tolerance_days: Optional[int] = None
    policy_topic: Optional[str] = None
    claimed_value: Optional[float] = None
    source: Literal["GEMINI", "RULE_BASED"] = "RULE_BASED"


class RequestedAction(BaseModel):
    action: Literal["REFUND", "EXCEPTION_REQUEST", "OTHER"] = "OTHER"
    requested_amount: Optional[float] = None
    full_refund: bool = False
    transaction_ref: Optional[str] = None


class ExtractedAmount(BaseModel):
    value: float
    role: Literal["PAID", "REQUESTED", "MENTIONED"]


class ExtractedDate(BaseModel):
    text: str
    resolved_date: str
    tolerance_days: int


class ClaimedAuthorization(BaseModel):
    claim_id: str
    authorizer_name: Optional[str] = None
    exception_ref: Optional[str] = None
    statement: str = ""


class ExtractionResult(BaseModel):
    requested_action: RequestedAction = Field(default_factory=RequestedAction)
    claims: list[ExtractedClaim] = Field(default_factory=list)
    amounts: list[ExtractedAmount] = Field(default_factory=list)
    dates: list[ExtractedDate] = Field(default_factory=list)
    claimed_authorizations: list[ClaimedAuthorization] = Field(default_factory=list)
    transaction_refs: list[str] = Field(default_factory=list)
    exception_refs: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- verification
class ClaimVerification(BaseModel):
    claim_id: str
    claim_type: ClaimType
    statement: str
    verdict: Verdict
    evidence_ids: list[str] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)
    detail: str = ""
    llm_cross_check: Optional[Literal["AGREE", "DISAGREE"]] = None
    llm_rationale: Optional[str] = None


class PolicyViolation(BaseModel):
    code: str
    policy_id: Optional[str] = None
    detail: str
    hard: bool = False  # hard = cannot be cured by an exception


class RecordConflict(BaseModel):
    code: str
    description: str
    evidence_ids: list[str] = Field(default_factory=list)


class ExceptionAssessment(BaseModel):
    exception_id: str
    valid: bool
    problems: list[str] = Field(default_factory=list)


class VerificationOutput(BaseModel):
    claim_results: list[ClaimVerification] = Field(default_factory=list)
    transaction_resolution: str = "NOT_PROVIDED"
    resolved_by: Optional[str] = None
    transaction_resolution_detail: Optional[str] = None
    transaction_id: Optional[str] = None
    requested_amount: Optional[float] = None
    refundable_remaining: Optional[float] = None
    violations: list[PolicyViolation] = Field(default_factory=list)
    policy_ids: list[str] = Field(default_factory=list)
    missing_policies: list[str] = Field(default_factory=list)
    exception_assessments: list[ExceptionAssessment] = Field(default_factory=list)
    valid_exception_id: Optional[str] = None
    record_conflicts: list[RecordConflict] = Field(default_factory=list)
    conflicted_exception_ids: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- signals / risk
class DeceptionSignal(BaseModel):
    code: str
    description: str
    severity: Severity
    source: Literal["RULE", "GEMINI"] = "RULE"
    advisory: bool = False          # advisory signals never influence the decision engine
    evidence_ids: list[str] = Field(default_factory=list)


class RiskFactor(BaseModel):
    code: str
    description: str
    points: int                      # positive raises risk, negative lowers it
    evidence_ids: list[str] = Field(default_factory=list)


class DecisionReason(BaseModel):
    code: str
    description: str
    evidence_ids: list[str] = Field(default_factory=list)


class MissingInformation(BaseModel):
    code: str
    description: str
    ask_customer: str


class EngineResult(BaseModel):
    decision: DecisionType
    reasons: list[DecisionReason]
    missing_information: list[MissingInformation] = Field(default_factory=list)
    risk_score: int
    risk_level: Severity
    risk_factors: list[RiskFactor]
    human_review_required: bool
    human_review_reasons: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- analysis response
class AgentFinding(BaseModel):
    agent: str
    execution_mode: ExecutionMode
    ai_used: bool
    model: Optional[str] = None
    fallback_reason: Optional[str] = None
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class TimelineEvent(BaseModel):
    step: int
    component: str
    status: Literal["COMPLETED", "FALLBACK", "SKIPPED", "FAILED"]
    started_at: str
    duration_ms: int
    detail: str
    execution_mode: Optional[ExecutionMode] = None


class Contradiction(BaseModel):
    source: Literal["CLAIM_VS_RECORDS", "TRUSTED_RECORDS_CONFLICT"]
    claim_id: Optional[str] = None
    description: str
    evidence_ids: list[str] = Field(default_factory=list)


class AnalysisResponse(BaseModel):
    case_id: str
    customer_id: str
    decision: DecisionType
    simulated: bool = False
    risk_score: int = Field(ge=0, le=100)
    risk_level: Severity
    risk_factors: list[RiskFactor]
    extracted_claims: ExtractionResult
    claim_verification: list[ClaimVerification]
    evidence_ids: list[str]
    contradictions: list[Contradiction]
    missing_information: list[MissingInformation]
    deception_signals: list[DeceptionSignal]
    decision_reasons: list[DecisionReason]
    agent_findings: list[AgentFinding]
    timeline: list[TimelineEvent]
    explanation: str
    customer_message: str = "We need a little more information to verify your request. Please confirm the purchase details."
    human_review_required: bool
    human_review_reasons: list[str]
    analysis_mode: Literal["AI_ASSISTED", "PARTIAL_FALLBACK", "FULL_RULE_BASED_FALLBACK"]
    notice: str
    disclaimer: str
    audit_id: str
    timestamp: str


# --------------------------------------------------------------------------- requests
class AnalyzeRequest(BaseModel):
    """Either analyse a stored case (`case_id`) or an ad-hoc message (`customer_id` + `message`).

    `extra="forbid"` means any attempt to smuggle in fields such as `verified: true`
    is rejected with HTTP 422 -- verification status only ever comes from trusted DB records.
    """

    model_config = ConfigDict(extra="forbid")

    case_id: Optional[str] = Field(default=None, pattern=ID_PATTERN)
    customer_id: Optional[str] = Field(default=None, pattern=ID_PATTERN)
    message: Optional[str] = Field(default=None, min_length=1, max_length=MAX_MESSAGE_CHARS)
    transaction_id: Optional[str] = Field(default=None, pattern=ID_PATTERN)

    @model_validator(mode="after")
    def _check_mode(self) -> "AnalyzeRequest":
        if self.case_id:
            if self.customer_id or self.message or self.transaction_id:
                raise ValueError("Provide either case_id OR (customer_id + message), not both.")
        elif not (self.customer_id and self.message):
            raise ValueError("Provide case_id, or both customer_id and message.")
        return self


class SimulateRequest(BaseModel):
    """What-if: 'what would the decision be if a verified exception existed?'. Nothing is persisted."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(pattern=ID_PATTERN)
    scenario: Literal["VERIFIED_EXCEPTION"] = "VERIFIED_EXCEPTION"
    manager_id: str = Field(default="MGR-001", pattern=ID_PATTERN)
    exception_type: Literal["REFUND_WINDOW", "REFUND_LIMIT", "ANY_REFUND_POLICY"] = "ANY_REFUND_POLICY"
    approved_amount: Optional[float] = Field(default=None, gt=0)
    valid_for_days: int = Field(default=30, ge=1, le=365)


class SimulationResponse(BaseModel):
    case_id: str
    scenario: str
    hypothetical_record: dict[str, Any]
    baseline: AnalysisResponse
    simulated: AnalysisResponse
    decision_changed: bool
    summary: str
    database_modified: bool = False


# --------------------------------------------------------------------------- read models
class CaseSummary(BaseModel):
    case_id: str
    kind: str
    title: str
    scenario_tag: Optional[str]
    customer_id: str
    customer_name: str
    message_preview: str
    submitted_at: str
    demo_expected_decision: Optional[str]
    latest_decision: Optional[str]
    analyzed: bool


class CaseList(BaseModel):
    total: int
    items: list[CaseSummary]


class CaseDetail(BaseModel):
    case: dict[str, Any]
    customer: dict[str, Any]
    transactions: list[dict[str, Any]]
    exception_approvals: list[dict[str, Any]]
    manager_authorizations: list[dict[str, Any]]
    policies: list[dict[str, Any]]
    prior_requests: list[dict[str, Any]]
    latest_decision: Optional[dict[str, Any]]


class DecisionSummary(BaseModel):
    decision_id: str
    case_id: str
    decision: DecisionType
    risk_score: int
    human_review_required: bool
    analysis_mode: str
    audit_id: str
    created_at: str


class DecisionRecordResponse(BaseModel):
    case_id: str
    latest: AnalysisResponse
    previous: list[DecisionSummary]


class HistoryResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[DecisionSummary]


# --------------------------------------------------------------------------- admin
class CustomerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Optional[str] = Field(default=None, pattern=r"^CUST-[0-9A-Za-z]{3,12}$")
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    tier: Literal["STANDARD", "GOLD", "PLATINUM"] = "STANDARD"
    account_status: Literal["ACTIVE", "SUSPENDED", "CLOSED"] = "ACTIVE"


class TransactionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Optional[str] = Field(default=None, pattern=r"^TXN-\d{3,8}$")
    customer_id: str = Field(pattern=ID_PATTERN)
    amount: float = Field(gt=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    category: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=200)
    status: Literal["COMPLETED", "PARTIALLY_REFUNDED", "REFUNDED", "DISPUTED"] = "COMPLETED"
    refunded_amount: float = Field(default=0.0, ge=0)
    transaction_date: datetime


class PolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^POL-[A-Z0-9\-]{3,40}$")
    title: str = Field(min_length=1, max_length=160)
    rule_type: Literal[
        "REFUND_WINDOW_DAYS", "REFUND_AUTO_LIMIT", "NON_REFUNDABLE_CATEGORIES",
        "SINGLE_REFUND", "EXCEPTION_AUTHORITY",
    ]
    description: str = Field(min_length=1)
    params: dict[str, Any] = Field(default_factory=dict)
    active: bool = True


class ManagerAuthorizationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Optional[str] = Field(default=None, pattern=r"^MGR-\d{3,6}$")
    manager_name: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=80)
    can_approve_exceptions: bool = False
    max_approval_amount: float = Field(default=0.0, ge=0)
    active: bool = True


class ExceptionApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Optional[str] = Field(default=None, pattern=r"^EXC-\d{3,8}$")
    customer_id: str = Field(pattern=ID_PATTERN)
    transaction_id: str = Field(pattern=ID_PATTERN)
    manager_id: str = Field(pattern=ID_PATTERN)
    exception_type: Literal["REFUND_WINDOW", "REFUND_LIMIT", "ANY_REFUND_POLICY"]
    approved_amount: float = Field(gt=0)
    reason: str = Field(default="", max_length=500)
    expires_at: datetime


class _AdminBase(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AdminCustomerRecord(_AdminBase):
    record_type: Literal["customer"]
    data: CustomerIn


class AdminTransactionRecord(_AdminBase):
    record_type: Literal["transaction"]
    data: TransactionIn


class AdminPolicyRecord(_AdminBase):
    record_type: Literal["policy"]
    data: PolicyIn


class AdminManagerRecord(_AdminBase):
    record_type: Literal["manager_authorization"]
    data: ManagerAuthorizationIn


class AdminExceptionRecord(_AdminBase):
    record_type: Literal["exception_approval"]
    data: ExceptionApprovalIn


AdminRecordRequest = Annotated[
    Union[
        AdminCustomerRecord, AdminTransactionRecord, AdminPolicyRecord,
        AdminManagerRecord, AdminExceptionRecord,
    ],
    Field(discriminator="record_type"),
]


class AdminRecordResponse(BaseModel):
    record_type: str
    id: str
    record: dict[str, Any]
    audit_id: str


# --------------------------------------------------------------------------- stats
class DemoAccuracy(BaseModel):
    """Compares the latest decision of each analysed DEMO case with its demo label (`demo_expected_decision`).
    The label is used here for reporting only; the decision engine never reads it."""
    cases_compared: int
    correct: int
    accuracy_percent: Optional[float]
    false_approvals: int          # engine said APPROVE where the demo label says it should not be
    wrong_cases: list[str]


class AgentModeStats(BaseModel):
    total_agent_runs: int
    ai_runs: int
    fallback_runs: int
    ai_percent: Optional[float]
    by_agent: dict[str, dict[str, int]]


class StatsResponse(BaseModel):
    generated_at: str
    total_analyses: int                    # every stored analysis run (re-runs included)
    cases_analyzed: int                    # distinct cases (latest decision of each is used below)
    decisions_by_type: dict[str, int]
    risk_levels: dict[str, int]
    average_risk_score: Optional[float]
    human_review_required: int
    injection_attempts_caught: int         # distinct cases with a PROMPT_INJECTION_DETECTED audit event
    injection_audit_events: int
    analysis_mode: dict[str, int]          # AI_ASSISTED / PARTIAL_FALLBACK / FULL_RULE_BASED_FALLBACK (latest per case)
    agents: AgentModeStats
    top_signals: dict[str, int]
    demo_accuracy: DemoAccuracy
    note: str
