# Vera retrieval evaluation (retrieval-v2, `hash:512`)

Seed: 19. Corpus: 24 synthetic data sheets in 4 workbooks. Queries: 61. Gold labels: generator family and exact text-cell membership.
Query/label SHA-256: `179f7862d280d75c0a4f4574cddd6a4fd05ab5b1197e14de578a3847ad370700`.

Hit@k = at least one relevant sheet in the top k; Recall@3 = fraction of relevant sheets found.
The report-level RRF arm is experimental; it does not change automatic routing.

## Overall retrieval metrics

| Mode | Queries | Hit@1 | Hit@3 | Recall@3 | MRR | Median ms | P95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Lexical (SQL TF-IDF + Jaro-Winkler) | 61 | 95.1% | 95.1% | 73.8% | 0.954 | 14.28 | 21.88 |
| Dense (`hash:512`) | 61 | 86.9% | 86.9% | 67.2% | 0.884 | 18.97 | 24.88 |
| Hybrid (Lexical + Dense RRF) | 61 | 93.4% | 95.1% | 73.4% | 0.944 | 33.64 | 46.12 |
| Report-level RRF (experimental) | 61 | 95.1% | 96.7% | 72.1% | 0.959 | 33.68 | 62.15 |

## Hit@1 by query type

| Query type | Asked | Lexical | Dense | Hybrid | Report RRF |
|---|---:|---:|---:|---:|---:|
| exact | 12 | 100.0% | 91.7% | 100.0% | 100.0% |
| typo | 12 | 100.0% | 91.7% | 100.0% | 100.0% |
| morphological | 12 | 100.0% | 75.0% | 100.0% | 91.7% |
| compound | 12 | 75.0% | 75.0% | 75.0% | 83.3% |
| value | 13 | 100.0% | 100.0% | 92.3% | 100.0% |
