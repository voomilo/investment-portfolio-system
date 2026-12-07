"""Repair read models and notifications over real gRPC without clearing source data."""

import argparse

from app.application.commands import Commands
from app.bootstrap import Runtime


def rebuild(runtime, token):
    with runtime.command_lock, runtime.clients() as clients:
        actor = clients.accounts.validate_session(token)
        return Commands(clients).rebuild(actor)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--token", required=True, help="JWT from login; use the administrator or portfolio owner"
    )
    args = parser.parse_args()
    runtime = Runtime()
    try:
        print(f"Синхронизировано портфелей: {rebuild(runtime, args.token)}")
    finally:
        runtime.dispose()


if __name__ == "__main__":
    main()
