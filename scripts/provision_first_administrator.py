"""Secure one-time local platform-administrator provisioning."""

from __future__ import annotations

import getpass
import secrets
import sys

from app.auth.store import (
    AuthStoreUnavailable,
    count_users,
    initialize_auth_store,
    provision_first_administrator,
)
from app.config import get_settings


def main() -> int:
    try:
        initialize_auth_store()
        if count_users() != 0:
            print("Authentication is already provisioned.", file=sys.stderr)
            return 2
        settings = get_settings()
        if not settings.auth_bootstrap_token:
            print(
                "Set AUTH_BOOTSTRAP_TOKEN to a high-entropy secret before provisioning.",
                file=sys.stderr,
            )
            return 2
        provided = getpass.getpass("Bootstrap token: ")
        if not secrets.compare_digest(provided, settings.auth_bootstrap_token):
            print("Invalid bootstrap token.", file=sys.stderr)
            return 2
        email = input("Administrator email: ").strip()
        display_name = input("Administrator name: ").strip()
        password = getpass.getpass("Administrator password: ")
        confirmation = getpass.getpass("Confirm administrator password: ")
        if password != confirmation:
            print("Passwords do not match.", file=sys.stderr)
            return 2
        if len(password) < 12:
            print("Password must contain at least 12 characters.", file=sys.stderr)
            return 2
        provision_first_administrator(
            email=email,
            display_name=display_name,
            password=password,
        )
        print("First administrator provisioned.")
        return 0
    except AuthStoreUnavailable as error:
        print(str(error), file=sys.stderr)
        return 3
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
