# Setup Guide

## Prerequisites

Install these 4 tools first (most machines already have Python, Node, and a browser):

- **Python 3.11+** (3.11 or 3.12 recommended if you plan to install optional Kokoro TTS)
- **Node.js (LTS)** with `npm`
- **FFmpeg & FFprobe**
- **Chromium-based browser** (Google Chrome, Microsoft Edge, Brave, or Chromium)

### Quick install commands

- **Windows (winget):**
  ```powershell
  winget install Python.Python.3.12 OpenJS.NodeJS.LTS Gyan.FFmpeg Google.Chrome
  ```
- **macOS (Homebrew):**
  ```bash
  brew install python@3.12 node ffmpeg
  brew install --cask google-chrome
  ```
- **Ubuntu / Debian:**
  ```bash
  sudo apt-get update && sudo apt-get install -y python3 python3-venv python3-pip nodejs npm ffmpeg chromium
  ```

---

## Running Setup

From the repository root:

```bash
python setup.py --auto --with-natural-earth
```

*(On macOS/Linux use `python3` if `python` is not linked; on Windows you can use `py -3`.)*

### What `setup.py` does
1. Detects `node`, `npm`, `ffmpeg`, `ffprobe`, a Chromium browser, and NVIDIA `h264_nvenc`.
2. Creates `assets/registry.json` from `assets/registry.example.json` (if missing).
3. Installs `puppeteer-core`, `three`, and `three-legacy` inside `engine/dependencies/` via `npm ci`.
4. Creates `engine/dependencies/.venv` and installs `edge-tts` and `Pillow`.
5. Writes `config/dependencies.json` (gitignored, machine-local).
6. Downloads Natural Earth 50m world country boundaries (~3 MB) if `--with-natural-earth` is passed.
7. Runs the editorial unit tests, a 2-frame smoke audit contact sheet, and a 1-second 720p smoke render (then cleans up temporary smoke files).

### Useful flags

| Flag | Purpose |
| --- | --- |
| `--doctor` | Read-only check; prints JSON status and exits `0` if core is ready. |
| `--auto` | Tries to install missing FFmpeg via `winget` (Windows) or `brew` (macOS). |
| `--with-natural-earth` | Downloads starter Natural Earth 50m GeoJSON (~3 MB). |
| `--with-kokoro` | Installs optional local **Kokoro-82M** TTS into `engine/dependencies/kokoro/.venv`. Auto-selects CUDA 12.8 on NVIDIA GPUs (~8 GB), or MPS/CPU on Mac/CPU-only (~2 GB). Requires Python 3.10–3.12. |
| `--with-asr` | Installs optional **faster-whisper** into `engine/dependencies/lourd-asr/.venv` and downloads the `small` model (~800 MB). |
| `--verify-tts` | Also runs a short online Edge TTS check during verification. |
| `--software-webgl` | Uses SwiftShader software WebGL for the smoke test (useful on headless servers or VMs without a GPU). |
| `--ffmpeg-dir <dir>` | Point explicitly to a folder containing `ffmpeg` and `ffprobe`. |
| `--browser <path>` | Point explicitly to Chrome/Edge/Brave/Chromium (or set `CHROME_PATH`). |
| `--skip-verify` | Skip the smoke render. |
| `--reinstall` | Reinstall Node and core Python packages. |

---

## Optional: DaVinci Resolve Studio (for `lourd-history-editorial`)

Only needed if you use `python studio.py resolve`:
1. Install **DaVinci Resolve Studio** (paid version — the free version does not expose external scripting).
2. Enable **Preferences → System → General → External scripting using → Local**.
3. Keep Resolve Studio open, then test: `python studio.py resolve probe`.

Default Windows, macOS, and Linux scripting paths are auto-detected. Override with `RESOLVE_SCRIPT_API` and `RESOLVE_SCRIPT_LIB` if installed in a custom location.

---

## Troubleshooting

- **Windows: `python` opens the Microsoft Store:** use `py -3 setup.py ...` instead, or disable the App Execution Alias for `python.exe` in Windows Settings.
- **FFmpeg not found after `winget install`:** open a new terminal or re-run `setup.py` (it scans `%LOCALAPPDATA%\Microsoft\WinGet\Packages`), or pass `--ffmpeg-dir`.
- **Black frames or WebGL error on Linux / VM:** run with `--software-webgl` (both `setup.py` and `studio.py render` / `audit` support it).
- **Kokoro install fails on Python 3.13:** install Python 3.12 alongside it (`py -3.12` on Windows, `brew install python@3.12` on macOS) and re-run `python setup.py --with-kokoro` — it automatically looks for Python 3.10–3.12.
- **Edge TTS fails offline:** Edge TTS requires an internet connection. For offline narration, either pass your own `.wav`/`.mp3` or install Kokoro (`--with-kokoro`) and pass `--engine kokoro --offline`.
