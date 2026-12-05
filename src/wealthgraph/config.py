"""Central configuration: paths, sampling window, seeds. Nothing secret lives here."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"
LABELS = DATA / "labels"
OUTPUT = ROOT / "output"
SQL_DIR = Path(__file__).resolve().parent / "sql"

# Sampling window: 18 months back from the as-of date (D1 in DECISIONS.md).
AS_OF = date(2026, 12, 4)
WINDOW_START = date(2025, 6, 4)
SAMPLE_SIZE = 300
SEED = 20261204
N_TEST_ISSUERS = 50
N_DEV_ISSUERS = 15
N_SCORED = 30

SEC_RATE_PER_SEC = 6.0  # SEC fair-access limit is 10/s; stay well under.
WEB_RATE_PER_SEC = 3.0
GDELT_RATE_PER_SEC = 1 / 10.0  # GDELT asks for <=1 request per 5 s; at 6 s we still got 429s (E9)


@dataclass(frozen=True)
class Settings:
    sec_user_agent: str | None
    live: bool


def settings(live: bool) -> Settings:
    ua = os.environ.get("SEC_USER_AGENT")
    if live and not ua:
        raise SystemExit(
            "SEC_USER_AGENT is not set. SEC requires a descriptive User-Agent with a contact "
            'email, e.g.  export SEC_USER_AGENT="Your Name your.email@example.com"'
        )
    return Settings(sec_user_agent=ua, live=live)
