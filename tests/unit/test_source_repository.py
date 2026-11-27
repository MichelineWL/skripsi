from app.models.division import Division
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.organization import Organization
from app.models.period import Period
from app.models.program import Program
from app.repositories.source_repository import SourceRepository


def add(db_session, item):
    db_session.add(item)
    db_session.flush()
    return item


def create_context(db_session):
    organization = add(db_session, Organization(name="Org"))
    period = add(
        db_session,
        Period(organization_id=organization.id, name="2026"),
    )
    division = add(
        db_session,
        Division(
            organization_id=organization.id,
            period_id=period.id,
            name="Finance",
        ),
    )
    program = add(
        db_session,
        Program(
            organization_id=organization.id,
            period_id=period.id,
            division_id=division.id,
            name="Main Event",
            status="active",
        ),
    )

    return organization, period, division, program


def add_version(db_session, document_id, number):
    return add(
        db_session,
        DocumentVersion(
            document_id=document_id,
            version_number=number,
            file_path=f"v{number}.pdf",
            file_hash=f"hash-{document_id}-{number}",
        ),
    )


def test_returns_document_and_context_metadata(db_session):
    organization, period, division, program = create_context(
        db_session
    )
    document = add(
        db_session,
        Document(
            organization_id=organization.id,
            period_id=period.id,
            division_id=division.id,
            program_id=program.id,
            title="SOP Keuangan",
            document_type="sop",
        ),
    )
    version = add_version(db_session, document.id, 1)
    db_session.commit()

    sources = SourceRepository(db_session).get_by_version_ids(
        [version.id]
    )

    assert sources[version.id] == {
        "organization_id": organization.id,
        "document_id": document.id,
        "document_title": "SOP Keuangan",
        "document_type": "sop",
        "version_number": 1,
        "is_latest_version": True,
        "period_id": period.id,
        "period_name": "2026",
        "division_id": division.id,
        "division_name": "Finance",
        "program_id": program.id,
        "program_name": "Main Event",
    }


def test_marks_only_highest_version_as_latest(db_session):
    organization, *_ = create_context(db_session)
    document = add(
        db_session,
        Document(
            organization_id=organization.id,
            title="RAB",
            document_type="budget",
        ),
    )
    old = add_version(db_session, document.id, 1)
    new = add_version(db_session, document.id, 2)
    db_session.commit()

    sources = SourceRepository(db_session).get_by_version_ids(
        [old.id, new.id]
    )

    assert sources[old.id]["is_latest_version"] is False
    assert sources[new.id]["is_latest_version"] is True


def test_document_without_context_returns_none_fields(db_session):
    organization, *_ = create_context(db_session)
    document = add(
        db_session,
        Document(
            organization_id=organization.id,
            title="Catatan",
            document_type="notes",
        ),
    )
    version = add_version(db_session, document.id, 1)
    db_session.commit()

    source = SourceRepository(db_session).get_by_version_ids(
        [version.id]
    )[version.id]

    assert source["period_name"] is None
    assert source["division_name"] is None
    assert source["program_name"] is None


def test_unknown_and_none_ids_are_ignored(db_session):
    repository = SourceRepository(db_session)

    assert repository.get_by_version_ids([]) == {}
    assert repository.get_by_version_ids([None]) == {}
    assert repository.get_by_version_ids([12345]) == {}


def build_catalog(db_session):
    organization, period, division, program = create_context(db_session)
    other_org, other_period, *_ = create_context(db_session)

    in_context = add(
        db_session,
        Document(
            organization_id=organization.id,
            period_id=period.id,
            division_id=division.id,
            program_id=program.id,
            title="SOP",
            document_type="sop",
        ),
    )
    no_context = add(
        db_session,
        Document(
            organization_id=organization.id,
            title="Catatan",
            document_type="notes",
        ),
    )
    foreign = add(
        db_session,
        Document(
            organization_id=other_org.id,
            period_id=other_period.id,
            title="Lain",
            document_type="sop",
        ),
    )

    v_old = add_version(db_session, in_context.id, 1)
    v_new = add_version(db_session, in_context.id, 2)
    v_note = add_version(db_session, no_context.id, 1)
    v_foreign = add_version(db_session, foreign.id, 1)
    db_session.commit()

    return {
        "organization": organization,
        "period": period,
        "division": division,
        "program": program,
        "other_period": other_period,
        "versions": (v_old, v_new, v_note, v_foreign),
    }


def test_version_ids_without_filters_cover_whole_organization(db_session):
    catalog = build_catalog(db_session)
    v_old, v_new, v_note, _ = catalog["versions"]

    ids = SourceRepository(db_session).get_version_ids(
        organization_id=catalog["organization"].id,
    )

    assert ids == [v_old.id, v_new.id, v_note.id]


def test_version_ids_filtered_by_context_exclude_unlabeled_documents(
    db_session,
):
    catalog = build_catalog(db_session)
    v_old, v_new, *_ = catalog["versions"]
    repository = SourceRepository(db_session)

    for key in ("period", "division", "program"):
        ids = repository.get_version_ids(
            organization_id=catalog["organization"].id,
            **{f"{key}_id": catalog[key].id},
        )

        assert ids == [v_old.id, v_new.id]


def test_version_ids_latest_only(db_session):
    catalog = build_catalog(db_session)
    _, v_new, v_note, _ = catalog["versions"]

    ids = SourceRepository(db_session).get_version_ids(
        organization_id=catalog["organization"].id,
        latest_versions_only=True,
    )

    assert ids == [v_new.id, v_note.id]


def test_find_invalid_context(db_session):
    catalog = build_catalog(db_session)
    repository = SourceRepository(db_session)
    organization_id = catalog["organization"].id

    assert repository.find_invalid_context(
        organization_id,
        period_id=catalog["period"].id,
        division_id=catalog["division"].id,
        program_id=catalog["program"].id,
    ) == []

    assert repository.find_invalid_context(
        organization_id,
        period_id=catalog["other_period"].id,
        program_id=9999,
    ) == ["period_id", "program_id"]
