"""Measure the frozen classifier against the 50 hand labels.

Records which classifier commit was scored, so the headline numbers can be tied to the
`classifier-v1` tag (DECISIONS.md D9). Zero denominators are reported as undefined.
"""
from __future__ import annotations

import json
import math
import subprocess

import pandas as pd

from .config import LABELS, OUTPUT, PROCESSED, ROOT

CLASSES = ["operating", "fund", "spv", "shell_holding"]
LABEL_FILE = LABELS / "labelled_50.csv"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(c - h, 3), round(c + h, 3)


def _git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def classifier_version() -> dict:
    """Is the classify.py being scored byte-identical to the one at tag classifier-v1?"""
    head_blob = _git("hash-object", "src/wealthgraph/classify.py")
    tag_blob = _git("rev-parse", "classifier-v1:src/wealthgraph/classify.py")
    if head_blob is None or tag_blob is None:  # e.g. a zip/shared-folder copy without .git (audit A5-recheck)
        frozen = None
    else:
        frozen = head_blob == tag_blob
    return {"classify_py_blob": head_blob, "classifier_v1_blob": tag_blob, "is_frozen_v1": frozen,
            "tag_commit": _git("rev-list", "-n", "1", "classifier-v1")}


def metrics(df: pd.DataFrame) -> dict:
    out = {"n": int(len(df)), "accuracy": round(float((df.label == df.pred).mean()), 3) if len(df) else None,
           "per_class": {}}
    for c in CLASSES:
        tp = int(((df.pred == c) & (df.label == c)).sum())
        n_pred = int((df.pred == c).sum())
        n_true = int((df.label == c).sum())
        out["per_class"][c] = {
            "support_true": n_true, "predicted": n_pred, "tp": tp,
            "precision": round(tp / n_pred, 3) if n_pred else "undefined (0 predicted)",
            "precision_ci95": wilson(tp, n_pred),
            "recall": round(tp / n_true, 3) if n_true else "undefined (0 true)",
            "recall_ci95": wilson(tp, n_true),
        }
    out["confusion"] = pd.crosstab(df.label, df.pred).reindex(index=CLASSES, columns=CLASSES, fill_value=0).to_dict()
    return out


def run() -> dict | None:
    if not LABEL_FILE.exists():
        print(f"[evaluate] {LABEL_FILE.relative_to(ROOT)} not found: skipping evaluation")
        return None
    labels = pd.read_csv(LABEL_FILE, dtype={"cik": str})
    labels["label"] = labels.label.astype(str).str.strip().str.lower()
    bad = labels[~labels.label.isin(CLASSES)]
    if len(bad):
        raise SystemExit(f"[evaluate] {len(bad)} rows have a label outside {CLASSES}: {bad.cik.tolist()[:5]}")
    pred = pd.read_csv(PROCESSED / "classified_issuers.csv", dtype={"cik": str})
    df = labels[["cik", "entity_name", "label", "label_confidence", "label_note"]].merge(
        pred[["cik", "pred", "confidence", "reason"]], on="cik", how="left", validate="one_to_one")
    if df.pred.isna().any():
        raise SystemExit("[evaluate] some labelled issuers have no prediction: sample/label mismatch")
    amb = df.label_confidence.astype(str).str.lower().str.startswith("amb")
    version = classifier_version()
    result = {
        "classifier": version,
        "headline_note": ("v1 frozen before labels were read" if version["is_frozen_v1"] is True
                          else "freeze not verifiable in this repo (tag classifier-v1 absent: history squashed for "
                               "submission); verified in the development history, see DECISIONS.md D13 and A5"
                          if version["is_frozen_v1"] is None
                          else "WARNING: classify.py differs from classifier-v1; these are post-freeze (v2) numbers"),
        "all_labels": metrics(df),
        "clear_labels_only": metrics(df[~amb]),
        "n_ambiguous_labels": int(amb.sum()),
        "by_prediction_confidence": {c: metrics(df[df.confidence == c])["accuracy"] for c in ("high", "low")},
    }
    OUTPUT.mkdir(exist_ok=True)
    tag = "v2_post_freeze" if version["is_frozen_v1"] is False else "v1"
    (OUTPUT / f"eval_{tag}.json").write_text(json.dumps(result, indent=2, default=str))
    df[df.label != df.pred].to_csv(OUTPUT / f"eval_{tag}_errors.csv", index=False)
    print(f"[evaluate] {tag}: n={len(df)} accuracy={result['all_labels']['accuracy']} "
          f"ambiguous={result['n_ambiguous_labels']} -> output/eval_{tag}.json")
    return result
