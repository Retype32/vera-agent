"""Talking to a language model served by Ollama on this machine.

This is the only module in the package that opens a network connection, and it only
ever connects to this machine. A host that is not a loopback address is refused, so a
mistyped setting cannot send a report's column names or a person's question anywhere.
"""

from __future__ import annotations

import ipaddress
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

DEFAULT_HOST = "http://127.0.0.1:11434"
#: Default local model: best measured in seed-7 eval (82.8% right, 6.2% wrong, 3.2 GB loaded).
DEFAULT_MODEL = "qwen3.5:4b"
#: Context window requested per call: large enough for wide cards and repairs without ballooning KV RAM on 8 GB PCs.
DEFAULT_NUM_CTX = 8192
#: Cap output length so a greedy repetition loop under JSON schema decoding stops cleanly instead of timing out.
DEFAULT_NUM_PREDICT = 1024
#: Keep the model loaded between turns in a short session, then release RAM.
DEFAULT_KEEP_ALIVE = "10m"
#: Default local embedding model when using Ollama embeddings.
DEFAULT_EMBED_MODEL = "nomic-embed-text"


class ModelError(RuntimeError):
    """The local model could not be reached or did not answer."""


@dataclass
class CallStats:
    """Token counts and durations reported by Ollama for one `/api/chat` call."""

    prompt_tokens: int | None = None
    output_tokens: int | None = None
    total_seconds: float | None = None
    load_seconds: float | None = None
    prompt_eval_seconds: float | None = None
    eval_seconds: float | None = None


def _ns_to_seconds(value: Any) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return round(float(value) / 1_000_000_000, 4)
    return None


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _extract_stats(reply: dict[str, Any]) -> CallStats:
    return CallStats(
        prompt_tokens=_int_or_none(reply.get("prompt_eval_count")),
        output_tokens=_int_or_none(reply.get("eval_count")),
        total_seconds=_ns_to_seconds(reply.get("total_duration")),
        load_seconds=_ns_to_seconds(reply.get("load_duration")),
        prompt_eval_seconds=_ns_to_seconds(reply.get("prompt_eval_duration")),
        eval_seconds=_ns_to_seconds(reply.get("eval_duration")),
    )


def _loopback(host: str) -> str:
    try:
        parsed = urlparse(host if "://" in host else f"http://{host}")
        name = parsed.hostname or ""
        port = parsed.port
        local = name == "localhost" or ipaddress.ip_address(name).is_loopback
        if (parsed.scheme != "http" or not local or parsed.username is not None
                or parsed.password is not None or parsed.path not in ("", "/")
                or parsed.query or parsed.fragment or parsed.params or "%" in name
                or port == 0):
            raise ValueError("not a plain loopback origin")
    except ValueError as exc:
        raise ModelError("the language model must be on this machine; use a plain HTTP loopback origin") from exc
    name = "127.0.0.1" if name == "localhost" else name
    authority = f"[{name}]" if ":" in name else name
    return f"http://{authority}:{port or 11434}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Even a trusted local server must not redirect a report/question elsewhere.
        return None


#: No proxy and no redirects: every HTTP connection stays at the validated origin.
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _canonical_model(model: str) -> str:
    # Ollama's untagged name means :latest, not any installed variant.
    return model if ":" in model.rsplit("/", 1)[-1] else f"{model}:latest"


def _model_info(host: str, model: str) -> dict[str, Any] | None:
    try:
        with _DIRECT.open(host + "/api/tags", timeout=3) as response:
            payload = json.loads(response.read())
        models = payload.get("models", []) if isinstance(payload, dict) else []
        if not isinstance(models, list):
            return None
        for item in models:
            if isinstance(item, dict):
                name = item.get("name") or item.get("model")
                if isinstance(name, str) and _canonical_model(name) == _canonical_model(model):
                    return item
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        pass
    return None


class Ollama:
    def __init__(self, model: str | None = None, host: str | None = None, timeout: float = 300.0,
                 num_ctx: int | None = None, num_predict: int | None = None,
                 keep_alive: str | None = None, num_thread: int | None = None) -> None:
        self.model = model or os.environ.get("VERA_MODEL", DEFAULT_MODEL)
        self.host = _loopback(host or os.environ.get("VERA_OLLAMA_HOST", DEFAULT_HOST))
        self.timeout = timeout
        self.num_ctx = num_ctx if num_ctx is not None else int(os.environ.get("VERA_NUM_CTX", DEFAULT_NUM_CTX))
        self.num_predict = (num_predict if num_predict is not None
                            else int(os.environ.get("VERA_NUM_PREDICT", DEFAULT_NUM_PREDICT)))
        self.keep_alive = (keep_alive if keep_alive is not None
                           else os.environ.get("VERA_KEEP_ALIVE", DEFAULT_KEEP_ALIVE))
        env_threads = os.environ.get("VERA_NUM_THREAD")
        self.num_thread = num_thread if num_thread is not None else (int(env_threads) if env_threads else None)
        #: Token counts and timings from the most recent `chat` call.
        self.last_stats: CallStats | None = None

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            self.host + path, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with _DIRECT.open(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ModelError(f"no answer from the local model at {self.host}: {exc}") from exc

    def available(self) -> bool:
        return self.model_info() is not None

    def model_info(self) -> dict[str, Any] | None:
        """Metadata for the exact installed tag, including its digest when supplied."""
        return _model_info(self.host, self.model)

    def chat(self, messages: list[dict[str, str]], schema: dict[str, Any] | None = None,
             *, temperature: float | None = None) -> str:
        """One reply. With `schema`, the reply is JSON the decoder holds to that schema."""
        temp = 0 if temperature is None else temperature
        options: dict[str, Any] = {
            "temperature": temp, "num_ctx": self.num_ctx, "num_predict": self.num_predict,
        }
        if temp == 0:
            options["seed"] = 0
        if self.num_thread is not None:
            options["num_thread"] = self.num_thread
        payload: dict[str, Any] = {
            "model": self.model, "messages": messages, "stream": False, "think": False,
            "keep_alive": self.keep_alive, "options": options,
        }
        if schema is not None:
            payload["format"] = schema
        reply = self._post("/api/chat", payload)
        self.last_stats = _extract_stats(reply)
        return reply.get("message", {}).get("content", "")


class OllamaEmbedder:
    """Local embedding client over Ollama (`/api/embed`, with `/api/embeddings` fallback)."""

    def __init__(
        self,
        model: str | None = None,
        host: str | None = None,
        timeout: float = 60.0,
        keep_alive: str | None = None,
    ) -> None:
        self.model = model or os.environ.get("VERA_EMBED_MODEL", DEFAULT_EMBED_MODEL)
        self.host = _loopback(host or os.environ.get("VERA_OLLAMA_HOST", DEFAULT_HOST))
        self.timeout = timeout
        self.keep_alive = (
            keep_alive if keep_alive is not None else os.environ.get("VERA_KEEP_ALIVE", DEFAULT_KEEP_ALIVE)
        )

    @property
    def name(self) -> str:
        return f"ollama:{self.model}"

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            self.host + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with _DIRECT.open(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def available(self) -> bool:
        return self.model_info() is not None

    def model_info(self) -> dict[str, Any] | None:
        """Metadata for the exact installed tag, including its digest when supplied."""
        return _model_info(self.host, self.model)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            reply = self._post("/api/embed", {"model": self.model, "input": texts, "keep_alive": self.keep_alive})
            vectors = reply.get("embeddings")
            if isinstance(vectors, list) and len(vectors) == len(texts):
                return [[float(x) for x in vec] for vec in vectors]
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise ModelError(f"no embeddings from the local model at {self.host}: {exc}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ModelError(f"no embeddings from the local model at {self.host}: {exc}") from exc

        # Fallback for older Ollama servers that expose `/api/embeddings` one prompt at a time.
        out: list[list[float]] = []
        try:
            for item in texts:
                reply = self._post("/api/embeddings", {"model": self.model, "prompt": item})
                vec = reply.get("embedding")
                if not isinstance(vec, list):
                    raise ModelError("Ollama returned no embedding vector.")
                out.append([float(x) for x in vec])
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ModelError(f"no embeddings from the local model at {self.host}: {exc}") from exc
        return out

