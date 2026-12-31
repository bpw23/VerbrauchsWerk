#!/usr/bin/env python3
"""Idempotente Datenbankmigrationen für den Update-Prozess."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def _ensure_building_schema(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS buildings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(160) NOT NULL,
            location VARCHAR(120) NOT NULL DEFAULT '',
            postal_code VARCHAR(20) NOT NULL DEFAULT '',
            street VARCHAR(255) NOT NULL DEFAULT '',
            comment TEXT NOT NULL DEFAULT ''
        )
        """
    )
    connection.execute("CREATE INDEX IF NOT EXISTS ix_buildings_name ON buildings (name)")
    rental_columns = _columns(connection, "rental_objects")
    if rental_columns and "building_id" not in rental_columns:
        connection.execute(
            "ALTER TABLE rental_objects ADD COLUMN building_id INTEGER REFERENCES buildings(id) ON DELETE SET NULL"
        )


def _migrate_rental_object_addresses(connection: sqlite3.Connection) -> tuple[int, int]:
    rental_columns = _columns(connection, "rental_objects")
    required = {"id", "name", "building_id", "location", "street"}
    if not required.issubset(rental_columns):
        return 0, 0

    rows = connection.execute(
        """
        SELECT id, name, building_id, location, street
        FROM rental_objects
        WHERE COALESCE(location, '') <> '' OR COALESCE(street, '') <> ''
        ORDER BY id
        """
    ).fetchall()
    created = 0
    for row in rows:
        building_id = row[2]
        building = None
        if building_id is not None:
            building = connection.execute(
                "SELECT id, location, street FROM buildings WHERE id = ?", (building_id,)
            ).fetchone()

        if building is not None:
            location = building[1] or row[3]
            street = building[2] or row[4]
            if location != building[1] or street != building[2]:
                connection.execute(
                    "UPDATE buildings SET location = ?, street = ? WHERE id = ?",
                    (location, street, building[0]),
                )
        else:
            building = connection.execute(
                "SELECT id FROM buildings WHERE location = ? AND street = ? ORDER BY id LIMIT 1",
                (row[3], row[4]),
            ).fetchone()
            if building is None:
                name = row[4] or f"Gebäude {row[1]}"
                cursor = connection.execute(
                    "INSERT INTO buildings (name, location, street) VALUES (?, ?, ?)",
                    (name, row[3], row[4]),
                )
                building_id = cursor.lastrowid
                created += 1
            else:
                building_id = building[0]
            connection.execute(
                "UPDATE rental_objects SET building_id = ? WHERE id = ?",
                (building_id, row[0]),
            )

    connection.execute("UPDATE rental_objects SET location = '', street = ''")
    return len(rows), created


def _clear_legacy_site_addresses(connection: sqlite3.Connection) -> int:
    if "address" not in _columns(connection, "sites"):
        return 0
    cursor = connection.execute(
        "UPDATE sites SET address = '' WHERE COALESCE(address, '') <> ''"
    )
    return cursor.rowcount


def migrate(db_path: str | Path) -> dict[str, int]:
    path = Path(db_path)
    if not path.is_file():
        raise FileNotFoundError(f"Datenbank nicht gefunden: {path}")

    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        with connection:
            _ensure_building_schema(connection)
            rental_objects, buildings = _migrate_rental_object_addresses(connection)
            sites = _clear_legacy_site_addresses(connection)
        return {
            "rental_objects": rental_objects,
            "buildings_created": buildings,
            "sites_cleared": sites,
        }
    finally:
        connection.close()


def main() -> None:
    db_path = sys.argv[1] if len(sys.argv) > 1 else "/var/lib/mieterstrom/mieterstrom.db"
    result = migrate(db_path)
    print(
        "Migration completed: "
        f"{result['rental_objects']} rental objects cleaned, "
        f"{result['buildings_created']} buildings created, "
        f"{result['sites_cleared']} legacy site addresses cleared."
    )


if __name__ == "__main__":
    main()
