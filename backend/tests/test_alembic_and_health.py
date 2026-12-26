from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from alembic import command
from app.core.config import get_settings
from app.db.models import Base, OutboxJob, SyncCursor
from app.db.session import configure_database, get_db, get_session_factory
from app.main import create_app


def test_alembic_upgrade_downgrade_parity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(backend_dir)

    db_file = tmp_path / "alembic_parity.db"
    db_url = f"sqlite:///{db_file}"

    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        actual_tables = set(inspector.get_table_names()) - {"alembic_version"}
        expected_tables = set(Base.metadata.tables.keys())
        assert actual_tables == expected_tables
        assert len(expected_tables) == 11

        for table_name, table in Base.metadata.tables.items():
            actual_cols = {col["name"] for col in inspector.get_columns(table_name)}
            expected_cols = {col.name for col in table.columns}
            assert actual_cols == expected_cols, f"Column mismatch on {table_name}"

            actual_indexes = {idx["name"] for idx in inspector.get_indexes(table_name)}
            expected_indexes = {idx.name for idx in table.indexes if idx.name}
            assert expected_indexes.issubset(actual_indexes), (
                f"Missing indexes on {table_name}: {expected_indexes - actual_indexes}"
            )
    finally:
        engine.dispose()

    command.downgrade(cfg, "base")
    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        remaining = set(inspector.get_table_names()) - {"alembic_version"}
        assert remaining == set()
    finally:
        engine.dispose()

    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        assert set(inspector.get_table_names()) - {"alembic_version"} == set(Base.metadata.tables.keys())
        outbox_indexes = {idx["name"] for idx in inspector.get_indexes("outbox_jobs")}
        assert "ix_outbox_status_available" in outbox_indexes
        assert "ix_outbox_jobs_dedupe_key" in outbox_indexes
        rl_indexes = {idx["name"] for idx in inspector.get_indexes("rate_limit_entries")}
        assert "ix_rate_limit_key_acquired" in rl_indexes
    finally:
        engine.dispose()


def test_health_enrichment_and_degraded_modes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    # 1. Seed pending outbox job + worker heartbeat
    with get_session_factory()() as db:
        db.add(
            OutboxJob(
                job_type="tms_write",
                dedupe_key="tms_write:health-test-1",
                awb="DLVHEALTH01",
                payload_json={"action_type": "reattempt", "payload": {}},
                status="pending",
                correlation_id="corr-health-1",
            )
        )
        db.add(
            OutboxJob(
                job_type="tms_write",
                dedupe_key="tms_write:health-test-2",
                awb="DLVHEALTH02",
                payload_json={"action_type": "reattempt", "payload": {}},
                status="completed",
                correlation_id="corr-health-2",
            )
        )
        db.add(SyncCursor(key="worker_heartbeat", value="2026-12-28T10:00:00+00:00"))
        db.commit()

    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["rate_limiter_backend"] == "database"
    assert data["outbox_pending"] == 1
    assert data["worker_last_heartbeat"] == "2026-12-28T10:00:00+00:00"

    # 2. Missing tables (unmigrated DB) -> HTTP 200 degraded
    unmigrated_db = tmp_path / "unmigrated.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{unmigrated_db}")
    get_settings.cache_clear()
    configure_database(f"sqlite:///{unmigrated_db}")
    unmigrated_app = create_app()
    with TestClient(unmigrated_app) as tc:
        # Drop outbox_jobs after lifespan init_db() to simulate unmigrated schema
        with get_session_factory()() as db:
            db.execute(text("DROP TABLE outbox_jobs"))
            db.commit()
        degraded = tc.get("/api/health")
        assert degraded.status_code == 200
        dbody = degraded.json()
        assert dbody["status"] == "degraded"
        assert dbody["database"] == "connected"
        assert dbody["outbox_pending"] is None
        assert dbody["worker_last_heartbeat"] is None

    # 3. Failing DB session -> HTTP 200 degraded with database == "error"
    class BrokenSession:
        def execute(self, *args: object, **kwargs: object) -> object:
            raise RuntimeError("DB unreachable")

        def rollback(self) -> None:
            pass

        def close(self) -> None:
            pass

    def broken_db_override() -> Generator[Session, None, None]:
        yield BrokenSession()  # type: ignore[misc]

    unmigrated_app.dependency_overrides[get_db] = broken_db_override
    with TestClient(unmigrated_app) as tc:
        err_resp = tc.get("/api/health")
        assert err_resp.status_code == 200
        ebody = err_resp.json()
        assert ebody["status"] == "degraded"
        assert ebody["database"] == "error"
        assert ebody["outbox_pending"] is None
        assert ebody["worker_last_heartbeat"] is None

    get_settings.cache_clear()
