# ETL results

| Folder | What it is | Run ID |
|---|---|---|
| `final-3000-papers/` | **Final dataset** used by the app and demo: 3,000 core works (600 per year, 2021–2025) | run_20261206T231554Z |
| `test-run-100-papers/` | Test run (pilot) of 100 core works, used to check field mappings, data quality and embeddings before the full load | run_20261206T222951Z |

Both runs use the same 8 OpenAlex AI/ML topics:
T10181 Natural Language Processing Techniques, T10028 Topic Modeling,
T10320 Neural Networks and Applications, T10462 Reinforcement Learning in Robotics,
T11689 Adversarial Robustness in Machine Learning, T11307 Domain Adaptation and Few-Shot Learning,
T12026 Explainable Artificial Intelligence (XAI), T11273 Advanced Graph Neural Networks.

Embeddings: sentence-transformers/all-MiniLM-L6-v2 (384-dim, normalized).
Screenshots of the collections, a paper document and the graph view are in
`test-run-100-papers/screenshots/`; they look the same for the final run.

## P4: refresh, data-quality report and deduplication
`p4-quality-refresh-dedup/`: weekly refresh of the 3,000 tracked papers (run_20261207T021824Z: 0 missing,
0 stale edges, 3,000 embeddings reused), the data-quality report before and after deduplication, and the
deduplicated selection (run_20261207T023705Z: 8 duplicate works replaced, 600 per year kept).
The deduplicated run is the current dataset.
