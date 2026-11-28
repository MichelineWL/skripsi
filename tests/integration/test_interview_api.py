import pytest
from fastapi.testclient import TestClient

from app.core.dependencies import get_interview_service
from app.core.exceptions import BusinessRuleError
from app.main import app
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.organization import Organization
from app.services.interview_service import InterviewService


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


def test_start_does_not_call_ai(setup):
    view = setup["svc"].start(setup["content"].id)

    assert view["questions"] == []
    assert view["generated_by"] is None
    assert setup["questions"].calls == []


def test_generate_creates_three_questions_once(setup):
    svc, content = setup["svc"], setup["content"]
    svc.start(content.id)

    first = svc.generate_questions(content.id)
    again = svc.generate_questions(content.id)
    reopened = svc.start(content.id)

    assert first["generated_by"] == "model"
    assert [q["text"] for q in first["questions"]] == setup["questions"].questions
    assert [q["id"] for q in again["questions"]] == [q["id"] for q in first["questions"]]
    assert [q["id"] for q in reopened["questions"]] == [q["id"] for q in first["questions"]]
    assert len(setup["questions"].calls) == 1  # tidak memanggil model lagi
    assert setup["questions"].calls[0][2] == "Target peserta 400 orang."


def test_generate_failure_has_no_template_fallback(setup):
    setup["svc"]._question_generator = FakeQuestions(fail=True)

    with pytest.raises(BusinessRuleError, match="AI belum berhasil"):
        setup["svc"].generate_questions(setup["content"].id)
    assert setup["svc"].start(setup["content"].id)["questions"] == []


def test_regenerate_replaces_unanswered_questions_only(setup):
    svc, content = setup["svc"], setup["content"]
    first = svc.generate_questions(content.id)
    svc._question_generator = FakeQuestions(["Baru 1?", "Baru 2?", "Baru 3?"])

    second = svc.generate_questions(content.id, regenerate=True)
    assert [q["text"] for q in second["questions"]] == ["Baru 1?", "Baru 2?", "Baru 3?"]
    assert first["questions"][0]["text"] == "Kenapa target 400?"

    svc.complete(content.id, reviewer="A", answers={second["questions"][0]["id"]: "jawab"})
    with pytest.raises(BusinessRuleError, match="sudah dijawab"):
        svc.generate_questions(content.id, regenerate=True)


def test_complete_without_questions_still_approves(setup):
    out = setup["svc"].complete(setup["content"].id, reviewer="A", answers={})
    assert out["status"] == "ready" and out["answered"] == 0


def test_complete_saves_answers_approves_and_indexes_notes(setup):
    svc, content = setup["svc"], setup["content"]
    q = svc.generate_questions(content.id)["questions"]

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
    q = svc.generate_questions(content.id)["questions"]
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
        assert client.post(f"/reviews/{content_id}/interview").json()["questions"] == []
        view = client.post(f"/reviews/{content_id}/interview/questions").json()
        assert len(view["questions"]) == 3

        response = client.post(f"/reviews/{content_id}/complete", json={
            "reviewer": "Pemeriksa",
            "answers": [{"question_id": view["questions"][2]["id"], "answer": "Mulai publikasi H-60."}],
        })
        assert response.status_code == 200
        assert response.json()["answered"] == 1

        assert client.post("/reviews/999999/interview").status_code == 404
        # Sudah dijawab dan disimpan: tidak boleh dibuat ulang.
        locked = client.post(f"/reviews/{content_id}/interview/questions?regenerate=true")
        assert locked.status_code == 422 and "sudah dijawab" in locked.json()["detail"]
        assert client.post(f"/reviews/{content_id}/complete", json={"reviewer": "", "answers": []}).status_code == 422
    finally:
        app.dependency_overrides.clear()
