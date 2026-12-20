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
    if engine.dialect.name != "sqlite":
        return
    with engine.begin() as connection:
        table_columns = {
            table: {column["name"] for column in inspect(connection).get_columns(table)}
            for table in ("sites", "devices")
        }
        migrations = {
            "sites": (
                "rental_object_id",
                "ALTER TABLE sites ADD COLUMN rental_object_id INTEGER "
                "REFERENCES rental_objects(id) ON DELETE SET NULL",
            ),
            "devices": (
                "meter_definition_id",
                "ALTER TABLE devices ADD COLUMN meter_definition_id INTEGER "
                "REFERENCES meter_definitions(id) ON DELETE SET NULL",
            ),
        }
        for table, (column, statement) in migrations.items():
            if column not in table_columns[table]:
                connection.execute(text(statement))


if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
