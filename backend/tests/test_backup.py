"""Tests automatisés de sauvegarde à chaud, manifeste SHA-256 et restauration sûre (L1.6 / T-02)."""

from __future__ import annotations

import json
import sqlite3
import stat
import threading
import time
from pathlib import Path

import pytest

from app.backup.manager import (
    BackupError,
    BackupIntegrityError,
    BackupManager,
    BackupPermissionError,
    BackupSchemaError,
)
from app.backup.manifest import (
    BACKUP_DATABASE_FILENAME,
    MANIFEST_FILENAME,
    BackupManifest,
    BackupManifestError,
    compute_file_sha256,
    load_manifest,
    save_manifest,
    validate_backup_id,
)
from app.core.paths import ensure_dirs, resolve_paths
from app.db.connection import DatabaseManager
from app.db.migrations import initialize_database
from app.security.linux_keyring import LinuxKeyringSecretStore


class _StubKeyring:
    def __init__(self) -> None:
        self._data: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self._data.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._data[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        self._data.pop((service, username), None)


def _seed_synth_data(db_path: Path, values: list[tuple[str, str]]) -> None:
    initialize_database(db_path)
    with DatabaseManager(db_path).connection() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS synth_items (id TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.executemany(
            "INSERT OR REPLACE INTO synth_items (id, value) VALUES (?, ?)",
            values,
        )


def _read_synth_items(db_path: Path) -> dict[str, str]:
    with DatabaseManager(db_path).connection() as conn:
        rows = conn.execute("SELECT id, value FROM synth_items ORDER BY id").fetchall()
        return {str(r[0]): str(r[1]) for r in rows}


@pytest.mark.T02
def test_create_backup_manifest_sha256_permissions_and_no_secrets_or_docs(
    tmp_path: Path,
) -> None:
    paths = resolve_paths(app_name="adminia-bkp", data_dir_override=tmp_path / "isolated")
    ensure_dirs(paths)
    _seed_synth_data(paths.database_file, [("i1", "first"), ("i2", "second")])

    # Secret synthétique dans le stub Keyring et document personnel dans documents/.
    secret_value = "synthetic-keyring-secret-DO-NOT-BACKUP-999"
    store = LinuxKeyringSecretStore(service_name="adminia-bkp", backend=_StubKeyring())
    store.set_secret("openrouter.api_key", secret_value)
    personal_doc = paths.documents_dir / "note-privee.txt"
    personal_doc.write_text("Document personnel confidentiel", encoding="utf-8")

    manager = BackupManager(paths.backups_dir)
    result = manager.create_backup(paths.database_file)

    # Permissions privées strictes (0o700 dossier, 0o600 fichiers).
    assert stat.S_IMODE(paths.backups_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(result.backup_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(result.database_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(result.manifest_path.stat().st_mode) == 0o600

    # Manifeste conforme et empreinte SHA-256 exacte.
    sha256, size_bytes = compute_file_sha256(result.database_path)
    manifest = load_manifest(result.manifest_path)
    assert manifest.backup_id == result.backup_dir.name
    assert manifest.size_bytes == size_bytes
    assert manifest.sha256 == sha256
    assert manifest.schema_version == "003_init_tasks_reminders_notifications"
    assert manifest.applied_migrations == (
        "001_init_schema_migrations",
        "002_init_settings_and_audit",
        "003_init_tasks_reminders_notifications",
    )
    assert manifest.integrity_check == "ok"
    assert manifest.includes_secrets is False
    assert manifest.includes_documents is False

    # Contenu strict : uniquement database.sqlite et manifest.json (aucun doc ni secret).
    assert sorted(p.name for p in result.backup_dir.iterdir()) == sorted(
        (BACKUP_DATABASE_FILENAME, MANIFEST_FILENAME)
    )
    assert secret_value.encode("utf-8") not in result.database_path.read_bytes()
    assert secret_value not in result.manifest_path.read_text(encoding="utf-8")
    assert b"Document personnel confidentiel" not in result.database_path.read_bytes()

    # Vérification complète et listing.
    verified = manager.verify_backup(
        result.backup_dir,
        expected_schema_version="003_init_tasks_reminders_notifications",
    )
    assert verified.actual_sha256 == sha256
    listed = manager.list_backups()
    assert len(listed) == 1
    assert listed[0].backup_id == manifest.backup_id


@pytest.mark.T02
def test_hot_backup_during_active_database_writes(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "active.db"
    backups_dir = tmp_path / "backups"
    _seed_synth_data(db_path, [("seed-0", "ok")])

    stop_event = threading.Event()
    writer_errors: list[Exception] = []
    written_count = 0

    def active_writer() -> None:
        nonlocal written_count
        try:
            with DatabaseManager(db_path).connection() as conn:
                idx = 1
                while not stop_event.is_set() and idx <= 200:
                    conn.execute(
                        "INSERT INTO synth_items (id, value) VALUES (?, ?)",
                        (f"row-{idx}", f"val-{idx}"),
                    )
                    written_count = idx
                    idx += 1
                    time.sleep(0.002)
        except Exception as exc:
            writer_errors.append(exc)

    writer = threading.Thread(target=active_writer)
    writer.start()
    try:
        # Laisse quelques écritures démarrer avant la sauvegarde à chaud.
        deadline = time.monotonic() + 2.0
        while written_count < 5 and time.monotonic() < deadline:
            time.sleep(0.005)
        manager = BackupManager(backups_dir)
        backup = manager.create_backup(db_path)
    finally:
        stop_event.set()
        writer.join(timeout=5.0)

    assert not writer_errors
    verified = manager.verify_backup(backup.backup_dir)
    assert verified.manifest.integrity_check == "ok"

    # La sauvegarde contient un instantané cohérent (au moins la graine initiale).
    restored_db = tmp_path / "restored" / "active.db"
    manager.restore_backup(backup.backup_dir, restored_db)
    restored_items = _read_synth_items(restored_db)
    assert restored_items["seed-0"] == "ok"
    assert len(restored_items) >= 1


@pytest.mark.T02
def test_tampered_backup_extra_file_bad_permissions_and_schema_mismatch_rejected(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "data" / "app.db"
    backups_dir = tmp_path / "backups"
    _seed_synth_data(db_path, [("k1", "original")])

    manager = BackupManager(backups_dir)
    backup = manager.create_backup(db_path)

    # 1. Schéma incompatible rejeté.
    with pytest.raises(BackupSchemaError, match="incompatible"):
        manager.verify_backup(backup.backup_dir, expected_schema_version="999_future")

    # 2. Fichier supplémentaire non prévu rejeté.
    stray = backup.backup_dir / "secret-extra.txt"
    stray.write_text("unwanted", encoding="utf-8")
    with pytest.raises(BackupIntegrityError, match="Contenu inattendu"):
        manager.verify_backup(backup.backup_dir)
    stray.unlink()

    # 3. Permissions trop permissives rejetées.
    backup.database_path.chmod(0o644)
    with pytest.raises(BackupPermissionError):
        manager.verify_backup(backup.backup_dir)
    backup.database_path.chmod(0o600)

    # 4. Altération d'un octet du fichier SQLite -> rejet SHA-256.
    raw = bytearray(backup.database_path.read_bytes())
    raw[-1] ^= 0xFF
    backup.database_path.write_bytes(bytes(raw))
    with pytest.raises(BackupIntegrityError, match="SHA-256"):
        manager.verify_backup(backup.backup_dir)


@pytest.mark.T02
def test_valid_restore_and_preserve_existing_database_on_failure(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "adminia.db"
    backups_dir = tmp_path / "backups"
    _seed_synth_data(db_path, [("a", "v1"), ("b", "v1")])

    manager = BackupManager(backups_dir)
    backup = manager.create_backup(db_path)

    # Modifie ensuite la base active avant de tester un échec puis une vraie restauration.
    with DatabaseManager(db_path).connection() as conn:
        conn.execute("UPDATE synth_items SET value = 'v2' WHERE id = 'a'")
        conn.execute("INSERT INTO synth_items (id, value) VALUES ('c', 'v2')")

    # Crée une seconde sauvegarde puis corrompt sa base -> restauration refusée, cible intacte.
    bad_backup = manager.create_backup(db_path)
    bad_backup.database_path.write_bytes(b"corrupted-not-sqlite")
    with pytest.raises(BackupIntegrityError):
        manager.restore_backup(bad_backup.backup_dir, db_path)
    assert _read_synth_items(db_path) == {"a": "v2", "b": "v1", "c": "v2"}

    # Restauration valide depuis la 1re sauvegarde : base restaurée + snapshot de récupération créé.
    restore_res = manager.restore_backup(
        backup.backup_dir,
        db_path,
        expected_schema_version="003_init_tasks_reminders_notifications",
    )
    assert _read_synth_items(db_path) == {"a": "v1", "b": "v1"}
    assert restore_res.recovery_backup_path is not None
    assert restore_res.recovery_backup_path.is_file()
    assert stat.S_IMODE(restore_res.recovery_backup_path.stat().st_mode) == 0o600
    assert _read_synth_items(restore_res.recovery_backup_path) == {
        "a": "v2",
        "b": "v1",
        "c": "v2",
    }

    # Vérification finale de la base restaurée (WAL, foreign_keys=ON, integrity_check == ok).
    with DatabaseManager(db_path).connection() as conn:
        assert [row[0] for row in conn.execute("PRAGMA integrity_check").fetchall()] == ["ok"]
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


@pytest.mark.T02
def test_restore_rollback_preserves_target_if_post_replace_check_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.backup.manager as backup_manager_mod

    db_path = tmp_path / "data" / "adminia.db"
    backups_dir = tmp_path / "backups"
    _seed_synth_data(db_path, [("orig", "keep-me")])
    manager = BackupManager(backups_dir)
    backup = manager.create_backup(db_path)

    with DatabaseManager(db_path).connection() as conn:
        conn.execute("UPDATE synth_items SET value = 'current-live' WHERE id = 'orig'")

    original_inspect = backup_manager_mod._inspect_sqlite_integrity_and_schema
    call_counter = {"n": 0}

    def fail_on_post_restore(path: Path, *, busy_timeout_ms: int = 5000):
        call_counter["n"] += 1
        # Appels : 1=verify_backup, 2=staged_db, 3=post-replace check -> échec simulé.
        if call_counter["n"] == 3:
            raise BackupIntegrityError("simulated post-replace corruption")
        return original_inspect(path, busy_timeout_ms=busy_timeout_ms)

    monkeypatch.setattr(backup_manager_mod, "_inspect_sqlite_integrity_and_schema", fail_on_post_restore)

    with pytest.raises(BackupIntegrityError, match="simulated"):
        manager.restore_backup(backup.backup_dir, db_path)

    # Restaurer la fonction normale et vérifier que la base initiale a été intégralement préservée.
    monkeypatch.setattr(backup_manager_mod, "_inspect_sqlite_integrity_and_schema", original_inspect)
    assert _read_synth_items(db_path) == {"orig": "current-live"}


def test_manifest_validation_errors_and_confinement(tmp_path: Path) -> None:
    with pytest.raises(BackupManifestError):
        validate_backup_id("../evil")
    with pytest.raises(BackupManifestError):
        validate_backup_id("Bad/Id")

    # Manifeste déclarant des secrets ou champs inconnus strictement refusé.
    bad_manifest = tmp_path / "manifest.json"
    bad_manifest.write_text(
        json.dumps(
            {
                "manifest_version": 1,
                "backup_id": "adminia-backup-test-1234",
                "created_at": "2026-12-22T12:00:00Z",
                "database_filename": "database.sqlite",
                "size_bytes": 100,
                "sha256": "0" * 64,
                "schema_version": "001_init_schema_migrations",
                "applied_migrations": ["001_init_schema_migrations"],
                "integrity_check": "ok",
                "includes_secrets": True,
                "includes_documents": False,
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(BackupManifestError):
        load_manifest(bad_manifest)

    # Manifeste valide écrit de manière atomique et privée.
    valid = BackupManifest(
        backup_id="adminia-backup-20261222-a1b2c3d4",
        created_at="2026-12-22T12:00:00Z",
        size_bytes=512,
        sha256="a" * 64,
        schema_version="001_init_schema_migrations",
        applied_migrations=("001_init_schema_migrations",),
    )
    out = tmp_path / "valid_manifest.json"
    save_manifest(valid, out)
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert load_manifest(out) == valid

    # Sauvegarde hors backups_dir refusée.
    backups_dir = tmp_path / "backups"
    backups_dir.mkdir(mode=0o700)
    outside_dir = tmp_path / "outside-backup"
    outside_dir.mkdir(mode=0o700)
    manager = BackupManager(backups_dir)
    with pytest.raises(BackupPermissionError):
        manager.verify_backup(outside_dir)

    # Lien symbolique sur backups_dir refusé.
    link_backups = tmp_path / "link-backups"
    link_backups.symlink_to(backups_dir)
    with pytest.raises(BackupPermissionError):
        BackupManager(link_backups)

    # Base source inexistante refusée.
    with pytest.raises(BackupError, match="introuvable"):
        manager.create_backup(tmp_path / "missing.db")
