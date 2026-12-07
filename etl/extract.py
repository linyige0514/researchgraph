"""Extract: select the core corpus from OpenAlex, retain raw responses, checkpoint pagination."""
from __future__ import annotations

import copy
import datetime as dt
import logging
from pathlib import Path

from .common import (normalize_title, parse_openalex_id, read_json, read_jsonl, run_dir, utc_now,
                     write_json, write_jsonl)
from .openalex import AUTHORSHIP_TRUNCATION_LIMIT, OpenAlexClient

log = logging.getLogger(__name__)
TOPIC_CHUNK = 50  # OpenAlex OR-filters accept up to 100 values; stay well under


def _year_windows(from_date: str, to_date: str) -> list[tuple[int, str, str]]:
    f, t = dt.date.fromisoformat(from_date), dt.date.fromisoformat(to_date)
    out = []
    for y in range(f.year, t.year + 1):
        start = max(f, dt.date(y, 1, 1))
        end = min(t, dt.date(y, 12, 31))
        out.append((y, start.isoformat(), end.isoformat()))
    return out


def _quotas(limit: int, n: int) -> list[int]:
    base, rem = divmod(limit, n)
    return [base + (1 if i < rem else 0) for i in range(n)]


def _sort_key(work: dict) -> tuple:
    # Deterministic: most cited first, then numeric OpenAlex ID
    key = parse_openalex_id(work.get("id")) or "W0"
    return (-(work.get("cited_by_count") or 0), int(key[1:]))


def _window_filter(topic_chunk: list[str], start: str, end: str, types: list[str]) -> str:
    parts = ["topics.id:" + "|".join(topic_chunk),
             f"from_publication_date:{start}",
             f"to_publication_date:{end}"]
    if types:
        parts.append("type:" + "|".join(types))
    return ",".join(parts)


def run_extract(cfg: dict, run_id: str, client: OpenAlexClient | None = None,
                limit_override: int | None = None,
                from_manifest_run: str | None = None) -> dict:
    """Run (or resume) extraction for run_id. Returns the manifest dict."""
    client = client or OpenAlexClient(cfg)
    rdir = run_dir(cfg, run_id)
    raw = rdir / "raw"
    state_path = rdir / "extract_state.json"
    state = read_json(state_path, default={"windows": {}, "stub_batches_done": []})
    corpus = copy.deepcopy(cfg["corpus"])
    if limit_override:
        corpus["core_work_limit"] = int(limit_override)

    if from_manifest_run:
        core, missing = _refetch_tracked(cfg, client, from_manifest_run, raw)
        mode = "refresh_tracked"
    else:
        core = _select_corpus(corpus, client, raw, state, state_path)
        missing = []
        mode = "select"

    core = _complete_truncated_authors(core, client, raw)
    write_jsonl(rdir / "works_core.jsonl", core)

    core_ids = {parse_openalex_id(w["id"]) for w in core}
    stub_ids = sorted({k for w in core for r in (w.get("referenced_works") or [])
                       if (k := parse_openalex_id(r, "W")) and k not in core_ids},
                      key=lambda k: int(k[1:]))
    if cfg["openalex"].get("enrich_stubs"):
        _enrich_stubs(stub_ids, client, raw, rdir, state, state_path)

    manifest = {
        "run_id": run_id,
        "mode": mode,
        "schema_version": cfg.get("schema_version"),
        "retrieved_at": utc_now(),
        "corpus_config": corpus,
        "source_run_for_refresh": from_manifest_run,
        "core_count": len(core),
        "core_ids": sorted(core_ids, key=lambda k: int(k[1:])),
        "external_reference_count": len(stub_ids),
        "counts_by_year": _counts_by_year(core),
        "source_totals_by_window": {k: v.get("source_total") for k, v in state["windows"].items()},
        "missing_on_refresh": missing,
        "dedup_decisions": state.get("dedup_decisions", []) if mode == "select" else [],
        "openalex_requests": client.request_count,
    }
    write_json(rdir / "manifest.json", manifest)
    log.info("Extract done: %d core works, %d external references, %d requests",
             len(core), len(stub_ids), client.request_count)
    return manifest


def _counts_by_year(works: list[dict]) -> dict:
    out: dict[str, int] = {}
    for w in works:
        y = str(w.get("publication_year"))
        out[y] = out.get(y, 0) + 1
    return dict(sorted(out.items()))


def _select_corpus(corpus: dict, client: OpenAlexClient, raw: Path,
                   state: dict, state_path: Path) -> list[dict]:
    topics = [t for t in (parse_openalex_id(x, "T") for x in corpus.get("topic_ids") or []) if t]
    if not topics:
        raise SystemExit("config.yaml corpus.topic_ids is empty. Run `python -m etl.cli list-topics`, "
                         "review the candidates with the team, and add the accepted IDs.")
    limit = int(corpus["core_work_limit"])
    buffer = int(corpus.get("fetch_buffer_per_year", 50))
    types = corpus.get("work_types") or []
    sort = corpus.get("order_within_year") or "cited_by_count:desc"

    if corpus.get("per_year_quota", True):
        windows = _year_windows(corpus["from_date"], corpus["to_date"])
        quotas = _quotas(limit, len(windows))
    else:
        windows = [(0, corpus["from_date"], corpus["to_date"])]
        quotas = [limit]

    pools: list[tuple] = []
    for (year, start, end), quota in zip(windows, quotas):
        candidates: dict[str, dict] = {}
        chunks = [topics[i:i + TOPIC_CHUNK] for i in range(0, len(topics), TOPIC_CHUNK)]
        for ci, chunk in enumerate(chunks):
            wkey = f"{year}_c{ci}"
            ws = state["windows"].setdefault(wkey, {"cursor": "*", "pages": 0, "fetched": 0, "done": False})
            target = quota + buffer
            filt = _window_filter(chunk, start, end, types)
            while not ws["done"]:
                page_iter = client.iter_works(filt, sort, cursor=ws["cursor"], max_results=1)
                page, next_cursor = next(page_iter)
                ws["pages"] += 1
                write_json(raw / "works" / f"{wkey}_p{ws['pages']:04d}.json", page)
                n = len(page.get("results", []))
                ws["fetched"] += n
                ws["source_total"] = page.get("meta", {}).get("count")
                ws["cursor"] = next_cursor
                ws["done"] = (not next_cursor) or n == 0 or ws["fetched"] >= target
                write_json(state_path, state)  # checkpoint after every saved page
            # Rebuild candidates from saved raw pages (makes resume exact)
            for p in sorted((raw / "works").glob(f"{wkey}_p*.json")):
                for w in read_json(p).get("results", []):
                    k = parse_openalex_id(w.get("id"), "W")
                    if k:
                        candidates.setdefault(k, w)  # dedup topic-chunk union by ID
        pools.append((year, quota, candidates))

    selected, decisions = select_unique(pools, corpus.get("known_duplicates") or [],
                                        corpus.get("exclude_work_ids") or [])
    for year, quota, candidates in pools:
        n = sum(1 for w in selected if w["_window"] == year)
        log.info("Window %s: %d candidates -> %d selected (quota %d)", year or "all", len(candidates), n, quota)
    if decisions:
        log.info("Deduplication: %d duplicate works skipped, %d excluded by config",
                 sum(d["reason"] != "excluded_by_config" for d in decisions),
                 sum(d["reason"] == "excluded_by_config" for d in decisions))
    state["dedup_decisions"] = decisions
    for w in selected:
        w.pop("_window", None)
    return selected


MIN_TITLE_KEY = 25  # very short generic titles ("Introduction") are never treated as duplicates


def select_unique(pools: list[tuple], known_duplicates: list, exclude_ids: list) -> tuple[list[dict], list[dict]]:
    """Fill each window's quota with distinct works.

    Candidates from all windows are visited from most to least cited. A work is skipped if a work
    already accepted shares its normalized title or is listed with it in `known_duplicates`
    (the arXiv preprint and the journal version of one paper are separate OpenAlex records, and
    can even fall in different years). The most-cited copy is kept, so citation edges attach to it,
    and the next-ranked candidate takes the freed slot. Returns (selected works, decisions log).
    """
    alias: dict[str, str] = {}
    for group in known_duplicates:
        ids = sorted({k for k in (parse_openalex_id(x, "W") for x in group) if k}, key=lambda k: int(k[1:]))
        for k in ids:
            alias[k] = "known:" + ids[0]
    excluded = {k for k in (parse_openalex_id(x, "W") for x in exclude_ids) if k}

    def group_of(key: str, w: dict) -> tuple[str, str]:
        if key in alias:
            return alias[key], "known_duplicate"
        t = normalize_title(w.get("title") or w.get("display_name"))
        return ("title:" + t, "same_title") if len(t) >= MIN_TITLE_KEY else ("id:" + key, "")

    quota = {year: q for year, q, _ in pools}
    filled = {year: 0 for year, _, _ in pools}
    everyone = [(year, w) for year, _, cands in pools for w in cands.values()]
    everyone.sort(key=lambda yw: _sort_key(yw[1]))
    taken: dict[str, str] = {}
    selected, decisions = [], []
    for year, w in everyone:
        key = parse_openalex_id(w.get("id"), "W")
        if not key:
            continue
        if key in excluded:
            decisions.append({"dropped": key, "kept": None, "reason": "excluded_by_config"})
            continue
        group, reason = group_of(key, w)
        if group in taken:
            decisions.append({"dropped": key, "kept": taken[group], "reason": reason,
                              "title": w.get("title"), "year": w.get("publication_year"),
                              "cited_by_count": w.get("cited_by_count")})
            continue
        if filled[year] >= quota[year]:
            continue
        taken[group] = key
        filled[year] += 1
        selected.append(dict(w, _window=year))
    selected.sort(key=lambda w: (str(w["_window"]), _sort_key(w)))
    return selected, decisions


def _refetch_tracked(cfg: dict, client: OpenAlexClient, source_run: str,
                     raw: Path) -> tuple[list[dict], list[str]]:
    src_manifest = read_json(run_dir(cfg, source_run) / "manifest.json")
    if not src_manifest:
        raise SystemExit(f"No manifest for run {source_run}")
    tracked = src_manifest["core_ids"]
    found: dict[str, dict] = {}
    for i in range(0, len(tracked), 50):
        batch_path = raw / "tracked" / f"batch_{i // 50:04d}.json"
        if batch_path.exists():
            results = read_json(batch_path)
        else:
            results = client.get_works_by_ids(tracked[i:i + 50])
            write_json(batch_path, results)
        for w in results:
            k = parse_openalex_id(w.get("id"), "W")
            if k:
                found[k] = w
    missing = [k for k in tracked if k not in found]
    if missing:
        log.warning("%d tracked works missing from API response; flagged for review, not deleted",
                    len(missing))
    return [found[k] for k in tracked if k in found], missing


def _complete_truncated_authors(core: list[dict], client: OpenAlexClient, raw: Path) -> list[dict]:
    out = []
    for w in core:
        if len(w.get("authorships") or []) >= AUTHORSHIP_TRUNCATION_LIMIT:
            k = parse_openalex_id(w["id"])
            path = raw / "details" / f"{k}.json"
            full = read_json(path)
            if full is None:
                full = client.get_work(k)
                write_json(path, full)
            log.info("Re-fetched %s for full authorship list (%d authors)",
                     k, len(full.get("authorships") or []))
            w = full
        out.append(w)
    return out


def _enrich_stubs(stub_ids: list[str], client: OpenAlexClient, raw: Path, rdir: Path,
                  state: dict, state_path: Path) -> None:
    done = set(state.get("stub_batches_done", []))
    for i in range(0, len(stub_ids), 50):
        b = i // 50
        if b in done:
            continue
        results = client.get_works_by_ids(stub_ids[i:i + 50], minimal=True)
        write_json(raw / "stubs" / f"batch_{b:05d}.json", results)
        done.add(b)
        state["stub_batches_done"] = sorted(done)
        write_json(state_path, state)
    rows = []
    for p in sorted((raw / "stubs").glob("batch_*.json")):
        rows.extend(read_json(p))
    write_jsonl(rdir / "stubs_enriched.jsonl", rows)


def list_topics(cfg: dict, subfields: list[str], out_path: Path,
                client: OpenAlexClient | None = None) -> int:
    """Write candidate topics for team review (CSV)."""
    import csv
    client = client or OpenAlexClient(cfg)
    rows = []
    for sf in subfields:
        for t in client.list_topics(sf):
            rows.append({
                "topic_id": parse_openalex_id(t.get("id"), "T"),
                "display_name": t.get("display_name"),
                "works_count": t.get("works_count"),
                "subfield": (t.get("subfield") or {}).get("display_name"),
                "field": (t.get("field") or {}).get("display_name"),
                "keywords": "; ".join(k if isinstance(k, str) else (k.get("display_name") or "") for k in (t.get("keywords") or [])[:8]),
                "include": "",
            })
    rows.sort(key=lambda r: -(r["works_count"] or 0))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["topic_id"])
        w.writeheader()
        w.writerows(rows)
    return len(rows)
