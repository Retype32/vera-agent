# Installing Vera

## A folder that runs without setup

Each [release](https://github.com/Retype32/vera-agent/releases) carries a folder with everything inside:
Python, the engine and the page. Nothing is installed on the computer. Delete the folder to remove it.

| System | File | Start it with |
|---|---|---|
| Windows 10 or 11, x64 | `vera-windows-x64.zip` | `run_vera.bat` |
| macOS, Apple silicon | `vera-macos-arm64.tar.gz` | `./run_vera.sh` |
| Linux, x64 (glibc 2.35 or newer) | `vera-linux-x64.tar.gz` | `./run_vera.sh` |

1. Unpack all of it into a folder you may write to. Do not start it from inside the archive.
2. Start it. The page opens at http://127.0.0.1:8756.
3. Choose **Start interactive demo**, or add a report of your own.

The folders are not signed. Windows SmartScreen and macOS Gatekeeper may warn or refuse. Compare the file with
`SHA256SUMS.txt` on the release page first (`Get-FileHash` on Windows, `shasum -a 256` elsewhere). On macOS,
`xattr -dr com.apple.quarantine vera-macos-arm64` then lets the folder run.

If port 8756 is taken, add `--port 8757`. Reports you keep, profiles and logs go into the folder's `work`
directory, so keep that folder private. Vera listens on this computer only.

On every push, CI unpacks the Windows and Linux folders on their own systems and uses them: the server starts, the
page loads, four questions give their known answers, and the audit finds the planted duplicate. The macOS folder goes
through the same test before a release. It has not been tried on a Mac yet.

## With a local language model

Vera starts with rules alone, which answer plainly worded questions and decline the rest. For looser wording,
install [Ollama](https://ollama.com), pull a model, and start Vera with it:

```bash
ollama pull qwen3.5:4b
./run_vera.sh --planner auto --model qwen3.5:4b      # run_vera.bat on Windows
```

Rules go first and the model takes what they decline. Settings for small machines are in
[run-the-model.md](run-the-model.md).

## Docker

```bash
docker compose up --build        # then open http://127.0.0.1:8756
```

## From source

Rust, Python 3.11 or newer, and Node 20 or newer:

```bash
cd core  && cargo build --release && cd ..
cd agent && python3 -m venv .venv && .venv/bin/pip install -e ".[dev]" && cd ..
cd ui    && npm ci && npm run build && cd ..
agent/.venv/bin/vera serve
```

On Windows, `setup.bat` does the same and `run_vera.bat` starts it.
