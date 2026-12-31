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
            user_columns = {
                row[1] for row in connection.exec_driver_sql("PRAGMA table_info(users)")
            }
            user_column_definitions = {
                "failed_login_attempts": "INTEGER NOT NULL DEFAULT 0",
                "temporary_lock_count": "INTEGER NOT NULL DEFAULT 0",
                "locked_until": "DATETIME",
                "permanently_locked": "BOOLEAN NOT NULL DEFAULT 0",
            }
            for name, definition in user_column_definitions.items():
                if name not in user_columns:
                    connection.exec_driver_sql(f"ALTER TABLE users ADD COLUMN {name} {definition}")
            device_columns = {
                row[1] for row in connection.exec_driver_sql("PRAGMA table_info(devices)")
            }
            if device_columns and "tenant_reading_enabled" not in device_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE devices ADD COLUMN tenant_reading_enabled BOOLEAN NOT NULL DEFAULT 0"
                )
            settings_columns = {
                row[1] for row in connection.exec_driver_sql("PRAGMA table_info(invoice_settings)")
            }
            settings_column_definitions = {
                "admin_email": "VARCHAR(255) NOT NULL DEFAULT ''",
                "auto_monthly_invoices": "BOOLEAN NOT NULL DEFAULT 0",
                "auto_yearly_invoices": "BOOLEAN NOT NULL DEFAULT 0",
                "smtp_host": "VARCHAR(255)",
                "smtp_port": "INTEGER",
                "smtp_username": "VARCHAR(255)",
                "smtp_use_tls": "BOOLEAN",
                "smtp_use_ssl": "BOOLEAN",
                "smtp_from": "VARCHAR(255)",
                "email_greeting": "VARCHAR(255)",
                "email_name": "VARCHAR(255)",
                "invoice_text_blocks": "JSON",
            }
            for name, definition in settings_column_definitions.items():
                if name not in settings_columns:
                    connection.exec_driver_sql(f"ALTER TABLE invoice_settings ADD COLUMN {name} {definition}")
            invoice_columns = {
                row[1] for row in connection.exec_driver_sql("PRAGMA table_info(invoices)")
            }
            if invoice_columns and "email_sent_at" not in invoice_columns:
                connection.exec_driver_sql("ALTER TABLE invoices ADD COLUMN email_sent_at DATETIME")
            rental_object_columns = {
                row[1] for row in connection.exec_driver_sql("PRAGMA table_info(rental_objects)")
            }
            if rental_object_columns:
                if "heated_area_sqm" not in rental_object_columns:
                    connection.exec_driver_sql("ALTER TABLE rental_objects ADD COLUMN heated_area_sqm FLOAT")
                if "heating_type" not in rental_object_columns:
                    connection.exec_driver_sql("ALTER TABLE rental_objects ADD COLUMN heating_type VARCHAR(80) NOT NULL DEFAULT ''")
                if "building_id" not in rental_object_columns:
                    connection.exec_driver_sql("ALTER TABLE rental_objects ADD COLUMN building_id INTEGER REFERENCES buildings(id) ON DELETE SET NULL")
                if "unit_type" not in rental_object_columns:
                    connection.exec_driver_sql("ALTER TABLE rental_objects ADD COLUMN unit_type VARCHAR(80) NOT NULL DEFAULT ''")


if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
