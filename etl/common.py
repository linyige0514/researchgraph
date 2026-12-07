"""Shared helpers: config, run directories, IDs, hashing, JSONL I/O."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Iterable, Iterator

import yaml

ROOT = Path(__file__).resolve().parent.parent

# OpenAlex entity prefixes -> our collections
PREFIX_TO_COLLECTION = {
    "W": "papers",
    "A": "authors",
    "I": "institutions",
    "T": "topics",
    "S": "sources",
}
DOC_COLLECTIONS = ["papers", "authors", "institutions", "topics", "sources"]
EDGE_COLLECTIONS = {
    # name: (from collection, to collection)
    "WROTE": ("authors", "papers"),
    "CITES": ("papers", "papers"),
    "AFFILIATED_WITH": ("authors", "institutions"),
    "HAS_TOPIC": ("papers", "topics"),
    "PUBLISHED_IN": ("papers", "sources"),
}
# Uniqueness tuple per edge collection (also used to derive the deterministic _key)
EDGE_UNIQUE_FIELDS = {
    "WROTE": ["_from", "_to"],
    "CITES": ["_from", "_to"],
    "AFFILIATED_WITH": ["_from", "_to", "evidence_paper_id"],
    "HAS_TOPIC": ["_from", "_to"],
    "PUBLISHED_IN": ["_from"],
}

_ID_RE = re.compile(r"^(?:https?://openalex\.org/)?([WAITS])(\d+)$", re.IGNORECASE)


def load_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass


def load_config(path: str | Path | None = None) -> dict:
    path = Path(path) if path else ROOT / "config.yaml"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_run_id() -> str:
    return "run_" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def data_dir(cfg: dict) -> Path:
    p = Path(cfg["paths"]["data_dir"])
    if not p.is_absolute():
        p = ROOT / p
    return p


def run_dir(cfg: dict, run_id: str) -> Path:
    p = data_dir(cfg) / "runs" / run_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def latest_run_id(cfg: dict) -> str | None:
    runs = data_dir(cfg) / "runs"
    if not runs.exists():
        return None
    ids = sorted(p.name for p in runs.iterdir() if p.is_dir())
    return ids[-1] if ids else None


def parse_openalex_id(value: Any, expected_prefix: str | None = None) -> str | None:
    """'https://openalex.org/W123' or 'W123' -> 'W123'. Returns None if invalid."""
    if not isinstance(value, str):
        return None
    m = _ID_RE.match(value.strip())
    if not m:
        return None
    key = m.group(1).upper() + m.group(2)
    if expected_prefix and key[0] != expected_prefix:
        return None
    return key


def canonical_url(key: str) -> str:
    return f"https://openalex.org/{key}"


def short_id(value: Any) -> str | None:
    """For nested ids like subfield/field/domain URLs: 'https://openalex.org/subfields/1702' -> '1702'."""
    if not isinstance(value, str) or not value:
        return None
    return value.rstrip("/").rsplit("/", 1)[-1]


def normalize_title(t) -> str:
    """Lowercase, keep letters/digits only: used to detect the same work loaded twice."""
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip() if isinstance(t, str) or t is None else ""


def edge_key(fields: Iterable[Any]) -> str:
    raw = "|".join("" if v is None else str(v) for v in fields)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:24]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_jsonl(path: Path, rows: Iterable[dict]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    return n


def append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> Iterator[dict]:
    if not path.exists():
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)  # atomic, so checkpoints are never half-written


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)
