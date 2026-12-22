"""Reproducible ablations on one dataset, with exact local-model identity and isolated logs."""

from __future__ import annotations

from pathlib import Path

from vera.evals import run_eval
from vera.evals.arms import ARMS, extract_chat, model_manifest
from vera.evals.compare import compare_logs
from vera.evals.public import run_public_eval
from vera.session import choose_planner


def run_matrix(out: Path, model: str, *, suite: str, seed: int,
               per_family: int, limit: int | None = None) -> str:
    """Run rules, rules-first model fallback, and four fixed-model ablations on identical questions."""
    llm = choose_planner("llm", model=model)
    manifest = model_manifest(extract_chat(llm))
    if not manifest or not manifest["digest"]:
        raise ValueError("Matrix requires an installed local model with an identifiable Ollama digest.")
    if per_family < 1 or (limit is not None and limit < 1):
        raise ValueError("Evaluation sizes must be positive.")
    if suite == "synthetic" and limit is not None:
        raise ValueError("--limit applies only to the held-out suite.")
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Choose an empty output directory to avoid mixing experiments.")
    logs = []
    runs = [("baseline", "baseline", "plan"), ("auto", "auto", "plan")]
    runs.extend((arm, "llm", arm) for arm in ARMS)
    for name, kind, arm in runs:
        planner = choose_planner(kind, model=model)
        if kind != "baseline" and model_manifest(extract_chat(planner)) != manifest:
            raise ValueError("Model identity/settings changed or disappeared during the matrix.")
        log = out / f"{name}.jsonl"
        print(f"Running {name}...", flush=True)
        if suite == "synthetic":
            markdown = run_eval(planner, seed=seed, per_family=per_family, arm=arm, log=log)
        else:
            markdown = run_public_eval(planner, arm=arm, limit=limit, log=log)
        (out / f"{name}.md").write_text(markdown, encoding="utf-8")
        logs.append(log)
    if model_manifest(extract_chat(llm)) != manifest:
        raise ValueError("Model identity/settings changed during the matrix.")
    summary = compare_logs(logs)
    (out / "comparison.md").write_text(summary, encoding="utf-8")
    return summary
