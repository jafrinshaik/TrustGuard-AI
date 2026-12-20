"""TrustGuard AI -- multi-agent, evidence-driven deception detection backend.

Run:  uvicorn main:app --reload      (Swagger UI at /docs)
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from config import APP_NAME, APP_VERSION, get_settings
from data.seed_data import seed_if_empty
from database import SessionLocal, check_connection, get_db, init_db, utcnow
from models import (
    AuditLog, Customer, CustomerRequest, Decision, ExceptionApproval, ManagerAuthorization, Policy, Transaction,
)
from schemas import (
    AdminRecordRequest, AdminRecordResponse, AnalysisResponse, AnalyzeRequest, CaseDetail, CaseList, CaseSummary,
    DecisionRecordResponse, DecisionSummary, DecisionType, HistoryResponse, SimulateRequest, SimulationResponse,
    StatsResponse,
)
from services import admin_service
from services.analysis_service import AnalysisService
from services.auth import require_admin
from services.evidence_service import row_to_dict
from services.stats_service import compute_stats
from services.gemini_client import GeminiClient, GeminiSession

settings = get_settings()
logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("trustguard")

_gemini_client = GeminiClient(settings.gemini_api_key, settings.gemini_model, settings.gemini_timeout_seconds)
_analysis = AnalysisService()


def get_llm_client() -> GeminiClient:
    """Dependency (overridable in tests)."""
    return _gemini_client


def get_llm_session(client: GeminiClient = Depends(get_llm_client)) -> GeminiSession:
    return GeminiSession(client)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if settings.auto_seed:
        with SessionLocal() as db:
            if seed_if_empty(db):
                logger.info("Database was empty: demo data seeded.")
            else:
                logger.info("Database already seeded; skipping.")
    logger.info("Gemini %s (model=%s)", "configured" if _gemini_client.available else
                "NOT configured -> rule-based fallback only", settings.gemini_model)
    yield


app = FastAPI(
    title=f"{APP_NAME} API", version=APP_VERSION, lifespan=lifespan,
    description=("Multi-agent, evidence-driven deception **review** platform (Klymb AI Hackathon, Problem 2). "
                 "Four agents (claim extraction, evidence verification, deception signals, explanation) feed a "
                 "**deterministic decision engine**; the LLM can never override the decision. "
                 "Deception signals are review aids, not proof of dishonesty."))

app.add_middleware(
    CORSMiddleware, allow_origins=list(settings.frontend_urls), allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Authorization", "Content-Type"])


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    logger.exception("Unhandled error: %s", type(exc).__name__)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


def _preview(text: str, n: int = 140) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def _iso(dt) -> str:
    return dt.isoformat() + "Z" if dt else ""


# --------------------------------------------------------------------------- health
@app.get("/api/health", tags=["System"])
def health(db: Session = Depends(get_db), client: GeminiClient = Depends(get_llm_client)):
    db_ok = check_connection()
    counts = {}
    if db_ok:
        for name, model in (("customers", Customer), ("transactions", Transaction), ("policies", Policy),
                            ("exception_approvals", ExceptionApproval), ("manager_authorizations", ManagerAuthorization),
                            ("customer_requests", CustomerRequest), ("decisions", Decision), ("audit_logs", AuditLog)):
            counts[name] = db.scalar(select(func.count()).select_from(model)) or 0
    return {
        "status": "ok" if db_ok else "degraded", "app": APP_NAME, "version": APP_VERSION, "time": _iso(utcnow()),
        "environment": settings.app_env, "database": {"connected": db_ok, "seeded": counts.get("customers", 0) > 0, "counts": counts},
        "gemini": {"configured": client.available, "model": settings.gemini_model,
                   "mode": "AI_AVAILABLE" if client.available else "RULE_BASED_FALLBACK_ONLY"},
        "admin_endpoint_enabled": bool(settings.admin_api_key),
    }


# --------------------------------------------------------------------------- cases
@app.get("/api/cases", response_model=CaseList, tags=["Cases"])
def list_cases(kind: Optional[str] = Query(None, pattern="^(DEMO_CASE|PRIOR_REQUEST|ADHOC)$"),
               scenario: Optional[str] = Query(None, max_length=48),
               limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    q = select(CustomerRequest)
    if kind:
        q = q.where(CustomerRequest.kind == kind)
    else:
        q = q.where(CustomerRequest.kind != "PRIOR_REQUEST")
    if scenario:
        q = q.where(CustomerRequest.scenario_tag == scenario)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(CustomerRequest.id).limit(limit).offset(offset)).all()
    names = {c.id: c.name for c in db.scalars(select(Customer))}
    return CaseList(total=total, items=[CaseSummary(
        case_id=r.id, kind=r.kind, title=r.title, scenario_tag=r.scenario_tag, customer_id=r.customer_id,
        customer_name=names.get(r.customer_id, ""), message_preview=_preview(r.message), submitted_at=_iso(r.submitted_at),
        demo_expected_decision=r.demo_expected_decision, latest_decision=r.last_decision,
        analyzed=r.last_decision is not None and r.kind != "PRIOR_REQUEST") for r in rows])


@app.get("/api/cases/{case_id}", response_model=CaseDetail, tags=["Cases"])
def get_case(case_id: str, db: Session = Depends(get_db)):
    req = db.get(CustomerRequest, case_id)
    if req is None:
        raise HTTPException(404, f"Case {case_id} not found")
    customer = db.get(Customer, req.customer_id)
    latest = db.scalar(select(Decision).where(Decision.case_id == case_id).order_by(Decision.created_at.desc()))
    return CaseDetail(
        case=row_to_dict(req), customer=row_to_dict(customer),
        transactions=[row_to_dict(t) for t in db.scalars(select(Transaction).where(Transaction.customer_id == req.customer_id))],
        exception_approvals=[row_to_dict(e) for e in db.scalars(select(ExceptionApproval).where(ExceptionApproval.customer_id == req.customer_id))],
        manager_authorizations=[row_to_dict(m) for m in db.scalars(select(ManagerAuthorization))],
        policies=[row_to_dict(p) for p in db.scalars(select(Policy))],
        prior_requests=[row_to_dict(r) for r in db.scalars(select(CustomerRequest).where(
            CustomerRequest.customer_id == req.customer_id, CustomerRequest.id != case_id,
            CustomerRequest.submitted_at < req.submitted_at).order_by(CustomerRequest.submitted_at.desc()))],
        latest_decision=latest.response_json if latest else None)


# --------------------------------------------------------------------------- reviewer purchase context
@app.get("/api/customers/{customer_id}/transactions", tags=["Reviewer tools"])
def customer_transactions(customer_id: str, db: Session = Depends(get_db)):
    """Reviewer-demo endpoint: return purchases for the selected seeded customer.

    This endpoint is intended for the hackathon reviewer UI only. A production
    customer-facing deployment must protect it with authenticated account access.
    """
    if db.get(Customer, customer_id) is None:
        raise HTTPException(404, f"Customer {customer_id} not found")
    rows = db.scalars(select(Transaction).where(Transaction.customer_id == customer_id)
                      .order_by(Transaction.transaction_date.desc())).all()
    return [{"transaction_id": t.id, "product": t.description, "purchase_date": _iso(t.transaction_date),
             "amount": t.amount, "currency": t.currency, "status": t.status} for t in rows]


# --------------------------------------------------------------------------- analysis
@app.post("/api/analyze", response_model=AnalysisResponse, tags=["Analysis"])
def analyze(body: AnalyzeRequest, db: Session = Depends(get_db), llm: GeminiSession = Depends(get_llm_session)):
    """Analyse a stored case (`case_id`) or an ad-hoc message (`customer_id` + `message`). Verification
    status is derived only from trusted database records; the request body cannot carry verification flags."""
    return _analysis.analyze(db, llm, case_id=body.case_id, customer_id=body.customer_id, message=body.message,
                             transaction_id=body.transaction_id)


@app.post("/api/simulate", response_model=SimulationResponse, tags=["Analysis"])
def simulate(body: SimulateRequest, db: Session = Depends(get_db), llm: GeminiSession = Depends(get_llm_session)):
    """What-if: add a *hypothetical* verified exception in memory and compare decisions. Writes nothing."""
    return _analysis.simulate(db, llm, body)


# --------------------------------------------------------------------------- decisions & history
def _summary(d: Decision) -> DecisionSummary:
    return DecisionSummary(decision_id=d.id, case_id=d.case_id, decision=DecisionType(d.decision), risk_score=d.risk_score,
                           human_review_required=d.human_review_required, analysis_mode=d.analysis_mode,
                           audit_id=d.audit_id, created_at=_iso(d.created_at))


@app.get("/api/decisions/{case_id}", response_model=DecisionRecordResponse, tags=["Decisions"])
def get_decision(case_id: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(Decision).where(Decision.case_id == case_id).order_by(Decision.created_at.desc())).all()
    if not rows:
        if db.get(CustomerRequest, case_id) is None:
            raise HTTPException(404, f"Case {case_id} not found")
        raise HTTPException(404, f"Case {case_id} has not been analysed yet; POST /api/analyze first.")
    return DecisionRecordResponse(case_id=case_id, latest=AnalysisResponse.model_validate(rows[0].response_json),
                                  previous=[_summary(d) for d in rows[1:]])


@app.get("/api/history", response_model=HistoryResponse, tags=["Decisions"])
def history(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), case_id: Optional[str] = Query(None, max_length=64),
            decision: Optional[DecisionType] = None, db: Session = Depends(get_db)):
    q = select(Decision)
    if case_id:
        q = q.where(Decision.case_id == case_id)
    if decision:
        q = q.where(Decision.decision == decision.value)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(Decision.created_at.desc()).limit(limit).offset(offset)).all()
    return HistoryResponse(total=total, limit=limit, offset=offset, items=[_summary(d) for d in rows])


# --------------------------------------------------------------------------- stats
@app.get("/api/stats", response_model=StatsResponse, tags=["Decisions"])
def stats(db: Session = Depends(get_db)):
    """Dashboard numbers: decisions by type, injection attempts caught, AI vs rule-based fallback use,
    risk levels and accuracy against the demo labels. Read-only; makes no Gemini calls."""
    return compute_stats(db)


# --------------------------------------------------------------------------- admin
@app.post("/api/admin/records", response_model=AdminRecordResponse, status_code=201, tags=["Admin"])
def add_record(payload: AdminRecordRequest, db: Session = Depends(get_db), actor: str = Depends(require_admin)):
    """Add a trusted record (customer, transaction, policy, manager authorization or exception approval).
    Requires `Authorization: Bearer <ADMIN_API_KEY>`. Records created here are server-marked as verified."""
    return admin_service.create_record(db, payload, actor)
