"""Hybrid RAG retrieval tests: OllamaEmbedder (loopback), HashEmbedder, RRF fusion, and retrieval eval."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from vera import synth
from vera.evals.retrieval import run_retrieval_eval
from vera.llm.ollama import ModelError, OllamaEmbedder
from vera.memory import Hit, Memory
from vera.retrieve import HashEmbedder, choose_embedder, cosine, rrf_fuse


@pytest.mark.parametrize("host", ["http://example.com:11434", "https://127.0.0.1:11434", "192.168.1.10:11434"])
def test_embedder_enforces_loopback_only(host):
    with pytest.raises(ModelError, match="must be on this machine"):
        OllamaEmbedder(host=host)


def test_ollama_embedder_batch_and_legacy_fallback():
    seen_paths: list[str] = []
    use_legacy = False

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            data = json.dumps({"models": [{"name": "nomic-embed-text:latest"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):  # noqa: N802
            seen_paths.append(self.path)
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/embed" and use_legacy:
                self.send_response(404)
                self.end_headers()
                return
            if self.path == "/api/embed":
                payload = {"embeddings": [[float(i + 1), 0.5] for i, _ in enumerate(body["input"])]}
            else:
                payload = {"embedding": [0.25, 0.75]}
            data = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        emb = OllamaEmbedder(model="nomic-embed-text", host=f"http://localhost:{server.server_port}")
        assert emb.available()
        assert emb.embed(["alpha", "beta"]) == [[1.0, 0.5], [2.0, 0.5]]
        use_legacy = True
        assert emb.embed(["gamma"]) == [[0.25, 0.75]]
        assert "/api/embed" in seen_paths and "/api/embeddings" in seen_paths
    finally:
        server.shutdown()


def test_hash_embedder_cosine_and_rrf_fusion():
    emb = HashEmbedder()
    v_wh, v_typo, v_pay = emb.embed(["warehouse inventory stock", "warehose invntory stck", "payroll gross hours"])
    assert cosine(v_wh, v_typo) > cosine(v_wh, v_pay)
    assert choose_embedder("none") is None
    assert isinstance(choose_embedder("hash"), HashEmbedder)

    a = Hit("r1", "a.csv", None, "column", "stock", "Stock Value", 4.0, ["stock"], mode="lexical")
    b = Hit("r2", "b.csv", None, "column", "pay", "Gross Pay", 5.0, ["pay"], mode="lexical")
    da = Hit("r1", "a.csv", None, "column", "stock", "Stock Value", 0.9, ["stock"], mode="dense")
    dc = Hit("r3", "c.csv", None, "report", "", "Expenses", 0.85, ["expense"], mode="dense")
    fused = rrf_fuse([b, a], [da, dc], limit=3)
    # r1 appears in both lists so RRF promotes it above single-list hits.
    assert fused[0].report_id == "r1" and fused[0].mode == "hybrid"
    assert fused[0].lexical_score == 4.0 and fused[0].dense_score == 0.9


def test_memory_modes_and_lazy_backfill(tmp_path):
    sales = synth.write(synth.make("sales", 1), "plain", tmp_path, "sales")
    stock = synth.write(synth.make("stock", 1), "plain", tmp_path, "stock")

    # Populate with embeddings off, then reopen with HashEmbedder to verify lazy backfill.
    plain_mem = Memory(tmp_path / "m.duckdb", use_embeddings=False)
    (s_done,) = plain_mem.remember(sales.path)
    (k_done,) = plain_mem.remember(stock.path)
    assert plain_mem.search("warehose", mode="lexical")[0].report_id == k_done.id
    assert plain_mem.search("warehouse", mode="dense") == []
    plain_mem.close()

    hybrid_mem = Memory(tmp_path / "m.duckdb")
    dense_hits = hybrid_mem.search("warehousing inventoried", mode="dense")
    assert dense_hits and dense_hits[0].report_id == k_done.id
    hybrid_hits = hybrid_mem.search("revenue sales", mode="hybrid")
    assert hybrid_hits and hybrid_hits[0].report_id == s_done.id and hybrid_hits[0].mode == "hybrid"
    hybrid_mem.close()


def test_retrieval_eval_runs_end_to_end():
    md = run_retrieval_eval(seed=7)
    assert "## Overall retrieval metrics" in md
    assert "Hybrid (Lexical + Dense RRF)" in md
    assert "Recall@1 by query type" in md
