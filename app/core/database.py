from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings, sqlalchemy_url


DATABASE_URL = sqlalchemy_url(settings.database_url)

if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
    )
else:
    # Postgres (Supabase). Server serverless membuka koneksi baru per
    # permintaan, jadi koneksi diperiksa dulu dan pool dibuat kecil.
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=3,
        pool_recycle=300,
        # Pooler Supabase (PgBouncer) tidak mendukung prepared statement.
        connect_args={"prepare_threshold": None},
    )

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()