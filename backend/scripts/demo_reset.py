"""Restricted CLI script to wipe and re-seed the fictional demo hotel."""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import get_settings
from app.db.seed import DEMO_ALLOWED_ENVS, reset_demo_environment
from app.db.session import get_session_factory


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reset StayOS demo dataset (strictly forbidden in production)."
    )
    parser.add_argument(
        "--confirm-demo",
        action="store_true",
        help="Required explicit confirmation flag to wipe and re-seed the demo hotel.",
    )
    parser.add_argument(
        "--owner-user-id",
        default=os.getenv("SEED_OWNER_AUTH_USER_ID", "").strip(),
        help="Optional Supabase Auth UUID to retain/onboard as owner after reset.",
    )
    args = parser.parse_args()

    settings = get_settings()
    if settings.app_env.strip().lower() not in DEMO_ALLOWED_ENVS:
        print(
            f"ERROR: Demo reset refused when APP_ENV={settings.app_env!r}. Allowed: {sorted(DEMO_ALLOWED_ENVS)}",
            file=sys.stderr,
        )
        return 2

    if not args.confirm_demo:
        print(
            "ERROR: Pass --confirm-demo to reset the fictional demo hotel dataset.",
            file=sys.stderr,
        )
        return 2

    owner_uuid = uuid.UUID(args.owner_user_id) if args.owner_user_id else None
    session = get_session_factory()()
    try:
        summary = reset_demo_environment(
            session,
            settings=settings,
            owner_user_id=owner_uuid,
        )
        print(f"DEMO_RESET_COMPLETE: {summary}")
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
