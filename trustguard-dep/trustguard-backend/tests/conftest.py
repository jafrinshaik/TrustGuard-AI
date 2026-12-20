import os
import tempfile

# Environment MUST be set before the application modules are imported.
_TMP = tempfile.mkdtemp(prefix="trustguard-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["GEMINI_API_KEY"] = ""            # tests never call the real Gemini API
os.environ["ADMIN_API_KEY"] = "test-admin-key-0123456789"
os.environ["FRONTEND_URL"] = "http://localhost:3000"
os.environ["APP_ENV"] = "test"
os.environ["AUTO_SEED"] = "true"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from agents.llm_schemas import LLMExplanation, LLMExtraction, LLMSignals, LLMVerification  # noqa: E402
from data.seed_data import reset_and_seed  # noqa: E402
from services.gemini_client import GeminiError  # noqa: E402

ADMIN_HEADERS = {"Authorization": "Bearer test-admin-key-0123456789"}


@pytest.fixture()
def client():
    reset_and_seed(confirm=True)
    main.app.dependency_overrides.clear()
    with TestClient(main.app) as c:
        yield c
    main.app.dependency_overrides.clear()


@pytest.fixture()
def db():
    from database import SessionLocal
    with SessionLocal() as session:
        yield session


class FakeGemini:
    """Scripted stand-in for GeminiClient. Value may be a pydantic object or an Exception to raise."""
    available = True
    unavailable_reason = None
    model = "fake-gemini"

    def __init__(self, responses: dict):
        self.responses = responses
        self.calls: list[str] = []

    def generate_json(self, *, system_instruction, prompt, schema):
        self.calls.append(schema.__name__)
        value = self.responses.get(schema)
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise GeminiError("no scripted response", kind="invalid_output")
        return value


@pytest.fixture()
def use_fake_gemini(client):
    def _install(responses: dict) -> FakeGemini:
        fake = FakeGemini(responses)
        main.app.dependency_overrides[main.get_llm_client] = lambda: fake
        return fake
    return _install


def table_counts():
    from sqlalchemy import func, select
    from database import SessionLocal
    import models
    with SessionLocal() as s:
        return {m.__tablename__: s.scalar(select(func.count()).select_from(m))
                for m in (models.Customer, models.Transaction, models.Policy, models.ExceptionApproval,
                          models.ManagerAuthorization, models.CustomerRequest, models.Decision, models.AuditLog)}
