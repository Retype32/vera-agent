"""Hybrid RAG retrieval helpers: offline feature-hashed embeddings, Ollama embedding hook, and RRF fusion."""

from __future__ import annotations

import hashlib
import math
import os
import re
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, Protocol

from vera.llm.ollama import ModelError, OllamaEmbedder

#: Minimum cosine similarity for a dense vector hit to contribute to search/routing.
MIN_DENSE_COSINE = 0.17
#: Standard RRF smoothing constant.
RRF_K = 60


class Embedder(Protocol):
    @property
    def name(self) -> str: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def _hash_token(feature: str, dim: int) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    raw = int.from_bytes(digest, "little")
    bucket = (raw & ((1 << 63) - 1)) % dim
    sign = 1.0 if (raw >> 63) == 0 else -1.0
    return bucket, sign


class HashEmbedder:
    """Zero-dependency, deterministic local dense embedder over word, prefix, and character n-grams.

    Provides morphological and near-spelling semantic recall without network calls or model weights,
    while sharing the exact `Embedder` interface used by `OllamaEmbedder`.
    """

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim
        self.name = f"hash:{dim}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dim
            tokens = re.findall(r"[a-z0-9]+", str(text).lower())
            for tok in tokens:
                if len(tok) < 2:
                    continue
                idx, sign = _hash_token(f"w:{tok}", self.dim)
                vec[idx] += sign * 2.2
                if len(tok) >= 4:
                    p_idx, p_sign = _hash_token(f"p:{tok[:4]}", self.dim)
                    vec[p_idx] += p_sign * 1.1
                padded = f"^{tok}$"
                for n in (3, 4):
                    if len(padded) >= n:
                        for i in range(len(padded) - n + 1):
                            g_idx, g_sign = _hash_token(f"g:{padded[i:i + n]}", self.dim)
                            vec[g_idx] += g_sign * 0.55
            norm = math.sqrt(sum(v * v for v in vec))
            if norm > 0.0:
                vec = [v / norm for v in vec]
            vectors.append(vec)
        return vectors


def choose_embedder(mode: str | None = None, model: str | None = None) -> Embedder | None:
    """Select an embedding backend: `hash` (default), `ollama`, `auto` (Ollama if ready else hash), or `none`."""
    choice = (mode or os.environ.get("VERA_EMBEDDER", "hash")).lower()
    if choice in ("none", "off"):
        return None
    if choice == "hash":
        return HashEmbedder()
    if choice == "ollama":
        return OllamaEmbedder(model=model)
    if choice == "auto":
        try:
            client = OllamaEmbedder(model=model)
            if client.available():
                return client
        except ModelError:
            pass
        return HashEmbedder()
    raise ValueError(f"Unknown embedder mode '{choice}'. Choose hash, ollama, auto, or none.")


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity between two dense vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def rrf_fuse(
    lexical_hits: Sequence[Any],
    dense_hits: Sequence[Any],
    *,
    k: int = RRF_K,
    limit: int = 10,
    kind_weights: dict[str, float] | None = None,
) -> list[Any]:
    """Merge lexical and dense ranked lists using Reciprocal Rank Fusion (RRF)."""
    weights = kind_weights or {"report": 1.15, "column": 1.08, "value": 1.08, "fact": 1.0}
    merged: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    for rank, hit in enumerate(lexical_hits, start=1):
        key = (hit.report_id, hit.kind, hit.ref, hit.text)
        entry = merged.setdefault(
            key,
            {"hit": hit, "rrf": 0.0, "lex": 0.0, "dense": 0.0, "words": list(hit.words)},
        )
        entry["lex"] = max(entry["lex"], float(hit.score))
        entry["rrf"] += (1.0 / (k + rank)) * weights.get(hit.kind, 1.0)
        for w in hit.words:
            if w not in entry["words"]:
                entry["words"].append(w)

    for rank, hit in enumerate(dense_hits, start=1):
        key = (hit.report_id, hit.kind, hit.ref, hit.text)
        entry = merged.setdefault(
            key,
            {"hit": hit, "rrf": 0.0, "lex": 0.0, "dense": 0.0, "words": list(hit.words)},
        )
        entry["dense"] = max(entry["dense"], float(hit.score))
        entry["rrf"] += (1.0 / (k + rank)) * weights.get(hit.kind, 1.0)
        for w in hit.words:
            if w not in entry["words"]:
                entry["words"].append(w)

    ranked = sorted(
        merged.values(),
        key=lambda e: (-e["rrf"], -e["lex"], -e["dense"], e["hit"].report_id, e["hit"].kind, e["hit"].ref),
    )[:limit]
    out = []
    for entry in ranked:
        h = entry["hit"]
        out.append(
            replace(
                h,
                score=round(entry["rrf"], 6),
                words=entry["words"],
                mode="hybrid",
                lexical_score=round(entry["lex"], 4),
                dense_score=round(entry["dense"], 4),
            )
        )
    return out


def report_rrf(lexical_hits: Sequence[Any], dense_hits: Sequence[Any],
               *, k: int = RRF_K) -> list[tuple[str, float]]:
    """Fuse distinct report ranks: repeated descriptors cannot earn repeated votes.

    Each backend contributes at most one vote per report, based on its first hit.
    This is an experimental scoring arm, not the default router.
    """
    scores: dict[str, float] = {}
    for hits in (lexical_hits, dense_hits):
        ranked = list(dict.fromkeys(hit.report_id for hit in hits))
        for rank, rid in enumerate(ranked, 1):
            scores[rid] = scores.get(rid, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))
