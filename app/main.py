from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.api.routes.organizations import router as organizations_router
from app.api.routes.periods import router as periods_router
from app.api.routes.divisions import router as divisions_router
from app.api.routes.programs import router as programs_router
from app.api.routes.documents import router as documents_router
from app.api.routes.document_versions import router as document_versions_router
from app.api.routes.extracted_contents import (
    router as extracted_contents_router,
)
from app.api.routes.retrieval import router as retrieval_router
from app.api.routes.reviews import router as reviews_router
from app.api.routes.checklist import router as checklist_router
from app.api.routes.answers import router as answers_router
from app.api.routes.library import router as library_router
from app.api.routes.uat import router as uat_router
from app.api.routes.folders import router as folders_router
from app.api.routes.titles import router as titles_router

@asynccontextmanager
async def lifespan(_app):
    yield
    # Lepaskan kunci folder Qdrant lokal saat server berhenti.
    from app.services.qdrant_service import close_shared_clients

    close_shared_clients()


app = FastAPI(
    lifespan=lifespan,
    title=settings.app_name,
    description="Research prototype for organizational knowledge continuity.",
    version="0.1.0",
    debug=settings.debug,
)

app.include_router(organizations_router)
app.include_router(periods_router)
app.include_router(divisions_router)
app.include_router(programs_router)
app.include_router(documents_router)
app.include_router(document_versions_router)
app.include_router(extracted_contents_router)
app.include_router(retrieval_router)
app.include_router(reviews_router)
app.include_router(checklist_router)
app.include_router(answers_router)
app.include_router(library_router)
app.include_router(uat_router)
app.include_router(folders_router)
app.include_router(titles_router)

@app.middleware("http")
async def revalidate_frontend_assets(request, call_next):
    # Browser selalu memeriksa ulang HTML/JS/CSS, supaya perubahan
    # tampilan langsung terpakai tanpa harus hard refresh.
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if content_type.startswith(("text/html", "text/javascript", "application/javascript", "text/css")):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/health")
def health_check():
    return {"status": "healthy"}


# Frontend statis dilayani di "/" setelah semua route API terdaftar,
# sehingga route API tetap didahulukan.
frontend_dir = Path(__file__).resolve().parent.parent / "frontend" / "static"

if frontend_dir.is_dir():
    app.mount(
        "/",
        StaticFiles(directory=frontend_dir, html=True),
        name="frontend",
    )
