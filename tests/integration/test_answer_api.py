from fastapi.testclient import TestClient

from app.core.dependencies import get_answer_service
from app.core.exceptions import BusinessRuleError
from app.main import app
from app.services.answer_service import AnswerService
from tests.unit.test_answer_service import FakeGenerator, FakeRetrieval, result


def client_with(svc):
    app.dependency_overrides[get_answer_service] = lambda: svc
    return TestClient(app)


def teardown_function():
    app.dependency_overrides.clear()


def test_answer_endpoint_returns_citations():
    gen = FakeGenerator({"status": "answered", "answer": "Venue.", "citations": [1]})
    client = client_with(AnswerService(FakeRetrieval([result()]), generator=gen, log_path=None))

    response = client.post("/answers/", json={"question": " Apa tugas Logistik? ", "organization_id": 1})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["question"] == "Apa tugas Logistik?"
    assert body["status"] == "answered"
    assert body["citations"][0]["document_title"] == "D01 Struktur"
    assert body["retrieved"][0]["excerpt"] == "Logistik mengurus venue."


def test_answer_endpoint_validates_input():
    client = client_with(AnswerService(FakeRetrieval([]), generator=None, log_path=None))

    assert client.post("/answers/", json={"question": "  ", "organization_id": 1}).status_code == 422
    assert client.post("/answers/", json={"question": "x", "organization_id": 0}).status_code == 422


def test_answer_endpoint_maps_business_errors_to_400():
    class Broken:
        def answer(self, **kwargs):
            raise BusinessRuleError("Gagal menghubungi model AI.")

    client = client_with(Broken())

    response = client.post("/answers/", json={"question": "x", "organization_id": 1})

    assert response.status_code == 400
    assert response.json()["detail"] == "Gagal menghubungi model AI."
