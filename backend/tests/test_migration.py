import sqlite3

from migration import migrate


def test_migration_moves_legacy_addresses_and_is_idempotent(tmp_path):
    db_path = tmp_path / "legacy.db"
    connection = sqlite3.connect(db_path)
    connection.executescript(
        """
        CREATE TABLE rental_objects (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            location TEXT,
            street TEXT
        );
        CREATE TABLE sites (
            id INTEGER PRIMARY KEY,
            address TEXT
        );
        INSERT INTO rental_objects (id, name, location, street) VALUES
            (1, 'Wohnung 1', 'Berlin', 'Hauptstr. 1'),
            (2, 'Wohnung 2', 'Berlin', 'Hauptstr. 1'),
            (3, 'Leerstand', '', '');
        INSERT INTO sites (id, address) VALUES (1, 'Alte Adresse');
        """
    )
    connection.close()

    result = migrate(db_path)

    assert result == {"rental_objects": 2, "buildings_created": 1, "sites_cleared": 1}
    connection = sqlite3.connect(db_path)
    buildings = connection.execute("SELECT id, location, street FROM buildings").fetchall()
    assert buildings == [(1, "Berlin", "Hauptstr. 1")]
    objects = connection.execute(
        "SELECT id, building_id, location, street FROM rental_objects ORDER BY id"
    ).fetchall()
    assert objects == [
        (1, 1, "", ""),
        (2, 1, "", ""),
        (3, None, "", ""),
    ]
    assert connection.execute("SELECT address FROM sites").fetchone()[0] == ""
    connection.close()

    assert migrate(db_path) == {"rental_objects": 0, "buildings_created": 0, "sites_cleared": 0}
