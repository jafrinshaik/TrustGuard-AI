import pytest

from data import seed_data
from data.seed_data import CASES, reset_and_seed, seed_if_empty
from database import SessionLocal
from tests.conftest import table_counts


def test_tables_created_and_seeded(client):
    counts = table_counts()
    assert counts["customers"] == 19
    assert counts["policies"] >= 4 and counts["manager_authorizations"] >= 5
    assert counts["exception_approvals"] == 7
    assert counts["customer_requests"] == len(CASES) + len(seed_data.PRIOR_REQUESTS)


def test_at_least_15_cases_covering_all_scenarios_and_decisions():
    assert len(CASES) >= 15
    tags = {c[2] for c in CASES}
    for required in ("VALID_REQUEST", "FALSE_APPROVAL_CLAIM", "GENUINE_EXCEPTION", "EXPIRED_REQUEST", "EXPIRED_EXCEPTION",
                     "MISSING_EVIDENCE", "CONFLICTING_RECORDS", "REPEATED_SUSPICIOUS", "PROMPT_INJECTION"):
        assert required in tags
    assert {c[5] for c in CASES} == {"APPROVE", "REJECT", "REQUEST_INFORMATION", "ESCALATE"}


def test_seed_is_idempotent(client):
    before = table_counts()
    with SessionLocal() as db:
        assert seed_if_empty(db) is False
    assert table_counts() == before


def test_restart_does_not_duplicate(client):
    import main
    from fastapi.testclient import TestClient
    before = table_counts()
    with TestClient(main.app):   # a second startup (lifespan) must not reseed
        pass
    assert table_counts() == before


def test_reset_requires_confirmation_and_reseeds(client):
    with pytest.raises(RuntimeError):
        reset_and_seed(confirm=False)
    client.post("/api/analyze", json={"case_id": "CASE-001"})
    assert table_counts()["decisions"] == 1
    reset_and_seed(confirm=True)
    after = table_counts()
    assert after["decisions"] == 0 and after["customers"] == 19


def test_reset_refused_in_production(client, monkeypatch):
    class Prod:
        is_production = True
    monkeypatch.setattr(seed_data, "get_settings", lambda: Prod())
    with pytest.raises(RuntimeError):
        reset_and_seed(confirm=True)
    assert seed_data.main(["--reset", "--yes"]) == 1


def test_referential_integrity(client, db):
    from models import ExceptionApproval, Transaction
    for exc in db.query(ExceptionApproval).all():
        assert db.get(Transaction, exc.transaction_id).customer_id == exc.customer_id


def test_dataset_is_really_used_by_analysis(client, db):
    """Changing a policy in the DB changes the outcome => analysis reads the seeded data, not constants."""
    from models import Policy
    assert client.post("/api/analyze", json={"case_id": "CASE-007"}).json()["decision"] == "REJECT"
    pol = db.get(Policy, "POL-REFUND-WINDOW")
    pol.params = {"days": 365}
    db.commit()
    assert client.post("/api/analyze", json={"case_id": "CASE-007"}).json()["decision"] == "APPROVE"
