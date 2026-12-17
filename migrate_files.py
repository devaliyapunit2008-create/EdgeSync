"""Idempotent migration from the original PostgreSQL schema."""
from sqlalchemy import text

from database import Base, engine


def migrate():
    with engine.begin() as db:
        if engine.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(81915421)"))
        Base.metadata.create_all(db)
        if engine.dialect.name != "postgresql":
            return
        for definition in (
            "group_id INTEGER REFERENCES groups(id)",
            "uploaded_by INTEGER REFERENCES users(id)",
            "storage_key VARCHAR(32)",
            "sha256 VARCHAR(64)",
            "folder_id INTEGER REFERENCES folders(id)",
            "deleted_at TIMESTAMP WITH TIME ZONE",
        ):
            db.execute(text(f"ALTER TABLE file_metadata ADD COLUMN IF NOT EXISTS {definition}"))
        for definition in ("token_hash VARCHAR(64)", "expires_at TIMESTAMP WITH TIME ZONE"):
            db.execute(text(f"ALTER TABLE group_invitations ADD COLUMN IF NOT EXISTS {definition}"))
        db.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_edgesync_storage_key ON file_metadata (storage_key)"))
        db.execute(text("CREATE INDEX IF NOT EXISTS ix_edgesync_file_scope ON file_metadata (group_id, uploaded_by)"))


if __name__ == "__main__":
    migrate()
    print("EdgeSync database schema is ready.")
