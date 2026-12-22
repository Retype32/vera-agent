# Security and operations

Vera is intended for one trusted local user on a trusted machine. Do not expose it directly on the Internet,
share the work folder, or use real employer data in portfolio demos. It has no application authentication or
tenant isolation.

| Risk | Control | Evidence / limitation |
|---|---|---|
| Report content or questions contain instruction-like text | Treat report metadata as untrusted; only structured plans are accepted and checked in Rust; results are rendered from computed cells | Regression tests simulate a compromised model. This does not prove a real model cannot make an incorrect valid plan. Narrative answers have weaker checks. |
| Local-model requests leave the machine | Strict loopback HTTP origins, no proxy, no redirect, exact model tags | Tests exercise malformed origins, IPv6 and redirect refusal on a local stand-in. The local Ollama process itself is trusted. |
| Browser visits an unrelated website while Vera is running | Validate local Host and same-origin Origin; reject cross-site fetches; disable API caching and framing | Tests verify requests are denied before upload. This is not authentication against other local processes. |
| Model-written SQL reads other data | Direct SQL is an explicit evaluation-only baseline; one in-memory table copy, no external access or extension loading, 128 MB query memory setting, row caps, five-second cooperative interrupt | Tests attempt external file reads and access to a second table. This is not an OS-level sandbox; use synthetic/public data only. |
| Debugging traces expose financial data | Default JSONL is content-free; full traces are opt-in | Tests check the exact allowlisted keys and aggregate summaries. Operational counts and timings may still be sensitive. |
| Model comparisons use different weights or question sets | Capture exact Ollama tag, digest and generation settings; compare versioned question-set fingerprints | Matrix refuses unavailable models; local stand-in tests verify orchestration. Real neural/model weights must be evaluated separately. |

## Operations

Start Vera on loopback (default port 8756). Docker must publish only on loopback as in the supplied compose file.
During Vite development requests are proxied under the same browser origin. Do not bind a public host or
put Vera behind a public reverse proxy.

Default turn metrics are written to `work/logs/metrics.jsonl`. Inspect them using:

```bash
vera metrics
vera metrics --log work/logs/metrics.jsonl
```

The summary includes recorded turns by status, checker rejections, repaired turns, median and p95 latency,
and malformed records. It is an operational monitor, not an accuracy measure: an answered turn may still
be incorrect. Only recorded interactive answer paths are counted; rejected requests or exceptions prior to
recording are not included. No external telemetry is sent by Vera.

- Unset `VERA_CONVERSATION_LOG` or set it to `metrics` for the default telemetry.
- Set it to `off` to disable all turn logging.
- Set it to `full` for detailed local debugging (or a custom file path). Full traces may contain questions,
  report names, report-derived values, query plans, and raw model output. Use only with approved synthetic data.
- Existing detailed logs are not automatically removed by this change. Review and remove them as appropriate.
  Reports and profiles in the work folder still contain user data; protect them with filesystem permissions
  and your local retention policy.

## Reproduce the retrieval study

```bash
vera eval-retrieval --embedder hash --seed 7 --out work/retrieval-7.md --log work/retrieval-7.jsonl
vera eval-retrieval --embedder hash --seed 19 --out work/retrieval-19.md --log work/retrieval-19.jsonl
vera eval-retrieval --embedder ollama --seed 7 --out work/retrieval-neural.md
```

The first two runs are documented in the repository. The third requires a locally installed embedding model
and is not yet a measured result. The seed 19 replication yielded 61 queries (distinct value queries vary
with the generated workbooks).

For six matched answer ablations, use a real installed local Ollama model and an empty output directory:

```bash
vera eval-matrix --model qwen3.5:4b --suite held-out --out-dir work/matrix-held-out
```

Outputs include per-arm Markdown and JSONL, plus a comparison report. Use `--suite synthetic --per-family 1`
for a smaller synthetic run; use `--limit` only with held-out. All outputs are local and should not be
committed without review. The matrix requires an exact model tag/digest and does not download weights.
