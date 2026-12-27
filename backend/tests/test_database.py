"""Tests automatisés de persistance SQLite locale et migrations (AdminIA L1.3 / T-01)."""

from __future__ import annotations

import hashlib
import re
import sqlite3
import stat
from pathlib import Path

import pytest

from app.core.paths import resolve_paths
from app.db.connection import (
    DEFAULT_BUSY_TIMEOUT_MS,
    DEFAULT_SYNCHRONOUS,
    DatabaseConfigurationError,
    DatabaseConnectionConfig,
    DatabaseConnectionError,
    DatabaseError,
    DatabaseManager,
    close_connection,
    open_connection,
    transaction,
    verify_connection_settings,
)
from app.db.migrations import (
    DEFAULT_SCHEMA_DIR,
    MigrationChecksumError,
    MigrationDiscoveryError,
    MigrationError,
    MigrationExecutionError,
    apply_migrations,
    discover_migrations,
    get_applied_migrations,
    initialize_database,
    split_sql_statements,
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _user_tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    return {str(row[0]) for row in rows}


@pytest.mark.T01
def test_database_creation_xdg_location_wal_and_permissions(
    isolated_xdg_env: dict[str, Path],
) -> None:
    paths = resolve_paths(app_name="adminia")
    assert paths.database_file == isolated_xdg_env["XDG_DATA_HOME"].resolve() / "adminia" / "adminia.db"
    assert not paths.database_file.exists()

    manager = DatabaseManager(paths.database_file)
    pragmas = manager.initialize()

    assert paths.database_file.is_file()
    assert stat.S_IMODE(paths.database_file.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(paths.database_file.stat().st_mode) == 0o600
    assert pragmas.journal_mode == "wal"
    assert pragmas.foreign_keys is True
    assert pragmas.busy_timeout_ms == DEFAULT_BUSY_TIMEOUT_MS
    assert pragmas.synchronous == DEFAULT_SYNCHRONOUS
    assert manager.open_connection_count == 0


@pytest.mark.T01
def test_reopen_database_preserves_wal_and_enforces_foreign_keys_every_connection(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "data" / "reopen.db"
    manager = DatabaseManager(db_path)
    manager.initialize()

    # Données synthétiques isolées : création d'une relation parent/enfant uniquement pour le test.
    with manager.connection() as conn1:
        pragmas1 = verify_connection_settings(conn1)
        assert pragmas1.journal_mode == "wal"
        assert pragmas1.foreign_keys is True
        conn1.execute("CREATE TABLE synth_parent (id TEXT PRIMARY KEY)")
        conn1.execute(
            "CREATE TABLE synth_child ("
            "id TEXT PRIMARY KEY, "
            "parent_id TEXT NOT NULL REFERENCES synth_parent(id)"
            ")"
        )
        conn1.execute("INSERT INTO synth_parent (id) VALUES ('p-1')")
        conn1.execute("INSERT INTO synth_child (id, parent_id) VALUES ('c-1', 'p-1')")

    # Réouverture via un nouveau gestionnaire : WAL persiste et foreign_keys=ON est réappliqué.
    manager2 = DatabaseManager(db_path)
    with manager2.connection() as conn2:
        pragmas2 = verify_connection_settings(conn2)
        assert pragmas2.journal_mode == "wal"
        assert pragmas2.foreign_keys is True
        row = conn2.execute(
            "SELECT parent_id FROM synth_child WHERE id = ?", ("c-1",)
        ).fetchone()
        assert row is not None
        assert row[0] == "p-1"

        # Une relation invalide doit être rejetée par SQLite.
        with pytest.raises(sqlite3.IntegrityError):
            conn2.execute(
                "INSERT INTO synth_child (id, parent_id) VALUES ('c-bad', 'missing-parent')"
            )

        # Suppression du parent référencé également refusée.
        with pytest.raises(sqlite3.IntegrityError):
            conn2.execute("DELETE FROM synth_parent WHERE id = 'p-1'")


@pytest.mark.T01
def test_migrations_initial_run_idempotency_and_no_business_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "adminia.db"
    backups_dir = tmp_path / "backups"

    expected_versions = (
        "001_init_schema_migrations",
        "002_init_settings_and_audit",
        "003_init_tasks_reminders_notifications",
    )

    first = initialize_database(db_path, pre_migration_backup_dir=backups_dir)
    assert first.applied_versions == expected_versions
    assert first.skipped_versions == ()
    assert first.current_version == "003_init_tasks_reminders_notifications"
    # Base vierge : aucune sauvegarde pré-migration inutile.
    assert first.pre_migration_backup_path is None

    expected_checksums = {
        version: _sha256((DEFAULT_SCHEMA_DIR / f"{version}.sql").read_text(encoding="utf-8"))
        for version in expected_versions
    }

    with DatabaseManager(db_path).connection() as conn:
        # Tables L1 techniques + tables L2.1 autorisées uniquement (aucune table L3-L5).
        assert _user_tables(conn) == {
            "schema_migrations",
            "app_settings",
            "audit_events",
            "tasks",
            "reminders",
            "notifications",
        }
        applied_before = get_applied_migrations(conn)
        assert list(applied_before.keys()) == list(expected_versions)
        for version in expected_versions:
            entry = applied_before[version]
            assert entry.checksum == expected_checksums[version]
            assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", entry.applied_at)

    # Seconde exécution : idempotente, aucune réexécution et horodatages inchangés.
    second = initialize_database(db_path, pre_migration_backup_dir=backups_dir)
    assert second.applied_versions == ()
    assert second.skipped_versions == expected_versions
    assert second.current_version == "003_init_tasks_reminders_notifications"
    assert second.pre_migration_backup_path is None

    with DatabaseManager(db_path).connection() as conn:
        applied_after = get_applied_migrations(conn)
        assert applied_after == applied_before


@pytest.mark.T01
def test_app_settings_and_audit_events_constraints(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "constraints.db"
    initialize_database(db_path)

    with DatabaseManager(db_path).connection() as conn:
        conn.execute(
            "INSERT INTO app_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
            ("timezone", '"Europe/Paris"', "2026-12-24T10:00:00Z"),
        )
        conn.execute(
            "INSERT INTO audit_events "
            "(id, actor, event_type, target_type, target_id, metadata_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "evt-001",
                "backend_policy",
                "permission.denied",
                "action",
                "gmail.send",
                '{"reason": "EXPLICITLY_FORBIDDEN"}',
                "2026-12-24T10:00:00Z",
            ),
        )

        # JSON invalide refusé sur app_settings et audit_events.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO app_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                ("bad", "{not-json", "2026-12-24T10:00:00Z"),
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO audit_events "
                "(id, actor, event_type, metadata_json, created_at) VALUES (?, ?, ?, ?, ?)",
                ("evt-002", "system", "startup", "{not-json", "2026-12-24T10:00:00Z"),
            )
        # Acteur non autorisé refusé sur audit_events.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO audit_events "
                "(id, actor, event_type, metadata_json, created_at) VALUES (?, ?, ?, ?, ?)",
                ("evt-003", "unknown_actor", "startup", "{}", "2026-12-24T10:00:00Z"),
            )
        # Clé ou type vide refusés.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO app_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                ("   ", "{}", "2026-12-24T10:00:00Z"),
            )


@pytest.mark.T01
def test_pre_migration_backup_created_and_fail_closed(tmp_path: Path) -> None:
    schema_dir = tmp_path / "schema"
    schema_dir.mkdir()
    backups_dir = tmp_path / "backups"
    db_path = tmp_path / "data" / "upgrade.db"

    # Étape 1 : schéma initial 001 uniquement (base vierge -> pas de snapshot préalable).
    (schema_dir / "001_init_schema_migrations.sql").write_text(
        (DEFAULT_SCHEMA_DIR / "001_init_schema_migrations.sql").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    res1 = initialize_database(
        db_path,
        schema_dir=schema_dir,
        pre_migration_backup_dir=backups_dir,
    )
    assert res1.applied_versions == ("001_init_schema_migrations",)
    assert res1.pre_migration_backup_path is None

    # Étape 2 : ajout de 002 -> sauvegarde vérifiée créée automatiquement avant migration.
    (schema_dir / "002_init_settings_and_audit.sql").write_text(
        (DEFAULT_SCHEMA_DIR / "002_init_settings_and_audit.sql").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    res2 = initialize_database(
        db_path,
        schema_dir=schema_dir,
        pre_migration_backup_dir=backups_dir,
    )
    assert res2.applied_versions == ("002_init_settings_and_audit",)
    assert res2.pre_migration_backup_path is not None
    assert res2.pre_migration_backup_path.is_dir()
    assert res2.pre_migration_backup_path.name.startswith("pre-migration-")
    assert stat.S_IMODE(res2.pre_migration_backup_path.stat().st_mode) == 0o700
    assert stat.S_IMODE((res2.pre_migration_backup_path / "manifest.json").stat().st_mode) == 0o600
    assert stat.S_IMODE((res2.pre_migration_backup_path / "database.sqlite").stat().st_mode) == 0o600

    # Étape 3 : aucune migration pendante -> aucun nouveau snapshot.
    res3 = initialize_database(
        db_path,
        schema_dir=schema_dir,
        pre_migration_backup_dir=backups_dir,
    )
    assert res3.applied_versions == ()
    assert res3.pre_migration_backup_path is None

    # Étape 4 : échec de sauvegarde (lien symbolique interdit) -> abandon fail-closed.
    (schema_dir / "003_should_not_apply.sql").write_text(
        "CREATE TABLE synth_blocked (id TEXT PRIMARY KEY);\n",
        encoding="utf-8",
    )
    real_dir = tmp_path / "real_backups"
    real_dir.mkdir(mode=0o700)
    symlink_backups = tmp_path / "symlink_backups"
    symlink_backups.symlink_to(real_dir)

    with pytest.raises(MigrationError, match="sauvegarde préalable"):
        initialize_database(
            db_path,
            schema_dir=schema_dir,
            pre_migration_backup_dir=symlink_backups,
        )
    with DatabaseManager(db_path).connection() as conn:
        assert "synth_blocked" not in _user_tables(conn)
        assert "003_should_not_apply" not in get_applied_migrations(conn)


@pytest.mark.T01
def test_incremental_migrations_ordering_and_atomic_rollback(tmp_path: Path) -> None:
    schema_dir = tmp_path / "schema"
    schema_dir.mkdir()
    db_path = tmp_path / "db" / "incremental.db"

    (schema_dir / "001_init.sql").write_text(
        "CREATE TABLE IF NOT EXISTS schema_migrations (\n"
        "  version TEXT PRIMARY KEY,\n"
        "  applied_at TEXT NOT NULL,\n"
        "  checksum TEXT NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )
    (schema_dir / "002_first_synth.sql").write_text(
        "-- Commentaire ignoré\n"
        "CREATE TABLE synth_alpha (id TEXT PRIMARY KEY, label TEXT NOT NULL);\n"
        "INSERT INTO synth_alpha (id, label) VALUES ('a1', 'alpha;semicolon');\n",
        encoding="utf-8",
    )

    res1 = initialize_database(db_path, schema_dir=schema_dir)
    assert res1.applied_versions == ("001_init", "002_first_synth")
    assert res1.current_version == "002_first_synth"

    # Ajout d'une migration 003 invalide : rollback atomique (aucune trace partielle).
    (schema_dir / "003_broken.sql").write_text(
        "CREATE TABLE synth_partial (id TEXT PRIMARY KEY);\n"
        "THIS IS INVALID SQL;\n",
        encoding="utf-8",
    )

    with DatabaseManager(db_path).connection() as conn:
        with pytest.raises(MigrationExecutionError):
            apply_migrations(conn, schema_dir=schema_dir)
        assert "synth_partial" not in _user_tables(conn)
        applied = get_applied_migrations(conn)
        assert list(applied.keys()) == ["001_init", "002_first_synth"]

    # Correction de 003 : seule 003 est exécutée, 001 et 002 sont ignorées.
    (schema_dir / "003_broken.sql").write_text(
        "CREATE TABLE synth_beta (id TEXT PRIMARY KEY);\n",
        encoding="utf-8",
    )
    res2 = initialize_database(db_path, schema_dir=schema_dir)
    assert res2.applied_versions == ("003_broken",)
    assert res2.skipped_versions == ("001_init", "002_first_synth")
    assert res2.current_version == "003_broken"


def test_migration_rejects_tampered_checksum_and_orphaned_version(tmp_path: Path) -> None:
    schema_dir = tmp_path / "schema"
    schema_dir.mkdir()
    mig_file = schema_dir / "001_init.sql"
    mig_file.write_text(
        "CREATE TABLE IF NOT EXISTS schema_migrations (\n"
        "  version TEXT PRIMARY KEY, applied_at TEXT NOT NULL, checksum TEXT NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "db" / "checksum.db"
    initialize_database(db_path, schema_dir=schema_dir)

    # Altération d'un fichier déjà appliqué -> refus strict.
    mig_file.write_text(mig_file.read_text(encoding="utf-8") + "\n-- tampered\n", encoding="utf-8")
    with DatabaseManager(db_path).connection() as conn:
        with pytest.raises(MigrationChecksumError):
            apply_migrations(conn, schema_dir=schema_dir)

    # Migration enregistrée en base absente du code source -> refus strict.
    mig_file.unlink()
    (schema_dir / "002_other.sql").write_text(
        "CREATE TABLE synth_other (id TEXT PRIMARY KEY);\n",
        encoding="utf-8",
    )
    with DatabaseManager(db_path).connection() as conn:
        with pytest.raises(MigrationError, match="absentes du code source"):
            apply_migrations(conn, schema_dir=schema_dir)


def test_migration_rejects_disabling_foreign_keys(tmp_path: Path) -> None:
    schema_dir = tmp_path / "schema"
    schema_dir.mkdir()
    (schema_dir / "001_bad_fk.sql").write_text(
        "PRAGMA foreign_keys = OFF;\n"
        "CREATE TABLE synth_x (id TEXT PRIMARY KEY);\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "db" / "bad_fk.db"
    with DatabaseManager(db_path) as manager:
        manager.initialize()
        with manager.connection() as conn:
            with pytest.raises(MigrationExecutionError, match="foreign_keys"):
                apply_migrations(conn, schema_dir=schema_dir)
            assert "synth_x" not in _user_tables(conn)
            assert get_applied_migrations(conn) == {}


def test_migration_rejects_premature_commit(tmp_path: Path) -> None:
    schema_dir = tmp_path / "schema"
    schema_dir.mkdir()
    (schema_dir / "001_commit.sql").write_text(
        "CREATE TABLE synth_c (id TEXT PRIMARY KEY);\n"
        "COMMIT;\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "db" / "bad_commit.db"
    with DatabaseManager(db_path) as manager:
        manager.initialize()
        with manager.connection() as conn:
            with pytest.raises(MigrationExecutionError, match="prématurément"):
                apply_migrations(conn, schema_dir=schema_dir)


def test_migration_discovery_error_cases(tmp_path: Path) -> None:
    with pytest.raises(MigrationDiscoveryError, match="introuvable"):
        discover_migrations(tmp_path / "missing_dir")

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(MigrationDiscoveryError, match="Aucun fichier"):
        discover_migrations(empty_dir)

    bad_name_dir = tmp_path / "bad_name"
    bad_name_dir.mkdir()
    (bad_name_dir / "init.sql").write_text("SELECT 1;\n", encoding="utf-8")
    with pytest.raises(MigrationDiscoveryError, match="invalide"):
        discover_migrations(bad_name_dir)

    zero_seq_dir = tmp_path / "zero_seq"
    zero_seq_dir.mkdir()
    (zero_seq_dir / "000_zero.sql").write_text("SELECT 1;\n", encoding="utf-8")
    with pytest.raises(MigrationDiscoveryError, match=">= 001"):
        discover_migrations(zero_seq_dir)

    dup_dir = tmp_path / "dup"
    dup_dir.mkdir()
    (dup_dir / "001_first.sql").write_text("SELECT 1;\n", encoding="utf-8")
    (dup_dir / "001_second.sql").write_text("SELECT 1;\n", encoding="utf-8")
    with pytest.raises(MigrationDiscoveryError, match="dupliqué"):
        discover_migrations(dup_dir)

    symlink_dir = tmp_path / "symlink_dir"
    symlink_dir.mkdir()
    target_sql = tmp_path / "outside.sql"
    target_sql.write_text("SELECT 1;\n", encoding="utf-8")
    (symlink_dir / "001_link.sql").symlink_to(target_sql)
    with pytest.raises(MigrationDiscoveryError, match="Lien symbolique"):
        discover_migrations(symlink_dir)


def test_split_sql_statements_error_cases() -> None:
    with pytest.raises(MigrationExecutionError, match="incomplète"):
        split_sql_statements("CREATE TABLE incomplete (id TEXT PRIMARY KEY)")
    with pytest.raises(MigrationExecutionError, match="aucune instruction"):
        split_sql_statements("-- only comment\n/* block comment */\n")


def test_connection_validation_and_config_errors(tmp_path: Path) -> None:
    with pytest.raises(DatabaseConfigurationError):
        DatabaseConnectionConfig(busy_timeout_ms=0)
    with pytest.raises(DatabaseConfigurationError):
        DatabaseConnectionConfig(busy_timeout_ms=999_999)
    with pytest.raises(DatabaseConfigurationError):
        DatabaseConnectionConfig(busy_timeout_ms=True)  # type: ignore[arg-type]
    with pytest.raises(DatabaseConfigurationError):
        DatabaseConnectionConfig(synchronous="OFF")  # type: ignore[arg-type]

    with pytest.raises(DatabaseConnectionError, match="absolu"):
        open_connection(Path("relative.db"))

    directory = tmp_path / "is_a_dir"
    directory.mkdir()
    with pytest.raises(DatabaseConnectionError, match="répertoire"):
        open_connection(directory)

    real_file = tmp_path / "real.db"
    real_file.touch()
    symlink_db = tmp_path / "link.db"
    symlink_db.symlink_to(real_file)
    with pytest.raises(DatabaseConnectionError, match="lien symbolique"):
        open_connection(symlink_db)

    with pytest.raises(DatabaseConnectionError):
        open_connection(Path("/tmp/\x00invalid.db"))


def test_verify_connection_settings_detects_degraded_pragmas(tmp_path: Path) -> None:
    db_path = tmp_path / "degraded.db"
    raw = sqlite3.connect(str(db_path), isolation_level=None)
    try:
        # foreign_keys=OFF par défaut dans SQLite.
        with pytest.raises(DatabaseConfigurationError, match="foreign_keys"):
            verify_connection_settings(raw, require_wal=False)

        raw.execute("PRAGMA foreign_keys = ON")
        # journal_mode=DELETE au lieu de WAL.
        with pytest.raises(DatabaseConfigurationError, match="WAL"):
            verify_connection_settings(raw, require_wal=True)

        raw.execute("PRAGMA journal_mode = WAL")
        raw.execute("PRAGMA synchronous = NORMAL")
        with pytest.raises(DatabaseConfigurationError, match="busy_timeout"):
            verify_connection_settings(raw, expected_busy_timeout_ms=1234, require_wal=True)

        raw.execute("PRAGMA busy_timeout = 5000")
        raw.execute("PRAGMA synchronous = OFF")
        with pytest.raises(DatabaseConfigurationError, match="synchronous"):
            verify_connection_settings(raw, expected_busy_timeout_ms=5000, require_wal=True)
    finally:
        raw.close()


def test_open_connection_fails_when_wal_missing_and_closes_cleanly(tmp_path: Path) -> None:
    db_path = tmp_path / "not_wal.db"
    # Base créée en mode DELETE (sans initialisation WAL).
    raw = sqlite3.connect(str(db_path))
    raw.execute("CREATE TABLE t (id INT)")
    raw.commit()
    raw.close()

    with pytest.raises(DatabaseConfigurationError, match="WAL"):
        open_connection(db_path, enable_wal=False, require_wal=True)


def test_connection_closure_and_transaction_rollback(tmp_path: Path) -> None:
    db_path = tmp_path / "close.db"
    with DatabaseManager(db_path) as manager:
        manager.initialize()

        # Context manager ferme même en cas d'exception.
        leaked_ref: sqlite3.Connection | None = None
        with pytest.raises(ValueError, match="boom"):
            with manager.connection() as conn:
                leaked_ref = conn
                raise ValueError("boom")
        assert manager.open_connection_count == 0
        assert leaked_ref is not None
        with pytest.raises(sqlite3.ProgrammingError):
            leaked_ref.execute("SELECT 1")

        # Fermeture idempotente.
        close_connection(leaked_ref)

        # Connexions suivies fermées proprement par manager.close().
        c1 = manager.connect()
        c2 = manager.connect()
        assert manager.open_connection_count == 2
        c1.execute("CREATE TABLE synth_tx (id TEXT PRIMARY KEY)")
        with pytest.raises(RuntimeError, match="abort"):
            with transaction(c1):
                c1.execute("INSERT INTO synth_tx (id) VALUES ('tx-1')")
                raise RuntimeError("abort")
        assert c1.execute("SELECT COUNT(*) FROM synth_tx").fetchone()[0] == 0

        # Nested transaction refusée proprement.
        with transaction(c1):
            with pytest.raises(DatabaseError, match="déjà active"):
                with transaction(c1):
                    pass

    assert manager.open_connection_count == 0
    for conn in (c1, c2):
        with pytest.raises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")
