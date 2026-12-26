"""Comandos de operação. Uso: python -m app.cli create-admin --name "Ana" --email ana@x.com"""

import argparse

from pydantic import EmailStr, TypeAdapter

from app.config import get_settings
from app.database import get_session_factory
from app.model import Role
from app.model.errors import AppError
from app.service.user_service import UserService


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    command = parser.add_subparsers(dest="command", required=True).add_parser("create-admin")
    command.add_argument("--name", required=True)
    command.add_argument("--email", required=True, type=TypeAdapter(EmailStr).validate_python)
    args = parser.parse_args()
    with get_session_factory()() as db:
        try:
            _, token = UserService(db, get_settings()).create(
                None, name=args.name, email=args.email, role=Role.ADMIN
            )
        except AppError as error:
            parser.exit(1, f"{error.message}\n")
    print(f"Convite (uso único, defina a senha em POST /auth/accept-invite): {token}")


if __name__ == "__main__":
    main()
