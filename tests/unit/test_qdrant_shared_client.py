import threading

from app.core.config import settings
from app.services import qdrant_service
from app.services.qdrant_service import QdrantService, close_shared_clients


def test_services_share_one_local_client_and_close_is_safe(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "qdrant_path", str(tmp_path / "q"))
    monkeypatch.setattr(settings, "qdrant_collection_name", "shared_test")
    monkeypatch.setattr(settings, "qdrant_vector_size", 3)
    try:
        first = QdrantService()
        second = QdrantService()  # dulu: "already accessed by another instance"
        assert first.client is second.client

        first.close()  # klien bersama tidak ikut ditutup
        point = second.upsert_chunk([0.1, 0.2, 0.3], {"organization_id": 1})
        assert point
    finally:
        close_shared_clients()
    assert qdrant_service._shared_clients == {}


def test_parallel_requests_do_not_fight_over_the_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "qdrant_path", str(tmp_path / "q2"))
    monkeypatch.setattr(settings, "qdrant_collection_name", "parallel_test")
    monkeypatch.setattr(settings, "qdrant_vector_size", 3)
    errors = []

    def work():
        try:
            service = QdrantService()
            service.upsert_chunk([0.3, 0.2, 0.1], {"organization_id": 1})
            service.close()
        except Exception as exc:  # pragma: no cover - dicatat untuk assert
            errors.append(exc)

    try:
        threads = [threading.Thread(target=work) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    finally:
        close_shared_clients()
    assert errors == []
