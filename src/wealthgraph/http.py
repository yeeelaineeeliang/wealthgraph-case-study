"""One polite HTTP client with a provenance-preserving disk cache.

Every successful response is stored under data/raw/http/<host>/<sha1>.body and appended to
data/raw/http/manifest.jsonl with its URL, status, retrieval timestamp and local path.
Offline mode (the default run) only reads from this cache, so outputs are reproducible.
Failures are appended to data/raw/_failures.jsonl and never crash optional collectors.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

from .config import RAW, ROOT

CACHE_DIR = RAW / "http"
MANIFEST = CACHE_DIR / "manifest.jsonl"
FAILURES = RAW / "_failures.jsonl"
RETRY_STATUS = {429, 500, 502, 503, 504}


@dataclass
class Fetched:
    url: str
    status: int
    retrieved_at: str  # ISO-8601 UTC
    path: Path
    final_url: str = ""  # after redirects; differs from url when a domain redirects elsewhere

    def text(self) -> str:
        return self.path.read_text(encoding="utf-8", errors="replace")

    def json(self):
        return json.loads(self.text())


def host_of(url: str) -> str:
    """Hostname without port or leading 'www.' (audit A3: comparing netloc let 'prnewswire.com:443' slip through)."""
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def _key(url: str) -> Path:
    host = urlparse(url).netloc.replace(":", "_") or "local"
    return CACHE_DIR / host / (hashlib.sha1(url.encode()).hexdigest() + ".body")


def _load_manifest() -> dict[str, dict]:
    index: dict[str, dict] = {}
    if MANIFEST.exists():
        for line in MANIFEST.read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                rec["path"] = str(ROOT / rec["path"]) if rec.get("path") else None
                index[rec["url"]] = rec  # last write wins
    return index


def log_failure(source: str, url: str, reason: str) -> None:
    FAILURES.parent.mkdir(parents=True, exist_ok=True)
    with FAILURES.open("a") as f:
        f.write(json.dumps({"source": source, "url": url, "reason": reason,
                            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")


class Client:
    def __init__(self, user_agent: str | None, live: bool, rate_per_sec: float, source: str):
        self.live = live
        self.source = source
        self.min_interval = 1.0 / rate_per_sec
        self._last = 0.0
        self._lock = threading.Lock()
        self.session = requests.Session()
        if user_agent:
            self.session.headers["User-Agent"] = user_agent
        self.session.headers["Accept-Encoding"] = "gzip, deflate"
        self.manifest = _load_manifest()
        self.offline_misses: list[str] = []

    def _throttle(self) -> None:
        with self._lock:
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()

    def get(self, url: str, *, refresh: bool = False, timeout: float = 20.0,
            max_tries: int = 4, backoff: float = 1.0) -> Fetched | None:
        """Return a cached or freshly fetched 200 response, or None.

        Failures (non-200 after retries, network errors) are recorded in the manifest as negative
        entries with path=None, so an offline replay sees exactly the same successes AND failures
        as the live run that produced the cache (DECISIONS.md E5). `refresh=True` re-fetches.
        Transient failures (429/5xx) are retried by a later LIVE run; permanent ones are not (E9).
        """
        rec = self.manifest.get(url)
        if rec and not refresh:
            if rec.get("path") and Path(rec["path"]).exists():
                return Fetched(url, rec["status"], rec["retrieved_at"], Path(rec["path"]), rec.get("final_url") or url)
            transient = rec.get("status") in RETRY_STATUS
            if rec.get("path") is None and not (self.live and transient):
                return None  # cached failure: permanent ones always replay; transient ones (429/5xx) replay offline only
        if not self.live:
            # A cache miss is not a retrieval event: never write it into the raw failure log (E11),
            # otherwise every offline run would mutate data/raw. Callers report it via their own status.
            self.offline_misses.append(url)
            return None
        delay = backoff
        last_err, last_status = "", 0
        for _ in range(max_tries):
            self._throttle()
            try:
                r = self.session.get(url, timeout=timeout)
            except requests.RequestException as e:  # network error: retry
                last_err, last_status = f"{type(e).__name__}: {str(e)[:200]}", 0
            else:
                if r.status_code == 200:
                    return self._store(url, r)
                last_err, last_status = f"HTTP {r.status_code}", r.status_code
                if r.status_code not in RETRY_STATUS:
                    break
                ra = r.headers.get("Retry-After")
                if ra and ra.isdigit():
                    delay = max(delay, float(ra))
            time.sleep(delay)
            delay *= 2
        log_failure(self.source, url, last_err)
        self._append({"url": url, "status": last_status, "error": last_err, "path": None,
                      "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        return None

    def _append(self, rel: dict) -> None:
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        with MANIFEST.open("a") as f:
            f.write(json.dumps(rel) + "\n")
        self.manifest[rel["url"]] = {**rel, "path": str(ROOT / rel["path"]) if rel.get("path") else None}

    def _store(self, url: str, r: requests.Response) -> Fetched:
        path = _key(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
        retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        # Manifest stores paths relative to the repo root so the cache works on any machine.
        self._append({"url": url, "status": r.status_code, "retrieved_at": retrieved_at,
                      "path": str(path.relative_to(ROOT)), "final_url": r.url,
                      "content_type": r.headers.get("Content-Type", "")})
        return Fetched(url, r.status_code, retrieved_at, path, r.url)
