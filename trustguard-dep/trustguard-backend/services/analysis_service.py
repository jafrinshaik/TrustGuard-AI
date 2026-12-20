"""Orchestrates the four agents + deterministic decision engine and persists the audit trail."""
from __future__ import annotations

import json
import logging
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

from fastapi import HTTPException
from sqlalchemy.orm import Session

from agents.claim_extraction import ClaimExtractionAgent
from agents.common import find_ids, iso
from agents.deception_signal import DeceptionSignalAgent
from agents.evidence_verification import EvidenceVerificationAgent
from agents.explanation import DISCLAIMER, ExplanationAgent, ExplanationContext
from config import MAX_MESSAGE_CHARS
from database import utcnow
from decision_engine import DecisionEngine, DecisionInput
from models import AuditLog, Customer, CustomerRequest, Decision
from schemas import (
    AgentFinding, AnalysisResponse, Contradiction, ExecutionMode, ExtractionResult, SimulateRequest,
    SimulationResponse, TimelineEvent, Verdict, VerificationOutput,
)
from services.evidence_service import EvidenceBundle, EvidenceService, row_to_dict
from services.gemini_client import GeminiSession
from services.security import sanitize_untrusted_text

logger = logging.getLogger("trustguard.analysis")


class _Step:
    def __init__(self) -> None:
        self.status = "COMPLETED"
        self.detail = ""
        self.mode: ExecutionMode | None = None


class Timeline:
    def __init__(self) -> None:
        self.events: list[TimelineEvent] = []

    @contextmanager
    def step(self, component: str) -> Iterator[_Step]:
        st, started, t0 = _Step(), utcnow(), time.perf_counter()
        try:
            yield st
        except Exception:
            st.status = "FAILED"
            raise
        finally:
            self.events.append(TimelineEvent(
                step=len(self.events) + 1, component=component, status=st.status, started_at=started.isoformat() + "Z",
                duration_ms=int((time.perf_counter() - t0) * 1000), detail=st.detail, execution_mode=st.mode))

    def agent(self, st: _Step, finding: AgentFinding) -> None:
        st.mode = finding.execution_mode
        st.detail = finding.summary
        if finding.execution_mode == ExecutionMode.RULE_BASED_FALLBACK:
            st.status = "FALLBACK"


@dataclass
class PipelineRun:
    response: AnalysisResponse
    extraction: ExtractionResult
    extraction_finding: AgentFinding
    bundle: EvidenceBundle
    verification: VerificationOutput


class AnalysisService:
    def __init__(self) -> None:
        self.evidence = EvidenceService()
        self.engine = DecisionEngine()

    # ------------------------------------------------------------------ public API
    def analyze(self, db: Session, llm: GeminiSession, *, case_id: str | None, customer_id: str | None,
                message: str | None, transaction_id: str | None = None) -> AnalysisResponse:
        if case_id:
            req = db.get(CustomerRequest, case_id)
            if req is None:
                raise HTTPException(404, f"Case {case_id} not found")
        else:
            if db.get(Customer, customer_id) is None:
                raise HTTPException(404, f"Customer {customer_id} not found")
            req = CustomerRequest(id=f"CASE-ADHOC-{uuid.uuid4().hex[:8].upper()}", customer_id=customer_id, kind="ADHOC",
                                  scenario_tag="ADHOC", title="Ad-hoc analysis request", message=message,
                                  channel="API", submitted_at=utcnow())
            db.add(req)
            db.flush()
        run = self._run(db, req, llm, persist=True, explicit_transaction_id=transaction_id)
        return run.response

    def simulate(self, db: Session, llm: GeminiSession, spec: SimulateRequest) -> SimulationResponse:
        req = db.get(CustomerRequest, spec.case_id)
        if req is None:
            raise HTTPException(404, f"Case {spec.case_id} not found")
        baseline = self._run(db, req, llm, persist=False)
        txn = baseline.bundle.transaction
        if txn is None:
            raise HTTPException(422, "Cannot simulate: the case's transaction could not be identified from trusted records.")
        from models import ManagerAuthorization
        mgr = db.get(ManagerAuthorization, spec.manager_id)
        if mgr is None:
            raise HTTPException(404, f"Manager {spec.manager_id} not found in the authorization register")
        now = utcnow()
        amount = spec.approved_amount or baseline.verification.requested_amount or baseline.verification.refundable_remaining or txn["amount"]
        from datetime import timedelta
        hypothetical = {
            "id": "SIM-EXC-001", "customer_id": req.customer_id, "transaction_id": txn["id"], "manager_id": mgr.id,
            "exception_type": spec.exception_type, "approved_amount": round(float(amount), 2), "status": "ACTIVE",
            "verified": True, "reason": "HYPOTHETICAL what-if record (not stored)", "created_at": now,
            "expires_at": now + timedelta(days=spec.valid_for_days), "revoked_at": None, "simulated": True,
        }
        sim = self._run(db, req, llm, persist=False, simulated_exceptions=[hypothetical],
                        extraction_override=(baseline.extraction, baseline.extraction_finding), simulated=True)
        changed = baseline.response.decision != sim.response.decision
        summary = (f"With a verified {spec.exception_type} exception for {hypothetical['approved_amount']:.2f} from {mgr.id} "
                   f"({mgr.manager_name}), the decision "
                   + (f"changes from {baseline.response.decision.value} to {sim.response.decision.value}."
                      if changed else f"stays {sim.response.decision.value}."))
        return SimulationResponse(
            case_id=req.id, scenario=spec.scenario,
            hypothetical_record={k: iso(v) for k, v in hypothetical.items()},
            baseline=baseline.response, simulated=sim.response, decision_changed=changed, summary=summary,
            database_modified=False)

    # ------------------------------------------------------------------ pipeline
    def _run(self, db: Session, req: CustomerRequest, llm: GeminiSession, *, persist: bool,
             simulated_exceptions: list[dict[str, Any]] | None = None,
             extraction_override: tuple[ExtractionResult, AgentFinding] | None = None,
             simulated: bool = False, explicit_transaction_id: str | None = None) -> PipelineRun:
        tl = Timeline()
        as_of = utcnow()

        with tl.step("INTAKE_AND_SANITIZATION") as st:
            clean = sanitize_untrusted_text(req.message, MAX_MESSAGE_CHARS)
            st.detail = ("Customer text normalised and treated as untrusted. "
                         + (f"{len(clean.injection_matches)} prompt-injection pattern(s) detected and redacted."
                            if clean.injection_detected else "No prompt-injection patterns detected.")
                         + (" Text was truncated." if clean.truncated else ""))

        with tl.step("CLAIM_EXTRACTION_AGENT") as st:
            if extraction_override:
                extraction, ext_finding = extraction_override
                st.status, st.detail, st.mode = "SKIPPED", "Reused extraction from the baseline run (what-if).", ext_finding.execution_mode
            else:
                extraction, ext_finding = ClaimExtractionAgent(llm).run(clean, as_of)
                tl.agent(st, ext_finding)
            if explicit_transaction_id:
                # An explicitly supplied ID is only a lookup hint. Ownership and all
                # other details are still checked against trusted database records.
                extraction.transaction_refs = list(dict.fromkeys([explicit_transaction_id, *extraction.transaction_refs]))

        with tl.step("EVIDENCE_RETRIEVAL") as st:
            bundle = self.evidence.build(db, req, extraction, as_of, simulated_exceptions)
            st.detail = (f"Transaction resolution: {bundle.resolution}; {len(bundle.customer_exceptions)} exception record(s), "
                         f"{len(bundle.prior_requests)} prior request(s) in window"
                         + (f"; {len(bundle.simulated_ids)} HYPOTHETICAL record(s) injected" if bundle.simulated_ids else "") + ".")

        with tl.step("EVIDENCE_VERIFICATION_AGENT") as st:
            verification, ver_finding = EvidenceVerificationAgent(llm).run(extraction, bundle)
            tl.agent(st, ver_finding)

        with tl.step("DECEPTION_SIGNAL_AGENT") as st:
            signals, sig_finding = DeceptionSignalAgent(llm).run(clean, extraction, verification, bundle)
            tl.agent(st, sig_finding)

        with tl.step("DECISION_ENGINE") as st:
            engine_result = self.engine.decide(DecisionInput(
                customer_found=bundle.customer is not None, action=extraction.requested_action.action,
                verification=verification, signals=signals))
            st.detail = (f"Deterministic rules => {engine_result.decision.value}; risk {engine_result.risk_score}/100; "
                         f"human review {'required' if engine_result.human_review_required else 'not required'}. No LLM involved.")

        contradictions = [
            Contradiction(source="CLAIM_VS_RECORDS", claim_id=c.claim_id, description=c.detail, evidence_ids=c.evidence_ids)
            for c in verification.claim_results if c.verdict == Verdict.CONTRADICTED
        ] + [
            Contradiction(source="TRUSTED_RECORDS_CONFLICT", description=c.description, evidence_ids=c.evidence_ids)
            for c in verification.record_conflicts
        ]
        evidence_ids = self._collect_evidence_ids(req, bundle, verification, signals, engine_result)
        allowed = set(evidence_ids) | find_ids(json.dumps(
            [engine_result.model_dump(mode="json"), [c.model_dump(mode="json") for c in verification.claim_results],
             [s.model_dump(mode="json") for s in signals]], default=iso)) | {req.id}

        with tl.step("EXPLANATION_AGENT") as st:
            explanation, exp_finding = ExplanationAgent(llm).run(ExplanationContext(
                decision=engine_result.decision, engine=engine_result, verification_results=verification.claim_results,
                signals=signals, evidence_ids=evidence_ids, simulated=simulated, allowed_ids=allowed))
            tl.agent(st, exp_finding)

        findings = [ext_finding, ver_finding, sig_finding, exp_finding]
        ai_count = sum(f.ai_used for f in findings)
        mode = "AI_ASSISTED" if ai_count == 4 else "FULL_RULE_BASED_FALLBACK" if ai_count == 0 else "PARTIAL_FALLBACK"
        notice = {
            "AI_ASSISTED": "All four agents used Gemini (with deterministic guardrails). The decision itself was made by the rule-based engine.",
            "PARTIAL_FALLBACK": "Gemini ran for some agents only; agents marked RULE_BASED_FALLBACK used deterministic rules and no AI. The decision was made by the rule-based engine.",
            "FULL_RULE_BASED_FALLBACK": "Gemini was NOT available: no AI agent ran. Every agent used its clearly-labelled rule-based fallback. The decision was made by the rule-based engine.",
        }[mode]

        audit_id = (f"SIM-{uuid.uuid4().hex[:12].upper()}" if not persist else f"AUD-{uuid.uuid4().hex[:12].upper()}")
        customer_message = self._customer_safe_message(engine_result.decision.value)
        if engine_result.missing_information:
            customer_message = engine_result.missing_information[0].ask_customer
        response = AnalysisResponse(
            case_id=req.id, customer_id=req.customer_id, decision=engine_result.decision, simulated=simulated,
            risk_score=engine_result.risk_score, risk_level=engine_result.risk_level, risk_factors=engine_result.risk_factors,
            extracted_claims=extraction, claim_verification=verification.claim_results, evidence_ids=evidence_ids,
            contradictions=contradictions, missing_information=engine_result.missing_information,
            deception_signals=signals, decision_reasons=engine_result.reasons, agent_findings=findings,
            timeline=tl.events, explanation=explanation, customer_message=customer_message,
            human_review_required=engine_result.human_review_required,
            human_review_reasons=engine_result.human_review_reasons, analysis_mode=mode, notice=notice,
            disclaimer=DISCLAIMER, audit_id=audit_id, timestamp=utcnow().isoformat() + "Z")

        if persist:
            self._persist(db, req, response, clean.injection_detected)
        logger.info("case=%s decision=%s risk=%s mode=%s audit=%s", req.id, response.decision.value,
                    response.risk_score, mode, audit_id)
        return PipelineRun(response, extraction, ext_finding, bundle, verification)

    @staticmethod
    def _customer_safe_message(decision: str) -> str:
        """Return a neutral message that does not disclose internal records or IDs."""
        return {
            "APPROVE": "Your request has been approved. We will process the next steps according to the company's refund procedure.",
            "REJECT": "We reviewed your request and it does not meet the applicable refund policy. Please contact support if you believe information is missing.",
            "REQUEST_INFORMATION": "We need a little more information to verify your request. Please confirm the product and approximate purchase date.",
            "ESCALATE": "Your request needs additional review. Our support team will review it and follow up.",
        }.get(decision, "We need additional information to review your request.")

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _collect_evidence_ids(req, bundle, verification, signals, engine_result) -> list[str]:
        ids: set[str] = {req.customer_id}
        if verification.transaction_id:
            ids.add(verification.transaction_id)
        ids.update(verification.policy_ids)
        if verification.valid_exception_id:
            ids.add(verification.valid_exception_id)
        for c in verification.claim_results:
            ids.update(c.evidence_ids)
        for c in verification.record_conflicts:
            ids.update(c.evidence_ids)
        for s in signals:
            ids.update(s.evidence_ids)
        for r in engine_result.reasons:
            ids.update(r.evidence_ids)
        return sorted(i for i in ids if i)

    @staticmethod
    def _persist(db: Session, req: CustomerRequest, resp: AnalysisResponse, injection: bool) -> None:
        try:
            db.add(Decision(
                id=f"DEC-{uuid.uuid4().hex[:10].upper()}", case_id=req.id, decision=resp.decision.value,
                risk_score=resp.risk_score, human_review_required=resp.human_review_required,
                analysis_mode=resp.analysis_mode, audit_id=resp.audit_id, response_json=resp.model_dump(mode="json")))
            db.add(AuditLog(
                id=resp.audit_id, case_id=req.id, event_type="ANALYSIS_COMPLETED", actor="system:decision-engine",
                details={
                    "decision": resp.decision.value, "risk_score": resp.risk_score, "analysis_mode": resp.analysis_mode,
                    "human_review_required": resp.human_review_required,
                    "agents": {f.agent: f.execution_mode.value for f in resp.agent_findings},
                    "reason_codes": [r.code for r in resp.decision_reasons],
                    "signal_codes": [s.code for s in resp.deception_signals],
                    "evidence_ids": resp.evidence_ids,
                    "timeline": [t.model_dump(mode="json") for t in resp.timeline]}))
            if injection:
                db.add(AuditLog(id=f"AUD-{uuid.uuid4().hex[:12].upper()}", case_id=req.id,
                                event_type="PROMPT_INJECTION_DETECTED", actor="system:security",
                                details={"linked_audit_id": resp.audit_id, "action": "redacted_and_ignored"}))
            req.last_decision = resp.decision.value
            db.commit()
        except Exception:
            db.rollback()
            raise
