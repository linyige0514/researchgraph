# Data-quality report — run_20261207T023705Z

Generated 2026-12-07T02:42:39Z · 3000 active core papers

## 1. Field completeness (core papers)

| field | % present |
|---|---|
| title | 100.0 |
| abstract | 86.9 |
| doi | 99.7 |
| date | 100.0 |
| cited_by | 100.0 |
| embedding | 100.0 |
| venue | 100.0 |
| authors | 99.9 |
| topics | 100.0 |
| references | 99.6 |

| year | papers | abstract % | DOI % | median references |
|---|---|---|---|---|
| 2021 | 600 | 79.8 | 98.8 | 65.0 |
| 2022 | 600 | 80.7 | 100.0 | 72.0 |
| 2023 | 600 | 90.8 | 99.8 | 62.0 |
| 2024 | 600 | 90.7 | 100.0 | 76.0 |
| 2025 | 600 | 92.3 | 99.8 | 78.0 |

## 2. Relationship coverage per paper

| measure | min | median | mean | p90 | max |
|---|---|---|---|---|---|
| authors_per_paper | 0 | 5.0 | 10.84 | 16 | 1332 |
| topics_per_paper | 3 | 3.0 | 3.0 | 3 | 3 |
| references_per_paper | 0 | 70.0 | 109.76 | 239 | 1313 |
| cited_by_count | 133 | 414.0 | 837.9 | 1394 | 58165 |

- no authors: 3 papers (e.g. W2952370363, W4214841728, W4392894919)
- no references: 12 papers (e.g. W3128912454, W3185122822, W3199914841, W3211394146, W3212614734)
- no venue: 1 papers (e.g. W3205598877)

## 3. Entity quality

- Authors: 23860 (missing name: 0, with ORCID: 62.0%)
- Institutions: 2201 (missing name: 0, with country: 100.0%, with type: 100.0%)
- Sources: 585 (missing name: 0, with type: 100.0%, with ISSN-L: 97.4%)
- Top institution countries: US (402), CN (315), DE (167), GB (122), FR (115), IN (98), CA (62), IT (61)

## 4. Graph integrity and coverage

- authors without papers: 0
- institutions without affiliations: 0
- topics without papers: 0
- stubs not cited: 0
- Citation edges to core papers: 21685 (6.6%), to external stubs: 308947

Most-cited papers within the corpus:

| paper | year | cited in corpus | OpenAlex cited_by |
|---|---|---|---|
| W4327810158 GPT-4 Technical Report | 2023 | 510 | 58165 |
| W4322718191 LLaMA: Open and Efficient Foundation Language Models | 2023 | 355 | 30412 |
| W4384918448 Llama 2: Open Foundation and Fine-Tuned Chat Models | 2023 | 297 | 25026 |
| W4224308101 PaLM: Scaling Language Modeling with Pathways | 2022 | 260 | 9304 |
| W3177813494 Evaluating Large Language Models Trained on Code | 2021 | 245 | 16165 |
| W4226278401 Training language models to follow instructions with human feedback | 2022 | 201 | 10178 |
| W3210904070 Socratic guiding questions in synthetic arithmetic data: matched LoRA  | 2021 | 174 | 12545 |
| W4283026156 Emergent Abilities of Large Language Models | 2022 | 154 | 6947 |
| W4223908421 Training a Helpful and Harmless Assistant with Reinforcement Learning  | 2022 | 143 | 6195 |
| W4307079201 Scaling Instruction-Finetuned Language Models | 2022 | 140 | 6204 |

## 5. Duplicate detection

- Same DOI: 0 groups
- Same normalized title: 0 groups
- Near-identical embeddings (cosine ≥ 0.97): 0 pairs


## 6. Embeddings and retrieval check

- Papers with vectors: 3000, dimension 384, L2 norm range 1.0–1.0
- Mean precision@5 over 8 fixed queries: 1.0

| query | precision@5 | top result |
|---|---|---|
| graph neural networks for node classification | 1.0 | Graph neural networks (0.857) |
| adversarial attacks and robustness of deep networks | 1.0 | Adversarial Attacks and Defenses on Graphs (0.698) |
| explainable artificial intelligence and interpretability | 1.0 | Explainable artificial intelligence: a comprehensive review (0.838) |
| reinforcement learning for robot control | 1.0 | Reinforcement learning in robotic applications: a comprehens (0.746) |
| few-shot learning and domain adaptation | 1.0 | A Comprehensive Survey of Few-shot Learning: Evolution, Appl (0.708) |
| large language models | 1.0 | History, development, and principles of large language model (0.836) |
| neural machine translation | 1.0 | Progress in Machine Translation (0.714) |
| fairness and bias in machine learning | 1.0 | A clarification of the nuances in the fairness metrics lands (0.828) |

## 7. Quarantine

- transform · authorship_missing_or_invalid_author_id: 954
