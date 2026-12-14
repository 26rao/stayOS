from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("db_uri_with_password", re.compile(r"postgres(?:ql)?(?:\+psycopg)?://[^\s:@]+:[^\s@]+@")),
    ("redis_uri_with_password", re.compile(r"rediss?://[^\s:@]+:[^\s@]+@")),
    ("private_key_header", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("jwt_token", re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("openai_api_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("groq_api_key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b")),
)

_ALLOWLIST_SUBSTRINGS = (
    "REPLACE_WITH_",
    "<DB_PASSWORD>",
    "<TEST_PASSWORD>",
    "<UPSTASH_PASSWORD>",
    "demo_secret",
    "test-rzp-webhook-secret",
    "postgres.abc:secret@",
    "u:p@db.abc.supabase.co",
    "stayos:stayos@localhost",
    "default:tok@eu1.upstash.io",
    "stayos_ci_password",
    "user:secretpw@db.example.com",
    "gsk_test_dummy_key",
)


def scan_tracked_files(repo_root: Path = _REPO_ROOT) -> list[dict[str, str]]:
    tracked = subprocess.check_output(
        ["git", "ls-files"], cwd=repo_root, text=True
    ).splitlines()
    findings: list[dict[str, str]] = []
    for rel_path in tracked:
        if rel_path.endswith((".png", ".jpg", ".svg", ".ico", ".woff2")):
            continue
        full_path = repo_root / rel_path
        if not full_path.is_file():
            continue
        content = full_path.read_text(encoding="utf-8", errors="ignore")
        for line_no, line in enumerate(content.splitlines(), start=1):
            if any(marker in line for marker in _ALLOWLIST_SUBSTRINGS):
                continue
            for rule_name, pattern in _SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append(
                        {
                            "file": rel_path,
                            "line": str(line_no),
                            "rule": rule_name,
                        }
                    )
    return findings


def main() -> int:
    findings = scan_tracked_files()
    if findings:
        print(f"SECRET_SCAN_FAILED: {len(findings)} potential secret(s) detected:")
        for item in findings:
            print(f"  - {item['file']}:{item['line']} [{item['rule']}]")
        return 1
    print("SECRET_SCAN_PASSED: 0 exposed secrets across tracked files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
