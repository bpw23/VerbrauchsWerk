import argparse
import getpass
import os
import re

from sqlalchemy import select

from .auth import hash_password
from .database import Base, SessionLocal, engine
from .models import User


def create_admin():
    username = (os.getenv("ADMIN_USERNAME") or input("Admin-Benutzername: ")).strip()
    password = os.getenv("ADMIN_PASSWORD") or getpass.getpass("Admin-Passwort (mind. 12 Zeichen): ")
    if not re.fullmatch(r"[a-zA-Z0-9_.@-]{3,64}", username):
        raise SystemExit("Der Benutzername muss 3 bis 64 gültige Zeichen enthalten.")
    if len(password) < 12:
        raise SystemExit("Das Passwort muss mindestens 12 Zeichen lang sein.")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        existing = db.scalar(select(User).where(User.username == username))
        if existing:
            if existing.role == "admin":
                print(f"Admin '{username}' existiert bereits; es wurde nichts geändert.")
                return
            raise SystemExit(f"Benutzername '{username}' ist bereits als Lesezugang vergeben.")
        db.add(User(username=username, password_hash=hash_password(password), role="admin"))
        db.commit()
    print(f"Admin '{username}' wurde angelegt.")


def main():
    parser = argparse.ArgumentParser(description="Mieterstrom Verwaltungswerkzeuge")
    parser.add_argument("command", choices=["create-admin"])
    args = parser.parse_args()
    if args.command == "create-admin":
        create_admin()


if __name__ == "__main__":
    main()
