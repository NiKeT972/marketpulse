"""Fail fast when a secret the cloud runs need is missing (Phase 5).

Locally a missing key is fine: the run falls back to rules and the local database. In the cloud
that fallback would hide a misconfiguration (a "successful" run on rules, or a run against a
database that does not exist), so on GitHub Actions (`CI=true`), on Render (`RENDER=true`) or with
`STRICT_SECRETS=true` a missing required secret stops the command with a message naming it and
where to set it. Values are never printed.
"""

from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger(__name__)

WHERE = ("Set it as a repository secret (GitHub: Settings > Secrets and variables > Actions) "
         "or as an environment variable on Render.")

# What each command needs. Live runs need a model key; demo runs only need the database.
REQUIRED: dict[str, tuple[str, ...]] = {
    "run:live": ("DATABASE_URL", "GROQ_API_KEY"),
    "run:demo": ("DATABASE_URL",),
    "etl": ("DATABASE_URL",),
    "forecast": ("DATABASE_URL",),
    "db": ("DATABASE_URL",),
    "seed": ("DATABASE_URL",),
    "export-demo": ("DATABASE_URL",),
    "resume": ("DATABASE_URL",),
    "expire": ("DATABASE_URL",),
    "expire-overdue": ("DATABASE_URL",),
    "trace": ("DATABASE_URL",),
    "watchdog": ("DATABASE_URL", "OWNER_EMAIL", "RESEND_API_KEY"),
    "api": ("DATABASE_URL", "OWNER_EMAIL", "INTERNAL_CRON_SECRET", "SUPABASE_URL"),
}
# Missing these only degrades the run (no overflow provider, no traces, no email): warn.
RECOMMENDED: dict[str, tuple[str, ...]] = {
    "run:live": ("GEMINI_API_KEY", "LANGSMITH_API_KEY", "OWNER_EMAIL"),
}


class MissingSecrets(SystemExit):
    """Raised (exit code 2) when strict mode finds required secrets missing."""

    def __init__(self, message: str) -> None:
        super().__init__(2)
        self.message = message


def strict() -> bool:
    """True in the cloud: GitHub Actions, Render, or STRICT_SECRETS=true."""
    return any(os.environ.get(k, "").lower() == "true" for k in ("CI", "RENDER", "STRICT_SECRETS"))


def missing(names: tuple[str, ...], env: dict[str, str] | None = None) -> list[str]:
    """Names that are unset or blank in the environment."""
    env = os.environ if env is None else env
    return [n for n in names if not env.get(n, "").strip()]


def check(purpose: str, env: dict[str, str] | None = None, *, force: bool = False) -> None:
    """Raise `MissingSecrets` in strict mode if a required secret for `purpose` is missing;
    log a warning for missing recommended ones."""
    if not (force or strict()):
        return
    gone = missing(REQUIRED.get(purpose, ()), env)
    for n in missing(RECOMMENDED.get(purpose, ()), env):
        log.warning("%s is not set: %s runs without it", n, purpose)
    if gone:
        msg = f"error: missing required secret(s) for {purpose}: {', '.join(gone)}. {WHERE}"
        print(msg, file=sys.stderr)
        raise MissingSecrets(msg)
