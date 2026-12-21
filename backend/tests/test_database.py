import sqlite3

from sqlalchemy import create_engine

import app.database as database


def _create_old_database(path, *, with_dates):
    connection = sqlite3.connect(path)
    date_columns = "move_in_date DATE, move_out_date DATE," if with_dates else ""
    date_values = "'2020-01-01', '2020-12-31'," if with_dates else ""
    connection.executescript(f"""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY, username VARCHAR(64) NOT NULL UNIQUE,
            password_hash VARCHAR(255) NOT NULL, role VARCHAR(16) NOT NULL,
            is_active BOOLEAN NOT NULL
        );
        CREATE TABLE renters (
            id INTEGER PRIMARY KEY, first_name VARCHAR(120) NOT NULL,
            last_name VARCHAR(120) NOT NULL, street VARCHAR(255) NOT NULL,
            city VARCHAR(120) NOT NULL, postal_code VARCHAR(20) NOT NULL,
            email VARCHAR(255) NOT NULL, phone VARCHAR(80) NOT NULL,
            {date_columns} user_id INTEGER NOT NULL UNIQUE REFERENCES users(id)
        );
        INSERT INTO users VALUES (1, 'admin', 'x', 'admin', 1);
        INSERT INTO users VALUES (2, 'primary', 'x', 'user', 1);
        INSERT INTO renters VALUES (1, 'Max', 'Muster', '', '', '', '', '', {date_values} 2);
    """)
    connection.commit()
    connection.close()


def _migrate(tmp_path, monkeypatch, *, with_dates):
    path = tmp_path / "old.db"
    _create_old_database(str(path), with_dates=with_dates)
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    monkeypatch.setattr(database, "engine", engine)
    database.initialize_database()
    return path, engine


def test_renter_date_migration_preserves_values(tmp_path, monkeypatch):
    path, engine = _migrate(tmp_path, monkeypatch, with_dates=True)
    connection = sqlite3.connect(path)
    row = connection.execute(
        "SELECT move_in_date, move_out_date, user_id FROM renters"
    ).fetchone()
    assert row == ("2020-01-01", "2020-12-31", 2)
    columns = {item[1]: item for item in connection.execute("PRAGMA table_info(renters)")}
    assert columns["user_id"][3] == 0
    assert any(
        item[2] == "users" and item[6].upper() == "SET NULL"
        for item in connection.execute("PRAGMA foreign_key_list(renters)")
    )
    connection.close()
    engine.dispose()


def test_renter_date_migration_adds_missing_columns(tmp_path, monkeypatch):
    path = tmp_path / "missing.db"
    connection = sqlite3.connect(path)
    connection.executescript("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY, username VARCHAR(64) NOT NULL UNIQUE,
            password_hash VARCHAR(255) NOT NULL, role VARCHAR(16) NOT NULL,
            is_active BOOLEAN NOT NULL
        );
        CREATE TABLE renters (
            id INTEGER PRIMARY KEY, first_name VARCHAR(120) NOT NULL,
            last_name VARCHAR(120) NOT NULL, street VARCHAR(255) NOT NULL,
            city VARCHAR(120) NOT NULL, postal_code VARCHAR(20) NOT NULL,
            email VARCHAR(255) NOT NULL, phone VARCHAR(80) NOT NULL
        );
        INSERT INTO users VALUES (1, 'admin', 'x', 'admin', 1);
        INSERT INTO renters VALUES (1, 'Max', 'Muster', '', '', '', '', '');
    """)
    connection.commit()
    connection.close()
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    monkeypatch.setattr(database, "engine", engine)

    database.initialize_database()

    connection = sqlite3.connect(path)
    columns = {item[1]: item for item in connection.execute("PRAGMA table_info(renters)")}
    assert "move_in_date" in columns and "move_out_date" in columns
    assert "user_id" in columns and columns["user_id"][3] == 0
    assert any(item[2] for item in connection.execute("PRAGMA index_list(renters)"))
    connection.close()
    engine.dispose()
