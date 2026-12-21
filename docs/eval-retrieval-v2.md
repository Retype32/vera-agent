# Vera retrieval evaluation (retrieval-v2, `hash:512`)

Seed: 7. Corpus: 24 synthetic data sheets in 4 workbooks. Queries: 62. Gold labels: generator family and exact text-cell membership.
Query/label SHA-256: `239e0eff55b6c126ee886b64062c4a7362a310b100e6ad3718ab238bfabce1f4`.

Hit@k = at least one relevant sheet in the top k; Recall@3 = fraction of relevant sheets found.
The report-level RRF arm is experimental; it does not change automatic routing.

## Overall retrieval metrics

| Mode | Queries | Hit@1 | Hit@3 | Recall@3 | MRR | Median ms | P95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Lexical (SQL TF-IDF + Jaro-Winkler) | 62 | 95.2% | 95.2% | 74.2% | 0.955 | 16.10 | 40.11 |
| Dense (`hash:512`) | 62 | 88.7% | 88.7% | 68.5% | 0.899 | 19.76 | 31.29 |
| Hybrid (Lexical + Dense RRF) | 62 | 93.5% | 95.2% | 73.8% | 0.945 | 31.74 | 37.60 |
| Report-level RRF (experimental) | 62 | 95.2% | 96.8% | 72.4% | 0.960 | 34.29 | 81.41 |

## Hit@1 by query type

| Query type | Asked | Lexical | Dense | Hybrid | Report RRF |
|---|---:|---:|---:|---:|---:|
| exact | 12 | 100.0% | 91.7% | 100.0% | 100.0% |
| typo | 12 | 100.0% | 91.7% | 100.0% | 100.0% |
| morphological | 12 | 100.0% | 83.3% | 100.0% | 91.7% |
| compound | 12 | 75.0% | 75.0% | 75.0% | 83.3% |
| value | 14 | 100.0% | 100.0% | 92.9% | 100.0% |
