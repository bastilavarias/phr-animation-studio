# Animation Studio Starter

Plug-and-play, code-driven animation studio for creating **Vox / Johnny Harris style map explainers** and **documentary motion graphics** — end-to-end from script to rendered MP4. Runs locally on **Windows, macOS, and Linux** with zero Blender and zero AI video-gen credits.

## 1-Minute Setup with Codex or Claude Code

1. Clone or unzip this folder and open it in **Codex** or **Claude Code**.
2. Type:
   > **okay set it up**

Your AI will follow `AGENTS.md` / `CLAUDE.md`, run `setup.py`, install dependencies, write your local `config/dependencies.json`, download starter world map boundaries, and verify everything with a 1-second smoke render.

## Manual Setup

Requires **Python 3.11+**, **Node.js (LTS)**, **FFmpeg / FFprobe**, and a Chromium-based browser (**Chrome, Edge, Brave, or Chromium**).

```bash
python setup.py --auto --with-natural-earth
```

Optional local AI runtimes (not required for core usage):
```bash
python setup.py --with-kokoro   # Offline local Kokoro-82M TTS (CUDA / MPS / CPU, ~2–8 GB)
python setup.py --with-asr      # Offline local faster-whisper ASR for editorial skill (~800 MB)
```

See [SETUP.md](SETUP.md) for OS-specific prerequisite install commands and troubleshooting.

## End-to-End Pipeline

Once set up, ask your AI: *"Make a 30-second 16:9 Vox-style explainer about why the Panama Canal matters"* — or run any step manually:

```bash
# 1. Check health
python studio.py doctor

# 2. Generate narration (Edge TTS default, or --engine kokoro)
python studio.py tts --text "Hello world." --output projects/standalone/demo/vo.wav --word-timing projects/standalone/demo/words.json

# 3. Pace VO, detect cut timestamps, and mix editorial music bed
python studio.py audio --vo projects/standalone/demo/vo.wav --out projects/standalone/demo/audio --pace 1.15 --analyze

# 4. Stitch Esri satellite/hillshade maps or fetch Wikimedia Commons photos
python studio.py maps --config maps.json --out projects/standalone/demo/assets
python studio.py archival --out projects/standalone/demo/assets "Panama Canal ship:canal.jpg"

# 5. Audit sample frames (contact sheet + error diagnostics)
python studio.py audit --scene projects/standalone/scenes/smoke-test/scene.html --times 0.2,0.8 --output cache/audit.png

# 6. Render MP4 (16:9, 9:16, or 1:1; auto NVENC / VideoToolbox / libx264 fallback)
python studio.py render --scene projects/standalone/scenes/smoke-test/scene.html --duration 2 --fps 30 --output output/smoke.mp4
```

## Included Skills

- **`finn-vox-maps`** (`skills/finn-vox-maps/`) — Broadcast-style 3D tilted satellite maps, printed-atlas hillshading, archival photo split-screens, kinetic typography, and synthesized editorial audio beds.
- **`lourd-history-editorial`** (`skills/lourd-history-editorial/`, optional) — Presenter-led documentary post-production with local `faster-whisper` ASR, frame-accurate edit plans, and optional **DaVinci Resolve Studio** integration.

## Folder Structure

```text
animation-studio-starter/
├── AGENTS.md / CLAUDE.md   # AI-agent instructions (Codex & Claude Code)
├── setup.py / studio.py    # One-command setup + unified end-to-end CLI
├── config/                 # studio.json defaults + generated dependencies.json
├── engine/
│   ├── dependencies/       # package.json, requirements-*.txt, local venvs (gitignored)
│   ├── renderer/           # Cross-platform Puppeteer WebGL frame renderer
│   └── scripts/            # assets, footage, tts, render_cli
├── skills/                 # finn-vox-maps & optional lourd-history-editorial
├── projects/               # Your video projects (+ standalone smoke-test scene)
├── assets/                 # Shared attributed asset registry (gitignored media)
├── output/                 # Final rendered videos
├── cache/                  # Temporary frames, browser profiles, contact sheets
└── logs/                   # Render/diagnostic logs
```
