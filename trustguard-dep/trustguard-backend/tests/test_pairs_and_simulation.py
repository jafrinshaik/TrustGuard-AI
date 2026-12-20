"""Paired exception scenarios: the same situation with and without a verified exception."""
from tests.conftest import ADMIN_HEADERS, table_counts


def _decision(client, case_id):
    return client.post("/api/analyze", json={"case_id": case_id}).json()["decision"]


def test_pair_recorded_vs_unrecorded_exception(client):
    assert _decision(client, "CASE-004") == "APPROVE"              # exception recorded + authorized
    assert _decision(client, "CASE-005") == "REQUEST_INFORMATION"  # same story, nothing on record


def test_simulation_turns_request_information_into_approve_without_touching_db(client):
    before = table_counts()
    r = client.post("/api/simulate", json={"case_id": "CASE-005", "manager_id": "MGR-001"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["baseline"]["decision"] == "REQUEST_INFORMATION"
    assert body["simulated"]["decision"] == "APPROVE" and body["decision_changed"] is True
    assert body["simulated"]["simulated"] is True and body["database_modified"] is False
    assert body["hypothetical_record"]["id"].startswith("SIM-")
    assert body["simulated"]["audit_id"].startswith("SIM-")
    assert table_counts() == before                                  # nothing written: no decision, audit or record
    assert _decision(client, "CASE-005") == "REQUEST_INFORMATION"    # real data unchanged


def test_expired_vs_renewed_exception_pair(client):
    assert _decision(client, "CASE-006") == "REJECT"
    sim = client.post("/api/simulate", json={"case_id": "CASE-006", "manager_id": "MGR-002", "exception_type": "REFUND_WINDOW"}).json()
    assert sim["baseline"]["decision"] == "REJECT" and sim["simulated"]["decision"] == "APPROVE"


def test_simulation_with_unauthorized_manager_does_not_approve(client):
    sim = client.post("/api/simulate", json={"case_id": "CASE-005", "manager_id": "MGR-003"}).json()
    assert sim["simulated"]["decision"] == "ESCALATE"                # team lead cannot approve => records conflict
    sim2 = client.post("/api/simulate", json={"case_id": "CASE-005", "manager_id": "MGR-001", "approved_amount": 50}).json()
    assert sim2["simulated"]["decision"] != "APPROVE"                # amount not covered


def test_simulation_errors(client):
    assert client.post("/api/simulate", json={"case_id": "CASE-999"}).status_code == 404
    assert client.post("/api/simulate", json={"case_id": "CASE-005", "manager_id": "MGR-999"}).status_code == 404
    assert client.post("/api/simulate", json={"case_id": "CASE-008"}).status_code == 422   # no identifiable transaction
    assert client.post("/api/simulate", json={"case_id": "CASE-005", "verified": True}).status_code == 422


def test_real_admin_record_flips_the_same_case(client):
    assert _decision(client, "CASE-005") == "REQUEST_INFORMATION"
    r = client.post("/api/admin/records", headers=ADMIN_HEADERS, json={
        "record_type": "exception_approval",
        "data": {"customer_id": "CUST-1005", "transaction_id": "TXN-5005", "manager_id": "MGR-001",
                 "exception_type": "ANY_REFUND_POLICY", "approved_amount": 318.0, "reason": "Defective unit",
                 "expires_at": "2099-01-01T00:00:00Z"}})
    assert r.status_code == 201, r.text
    assert r.json()["record"]["verified"] is True and r.json()["id"].startswith("EXC-")
    assert _decision(client, "CASE-005") == "APPROVE"
