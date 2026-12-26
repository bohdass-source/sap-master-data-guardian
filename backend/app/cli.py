"""Administration commands: `python -m app.cli <command>`.

Passwords are read from a prompt or the environment, never from the command line, where they
would show up in the process list and the shell history.
"""

import argparse
import getpass
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from alembic import command
from alembic.config import Config
from pydantic import ValidationError

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import AppError
from app.domain.enums import Role
from app.schemas.identity import UserCreate
from app.services import retention, users
from app.services.demo_users import disable_demo_users, seed_demo_users
from app.services.reference_data import sync_reference_data

ADMIN_PASSWORD_ENV = "ADMIN_PASSWORD"  # noqa: S105 - name of the variable, not a password


def _prompt_password() -> str:
    password = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != password:
        raise ValueError("The passwords do not match.")
    return password


def _create_admin(args: argparse.Namespace) -> str:
    payload = UserCreate(
        username=args.username.strip().lower(),
        display_name=args.display_name,
        role=Role.ADMIN,
        password=os.environ.get(ADMIN_PASSWORD_ENV) or _prompt_password(),
    )
    with session_scope() as session:
        users.create_user(session, None, payload)
    return f"Administrator '{payload.username}' created."


def _seed_reference(_: argparse.Namespace) -> str:
    with session_scope() as session:
        sync_reference_data(session)
    return "Rules, migration profiles and mapping profiles are up to date."


def _seed_demo_users(_: argparse.Namespace) -> str:
    configured = get_settings().demo_password
    password = configured.get_secret_value() if configured else _prompt_password()
    with session_scope() as session:
        names = [u.username for u in seed_demo_users(session, password)]
    return f"Demo users ready: {', '.join(names)}"


def _setup(_: argparse.Namespace) -> str:
    """Start-up job of the Compose stack. Safe to repeat."""
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    lines = ["Database schema is up to date.", _seed_reference(_)]
    if get_settings().seed_demo:
        if get_settings().demo_password is None:
            raise ValueError("SEED_DEMO=true needs DEMO_PASSWORD.")
        lines.append(_seed_demo_users(_))
    return "\n".join(lines)


def _disable_demo_users(_: argparse.Namespace) -> str:
    with session_scope() as session:
        return f"Demo users deactivated: {disable_demo_users(session)}"


def _purge(args: argparse.Namespace) -> str:
    with session_scope() as session:
        result = retention.purge(
            session, get_settings(), older_than_days=args.older_than_days, execute=args.yes
        )
    text = f"data sets: {result.datasets}, reports: {result.reports}, expired sessions: {result.sessions}"
    if result.executed:
        return f"Permanently removed - {text}"
    return f"Dry run, nothing removed. Would remove - {text}. Repeat with --yes to execute."


def _days(value: str) -> int:
    days = int(value)
    if not 0 <= days <= 36_500:
        raise ValueError
    return days


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Administration commands")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser(
        "setup", help="migrate the schema, seed reference data and, if SEED_DEMO=true, the demo users"
    ).set_defaults(run=_setup)

    create_admin = commands.add_parser(
        "create-admin", help=f"create an administrator (password: prompt or {ADMIN_PASSWORD_ENV})"
    )
    create_admin.add_argument("--username", required=True)
    create_admin.add_argument("--display-name", required=True)
    create_admin.set_defaults(run=_create_admin)

    commands.add_parser(
        "seed-reference", help="insert missing rules, migration profiles and mapping profiles"
    ).set_defaults(run=_seed_reference)
    commands.add_parser(
        "seed-demo-users", help="create the five demo accounts (password: DEMO_PASSWORD or prompt)"
    ).set_defaults(run=_seed_demo_users)
    commands.add_parser("disable-demo-users", help="deactivate all demo accounts").set_defaults(
        run=_disable_demo_users
    )

    purge = commands.add_parser("purge", help="permanently remove data after its retention period")
    purge.add_argument(
        "--older-than-days", type=_days, required=True, help="days since the data set was deleted"
    )
    purge.add_argument("--yes", action="store_true", help="really remove the data (default: dry run)")
    purge.set_defaults(run=_purge)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        print(args.run(args))
    except ValidationError as exc:
        # Field names and reasons only: the default text would repeat the password.
        reasons = "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in exc.errors(include_input=False))
        print(f"Error: {reasons}", file=sys.stderr)
        return 1
    except (AppError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
