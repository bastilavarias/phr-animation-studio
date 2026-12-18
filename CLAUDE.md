# CLAUDE.md

Read `AGENTS.md` for the full setup protocol, end-to-end production pipeline, and workspace rules. Also consult `SKILLS.md` (and the relevant `skills/<name>/SKILL.md`) before building a video, and `SETUP.md` for troubleshooting.

## Fast Start — "okay set it up"

When the user asks to set up the studio:
1. Confirm Python 3.11+ (`python3 --version` or `py -3 --version` / `python --version`).
2. Run:
   ```bash
   python setup.py --auto --with-natural-earth
   ```
   (Use `--software-webgl` on headless/GPU-less machines if WebGL fails. Only add `--with-kokoro` or `--with-asr` if the user asks for optional local offline TTS or speech-to-text.)
3. Report detected tools, encoder (`NVENC` / `VideoToolbox` / `libx264`), and smoke-render result, then ask what video they want to make.

## Main CLI

All steps run through `python studio.py <command>`:
`setup`, `doctor`, `tts`, `audio`, `maps`, `archival`, `assets`, `footage`, `audit`, `render`, `preview`, `editorial`, `resolve`.
