def test_health(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["database"]["seeded"] is True
    assert h["gemini"]["configured"] is False and h["gemini"]["mode"] == "RULE_BASED_FALLBACK_ONLY"


def test_cases_list_and_detail(client):
    cases = client.get("/api/cases").json()
    assert cases["total"] == 19 and len(cases["items"]) == 19
    assert all(c["kind"] != "PRIOR_REQUEST" for c in cases["items"])
    assert client.get("/api/cases", params={"scenario": "PROMPT_INJECTION"}).json()["total"] == 2
    d = client.get("/api/cases/CASE-004").json()
    assert d["customer"]["id"] == "CUST-1004" and d["exception_approvals"][0]["id"] == "EXC-3001"
    assert d["latest_decision"] is None and d["policies"] and d["manager_authorizations"]
    assert client.get("/api/cases/CASE-999").status_code == 404
    prior = client.get("/api/cases/CASE-015").json()["prior_requests"]
    assert len(prior) == 4


def test_decision_endpoint_and_history(client):
    assert client.get("/api/decisions/CASE-001").status_code == 404            # not analysed yet
    assert client.get("/api/decisions/CASE-999").status_code == 404
    first = client.post("/api/analyze", json={"case_id": "CASE-001"}).json()
    client.post("/api/analyze", json={"case_id": "CASE-001"})
    rec = client.get("/api/decisions/CASE-001").json()
    assert rec["latest"]["decision"] == "APPROVE" and len(rec["previous"]) == 1
    assert client.get("/api/cases/CASE-001").json()["latest_decision"]["decision"] == "APPROVE"
    client.post("/api/analyze", json={"case_id": "CASE-007"})
    h = client.get("/api/history").json()
    assert h["total"] == 3 and h["items"][0]["case_id"] == "CASE-007"
    assert any(i["audit_id"] == first["audit_id"] for i in h["items"])
    assert client.get("/api/history", params={"decision": "REJECT"}).json()["total"] == 1
    assert client.get("/api/history", params={"limit": 0}).status_code == 422


def test_adhoc_analysis_is_stored_and_uses_database_records(client):
    msg = "Hello, I want a refund of $129.99 for TXN-5001, I bought it 10 days ago."
    body = client.post("/api/analyze", json={"customer_id": "CUST-1001", "message": msg}).json()
    assert body["decision"] == "APPROVE" and body["case_id"].startswith("CASE-ADHOC-")
    assert client.get(f"/api/decisions/{body['case_id']}").status_code == 200
    # another customer's transaction => never approved, escalated for human review
    other = client.post("/api/analyze", json={"customer_id": "CUST-1002", "message": "Refund TXN-5001 please"}).json()
    assert other["decision"] == "ESCALATE"
    assert any(c["reason_codes"] == ["TRANSACTION_NOT_OWNED"] for c in other["claim_verification"])


def test_unidentifiable_request(client):
    body = client.post("/api/analyze", json={"customer_id": "CUST-1001", "message": "What are your opening hours?"}).json()
    assert body["decision"] == "REQUEST_INFORMATION"


def test_optional_transaction_id_is_verified_against_selected_customer(client):
    body = client.post("/api/analyze", json={
        "customer_id": "CUST-1004",
        "transaction_id": "TXN-5004",
        "message": "I want a refund for the headphones I purchased 10 days ago.",
    }).json()
    assert body["decision"] == "REQUEST_INFORMATION"
    assert "TXN-5004" in body["evidence_ids"]
    assert "TXN-5004" not in body["customer_message"]


def test_foreign_transaction_id_is_not_accepted(client):
    body = client.post("/api/analyze", json={
        "customer_id": "CUST-1004",
        "transaction_id": "TXN-5001",
        "message": "Please refund my purchase.",
    }).json()
    assert body["decision"] == "ESCALATE"
    assert any(r["code"] == "TRANSACTION_OWNERSHIP_MISMATCH" for r in body["decision_reasons"])


def test_reviewer_purchase_context_endpoint(client):
    response = client.get("/api/customers/CUST-1004/transactions")
    assert response.status_code == 200
    assert any(row["transaction_id"] == "TXN-5004" for row in response.json())
