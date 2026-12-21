import sqlite3
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url


def _sqlite_path(database_url: str) -> Path:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        raise ValueError("Der Datenbank-Reset wird aktuell nur für SQLite unterstützt")
    database = url.database
    if not database or database == ":memory:":
        raise ValueError("Für eine In-Memory-Datenbank ist kein Reset mit Sicherungskopie möglich")
    return Path(database).expanduser().resolve()


def _new_backup_path(database_path: Path) -> Path:
    backup_dir = database_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = backup_dir / f"verbrauchswerk-backup-{timestamp}.db"
    candidate = base
    suffix = 1
    while candidate.exists():
        candidate = backup_dir / f"verbrauchswerk-backup-{timestamp}-{suffix:02d}.db"
        suffix += 1
    return candidate


def backup_and_reset(database_url: str) -> Path:
    """Sichert eine SQLite-Datenbank und leert anschließend alle Tabellen."""
    database_path = _sqlite_path(database_url)
    if not database_path.is_file():
        raise ValueError(f"Die Datenbankdatei wurde nicht gefunden: {database_path}")

    backup_path = _new_backup_path(database_path)
    source = sqlite3.connect(str(database_path), timeout=30)
    target = sqlite3.connect(str(backup_path), timeout=30)
    try:
        source.backup(target)
        target.commit()
    except Exception:
        target.close()
        source.close()
        backup_path.unlink(missing_ok=True)
        raise
    else:
        target.close()
        source.close()

    connection = sqlite3.connect(str(database_path), timeout=30)
    try:
        # Die Tabellen enthalten zyklische Fremdschlüssel (Benutzer/Mieter).
        # Für das vollständige Leeren werden sie daher kurz deaktiviert.
        connection.execute("PRAGMA foreign_keys=OFF")
        connection.execute("BEGIN")
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        for table in tables:
            escaped = table.replace('"', '""')
            connection.execute(f'DELETE FROM "{escaped}"')
        if connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence'"
        ).fetchone():
            connection.execute("DELETE FROM sqlite_sequence")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.close()

    return backup_path
