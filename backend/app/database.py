import os

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./mieterstrom.db")
_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def initialize_database() -> None:
    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        table_columns = {
            table: {column["name"] for column in inspect(connection).get_columns(table)}
            for table in ("sites", "devices")
        }
        migrations = {
            "sites": ("rental_object_id", "rental_objects"),
            "devices": ("meter_definition_id", "meter_definitions"),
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
