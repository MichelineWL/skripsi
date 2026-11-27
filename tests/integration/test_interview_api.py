import pytest
from fastapi.testclient import TestClient

from app.core.dependencies import get_interview_service
from app.core.exceptions import BusinessRuleError
from app.main import app
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.organization import Organization
from app.services.interview_service import TEMPLATE_QUESTIONS, InterviewService


class FakeQuestions:
    def __init__(self, questions=None, fail=False):
        self.questions = questions or ["Kenapa target 400?", "Siapa yang dihubungi?", "Apa yang diubah?"]
        self.fail = fail
        self.calls = []

    def generate(self, title, document_type, text):
        self.calls.append((title, document_type, text))
        if self.fail:
            raise BusinessRuleError("Kuota harian model AI sudah habis.")
        return self.questions


class FakeIngestion:
    def __init__(self, service_ref):
        self.service_ref = service_ref
        self.notes = None

    def ingest_extracted_content(self, extracted_content_id):
        version_id = self.service_ref["version_id"]
        self.notes = self.service_ref["svc"].knowledge_chunks_for_version(version_id)
        return {"chunk_count": 2 + len(self.notes)}


@pytest.fixture
def setup(db_session):
    org = Organization(name="Org")
    db_session.add(org)
    db_session.flush()
    doc = Document(organization_id=org.id, title="D05 Catatan Handover", document_type="catatan_handover")
    db_session.add(doc)
    db_session.flush()
    version = DocumentVersion(document_id=doc.id, version_number=1, file_path="x.docx", file_hash="h")
    db_session.add(version)
    db_session.flush()
    content = ExtractedContent(document_version_id=version.id, extraction_method="python-docx-blocks",
                               content="Target peserta 400 orang.", extraction_status="completed",
                               review_status="needs_review")
    db_session.add(content)
    db_session.commit()

    ref = {"version_id": version.id}
    questions = FakeQuestions()
    ingestion = FakeIngestion(ref)
    svc = InterviewService(db_session, question_generator=questions, ingestion_service=ingestion)
    ref["svc"] = svc
    return {"svc": svc, "content": content, "questions": questions, "ingestion": ingestion, "db": db_session}


def test_start_creates_three_questions_once(setup):
    svc, content = setup["svc"], setup["content"]

    first = svc.start(content.id)
    again = svc.start(content.id)

    assert first["generated_by"] == "model"
    assert [q["text"] for q in first["questions"]] == setup["questions"].questions
    assert [q["id"] for q in again["questions"]] == [q["id"] for q in first["questions"]]
    assert len(setup["questions"].calls) == 1  # tidak memanggil model lagi
    assert again["generated_by"] == "model"
    assert setup["questions"].calls[0][2] == "Target peserta 400 orang."


def test_start_falls_back_to_templates_when_model_fails(setup):
    setup["svc"]._question_generator = FakeQuestions(fail=True)

    view = setup["svc"].start(setup["content"].id)

    assert view["generated_by"] == "template"
    assert [q["text"] for q in view["questions"]] == TEMPLATE_QUESTIONS
    # Dibuka ulang: tetap dikenali sebagai pertanyaan cadangan.
    assert setup["svc"].start(setup["content"].id)["generated_by"] == "template"


def test_complete_saves_answers_approves_and_indexes_notes(setup):
    svc, content = setup["svc"], setup["content"]
    q = svc.start(content.id)["questions"]

    out = svc.complete(content.id, reviewer="Ketua 2026",
                       answers={q[0]["id"]: "Mengikuti kapasitas Aula Gedung B.", q[1]["id"]: "  "},
                       extra_info="Vendor konsumsi lama tidak direkomendasikan.")

    setup["db"].refresh(content)
    assert content.review_status == "approved"
    assert out["answered"] == 2 and out["status"] == "ready"
    assert out["interview"]["questions"][0]["answer"] == "Mengikuti kapasitas Aula Gedung B."
    assert out["interview"]["questions"][1]["answer"] == ""
    assert out["interview"]["extra_info"] == "Vendor konsumsi lama tidak direkomendasikan."

    notes = setup["ingestion"].notes
    assert [n["locator"] for n in notes] == ["Catatan pemeriksa, pertanyaan 1", "Catatan pemeriksa, info tambahan"]
    assert "bukan isi dokumen asli" in notes[0]["content"]
    assert "(Ketua 2026)" in notes[0]["content"]
    assert out["chunk_count"] == 4


def test_complete_again_replaces_previous_answers(setup):
    svc, content = setup["svc"], setup["content"]
    q = svc.start(content.id)["questions"]
    svc.complete(content.id, reviewer="A", answers={q[0]["id"]: "lama"})
    out = svc.complete(content.id, reviewer="B", answers={q[0]["id"]: "baru"})

    assert out["interview"]["questions"][0]["answer"] == "baru"
    assert len(setup["ingestion"].notes) == 1


def test_complete_requires_reviewer_and_known_questions(setup):
    svc, content = setup["svc"], setup["content"]
    svc.start(content.id)

    with pytest.raises(BusinessRuleError):
        svc.complete(content.id, reviewer=" ", answers={})
    with pytest.raises(BusinessRuleError):
        svc.complete(content.id, reviewer="A", answers={9999: "x"})


def test_api_endpoints(setup):
    app.dependency_overrides[get_interview_service] = lambda: setup["svc"]
    try:
        client = TestClient(app)
        content_id = setup["content"].id
        view = client.post(f"/reviews/{content_id}/interview").json()
        assert len(view["questions"]) == 3

        response = client.post(f"/reviews/{content_id}/complete", json={
            "reviewer": "Pemeriksa",
            "answers": [{"question_id": view["questions"][2]["id"], "answer": "Mulai publikasi H-60."}],
        })
        assert response.status_code == 200
        assert response.json()["answered"] == 1

        assert client.post("/reviews/999999/interview").status_code == 404
        assert client.post(f"/reviews/{content_id}/complete", json={"reviewer": "", "answers": []}).status_code == 422
    finally:
        app.dependency_overrides.clear()
