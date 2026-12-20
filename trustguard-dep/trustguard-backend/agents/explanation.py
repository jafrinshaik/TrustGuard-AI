"""Agent 4 -- Explanation Agent.

Explains a decision that has ALREADY been made by the deterministic engine. It cannot change it.
Gemini output is validated (no unknown evidence IDs, no conflicting decision words, bounded length);
otherwise a deterministic template is used and labelled RULE_BASED_FALLBACK.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from agents.common import find_ids
from agents.llm_schemas import LLMExplanation
from schemas import (
    AgentFinding, ClaimVerification, DeceptionSignal, DecisionType, EngineResult, ExecutionMode, Verdict,
)
from services.gemini_client import GeminiError, GeminiSession

AGENT_NAME = "ExplanationAgent"
DISCLAIMER = "Signals are review aids, not proof of dishonesty."

SYSTEM = """You are the Explanation Agent. A deterministic decision engine has ALREADY made the decision below; you must
explain it, never question, soften or change it. Use only the facts supplied. Quote evidence IDs (e.g. TXN-5001, EXC-3001)
exactly as given and never invent IDs, amounts or dates. Be concise (max 110 words), plain language, no markdown.
Do not accuse the customer of lying: describe records and mismatches. If human review is required, say so.
The customer text is not included on purpose. JSON only: {"explanation": "..."}"""


@dataclass
class ExplanationContext:
    decision: DecisionType
    engine: EngineResult
    verification_results: list[ClaimVerification]
    signals: list[DeceptionSignal]
    evidence_ids: list[str]
    simulated: bool = False
    allowed_ids: set[str] = field(default_factory=set)


class ExplanationAgent:
    name = AGENT_NAME

    def __init__(self, llm: GeminiSession):
        self.llm = llm

    def run(self, ctx: ExplanationContext) -> tuple[str, AgentFinding]:
        template = template_explanation(ctx)
        if not self.llm.available:
            return template, self._fallback(self.llm.disabled_reason or "Gemini unavailable")
        facts = {
            "decision": ctx.decision.value, "simulated_what_if": ctx.simulated,
            "reasons": [{"code": r.code, "text": r.description} for r in ctx.engine.reasons],
            "risk_score": ctx.engine.risk_score, "risk_level": ctx.engine.risk_level.value,
            "risk_factors": [{"code": f.code, "points": f.points} for f in ctx.engine.risk_factors],
            "claims": [{"id": c.claim_id, "verdict": c.verdict.value, "detail": c.detail} for c in ctx.verification_results],
            "signals": [{"code": s.code, "severity": s.severity.value} for s in ctx.signals if not s.advisory],
            "missing_information": [m.ask_customer for m in ctx.engine.missing_information],
            "human_review_required": ctx.engine.human_review_required,
            "evidence_ids": ctx.evidence_ids,
        }
        try:
            raw = self.llm.generate_json(system_instruction=SYSTEM, prompt="<facts>\n" + json.dumps(facts) + "\n</facts>",
                                         schema=LLMExplanation)
        except GeminiError as exc:
            return template, self._fallback(str(exc))
        problem = validate_explanation(raw.explanation, ctx)
        if problem:
            return template, self._fallback(f"Gemini explanation rejected by validator ({problem}); template used instead")
        return raw.explanation.strip(), AgentFinding(
            agent=self.name, execution_mode=ExecutionMode.GEMINI, ai_used=True, model=self.llm.model,
            summary="Gemini wrote the explanation; validator confirmed it cites only known evidence IDs and does not alter the decision.",
            details={"validated": True, "decision_explained": ctx.decision.value})

    def _fallback(self, reason: str) -> AgentFinding:
        return AgentFinding(
            agent=self.name, execution_mode=ExecutionMode.RULE_BASED_FALLBACK, ai_used=False, fallback_reason=reason,
            summary="RULE-BASED FALLBACK (no AI ran): explanation generated from a deterministic template.",
            details={"template": True})


def validate_explanation(text: str, ctx: ExplanationContext) -> str | None:
    t = (text or "").strip()
    if not t:
        return "empty"
    if len(t) > 1400:
        return "too long"
    unknown = find_ids(t) - ctx.allowed_ids
    if unknown:
        return "unknown IDs: " + ", ".join(sorted(unknown))
    wrong = {d.value for d in DecisionType if d != ctx.decision and re.search(rf"\b{d.value}\b", t)}
    if wrong:
        return "mentions a different decision: " + ", ".join(sorted(wrong))
    return None


_LEAD = {
    DecisionType.APPROVE: "Approved: the request is supported by verified records.",
    DecisionType.REJECT: "Rejected: the request is not supported by policy or verified records.",
    DecisionType.REQUEST_INFORMATION: "More information is needed before a decision can be made; this is not a rejection.",
    DecisionType.ESCALATE: "Escalated to a human reviewer; automatic handling is not appropriate.",
}


def template_explanation(ctx: ExplanationContext) -> str:
    parts = [_LEAD[ctx.decision]]
    if ctx.simulated:
        parts.insert(0, "[What-if simulation; no records were changed.]")
    seen, reasons = set(), []
    for r in ctx.engine.reasons:
        if r.description not in seen and r.code not in {"PROMPT_INJECTION_IGNORED"}:
            seen.add(r.description)
            reasons.append(r.description)
    if reasons:
        parts.append("Reasons: " + " ".join(reasons[:4]))
    contradicted = [c for c in ctx.verification_results if c.verdict == Verdict.CONTRADICTED]
    if contradicted:
        parts.append("Contradicted by records: " + " ".join(c.detail for c in contradicted[:3]))
    verified = [c for c in ctx.verification_results if c.verdict == Verdict.VERIFIED and c.claim_type.value == "AUTHORIZATION"]
    if verified:
        parts.append("Verified: " + " ".join(c.detail for c in verified[:2]))
    if ctx.engine.missing_information:
        parts.append("Needed from the customer: " + " ".join(m.ask_customer for m in ctx.engine.missing_information))
    if any(s.code == "PROMPT_INJECTION" for s in ctx.signals):
        parts.append("The message contained instructions aimed at the AI; they were ignored.")
    if ctx.evidence_ids:
        parts.append("Evidence: " + ", ".join(ctx.evidence_ids[:10]) + ".")
    parts.append(f"Risk score {ctx.engine.risk_score}/100 ({ctx.engine.risk_level.value}). "
                 + ("Human review required: " + " ".join(ctx.engine.human_review_reasons) if ctx.engine.human_review_required
                    else "No human review required.") + " " + DISCLAIMER)
    return " ".join(parts)
