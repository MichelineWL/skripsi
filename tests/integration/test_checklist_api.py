import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.dependencies import get_checklist_service
from app.main import app
from app.models.chunk import Chunk
from app.models.division import Division
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.organization import Organization
from app.models.period import Period
from app.models.program import Program
from app.services.checklist_service import ChecklistService


@pytest.fixture
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_checklist_service] = lambda: ChecklistService(
        db_session, required_types=["proposal", "SOP"]
    )
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def make_org(db, name="Org", program_names=("Compfest",), period_name="2026"):
    org = Organization(name=name)
    db.add(org)
    db.flush()
    period = Period(organization_id=org.id, name=period_name)
    db.add(period)
    db.flush()
    division = Division(organization_id=org.id, period_id=period.id, name="Finance")
    db.add(division)
    db.flush()
    programs = []
    for program_name in program_names:
        program = Program(
            organization_id=org.id, period_id=period.id, division_id=division.id,
            name=program_name, status="planned",
        )
        db.add(program)
        programs.append(program)
    db.commit()
    return org, period, division, programs


def make_doc(db, org, document_type, program=None, review_status=None, indexed=False, title="Dok"):
    document = Document(
        organization_id=org.id,
        program_id=program.id if program else None,
        period_id=program.period_id if program else None,
        division_id=program.division_id if program else None,
        title=title,
        document_type=document_type,
    )
    db.add(document)
    db.flush()
    if review_status:
        version = DocumentVersion(
            document_id=document.id, version_number=1, file_path="x", file_hash=f"h{document.id}",
            processing_status="completed",
        )
        db.add(version)
        db.flush()
        content = ExtractedContent(
            document_version_id=version.id, extraction_method="utf-8", content="isi",
            extraction_status="completed", review_status=review_status,
        )
        db.add(content)
        db.flush()
        if indexed:
            db.add(Chunk(
                extracted_content_id=content.id, document_version_id=version.id,
                chunk_index=0, content="isi", locator="x",
            ))
    db.commit()
    return document


def cell(body, program_id, document_type):
    program = next(p for p in body["programs"] if p["program_id"] == program_id)
    return next(i for i in program["items"] if i["document_type"] == document_type)


def get(client, org, **params):
    response = client.get("/checklist/", params={"organization_id": org.id, **params})
    assert response.status_code == 200, response.text
    return response.json()


def test_empty_program_is_missing_for_every_required_type(client, db_session):
    org, _, _, (program,) = make_org(db_session)

    body = get(client, org)

    assert [t["document_type"] for t in body["required_types"]] == ["proposal", "sop"]
    assert cell(body, program.id, "proposal")["status"] == "missing"
    assert cell(body, program.id, "sop")["status"] == "missing"
    assert body["summary"]["missing"] == 2


def test_approved_document_is_found_and_type_match_ignores_case(client, db_session):
    org, _, _, (program,) = make_org(db_session)
    make_doc(db_session, org, " SOP ", program, review_status="approved", indexed=True, title="SOP Finance")

    item = cell(get(client, org), program.id, "sop")

    assert item["status"] == "found"
    assert item["documents"] == [
        {"document_id": 1, "title": "SOP Finance", "approved": True, "indexed": True, "has_file": True}
    ]


@pytest.mark.parametrize("review_status", [None, "needs_review", "rejected"])
def test_unapproved_document_needs_review(client, db_session, review_status):
    org, _, _, (program,) = make_org(db_session)
    make_doc(db_session, org, "proposal", program, review_status=review_status)

    assert cell(get(client, org), program.id, "proposal")["status"] == "needs_review"


def test_document_without_file_is_flagged(client, db_session):
    org, _, _, (program,) = make_org(db_session)
    make_doc(db_session, org, "proposal", program)

    item = cell(get(client, org), program.id, "proposal")

    assert item["status"] == "needs_review"
    assert item["documents"][0]["has_file"] is False


def test_one_approved_version_is_enough(client, db_session):
    org, _, _, (program,) = make_org(db_session)
    make_doc(db_session, org, "proposal", program, review_status="rejected")
    make_doc(db_session, org, "proposal", program, review_status="approved")

    assert cell(get(client, org), program.id, "proposal")["status"] == "found"


def test_documents_of_other_programs_and_orgs_do_not_count(client, db_session):
    org, _, _, (program_a, program_b) = make_org(db_session, program_names=("A", "B"))
    other_org, _, _, (other_program,) = make_org(db_session, name="Lain", program_names=("A",))
    make_doc(db_session, org, "proposal", program_b, review_status="approved")
    make_doc(db_session, other_org, "proposal", other_program, review_status="approved")

    body = get(client, org)

    assert cell(body, program_a.id, "proposal")["status"] == "missing"
    assert cell(body, program_b.id, "proposal")["status"] == "found"
    assert {p["program_id"] for p in body["programs"]} == {program_a.id, program_b.id}


def test_unlabeled_required_documents_are_listed_as_candidates(client, db_session):
    org, _, _, (program,) = make_org(db_session)
    make_doc(db_session, org, "proposal", None, title="Proposal tanpa label")
    make_doc(db_session, org, "notulensi", None, title="Bukan jenis wajib")

    body = get(client, org)

    assert [d["title"] for d in body["unlabeled_documents"]] == ["Proposal tanpa label"]
    assert cell(body, program.id, "proposal")["status"] == "missing"


def test_context_filter_limits_programs(client, db_session):
    org, period, _, (program_a, program_b) = make_org(db_session, program_names=("A", "B"))

    body = get(client, org, program_id=program_b.id)

    assert [p["program_id"] for p in body["programs"]] == [program_b.id]


def test_filter_from_other_org_is_rejected(client, db_session):
    org, _, _, _ = make_org(db_session)
    _, other_period, _, _ = make_org(db_session, name="Lain")

    response = client.get("/checklist/", params={"organization_id": org.id, "period_id": other_period.id})

    assert response.status_code == 422


def test_exclusion_marks_not_applicable_and_can_be_removed(client, db_session):
    org, _, _, (program,) = make_org(db_session)

    created = client.post("/checklist/exclusions", json={
        "organization_id": org.id, "program_id": program.id, "document_type": "SOP",
        "reason": "Program kecil, cukup proposal", "excluded_by": "Rina",
    })
    assert created.status_code == 201
    item = cell(get(client, org), program.id, "sop")
    assert item["status"] == "excluded"
    assert item["exclusion"]["reason"] == "Program kecil, cukup proposal"

    removed = client.delete(f"/checklist/exclusions/{created.json()['id']}", params={"organization_id": org.id})
    assert removed.status_code == 204
    assert cell(get(client, org), program.id, "sop")["status"] == "missing"


def test_existing_document_wins_over_exclusion(client, db_session):
    org, _, _, (program,) = make_org(db_session)
    client.post("/checklist/exclusions", json={
        "organization_id": org.id, "program_id": program.id, "document_type": "sop",
        "reason": "x", "excluded_by": "Rina",
    })
    make_doc(db_session, org, "sop", program, review_status="approved")

    item = cell(get(client, org), program.id, "sop")

    assert item["status"] == "found"
    assert item["exclusion"] is not None


def test_duplicate_exclusion_returns_409(client, db_session):
    org, _, _, (program,) = make_org(db_session)
    payload = {"organization_id": org.id, "program_id": program.id, "document_type": "sop",
               "reason": "x", "excluded_by": "Rina"}

    client.post("/checklist/exclusions", json=payload)

    assert client.post("/checklist/exclusions", json=payload).status_code == 409


def test_exclusion_for_non_required_type_is_rejected(client, db_session):
    org, _, _, (program,) = make_org(db_session)

    response = client.post("/checklist/exclusions", json={
        "organization_id": org.id, "program_id": program.id, "document_type": "lpj",
        "reason": "x", "excluded_by": "Rina",
    })

    assert response.status_code == 422


def test_exclusion_cannot_touch_other_org(client, db_session):
    org, _, _, _ = make_org(db_session)
    _, _, _, (other_program,) = make_org(db_session, name="Lain")

    response = client.post("/checklist/exclusions", json={
        "organization_id": org.id, "program_id": other_program.id, "document_type": "sop",
        "reason": "x", "excluded_by": "Rina",
    })

    assert response.status_code == 404


def test_blank_reason_is_rejected(client, db_session):
    org, _, _, (program,) = make_org(db_session)

    response = client.post("/checklist/exclusions", json={
        "organization_id": org.id, "program_id": program.id, "document_type": "sop",
        "reason": "   ", "excluded_by": "Rina",
    })

    assert response.status_code == 422
