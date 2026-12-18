# Animation Skills

Read the matching `SKILL.md` before planning or building a video.

| Skill | Instructions | Best for | Dependencies | Outputs |
| --- | --- | --- | --- | --- |
| `finn-vox-maps` | [skills/finn-vox-maps/SKILL.md](skills/finn-vox-maps/SKILL.md) | Printed atlases, 3D tilted satellite maps, animated routes, archival photo split-screens, and kinetic editorial typography | Core setup (Chromium, Puppeteer, Three.js, Python, FFmpeg/FFprobe) | H.264 MP4, alpha WebM, or PNG sequences |
| `lourd-history-editorial` *(optional)* | [skills/lourd-history-editorial/SKILL.md](skills/lourd-history-editorial/SKILL.md) | Presenter-led documentary post-production, B-roll, photographic collage, and native DaVinci Resolve assembly | Optional `--with-asr` (`faster-whisper`) and paid DaVinci Resolve Studio (Local scripting) | Editable DRP, timeline/MP4, edit plan & provenance |

## Shared Narration (TTS)

Use `python studio.py tts`:
- **Default (`--engine edge`):** Edge TTS via `engine/dependencies/.venv` (free, tiny, online, supports `--word-timing` JSON). Voices include `en-US-AndrewNeural`, `en-US-BrianNeural`, `en-US-AriaNeural`, `en-US-EmmaNeural`, `en-GB-RyanNeural`, `fil-PH-AngeloNeural`, `fil-PH-BlessicaNeural`.
- **Optional offline (`--engine kokoro`):** Kokoro-82M (Apache-2.0), installed once via `python setup.py --with-kokoro` into `engine/dependencies/kokoro/`. Auto-selects CUDA, MPS, or CPU. Pass `--offline` after weights are cached.
- **Bring your own audio:** any `.wav` or `.mp3` can be passed directly to `python studio.py audio` or `python studio.py render --audio`.

## Shared Asset & Footage Tools

- `python studio.py assets list|search|natural-earth|add` — shared attributed asset registry (`assets/registry.json`).
- `python studio.py maps` — Esri World Imagery & Shaded Relief tile stitcher + GeoJSON compiler.
- `python studio.py archival` — Wikimedia Commons high-res documentary photo fetcher.
- `python studio.py footage discover|scan|clip` — public video discovery (Commons, Internet Archive, NASA, LOC), FFmpeg scene scanning, and frame-accurate clipping.
