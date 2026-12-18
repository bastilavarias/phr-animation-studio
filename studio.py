#!/usr/bin/env python3
"""Unified CLI entrypoint for Animation Studio (cross-platform, stdlib-only)."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEPS_PATH = ROOT / "config" / "dependencies.json"

HELP = """Animation Studio CLI — end-to-end scripting to rendering.

Usage: python studio.py <command> [args...]

Commands:
  setup       Detect/install dependencies and run smoke verification
  doctor      Check installed dependencies without changing anything
  tts         Generate narration WAV (+ optional word timestamps) via Edge TTS or Kokoro
  audio       Pace/normalize VO, detect silence beats, and mix editorial music bed
  maps        Stitch Esri World Imagery / Shaded Relief maps & compile Natural Earth GeoJSON
  archival    Fetch high-res Wikimedia Commons archival photos
  assets      Manage shared attributed asset registry (list, search, natural-earth, add)
  footage     Discover, scan, rank, and clip archival/public video footage
  audit       Capture a tiled contact sheet + diagnostics for sample scene timestamps
  render      Render an HTML/Three.js scene to MP4, alpha WebM, or PNG sequence
  preview     Serve the studio locally to preview a scene in your browser
  editorial   Optional: Lourd Editorial helper (conform, transcribe, align, scene, validate)
  resolve     Optional: DaVinci Resolve Studio helper (probe, build)

Run `python studio.py <command> --help` for command-specific flags.
"""


def load_deps() -> dict:
    if DEPS_PATH.is_file():
        return json.loads(DEPS_PATH.read_text(encoding="utf-8-sig"))
    return {}


def with_ffmpeg_env(deps: dict) -> dict:
    env = os.environ.copy()
    ff = deps.get("FFmpeg")
    if ff:
        ff_dir = str(Path(ff).parent)
        env["PATH"] = ff_dir + os.pathsep + env.get("PATH", "")
    return env


def run(python_exe: str, script: Path, rest: list[str], deps: dict) -> int:
    return subprocess.call([python_exe, str(script), *rest], cwd=str(ROOT), env=with_ffmpeg_env(deps))


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(HELP)
        return 0

    cmd, rest = sys.argv[1], sys.argv[2:]
    if cmd == "setup":
        return subprocess.call([sys.executable, str(ROOT / "setup.py"), *rest], cwd=str(ROOT))
    if cmd == "doctor":
        return subprocess.call([sys.executable, str(ROOT / "setup.py"), "--doctor", *rest], cwd=str(ROOT))

    deps = load_deps()
    py = deps.get("VenvPython") if deps.get("VenvPython") and Path(deps["VenvPython"]).is_file() else sys.executable

    if cmd in ("render", "audit", "preview"):
        return run(sys.executable, ROOT / "engine" / "scripts" / "render_cli.py", [cmd, *rest], deps)

    if cmd == "tts":
        use_kokoro = False
        for i, arg in enumerate(rest):
            if arg == "--engine=kokoro" or (arg == "--engine" and i + 1 < len(rest) and rest[i + 1] == "kokoro"):
                use_kokoro = True
        if use_kokoro:
            kpy = deps.get("KokoroPython")
            if not kpy or not Path(kpy).is_file():
                print("Kokoro is not installed. Run `python setup.py --with-kokoro` first.", file=sys.stderr)
                return 1
            return run(kpy, ROOT / "engine" / "scripts" / "tts.py", rest, deps)
        return run(py, ROOT / "engine" / "scripts" / "tts.py", rest, deps)

    if cmd == "audio":
        return run(sys.executable, ROOT / "skills" / "finn-vox-maps" / "scripts" / "mix_vox_audio.py", rest, deps)
    if cmd == "maps":
        return run(sys.executable, ROOT / "skills" / "finn-vox-maps" / "scripts" / "stitch_maps.py", rest, deps)
    if cmd == "archival":
        return run(sys.executable, ROOT / "skills" / "finn-vox-maps" / "scripts" / "fetch_archival.py", rest, deps)
    if cmd == "assets":
        return run(sys.executable, ROOT / "engine" / "scripts" / "assets.py", rest, deps)
    if cmd == "footage":
        return run(py, ROOT / "engine" / "scripts" / "footage.py", rest, deps)

    if cmd == "editorial":
        if rest and rest[0] == "transcribe":
            apy = deps.get("AsrPython")
            if not apy or not Path(apy).is_file():
                print("ASR (faster-whisper) is not installed. Run `python setup.py --with-asr` first.", file=sys.stderr)
                return 1
            return run(apy, ROOT / "skills" / "lourd-history-editorial" / "scripts" / "editorial.py", rest, deps)
        return run(sys.executable, ROOT / "skills" / "lourd-history-editorial" / "scripts" / "editorial.py", rest, deps)

    if cmd == "resolve":
        return run(sys.executable, ROOT / "skills" / "lourd-history-editorial" / "scripts" / "resolve_edit.py", rest, deps)

    print(f"Unknown command: {cmd}\n", file=sys.stderr)
    print(HELP, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
