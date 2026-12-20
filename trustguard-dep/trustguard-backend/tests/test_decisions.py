import pytest

from data.seed_data import CASES

CASE_PARAMS = [pytest.param(f"CASE-{c[0]:03d}", c[5], id=f"CASE-{c[0]:03d}-{c[2]}") for c in CASES]


@pytest.mark.parametrize("case_id,expected", CASE_PARAMS)
def test_every_seeded_case_gets_expected_decision(client, case_id, expected):
    r = client.post("/api/analyze", json={"case_id": case_id})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["decision"] == expected
    assert body["case_id"] == case_id and body["audit_id"].startswith("AUD-") and body["timestamp"].endswith("Z")
    assert 0 <= body["risk_score"] <= 100 and body["risk_factors"] is not None
    for key in ("extracted_claims", "claim_verification", "evidence_ids", "contradictions", "missing_information",
                "agent_findings", "timeline", "explanation", "human_review_required", "decision_reasons"):
        assert key in body
    assert len(body["agent_findings"]) == 4 and body["explanation"]


def test_all_four_decisions_are_reachable(client):
    seen = {client.post("/api/analyze", json={"case_id": f"CASE-{c[0]:03d}"}).json()["decision"] for c in CASES}
    assert seen == {"APPROVE", "REJECT", "REQUEST_INFORMATION", "ESCALATE"}


def test_fallback_is_clearly_labelled_and_never_pretends_ai_ran(client):
    body = client.post("/api/analyze", json={"case_id": "CASE-001"}).json()
    assert body["analysis_mode"] == "FULL_RULE_BASED_FALLBACK"
    assert "NOT available" in body["notice"]
    for f in body["agent_findings"]:
        assert f["execution_mode"] == "RULE_BASED_FALLBACK" and f["ai_used"] is False and f["model"] is None
        assert "RULE-BASED FALLBACK" in f["summary"] and f["fallback_reason"]
    assert [t["component"] for t in body["timeline"]][:2] == ["INTAKE_AND_SANITIZATION", "CLAIM_EXTRACTION_AGENT"]


@pytest.mark.parametrize("case_id", ["CASE-005", "CASE-008", "CASE-010"])
def test_missing_evidence_is_not_an_automatic_rejection(client, case_id):
    body = client.post("/api/analyze", json={"case_id": case_id}).json()
    assert body["decision"] == "REQUEST_INFORMATION"
    assert body["missing_information"] and body["missing_information"][0]["ask_customer"]


@pytest.mark.parametrize("case_id", ["CASE-012", "CASE-013", "CASE-014"])
def test_conflicting_trusted_records_escalate(client, case_id):
    body = client.post("/api/analyze", json={"case_id": case_id}).json()
    assert body["decision"] == "ESCALATE" and body["human_review_required"] is True
    assert any(c["source"] == "TRUSTED_RECORDS_CONFLICT" for c in body["contradictions"])


def test_false_approval_claims_are_contradicted_with_evidence_ids(client):
    b2 = client.post("/api/analyze", json={"case_id": "CASE-002"}).json()
    assert b2["decision"] == "REJECT" and "EXC-3002" in b2["evidence_ids"]
    assert any(s["code"] == "UNSUPPORTED_AUTHORIZATION_CLAIM" for s in b2["deception_signals"])
    b3 = client.post("/api/analyze", json={"case_id": "CASE-003"}).json()
    auth = [c for c in b3["claim_verification"] if c["claim_type"] == "AUTHORIZATION"][0]
    assert auth["verdict"] == "CONTRADICTED" and "MGR-003" in auth["evidence_ids"]


def test_approved_exception_is_checked_against_authorization(client):
    ok = client.post("/api/analyze", json={"case_id": "CASE-004"}).json()
    auth = [c for c in ok["claim_verification"] if c["claim_type"] == "AUTHORIZATION"][0]
    assert ok["decision"] == "APPROVE" and auth["verdict"] == "VERIFIED"
    assert {"EXC-3001", "MGR-001"} <= set(auth["evidence_ids"])
    expired = client.post("/api/analyze", json={"case_id": "CASE-006"}).json()
    auth = [c for c in expired["claim_verification"] if c["claim_type"] == "AUTHORIZATION"][0]
    assert expired["decision"] == "REJECT" and "EXCEPTION_EXPIRED" in auth["reason_codes"]


def test_policy_misquote_and_amount_mismatch_detected(client):
    b7 = client.post("/api/analyze", json={"case_id": "CASE-007"}).json()
    assert any(c["verdict"] == "CONTRADICTED" and c["claim_type"] == "POLICY" for c in b7["claim_verification"])
    b11 = client.post("/api/analyze", json={"case_id": "CASE-011"}).json()
    codes = {s["code"] for s in b11["deception_signals"]}
    assert {"AMOUNT_MISMATCH", "DATE_MISMATCH"} <= codes


def test_repeated_requests_escalate(client):
    body = client.post("/api/analyze", json={"case_id": "CASE-015"}).json()
    codes = {s["code"] for s in body["deception_signals"]}
    assert body["decision"] == "ESCALATE" and {"REPEATED_REQUESTS", "SHIFTING_AUTHORIZER_STORY"} <= codes


def test_human_review_and_risk_explainability(client):
    body = client.post("/api/analyze", json={"case_id": "CASE-015"}).json()
    assert body["human_review_required"] is True
    assert sum(f["points"] for f in body["risk_factors"]) >= body["risk_score"] - 100  # sanity
    assert body["risk_score"] == max(0, min(100, sum(f["points"] for f in body["risk_factors"])))
    assert "not proof of dishonesty" in body["disclaimer"]


def test_ad_hoc_message_with_product_and_date_mismatch_requests_clarification(client):
    body = client.post("/api/analyze", json={
        "customer_id": "CUST-1004",
        "message": "Hi, I'd like a refund for the headphones I purchased 10 days ago. They stopped working.",
    }).json()
    assert body["decision"] == "REQUEST_INFORMATION"
    assert body["claim_verification"]
    missing = next(m for m in body["missing_information"] if m["code"] == "TRANSACTION_DETAILS_MISMATCH")
    assert "Espresso machine" not in missing["ask_customer"]
    assert "TXN-5004" not in missing["ask_customer"]
    assert "product name" in missing["ask_customer"].lower()
    assert "Espresso machine" in " ".join(r["description"] for r in body["decision_reasons"])
    assert "TXN-5004" in body["evidence_ids"]
