# Vera for Windows — portable preview

**Windows 10/11, x64.** This is an unsigned preview, not a system installer. It includes a portable
Python runtime, Python dependencies, the compiled Rust engine and the built React interface.
You do not need to install Python, Rust, Node.js or Ollama to try the synthetic demo.

## Start

1. Download `vera-windows-x64.zip` from the [GitHub Releases page](https://github.com/Retype32/vera-agent/releases).
2. Extract **all** files into a writable folder in your user directory. Do not launch the batch file inside the ZIP.
3. Double-click `run_vera.bat`. The app opens at http://127.0.0.1:8756 in your default browser.
4. Choose **Start interactive demo**. Inspect the report, select **Ask & verify**, choose questions, expand
   **How I got this**, then select **Find the duplicate**.
5. Close the console or press Ctrl+C when finished.

A trial without the application: open `vera-demo.html` in a browser. This is a self-contained
interactive **replay** of actual generated baseline answers, not a live model or server.

If port 8756 is busy, open a command prompt in the extracted folder and use:

```bat
run_vera.bat --port 8757
```

You can verify the archive with PowerShell and compare the result against `SHA256SUMS.txt`:

```powershell
Get-FileHash .\vera-windows-x64.zip -Algorithm SHA256
```

The preview is not code-signed. Windows may show a security warning. Only run archives obtained from the
repository and verified against the published hash; do not bypass security warnings blindly.

## Optional AI model

The preview starts in **baseline** (deterministic rules) mode. To use a local Ollama model, separately install
Ollama and download an appropriate supported model. Then open the extracted folder in a command prompt:

```bat
run_vera.bat --planner auto --model qwen3.5:4b
```

If the requested tag is unavailable, auto mode falls back to baseline. The UI shows which planner is active.
Model weights are not bundled. The preview does not demonstrate newly measured neural model results.

## Local data and limits

The sample report is completely fictional; the duplicate in rows 8 and 9 is intentional. Totals reflect all
rows as loaded. Vera does not alter or silently deduplicate the source data. Real reports, saved profiles,
memory and logs stay under the extracted folder's `work` directory by default. Keep that folder private.
The app listens on loopback; it is not intended for public or multi-user deployment.

The CI build exercises the extracted Windows bundle in a separate path with spaces. It validates server
startup, UI assets, actual query results, the refusal of an unsupported question and duplicate detection.
A manual Windows desktop installation and SmartScreen experience may vary across machines.
