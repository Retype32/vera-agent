# Running Vera with a local model

Vera talks to [Ollama](https://ollama.com) on `127.0.0.1:11434` only. Nothing leaves this
machine at run time: once the models below are pulled, you can disconnect from the network
and run with `OLLAMA_NO_CLOUD=1`.

## 1. Settings for an 8 GB PC (CPU only)

Before starting `ollama serve`, set these environment variables so Ollama keeps KV-cache
memory small and loads only one model at a time:

**PowerShell (Windows):**
```powershell
$env:OLLAMA_FLASH_ATTENTION = "1"
$env:OLLAMA_KV_CACHE_TYPE = "q8_0"
$env:OLLAMA_MAX_LOADED_MODELS = "1"
$env:OLLAMA_NUM_PARALLEL = "1"
$env:OLLAMA_NO_CLOUD = "1"
ollama serve
```

**Bash (Linux, macOS, WSL):**
```bash
export OLLAMA_FLASH_ATTENTION=1
export OLLAMA_KV_CACHE_TYPE=q8_0
export OLLAMA_MAX_LOADED_MODELS=1
export OLLAMA_NUM_PARALLEL=1
export OLLAMA_NO_CLOUD=1
ollama serve
```

Vera itself sends `num_ctx = 8192` (`VERA_NUM_CTX`), `num_predict = 1024`
(`VERA_NUM_PREDICT`), `keep_alive = "10m"` (`VERA_KEEP_ALIVE`), `temperature = 0`, and
`think = false` on every request. On a CPU-only machine, you can also pin threads to
physical cores with `VERA_NUM_THREAD` (for example, `VERA_NUM_THREAD=4`), or lower
`VERA_NUM_CTX=4096` if free RAM is very tight.

## 2. Pull the candidate models

Pull the Q4-quantised models to compare (start with `qwen3:1.7b` and `qwen3:4b`; include
`qwen3.5:2b` and `qwen3.5:4b` if your Ollama version supports them):

```bash
ollama pull qwen3:1.7b
ollama pull qwen3:4b
ollama pull qwen3.5:2b
ollama pull qwen3.5:4b
```

## 3. Run the evaluation (locked test seed 7)

All evaluations use the locked test seed (`7`, 600 questions over 24 made-up reports,
including the held-out `expenses` family). Logs go to `work/` (ignored by git) and the
Markdown summary goes to `docs/eval-llm-<model>.md`:

**Windows (PowerShell):**
```powershell
agent\.venv\Scripts\vera.exe eval --planner llm --model qwen3:1.7b --log work\eval-qwen3-1.7b.jsonl --out docs\eval-llm-qwen3-1.7b.md
agent\.venv\Scripts\vera.exe eval --planner llm --model qwen3:4b --log work\eval-qwen3-4b.jsonl --out docs\eval-llm-qwen3-4b.md
agent\.venv\Scripts\vera.exe eval --planner llm --model qwen3.5:2b --log work\eval-qwen3.5-2b.jsonl --out docs\eval-llm-qwen3.5-2b.md
agent\.venv\Scripts\vera.exe eval --planner llm --model qwen3.5:4b --log work\eval-qwen3.5-4b.jsonl --out docs\eval-llm-qwen3.5-4b.md
```

**Linux / macOS / WSL:**
```bash
agent/.venv/bin/vera eval --planner llm --model qwen3:1.7b --log work/eval-qwen3-1.7b.jsonl --out docs/eval-llm-qwen3-1.7b.md
agent/.venv/bin/vera eval --planner llm --model qwen3:4b --log work/eval-qwen3-4b.jsonl --out docs/eval-llm-qwen3-4b.md
```

For a quick smoke test on one family before a full run:

```bash
vera eval --planner llm --model qwen3:4b --families deposits --per-family 1 --log work/smoke.jsonl
```

## 4. Check memory use while a model is loaded

While an evaluation is running (or right after, while `keep_alive` holds the model in
memory), run:

```bash
ollama ps
```

Record the reported size (`SIZE` and CPU/GPU split) and peak process RAM (Task Manager or
`Get-Process ollama* | Measure-Object WorkingSet64 -Sum` on Windows) alongside the
Markdown evaluation report.

## 5. Choosing the default model

- **Wrong-answer bar:** Vera's working bar is **0% wrong**. Any model with `wrong > 0`
  (or `wrong_plan > 0`) on the test set is at most a fallback until prompt, example, or
  tool fixes eliminate wrong plans.
- Among models that meet the wrong-answer bar, prefer higher `right` coverage (especially
  on `reworded` and the held-out `expenses` family), lower median latency, and a memory
  footprint that fits comfortably inside 8 GB RAM alongside DuckDB and the OS.
