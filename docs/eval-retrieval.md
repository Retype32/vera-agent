# Vera Hybrid RAG retrieval evaluation (`hash:512`)

> Historical v1 benchmark. Labels partly depended on the retrieval system itself, and the reported recall columns are hit rates. See [independently labelled retrieval-v2](eval-retrieval-v2.md) for the current results.

Corpus: 4 multi-sheet workbooks (24 remembered data sheets across 6 report categories; Notes and empty sheets filtered out). Queries: 62 cross-sheet routing queries (exact, typos, morphological/paraphrase, value lookup).

## Overall retrieval metrics

| Mode | Queries | Recall@1 | Recall@3 | MRR | Median ms |
|---|---:|---:|---:|---:|---:|
| Lexical (SQL TF-IDF + Jaro-Winkler) | 62 | 95.2% | 95.2% | 0.955 | 14.64 |
| Dense (hash:512) | 62 | 88.7% | 88.7% | 0.899 | 35.40 |
| Hybrid (Lexical + Dense RRF) | 62 | 95.2% | 95.2% | 0.953 | 53.76 |

## Recall@1 by query type

| Query type | Asked | Lexical R@1 | Dense R@1 | Hybrid RRF R@1 |
|---|---:|---:|---:|---:|
| Exact schema/domain terms | 12 | 100.0% | 91.7% | 100.0% |
| Misspelled queries | 12 | 100.0% | 91.7% | 100.0% |
| Morphological / inflected paraphrases | 12 | 100.0% | 83.3% | 100.0% |
| Compound / semantic paraphrases | 12 | 75.0% | 75.0% | 75.0% |
| Cell-value lookups | 14 | 100.0% | 100.0% | 100.0% |
