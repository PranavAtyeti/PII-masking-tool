"""Small environment switches for development and private deployments."""

import os


def _production() -> bool:
    return os.getenv("PRIVY_ENVIRONMENT", "development").strip().lower() in {
        "production",
        "prod",
    }


def _enabled(
    name: str,
    *,
    development_default: bool,
    production_default: bool = False,
) -> bool:
    default_value = production_default if _production() else development_default
    default = str(default_value).lower()
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def public_registration_enabled() -> bool:
    return _enabled("PRIVY_ALLOW_PUBLIC_REGISTRATION", development_default=True)


def guest_access_enabled() -> bool:
    return _enabled("PRIVY_ALLOW_GUEST_ACCESS", development_default=True)


def refresh_cookie_secure() -> bool:
    secure = _enabled(
        "PRIVY_REFRESH_COOKIE_SECURE",
        development_default=False,
        production_default=True,
    )
    if _production() and not secure:
        raise RuntimeError("PRIVY_REFRESH_COOKIE_SECURE must be enabled in production.")
    return secure
