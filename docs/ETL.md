# ETL pipeline (Member 1: Data / ETL — Linyi)

Pulls AI/ML works from OpenAlex, normalizes them into the P2 document + edge model, embeds
title + abstract with `text-embedding-3-small`, and loads everything into ArangoDB.
Every step is checkpointed, idempotent, and leaves a report you can show in P3/P4.

```
OpenAlex ──extract──▶ raw/ (every API page kept) ──transform──▶ normalized/ ──validate──▶ validated/
                                                                         │                 │
                                                              quarantine.jsonl     embed ──▶ embeddings.jsonl
                                                                                           │
                                                          ArangoDB ◀──load (upsert + reconcile)── verify ──▶ verify_report.json, spotcheck.md
```

## 1. One-time setup

```bash
pip install -r requirements.txt
cp .env.example .env        # fill in keys and passwords

# ArangoDB 3.12 with vector indexes enabled, persistent volume
docker run -d --name arangodb -p 8529:8529 \
  -e ARANGO_ROOT_PASSWORD=yourpassword \
  -v arangodb_data:/var/lib/arangodb3 \
  arangodb/arangodb:3.12 --experimental-vector-index

python -m etl.cli setup-db  # database, 5 doc + 5 edge collections, indexes, named graph, read-only app user
```

## 2. Choose the topic IDs (team decision)

```bash
python -m etl.cli list-topics --subfield 1702            # 1702 = Artificial Intelligence
python -m etl.cli list-topics --subfield 1702 --subfield 1707   # + Computer Vision, if the team wants it
```
This writes `data/topic_candidates.csv`. Mark the ones to keep, agree as a team, and paste the
accepted IDs into `config.yaml → corpus.topic_ids`.

## 3. Pilot (~100 works), then the full baseline

```bash
python -m etl.cli run --limit 100     # pilot: check field mappings, completeness, embeddings, runtime
python -m etl.cli status              # read the reports
python -m etl.cli run                 # full baseline (core_work_limit = 3000)
python -m etl.cli backup              # snapshot before handing off / before the demo
```
If a run is interrupted, resume it with `python -m etl.cli run --run-id <run_id>`.
Individual steps also run alone: `extract`, `transform`, `validate`, `embed`, `load`, `verify`.

## 4. Weekly refresh

```bash
python -m etl.cli refresh             # re-fetches the latest run's tracked IDs, then transform → verify
```
Changed papers are re-upserted; their old CITES / HAS_TOPIC / PUBLISHED_IN / WROTE /
AFFILIATED_WITH edges are removed only after the new set is fully loaded. Embeddings are
regenerated only when the title/abstract hash or model changes. Works missing from the API are
listed in `manifest.json → missing_on_refresh` for review, never deleted automatically.
A new `run` (full reselection) marks core papers that left the corpus `is_active = false`.

## What each run leaves in `data/runs/<run_id>/`

| File | Use |
|---|---|
| `manifest.json` | topic IDs, dates, cap, selected IDs, counts by year, source totals, request count |
| `raw/` | every API response, for replay and audit |
| `transform_report.json` | counts per collection, abstract coverage, quarantine reasons |
| `quarantine.jsonl` | every rejected record with its reason |
| `validate_report.json` | valid/input counts per collection; load refuses to run if this did not pass |
| `embed_report.json` | generated vs reused vectors |
| `load_report.json` | upserts, stale edges removed, papers deactivated |
| `verify_report.json` | dangling edges, cardinality, embedding consistency, trend counts vs manifest |
| `spotcheck.md` | 20 records compared field-by-field with their raw responses |

## Tests

```bash
python -m unittest -v      # offline: fake OpenAlex + fake embedder, no DB needed
```
Covers selection determinism and per-year quotas, abstract reconstruction, citation direction,
external stubs, self-citation / invalid-ID quarantine, authorship dedup, affiliation evidence,
PUBLISHED_IN 0..1, dangling-edge rejection, transform idempotence, embedding reuse and
re-embedding on text change, retry on 5xx, and checkpoint resume.

## Decisions to tell the team

1. **Corpus selection.** P2 said "deterministic order by publication date and ID". Taken literally,
   a 3,000 cap would fill up with January 2021 papers and break the trend charts. This pipeline
   instead splits the cap evenly across years (600 per year for 2021–2025), takes the most-cited
   works within each year, and breaks ties by ID. Reproducibility comes from the manifest, which
   stores the exact selected IDs; `refresh` re-fetches those same IDs.
2. **`is_active`** is true only for works currently in the core corpus. Core filter for every
   analytics query: `p.is_external == false AND p.is_active == true`.
3. **Stub enrichment** (`openalex.enrich_stubs`) is off by default. ~3,000 core works can reference
   ~50k–100k outside works, which means one request per 50 stubs. Turn it on if the citation views need
   titles for stubs.
4. **Vector index** creation is included (`vector-index` command / `arango.vector_index.enabled`),
   but Member 2 owns its parameters. Stubs have no embedding, so the index is created as sparse.
