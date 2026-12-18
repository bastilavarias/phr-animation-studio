# Lourd History Editorial
One reusable editing skill; owner supplies script and footage. Agent performs semantic and visual decisions assisted by tools. Candidate matching is lexical and not a substitute for reviewing real performance.
ASR: faster-whisper in a dedicated environment; local cached multilingual model directory; CPU int8 by default, CUDA only after runtime verification. Taglish accuracy requires review. No external upload.
Resolve: running Studio with Local scripting; unique project only. Builder verifies frame placement and exports DRP; advanced color/audio/Fusion/transition treatments require editorial passes. Media remain linked to originals or conform copies. DRP is not a media archive. Optional render is checked on disk. No overwrites.
For first real episode provide script, footage and optional B-roll. Synthetic benchmarks validate engineering, not human delivery or creative quality.

## Optional runtime setup (cross-platform)
- ASR: install via `python setup.py --with-asr` (creates `engine/dependencies/lourd-asr/.venv` with `faster-whisper` and downloads the multilingual `small` model into `engine/dependencies/lourd-asr/models/small`). CPU int8 runs offline; CUDA is optional.
- DaVinci Resolve Studio: paid optional dependency. Open Resolve Studio with **Local** external scripting enabled in Preferences → System → General. `resolve_edit.py` auto-detects default Windows, macOS, and Linux scripting paths (or override via `RESOLVE_SCRIPT_API` and `RESOLVE_SCRIPT_LIB`).
- Keep each real episode's source, original script, manifest, linked media, generated assets and Resolve project export together. Use explicit new outputs; no overwrites.