"""Manage StayOS Upstash QStash schedules once the hosted backend URL exists.

Usage:
  python scripts/qstash_schedules.py --list
  python scripts/qstash_schedules.py --sync --backend-url https://stayos-api.onrender.com
  python scripts/qstash_schedules.py --delete
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import quote

import httpx

if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.modules.automation.qstash import QSTASH_SCHEDULES


def _schedule_id(job_name: str) -> str:
    return f"stayos-{job_name}"


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def list_schedules(qstash_url: str, token: str) -> int:
    resp = httpx.get(
        f"{qstash_url.rstrip('/')}/v2/schedules",
        headers=_auth_headers(token),
        timeout=15.0,
    )
    resp.raise_for_status()
    items = resp.json()
    if not items:
        print("No QStash schedules registered.")
        return 0
    for item in items:
        print(
            f"- {item.get('scheduleId')}: cron={item.get('cron')} -> {item.get('destination')}"
        )
    return 0


def sync_schedules(qstash_url: str, token: str, backend_url: str) -> int:
    base = backend_url.strip().rstrip("/")
    if not base.startswith("https://"):
        raise ValueError("backend-url must be a public https:// URL")
    for job_name, meta in QSTASH_SCHEDULES.items():
        dest = f"{base}/api/v1/internal/qstash/{job_name}"
        encoded_dest = quote(dest, safe=":/")
        sid = _schedule_id(job_name)
        resp = httpx.post(
            f"{qstash_url.rstrip('/')}/v2/schedules/{encoded_dest}",
            headers={
                **_auth_headers(token),
                "Upstash-Cron": meta["cron"],
                "Upstash-Schedule-Id": sid,
                "Upstash-Retries": "3",
                "Content-Type": "application/json",
            },
            json={},
            timeout=15.0,
        )
        resp.raise_for_status()
        print(f"Synced {sid}: cron='{meta['cron']}' -> {dest}")
    return 0


def delete_schedules(qstash_url: str, token: str) -> int:
    for job_name in QSTASH_SCHEDULES:
        sid = _schedule_id(job_name)
        resp = httpx.delete(
            f"{qstash_url.rstrip('/')}/v2/schedules/{sid}",
            headers=_auth_headers(token),
            timeout=15.0,
        )
        if resp.status_code == 404:
            print(f"Skipped {sid} (not registered)")
            continue
        resp.raise_for_status()
        print(f"Deleted {sid}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="StayOS QStash schedule manager")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", action="store_true", help="List registered schedules")
    group.add_argument(
        "--sync", action="store_true", help="Create or update all 4 StayOS schedules"
    )
    group.add_argument("--delete", action="store_true", help="Remove StayOS schedules")
    parser.add_argument(
        "--backend-url",
        default="",
        help="Public HTTPS base URL of deployed StayOS API (defaults to BACKEND_PUBLIC_URL)",
    )
    args = parser.parse_args()

    settings = get_settings()
    if not settings.qstash_token:
        print("Error: QSTASH_TOKEN is not set in environment/.env", file=sys.stderr)
        return 1

    if args.list:
        return list_schedules(settings.qstash_url, settings.qstash_token)
    if args.sync:
        target_url = args.backend_url or settings.backend_public_url
        if not target_url:
            print(
                "Error: provide --backend-url https://<your-api>.onrender.com or set BACKEND_PUBLIC_URL",
                file=sys.stderr,
            )
            return 1
        return sync_schedules(settings.qstash_url, settings.qstash_token, target_url)
    return delete_schedules(settings.qstash_url, settings.qstash_token)


if __name__ == "__main__":
    raise SystemExit(main())
