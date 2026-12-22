import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./mieterstrom.db")
_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def initialize_database() -> None:
    from . import models  # noqa: F401 - Registrieren aller Tabellen vor create_all

    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "sqlite":
        with engine.begin() as connection:
            columns = {
                row[1] for row in connection.exec_driver_sql("PRAGMA table_info(users)")
            }
            if "created_at" not in columns:
                connection.exec_driver_sql("ALTER TABLE users ADD COLUMN created_at DATETIME")
            connection.exec_driver_sql(
                "UPDATE users SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"
            )
            log_columns = {
                row[1] for row in connection.exec_driver_sql("PRAGMA table_info(log_entries)")
            }
            if log_columns:
                if "category" not in log_columns:
                    connection.exec_driver_sql("ALTER TABLE log_entries ADD COLUMN category VARCHAR(32)")
                connection.exec_driver_sql(
                    "UPDATE log_entries SET category = 'data_source' WHERE category IS NULL"
                )


if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
