# Data-quality report — run_20261207T021824Z

Generated 2026-12-07T02:25:26Z · 3000 active core papers

## 1. Field completeness (core papers)

| field | % present |
|---|---|
| title | 100.0 |
| abstract | 86.9 |
| doi | 99.6 |
| date | 100.0 |
| cited_by | 100.0 |
| embedding | 100.0 |
| venue | 100.0 |
| authors | 99.9 |
| topics | 100.0 |
| references | 99.5 |

| year | papers | abstract % | DOI % | median references |
|---|---|---|---|---|
| 2021 | 600 | 79.8 | 98.8 | 65.0 |
| 2022 | 600 | 80.7 | 100.0 | 72.0 |
| 2023 | 600 | 90.8 | 99.5 | 62.5 |
| 2024 | 600 | 90.7 | 100.0 | 76.0 |
| 2025 | 600 | 92.3 | 99.7 | 78.5 |

## 2. Relationship coverage per paper

| measure | min | median | mean | p90 | max |
|---|---|---|---|---|---|
| authors_per_paper | 0 | 5.0 | 11.02 | 16 | 1332 |
| topics_per_paper | 3 | 3.0 | 3.0 | 3 | 3 |
| references_per_paper | 0 | 70.0 | 110.01 | 239 | 1313 |
| cited_by_count | 133 | 415.5 | 838.95 | 1397 | 58165 |

- no authors: 3 papers (e.g. W2952370363, W4214841728, W4392894919)
- no references: 14 papers (e.g. W3128912454, W3185122822, W3199914841, W3211394146, W3212614734)
- no venue: 1 papers (e.g. W3205598877)

## 3. Entity quality

- Authors: 23841 (missing name: 0, with ORCID: 62.0%)
- Institutions: 2197 (missing name: 0, with country: 100.0%, with type: 100.0%)
- Sources: 583 (missing name: 0, with type: 100.0%, with ISSN-L: 97.4%)
- Top institution countries: US (401), CN (315), DE (167), GB (122), FR (115), IN (98), CA (62), IT (61)

## 4. Graph integrity and coverage

- authors without papers: 0
- institutions without affiliations: 0
- topics without papers: 0
- stubs not cited: 0
- Citation edges to core papers: 21632 (6.6%), to external stubs: 308403

Most-cited papers within the corpus:

| paper | year | cited in corpus | OpenAlex cited_by |
|---|---|---|---|
| W4327810158 GPT-4 Technical Report | 2023 | 508 | 58165 |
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
- Same normalized title: 6 groups
- Near-identical embeddings (cosine ≥ 0.97): 3 pairs

| same-title group | years | DOIs |
|---|---|---|
| W4320003957, W4378189609, W7235815531 | 2022, 2023, 2023 | https://doi.org/10.48550/arxiv.2211.09110, https://doi.org/10.1111/nyas.15007, — |
| W4287062814, W4389977645 | 2021, 2023 | https://doi.org/10.48550/arxiv.2108.00154, https://doi.org/10.1109/tpami.2023.3341806 |
| W4287083725, W3183048323 | 2021, 2023 | https://doi.org/10.48550/arxiv.2107.03342, https://doi.org/10.1007/s10462-023-10562-9 |
| W4281690148, W7113318674 | 2023, 2023 | https://doi.org/10.48550/arxiv.2206.04615, — |
| W4401306886, W7115097999 | 2024, 2025 | https://doi.org/10.48550/arxiv.2407.21783, — |
| W4404344715, W4408380550 | 2024, 2025 | https://doi.org/10.48550/arxiv.2411.00201, https://doi.org/10.2139/ssrn.5175639 |

| pair | similarity | same title? | titles |
|---|---|---|---|
| W4401306886 / W7115097999 | 1.0 | yes | The Llama 3 Herd of Models / The Llama 3 herd of models |
| W4221149706 / W4312220150 | 0.9903 | no | GatorTron: A Large Clinical Language Model to / A large language model for electronic health  |
| W4281690148 / W7113318674 | 0.9895 | yes | Beyond the Imitation Game: Quantifying and ex / Beyond the Imitation Game: Quantifying and ex |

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

- transform · authorship_missing_or_invalid_author_id: 994
