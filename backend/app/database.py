import logging
import os

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.schema import CreateIndex, CreateTable


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./mieterstrom.db")
_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def _migrate_sqlite_renter_user_id() -> None:
    if engine.dialect.name != "sqlite":
        return
    # Modelle importieren, damit Base.metadata auch die referenzierten Tabellen kennt.
    from . import models

    raw = engine.raw_connection()
    try:
        cursor = raw.cursor()
        cursor.execute("PRAGMA foreign_keys=OFF")
        columns = {row[1]: row for row in cursor.execute("PRAGMA table_info(renters)")}
        for date_column in ("move_in_date", "move_out_date"):
            if date_column not in columns:
                cursor.execute(f"ALTER TABLE renters ADD COLUMN {date_column} DATE")
                columns[date_column] = True
        user_column = columns.get("user_id")
        if user_column is None:
            cursor.execute(
                "ALTER TABLE renters ADD COLUMN user_id INTEGER "
                "REFERENCES users(id) ON DELETE SET NULL"
            )
            cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_renters_user_id ON renters(user_id)")
            cursor.execute("PRAGMA foreign_keys=ON")
            return
        foreign_key = next((
            row for row in cursor.execute("PRAGMA foreign_key_list(renters)")
            if row[3] == "user_id"
        ), None)
        if user_column[3] == 0 and foreign_key is not None and foreign_key[6].upper() == "SET NULL":
            cursor.execute("PRAGMA foreign_keys=ON")
            return
        cursor.execute("BEGIN")
        table_ddl = str(CreateTable(models.Renter.__table__).compile(dialect=engine.dialect))
        table_ddl = table_ddl.replace("CREATE TABLE renters", "CREATE TABLE renters_new", 1)
        cursor.execute(table_ddl)
        cursor.execute("""
            INSERT INTO renters_new (
                id, first_name, last_name, street, city, postal_code, email, phone,
                move_in_date, move_out_date, user_id
            )
            SELECT id, first_name, last_name, street, city, postal_code, email, phone,
                move_in_date, move_out_date, user_id
            FROM renters
        """)
        cursor.execute("DROP TABLE renters")
        cursor.execute("ALTER TABLE renters_new RENAME TO renters")
        for index in models.Renter.__table__.indexes:
            index_ddl = str(CreateIndex(index).compile(dialect=engine.dialect))
            cursor.execute(index_ddl)
        raw.commit()
        cursor.execute("PRAGMA foreign_keys=ON")
    except Exception:
        raw.rollback()
        raw.cursor().execute("PRAGMA foreign_keys=ON")
        raise
    finally:
        raw.close()


def _migrate_renter_user_column_and_fk(connection) -> None:
    dialect = connection.dialect.name
    if dialect == "sqlite":
        return
    if dialect not in {"postgresql", "mysql"}:
        return

    columns = {column["name"] for column in inspect(connection).get_columns("renters")}
    if "user_id" not in columns:
        connection.execute(text("ALTER TABLE renters ADD COLUMN user_id INTEGER NULL"))
        connection.execute(text(
            "ALTER TABLE renters ADD CONSTRAINT uq_renters_user_id UNIQUE (user_id)"
        ))
    if dialect == "postgresql":
        connection.execute(text("ALTER TABLE renters ALTER COLUMN user_id DROP NOT NULL"))
    else:
        connection.execute(text("ALTER TABLE renters MODIFY COLUMN user_id INTEGER NULL"))

    foreign_key = next((
        key for key in inspect(connection).get_foreign_keys("renters")
        if key.get("constrained_columns") == ["user_id"]
    ), None)
    ondelete = str((foreign_key or {}).get("options", {}).get("ondelete", "")).upper()
    if foreign_key is not None and ondelete == "SET NULL":
        return
    if foreign_key is not None:
        constraint_name = foreign_key.get("name")
        if not constraint_name:
            raise RuntimeError("Der Name des renters.user_id-Foreign-Keys konnte nicht bestimmt werden")
        quoted_name = connection.dialect.identifier_preparer.quote_identifier(constraint_name)
        if dialect == "postgresql":
            connection.execute(text(f"ALTER TABLE renters DROP CONSTRAINT {quoted_name}"))
        else:
            connection.execute(text(f"ALTER TABLE renters DROP FOREIGN KEY {quoted_name}"))
    connection.execute(text(
        "ALTER TABLE renters ADD CONSTRAINT fk_renters_user_id "
        "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL"
    ))


def initialize_database() -> None:
    from . import models  # noqa: F401 - Registrieren aller Tabellen vor create_all

    Base.metadata.create_all(bind=engine)
    _migrate_sqlite_renter_user_id()
    with engine.begin() as connection:
        _migrate_renter_user_column_and_fk(connection)
        table_columns = {
            table: {column["name"] for column in inspect(connection).get_columns(table)}
            for table in ("sites", "devices", "users", "meter_definitions", "renters")
        }
        migrations = {
            "sites": ("rental_object_id", "rental_objects"),
            "devices": ("meter_definition_id", "meter_definitions"),
            "users": ("renter_id", "renters"),
        }
        for table, (column, reference_table) in migrations.items():
            if column in table_columns[table]:
                continue
            if engine.dialect.name == "mysql":
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} INTEGER"))
                connection.execute(text(
                    f"ALTER TABLE {table} ADD CONSTRAINT fk_{table}_{column} "
                    f"FOREIGN KEY ({column}) REFERENCES {reference_table}(id) ON DELETE SET NULL"
                ))
            else:
                connection.execute(text(
                    f"ALTER TABLE {table} ADD COLUMN {column} INTEGER "
                    f"REFERENCES {reference_table}(id) ON DELETE SET NULL"
                ))
        additional_columns = [
            ("devices", "meter_number", "VARCHAR(100) NOT NULL DEFAULT ''"),
            ("devices", "kind", "VARCHAR(16) NOT NULL DEFAULT 'strom'"),
            ("meter_definitions", "kind", "VARCHAR(16) NOT NULL DEFAULT 'strom'"),
            ("renters", "move_in_date", "DATE"),
            ("renters", "move_out_date", "DATE"),
        ]
        for table, column, definition in additional_columns:
            if column in table_columns[table]:
                continue
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))
            table_columns[table].add(column)
        blank_meter_numbers = connection.execute(text(
            "SELECT COUNT(*) FROM devices WHERE meter_number IS NULL OR TRIM(meter_number) = ''"
        )).scalar()
        if blank_meter_numbers:
            logger.warning(
                "%d vorhandene Zähler hatten keine Zählernummer und erhalten die Platzhalter ALT-<ID>.",
                blank_meter_numbers,
            )
            if engine.dialect.name == "mysql":
                connection.execute(text(
                    "UPDATE devices SET meter_number = CONCAT('ALT-', id) "
                    "WHERE meter_number IS NULL OR TRIM(meter_number) = ''"
                ))
            else:
                connection.execute(text(
                    "UPDATE devices SET meter_number = 'ALT-' || CAST(id AS TEXT) "
                    "WHERE meter_number IS NULL OR TRIM(meter_number) = ''"
                ))
        connection.execute(text(
            "UPDATE users SET renter_id = (SELECT id FROM renters WHERE renters.user_id = users.id) "
            "WHERE renter_id IS NULL AND role != 'admin' AND EXISTS "
            "(SELECT 1 FROM renters WHERE renters.user_id = users.id)"
        ))
        unassigned_readers = connection.execute(text(
            "SELECT username FROM users WHERE role != 'admin' AND renter_id IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM renters WHERE renters.user_id = users.id)"
        )).scalars().all()
        for username in unassigned_readers:
            logger.warning(
                "Lesender Benutzer '%s' hat keinen Mieter und keine primäre Mieterzuordnung; "
                "bitte die Zuordnung in der Benutzerverwaltung ergänzen.",
                username,
            )
        if engine.dialect.name in {"sqlite", "postgresql"}:
            for table, (column, _reference_table) in migrations.items():
                connection.execute(text(
                    f"CREATE INDEX IF NOT EXISTS ix_{table}_{column} ON {table} ({column})"
                ))
        elif engine.dialect.name == "mysql":
            for table, (column, _reference_table) in migrations.items():
                index_name = f"ix_{table}_{column}"
                indexes = {index["name"] for index in inspect(connection).get_indexes(table)}
                if index_name not in indexes:
                    connection.execute(text(f"CREATE INDEX {index_name} ON {table} ({column})"))


if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
