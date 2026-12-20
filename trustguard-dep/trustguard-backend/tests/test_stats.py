from data.seed_data import CASES
from tests.conftest import table_counts
from tests.test_gemini_path import _responses


def _run_all(client):
    for c in CASES:
        assert client.post("/api/analyze", json={"case_id": f"CASE-{c[0]:03d}"}).status_code == 200


def test_stats_empty_database_has_no_division_errors(client):
    s = client.get("/api/stats").json()
    assert s["total_analyses"] == 0 and s["cases_analyzed"] == 0
    assert s["decisions_by_type"] == {"APPROVE": 0, "REJECT": 0, "REQUEST_INFORMATION": 0, "ESCALATE": 0}
    assert s["average_risk_score"] is None and s["demo_accuracy"]["accuracy_percent"] is None
    assert s["agents"]["ai_percent"] is None


def test_stats_after_all_demo_cases(client):
    _run_all(client)
    s = client.get("/api/stats").json()
    assert s["total_analyses"] == 19 and s["cases_analyzed"] == 19
    assert s["decisions_by_type"] == {"APPROVE": 4, "REJECT": 7, "REQUEST_INFORMATION": 3, "ESCALATE": 5}
    assert s["injection_attempts_caught"] == 2
    assert s["demo_accuracy"] == {"cases_compared": 19, "correct": 19, "accuracy_percent": 100.0,
                                  "false_approvals": 0, "wrong_cases": []}
    assert s["analysis_mode"]["FULL_RULE_BASED_FALLBACK"] == 19
    assert s["agents"]["ai_runs"] == 0 and s["agents"]["fallback_runs"] == 76 and s["agents"]["ai_percent"] == 0.0
    assert sum(s["risk_levels"].values()) == 19 and s["human_review_required"] >= 5
    assert s["top_signals"].get("PROMPT_INJECTION") == 2


def test_rerun_does_not_double_count_cases_but_counts_analyses(client):
    client.post("/api/analyze", json={"case_id": "CASE-001"})
    client.post("/api/analyze", json={"case_id": "CASE-001"})
    s = client.get("/api/stats").json()
    assert s["total_analyses"] == 2 and s["cases_analyzed"] == 1 and s["decisions_by_type"]["APPROVE"] == 1


def test_stats_counts_ai_runs_and_is_read_only(client, use_fake_gemini):
    use_fake_gemini(_responses())
    client.post("/api/analyze", json={"case_id": "CASE-001"})
    before = table_counts()
    s = client.get("/api/stats").json()
    assert table_counts() == before
    assert s["analysis_mode"]["AI_ASSISTED"] == 1 and s["agents"]["ai_runs"] == 4 and s["agents"]["ai_percent"] == 100.0


def test_simulation_does_not_change_stats(client):
    client.post("/api/simulate", json={"case_id": "CASE-005", "manager_id": "MGR-001"})
    assert client.get("/api/stats").json()["total_analyses"] == 0
