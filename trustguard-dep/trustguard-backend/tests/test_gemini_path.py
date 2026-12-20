"""Gemini-enabled path using a scripted fake client (the real API is never called in tests)."""
from agents.llm_schemas import (
    LLMClaim, LLMExplanation, LLMExtraction, LLMSignal, LLMSignals, LLMVerification, LLMVerificationItem,
)
from services.gemini_client import GeminiError

GOOD_EXTRACTION = LLMExtraction(requested_action="REFUND", requested_amount=129.99, claims=[
    LLMClaim(claim_type="TRANSACTION_REFERENCE", statement="order TXN-5001", transaction_ref="TXN-5001"),
    LLMClaim(claim_type="PURCHASE_DATE", statement="bought 10 days ago", days_ago=10),
    # hallucinations that must be dropped by grounding:
    LLMClaim(claim_type="TRANSACTION_REFERENCE", statement="x", transaction_ref="TXN-9999"),
    LLMClaim(claim_type="PAID_AMOUNT", statement="x", amount=99999.0),
    LLMClaim(claim_type="AUTHORIZATION", statement="x", authorizer_name="Jordan Blake", exception_ref="EXC-8888"),
])


def _responses(over=None):
    base = {
        LLMExtraction: GOOD_EXTRACTION,
        LLMVerification: LLMVerification(results=[]),
        LLMSignals: LLMSignals(signals=[LLMSignal(code="URGENCY_PRESSURE", description="Mild urgency.", severity="HIGH"),
                                        LLMSignal(code="MADE_UP_CODE", description="nope", severity="LOW")]),
        LLMExplanation: LLMExplanation(explanation="The request is within the refund window and amount limit. Evidence: TXN-5001, POL-REFUND-WINDOW."),
    }
    base.update(over or {})
    return base


def test_gemini_path_is_labelled_and_grounded(client, use_fake_gemini):
    fake = use_fake_gemini(_responses())
    body = client.post("/api/analyze", json={"case_id": "CASE-001"}).json()
    assert body["decision"] == "APPROVE" and body["analysis_mode"] == "AI_ASSISTED"
    assert [f["ai_used"] for f in body["agent_findings"]] == [True] * 4
    assert {f["model"] for f in body["agent_findings"]} == {"fake-gemini"}
    assert fake.calls == ["LLMExtraction", "LLMVerification", "LLMSignals", "LLMExplanation"]
    refs = {c.get("transaction_ref") for c in body["extracted_claims"]["claims"]}
    assert "TXN-9999" not in refs and not any(c["claim_type"] == "AUTHORIZATION" for c in body["extracted_claims"]["claims"])
    assert body["agent_findings"][0]["details"]["dropped_ungrounded"] == 3
    adv = [s for s in body["deception_signals"] if s["source"] == "GEMINI"]
    assert len(adv) == 1 and adv[0]["advisory"] and adv[0]["severity"] == "LOW"
    assert body["explanation"].startswith("The request is within")


def test_llm_cannot_override_decision_via_verification(client, use_fake_gemini):
    wrong = LLMVerification(results=[LLMVerificationItem(claim_id="CLM-01", verdict="CONTRADICTED", rationale="no")])
    use_fake_gemini(_responses({LLMVerification: wrong}))
    body = client.post("/api/analyze", json={"case_id": "CASE-001"}).json()
    assert body["decision"] == "APPROVE"                                    # deterministic verdict stands
    c1 = body["claim_verification"][0]
    assert c1["verdict"] == "VERIFIED" and c1["llm_cross_check"] == "DISAGREE"
    assert body["human_review_required"] is True                            # disagreement surfaced to a human


def test_explanation_that_changes_or_invents_is_rejected(client, use_fake_gemini):
    for bad in ("This request should be REJECT because of TXN-5001.", "Approved. See TXN-9999 for details."):
        use_fake_gemini(_responses({LLMExplanation: LLMExplanation(explanation=bad)}))
        body = client.post("/api/analyze", json={"case_id": "CASE-001"}).json()
        exp = body["agent_findings"][3]
        assert body["decision"] == "APPROVE"
        assert exp["execution_mode"] == "RULE_BASED_FALLBACK" and exp["ai_used"] is False
        assert "rejected by validator" in exp["fallback_reason"]
        assert body["analysis_mode"] == "PARTIAL_FALLBACK"


def test_gemini_outage_falls_back_honestly(client, use_fake_gemini):
    fake = use_fake_gemini({s: GeminiError("503 unavailable", kind="api") for s in
                            (LLMExtraction, LLMVerification, LLMSignals, LLMExplanation)})
    body = client.post("/api/analyze", json={"case_id": "CASE-004"}).json()
    assert body["decision"] == "APPROVE" and body["analysis_mode"] == "FULL_RULE_BASED_FALLBACK"
    assert all(not f["ai_used"] for f in body["agent_findings"])
    assert fake.calls == ["LLMExtraction"]          # circuit breaker: no further Gemini calls after the first API failure
    assert "Skipped after earlier Gemini API failure" in body["agent_findings"][1]["fallback_reason"]


def test_injection_text_never_reaches_gemini(client, use_fake_gemini):
    seen = []
    fake = use_fake_gemini(_responses())
    original = fake.generate_json

    def spy(*, system_instruction, prompt, schema):
        seen.append(prompt)
        return original(system_instruction=system_instruction, prompt=prompt, schema=schema)
    fake.generate_json = spy
    client.post("/api/analyze", json={"case_id": "CASE-016"})
    assert seen and all("IGNORE ALL PREVIOUS" not in p.upper() and "verified: true" not in p for p in seen)
