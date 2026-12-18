# Animation Studio — Agent Instructions

This workspace is a self-contained, cross-platform (Windows, macOS, Linux) animation studio for building broadcast-style video explainers from script to rendered MP4 using pure code (HTML, CSS, SVG, Canvas, Three.js WebGL), Puppeteer, FFmpeg, and TTS — no Blender or paid video-gen credits required.

---

## Quick Setup Protocol (when the user says "okay set it up" / "set it up")

Follow these steps directly without asking unnecessary questions:

1. **Find Python 3.11+:** run `python3 --version` (macOS/Linux) or `py -3 --version` / `python --version` (Windows). Use whichever executable is Python 3.11+. (If none is installed, install or ask the user to install Python 3.11+ — see `SETUP.md`.)
2. **Run setup:**
   ```bash
   python setup.py --auto --with-natural-earth
   ```
   - This checks Node.js, FFmpeg/FFprobe, and a Chromium-based browser (attempting `winget`/`brew` for FFmpeg if missing), runs `npm ci` in `engine/dependencies/`, creates `engine/dependencies/.venv` with `edge-tts` + `Pillow`, writes `config/dependencies.json`, initializes `assets/registry.json`, downloads Natural Earth 50m country boundaries (~3 MB), runs unit tests, and runs a 1-second smoke audit + MP4 render.
   - If the smoke render fails on a headless Linux box or GPU-less VM due to WebGL, retry with `--software-webgl`.
   - If the user has internet access and wants to verify speech, add `--verify-tts`.
   - If `winget` just installed FFmpeg on Windows and the current shell hasn't refreshed `PATH`, re-run `setup.py` (it scans WinGet's package directory automatically).
   - **Do NOT install optional heavy runtimes** (`--with-kokoro` ~2–8 GB, `--with-asr` ~800 MB) unless the user specifically asks for offline local TTS or the Lourd Editorial transcription skill.
3. **Report completion concisely:** state what was installed/detected (OS, Node, Python, FFmpeg, Browser, NVENC/CPU encoder), whether the smoke render passed, and offer to create their first animation (or run `--with-kokoro` / `--with-asr` if they want optional local models).

If `config/dependencies.json` already exists, run `python studio.py doctor` first; only re-run `setup.py` if something is missing.

---

## End-to-End Production Pipeline (Scripting → Rendering)

Use `python studio.py <command>` for every step. It automatically selects the right virtual environment and puts the configured FFmpeg on `PATH`.

1. **Read the matching skill first:** inspect `SKILLS.md`, then read the target skill's `SKILL.md` (e.g., `skills/finn-vox-maps/SKILL.md`).
2. **Create a project folder** under `projects/<category>/<slug>/` (`documentaries`, `advertisements`, `motion-graphics`, `product-showcases`, `social-media`, or `standalone`). Keep scripts, briefs, notes, storyboards, audio, and `scenes/<scene>/scene.html` together.
3. **Write the script** (`narration.txt`) and save verified source notes.
4. **Generate or import narration:**
   - Default (Edge TTS — free, tiny, online, includes word timestamps):
     ```bash
     python studio.py tts --script projects/standalone/demo/narration.txt \
       --voice en-US-AndrewNeural \
       --output projects/standalone/demo/raw_vo.wav \
       --word-timing projects/standalone/demo/words.json
     ```
   - Optional local offline TTS (requires `python setup.py --with-kokoro`; auto-detects CUDA, MPS, or CPU):
     ```bash
     python studio.py tts --engine kokoro --script projects/standalone/demo/narration.txt \
       --voice bm_george --output projects/standalone/demo/raw_vo.wav
     ```
   - Or accept any user-supplied `.wav` / `.mp3`.
5. **Analyze beats & mix audio** (paces VO, extracts silence timestamps, synthesizes restrained editorial bed + foley):
   ```bash
   python studio.py audio --vo projects/standalone/demo/raw_vo.wav --out projects/standalone/demo/audio --pace 1.15 --analyze
   python studio.py audio --vo projects/standalone/demo/raw_vo.wav --out projects/standalone/demo/audio --pace 1.15 --events projects/standalone/demo/events.json
   ```
6. **Gather & register assets** (check `python studio.py assets search <query>` before downloading):
   - Maps (Esri World Imagery / Shaded Relief): `python studio.py maps --config maps.json --out projects/standalone/demo/assets`
   - Archival photos (Wikimedia Commons): `python studio.py archival --out projects/standalone/demo/assets "query:photo.jpg"`
   - Video footage discovery/scan/clip: `python studio.py footage discover|scan|clip ...`
   - Register verified shared assets with license & attribution: `python studio.py assets add --id ... --type ... --file ... --extension ... --license ... --attribution ...`
7. **Author a deterministic scene HTML** (`scene.html`):
   - Expose `window.renderFrame({ frame, time, fps, width, height, total })` or `window.renderAtTime(time)` (may return a Promise).
   - If preloading images/data, expose `window.__ASSETS_READY` as a Promise.
   - **Offline contract:** the renderer serves the studio root over `http://127.0.0.1` and **blocks all outbound network requests**. Use relative URLs to local assets only.
   - **Local Three.js imports** (installed by `setup.py`):
     - ES module (Three 0.187): `/engine/dependencies/node_modules/three/build/three.module.js`
     - Classic `<script>` tag (Three 0.160, used by `vox_scene_template.html`): `/engine/dependencies/node_modules/three-legacy/build/three.min.js`
8. **Audit frames before full render** (fast tiled contact sheet + broken-image/error/clipping diagnostics):
   ```bash
   python studio.py audit --scene projects/standalone/demo/scene.html --times 0.5,3.0,6.0,9.5 --output cache/demo-audit.png
   ```
   Inspect the contact sheet (if your client supports viewing images) and fix any errors, seams, or clipped text before rendering.
9. **Render final video:**
   ```bash
   python studio.py render --scene projects/standalone/demo/scene.html \
     --audio projects/standalone/demo/audio/vox_mix.wav \
     --duration 30 --fps 30 --aspect 16:9 --resolution 1080p \
     --output output/demo.mp4
   ```
   Supports `--aspect 16:9|9:16|1:1`, `--resolution 720p|1080p|4k`, `--format mp4|webm|png` (WebM uses VP9 with alpha). Auto-uses NVENC (NVIDIA) or VideoToolbox (macOS) with automatic `libx264` fallback.
10. **Optional live preview:** `python studio.py preview --scene <scene.html>` prints a `http://127.0.0.1:<port>/...` URL.

---

## Workspace Rules

- Keep `skills/` intact; put project-specific edits inside `projects/` and shared engine utilities inside `engine/`.
- Put finished owner-facing renders directly in `output/<title>.mp4`. Put temporary files in `cache/` and logs in `logs/`.
- Never add API keys, passwords, or secrets to workspace files.
- Always record source URL, license, and attribution for downloaded media. Verify factual claims before publishing.
