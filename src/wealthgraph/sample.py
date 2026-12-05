"""Build the sampling frame from EDGAR quarterly form indexes and draw a seeded sample.

Why the index instead of the SEC Form D bulk data sets: the bulk sets are published quarterly with a
lag, so they miss the most recent months of the 18-month window (DECISIONS.md D1).
"""
from __future__ import annotations

import random
import re
from datetime import date

import pandas as pd

from .config import AS_OF, PROCESSED, RAW, SAMPLE_SIZE, SEED, WINDOW_START
from .http import Client

INDEX_URL = "https://www.sec.gov/Archives/edgar/full-index/{y}/QTR{q}/form.idx"
FORMD_TYPES = {"D", "D/A"}


def quarters(start: date, end: date) -> list[tuple[int, int]]:
    out, y, q = [], start.year, (start.month - 1) // 3 + 1
    while (y, q) <= (end.year, (end.month - 1) // 3 + 1):
        out.append((y, q))
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    return out


ROW = re.compile(r"^(?P<left>.+?)\s+(?P<cik>\d{1,10})\s+(?P<date>\d{4}-\d{2}-\d{2})\s+(?P<file>edgar/\S+)\s*$")


def parse_form_idx(text: str) -> pd.DataFrame:
    """Parse form.idx by anchoring on the right-hand columns (CIK, date, path), which have a fixed
    shape. Fixed-width offsets are NOT used: long company names overflow their column and shift the
    CIK (found in our first run: 16 corrupted CIKs -> HTTP 403; see DECISIONS.md, Errors found)."""
    rows = []
    for l in text.splitlines():
        m = ROW.match(l)
        if not m:
            continue
        left = m["left"].rstrip()
        parts = re.split(r"\s{2,}", left, maxsplit=1)
        form, name = (parts[0], parts[1]) if len(parts) == 2 else (left.split(" ", 1)[0], left.split(" ", 1)[-1])
        rows.append([form.strip(), name.strip(), m["cik"], m["date"], m["file"]])
    df = pd.DataFrame(rows, columns=["form_type", "company_name", "cik", "date_filed", "file_name"])
    if df.empty:
        raise ValueError("form.idx parsed to zero rows: index structure may have changed")
    return df


def build_frame(client: Client) -> tuple[pd.DataFrame, list[dict]]:
    frames, sources = [], []
    for y, q in quarters(WINDOW_START, AS_OF):
        url = INDEX_URL.format(y=y, q=q)
        f = client.get(url)
        if f is None:
            raise SystemExit(f"Core input missing: could not retrieve {url} (see data/raw/_failures.jsonl)")
        df = parse_form_idx(f.text())
        df = df[df.form_type.isin(FORMD_TYPES)]
        df["index_url"] = url
        df["index_retrieved_at"] = f.retrieved_at
        frames.append(df)
        sources.append({"url": url, "retrieved_at": f.retrieved_at, "formd_rows": len(df)})
    frame = pd.concat(frames, ignore_index=True)
    frame["date_filed"] = pd.to_datetime(frame.date_filed).dt.date
    frame = frame[(frame.date_filed >= WINDOW_START) & (frame.date_filed <= AS_OF)]
    frame["accession"] = frame.file_name.str.extract(r"(\d{10}-\d{2}-\d{6})")
    frame = frame.drop_duplicates("accession").sort_values("accession").reset_index(drop=True)
    return frame, sources


def draw_sample(frame: pd.DataFrame, n: int = SAMPLE_SIZE, seed: int = SEED) -> pd.DataFrame:
    """Uniform random sample of accessions (filings), seeded and order-independent."""
    rng = random.Random(seed)
    idx = sorted(rng.sample(range(len(frame)), n))
    return frame.iloc[idx].reset_index(drop=True)


FRAME_SNAPSHOT = RAW / "edgar_index_formd_rows.csv.gz"


def run(client: Client) -> pd.DataFrame:
    """Live: rebuild the frame from the quarterly indexes and snapshot only the Form D rows
    (the full index files are ~32 MB each and mostly other forms, so they are not committed).
    Offline: read the snapshot, which carries each row's index URL and retrieval time."""
    if client.live or not FRAME_SNAPSHOT.exists():
        frame, sources = build_frame(client)
        frame.to_csv(FRAME_SNAPSHOT, index=False, compression="gzip")
    else:
        frame = pd.read_csv(FRAME_SNAPSHOT, dtype={"cik": str})
        frame["date_filed"] = pd.to_datetime(frame.date_filed).dt.date
        sources = (frame.groupby(["index_url", "index_retrieved_at"]).size()
                   .rename("formd_rows").reset_index()
                   .rename(columns={"index_url": "url", "index_retrieved_at": "retrieved_at"})
                   .to_dict("records"))
    PROCESSED.mkdir(parents=True, exist_ok=True)
    frame_summary = frame.groupby("form_type").size().rename("n").reset_index()
    frame_summary.to_csv(PROCESSED / "frame_summary.csv", index=False)
    pd.DataFrame(sources).to_csv(PROCESSED / "frame_sources.csv", index=False)
    sample = draw_sample(frame)
    sample.to_csv(PROCESSED / "sample_filings.csv", index=False)
    print(f"[sample] frame={len(frame)} Form D/D-A filings {frame.date_filed.min()}..{frame.date_filed.max()}; "
          f"sample={len(sample)}")
    return sample
