# ResearchGraph data contract (what the ETL guarantees)

For Members 2–4. Field names and types follow the P2 design.

## IDs
- `_key` = OpenAlex ID suffix: `W123` (papers), `A…` (authors), `I…` (institutions), `T…` (topics), `S…` (sources).
- `openalex_id` = canonical URL `https://openalex.org/W123` (unique index).
- Handles are `papers/W123`, etc. Edges store handles in `_from` / `_to`.
- Edge `_key` = SHA-1 (24 hex) of the uniqueness tuple, so reruns never duplicate.

## Common fields (all 5 document collections)
`_key`, `openalex_id`, `ingested_at` (UTC ISO), `source_updated_date` (papers only, else null), `last_seen_run_id`.

## papers
| field | type | notes |
|---|---|---|
| title | string/null | whitespace normalized |
| publication_year | int/null | |
| publication_date | string/null | `YYYY-MM-DD` |
| doi | string/null | full `https://doi.org/...` URL as supplied |
| abstract_text | string/null | rebuilt from OpenAlex inverted index; null if absent, never invented |
| cited_by_count | int/null | OpenAlex source-wide count, NOT loaded in-degree |
| work_type | string/null | article / preprint / review … |
| is_external | bool | true = referenced work outside core corpus |
| is_stub | bool | true = minimal record (identity + provenance, maybe title/year if enriched) |
| is_active | bool | true only for current core works |
| embedding | number[384]/null (all-MiniLM-L6-v2) | core papers with a title or abstract |
| embedding_model / embedding_text_hash / embedding_updated_at | string/null | |

**Core-corpus filter:** `FILTER p.is_external == false AND p.is_active == true`

## Other collections
- authors: `display_name`, `orcid` (URL as supplied). Identity is the ID, never the name.
- institutions: `display_name`, `country_code`, `institution_type`
- topics: `display_name`, `subfield_id`, `field_id`, `domain_id` (bare ids such as `1702`)
- sources: `display_name`, `source_type`, `issn_l`

## Edges (named graph `research_graph`)
| edge | direction | extra fields | unique on |
|---|---|---|---|
| WROTE | authors → papers | author_position, is_corresponding | _from,_to |
| CITES | papers → papers (citing → cited) | origin_work_id | _from,_to |
| AFFILIATED_WITH | authors → institutions | evidence_paper_id, publication_year | _from,_to,evidence_paper_id |
| HAS_TOPIC | papers → topics | score | _from,_to |
| PUBLISHED_IN | papers → sources (primary only) | primary_location=true | _from (0..1 per paper) |

## Counting rules
- Coauthor strength = number of distinct shared core papers (no COAUTHOR collection).
- Institution paper counts = distinct `evidence_paper_id`; restrict to active core papers.
- AFFILIATED_WITH is an observation from one paper, not current employment.
- Citation paths stop at stubs; "no path" means no path in the loaded graph.

## Guarantees checked by `verify`
Zero dangling edges, no self-citations, ≤1 PUBLISHED_IN per paper, every vector has the configured
model and dimension, and core counts by year in the DB match the manifest.

## Access
The app and agent connect with the read-only user (`ARANGO_APP_USER`). Only the ETL writes.
