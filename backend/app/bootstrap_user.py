"""Create the initial private prototype account from one-off job secrets."""

import os
import sys

from argon2 import PasswordHasher

from . import mapping_store


def main() -> int:
    email = os.getenv("PRIVY_BOOTSTRAP_USER_EMAIL", "").strip()
    password = os.getenv("PRIVY_BOOTSTRAP_USER_PASSWORD", "")
    display_name = os.getenv("PRIVY_BOOTSTRAP_USER_DISPLAY_NAME", "").strip() or None
    if not email or not password:
        print(
            "Set PRIVY_BOOTSTRAP_USER_EMAIL and PRIVY_BOOTSTRAP_USER_PASSWORD ",
            "as one-off Cloud Run Job secrets.",
            file=sys.stderr,
        )
        return 2

    try:
        user = mapping_store.create_local_user(
            email=email,
            password_hash=PasswordHasher().hash(password),
            display_name=display_name,
        )
    except ValueError as exc:
        print(f"Could not create bootstrap account: {exc}", file=sys.stderr)
        return 1

    print(f"Created initial Privy account ({user['role']}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
