"""Aggregate statistics computed from stored decisions and audit logs (read-only)."""
from __future__ import annotations

from collections import Counter, defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from database import utcnow
from models import AuditLog, CustomerRequest, Decision
from schemas import AgentModeStats, DecisionType, DemoAccuracy, StatsResponse


def compute_stats(db: Session) -> StatsResponse:
    rows = db.scalars(select(Decision).order_by(Decision.created_at.asc())).all()
    latest: dict[str, Decision] = {}
    for d in rows:                       # later rows overwrite earlier ones => latest decision per case
        latest[d.case_id] = d
    latest_rows = list(latest.values())

    by_type = {t.value: 0 for t in DecisionType}
    by_type.update(Counter(d.decision for d in latest_rows))
    levels = Counter(d.response_json.get("risk_level", "LOW") for d in latest_rows)
    risk_levels = {k: levels.get(k, 0) for k in ("LOW", "MEDIUM", "HIGH")}
    avg = round(sum(d.risk_score for d in latest_rows) / len(latest_rows), 1) if latest_rows else None
    modes = Counter(d.analysis_mode for d in latest_rows)
    mode_counts = {k: modes.get(k, 0) for k in ("AI_ASSISTED", "PARTIAL_FALLBACK", "FULL_RULE_BASED_FALLBACK")}

    per_agent: dict[str, dict[str, int]] = defaultdict(lambda: {"ai": 0, "fallback": 0})
    signals: Counter[str] = Counter()
    for d in latest_rows:
        for f in d.response_json.get("agent_findings", []):
            per_agent[f["agent"]]["ai" if f.get("ai_used") else "fallback"] += 1
        for s in d.response_json.get("deception_signals", []):
            if not s.get("advisory"):
                signals[s["code"]] += 1
    ai = sum(v["ai"] for v in per_agent.values())
    fb = sum(v["fallback"] for v in per_agent.values())
    total_runs = ai + fb

    inj = db.scalars(select(AuditLog).where(AuditLog.event_type == "PROMPT_INJECTION_DETECTED")).all()

    demo = db.scalars(select(CustomerRequest).where(
        CustomerRequest.kind == "DEMO_CASE", CustomerRequest.demo_expected_decision.is_not(None),
        CustomerRequest.last_decision.is_not(None))).all()
    wrong = [r.id for r in demo if r.last_decision != r.demo_expected_decision]
    false_approvals = sum(1 for r in demo if r.last_decision == "APPROVE" and r.demo_expected_decision != "APPROVE")

    return StatsResponse(
        generated_at=utcnow().isoformat() + "Z",
        total_analyses=len(rows), cases_analyzed=len(latest_rows), decisions_by_type=by_type,
        risk_levels=risk_levels, average_risk_score=avg,
        human_review_required=sum(1 for d in latest_rows if d.human_review_required),
        injection_attempts_caught=len({a.case_id for a in inj}), injection_audit_events=len(inj),
        analysis_mode=mode_counts,
        agents=AgentModeStats(
            total_agent_runs=total_runs, ai_runs=ai, fallback_runs=fb,
            ai_percent=round(100 * ai / total_runs, 1) if total_runs else None, by_agent=dict(per_agent)),
        top_signals=dict(signals.most_common(8)),
        demo_accuracy=DemoAccuracy(
            cases_compared=len(demo), correct=len(demo) - len(wrong),
            accuracy_percent=round(100 * (len(demo) - len(wrong)) / len(demo), 1) if demo else None,
            false_approvals=false_approvals, wrong_cases=sorted(wrong)),
        note=("Counts use the latest decision of each case. demo_accuracy compares with the demo labels "
              "(demo_expected_decision) for reporting only; the decision engine never reads them."))
