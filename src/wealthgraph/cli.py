"""Single entry point.

    python -m wealthgraph all          # offline: rebuild every output from data/raw + data/labels
    python -m wealthgraph all --live   # re-fetch sources (needs SEC_USER_AGENT), then rebuild
    python -m wealthgraph <stage> [--live]
"""
from __future__ import annotations

import argparse

import pandas as pd

from . import config
from .config import GDELT_RATE_PER_SEC, PROCESSED, SEC_RATE_PER_SEC, WEB_RATE_PER_SEC
from .http import Client

# Stages are added only once they exist and have been audited (CLAUDE.md gating).
STAGES = ["sample", "formd", "labelsheet", "classify", "evaluate", "web", "press", "coverage", "score"]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="wealthgraph")
    ap.add_argument("stage", choices=STAGES + ["all"])
    ap.add_argument("--live", action="store_true", help="fetch from the network instead of the saved cache")
    args = ap.parse_args(argv)
    s = config.settings(args.live)
    sec = Client(s.sec_user_agent, s.live, SEC_RATE_PER_SEC, "sec")
    web_ua = "Mozilla/5.0 (compatible; WealthGraphCaseStudy/0.1; research; respects robots.txt)"
    web = Client(web_ua, s.live, WEB_RATE_PER_SEC, "web")
    todo = STAGES if args.stage == "all" else [args.stage]

    def load(name: str) -> pd.DataFrame:
        return pd.read_csv(PROCESSED / name, dtype={"cik": str})

    for stage in todo:
        if stage == "sample":
            from . import sample
            sample.run(sec)
        elif stage == "formd":
            from . import formd
            formd.run(sec, load("sample_filings.csv"))
        elif stage == "labelsheet":
            from . import labelsheet
            labelsheet.run()
        elif stage == "classify":
            from . import classify
            classify.run()
        elif stage == "coverage":
            from . import coverage
            coverage.run()
        elif stage == "evaluate":
            from . import evaluate
            evaluate.run()
        elif stage == "web":
            from . import web as web_source
            web_source.run(web)
        elif stage == "press":
            from . import press
            gdelt = Client(web_ua, s.live, GDELT_RATE_PER_SEC, "gdelt")
            press.run(gdelt, web)
        elif stage == "score":
            from . import score
            score.run()


if __name__ == "__main__":
    main()
