"""Unified cross-platform TTS CLI (Edge TTS default, optional local Kokoro CUDA/MPS/CPU)."""

import argparse
import asyncio
import html
import json
import os
import subprocess
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEPS_PATH = ROOT / "config" / "dependencies.json"
KOKORO_MODELS = ROOT / "engine" / "dependencies" / "kokoro" / "models"

EDGE_VOICES = (
    "en-US-AndrewNeural",
    "en-US-BrianNeural",
    "en-US-AriaNeural",
    "en-US-EmmaNeural",
    "en-GB-RyanNeural",
    "en-GB-SoniaNeural",
    "fil-PH-AngeloNeural",
    "fil-PH-BlessicaNeural",
)

KOKORO_VOICES = (
    "bm_george",
    "bm_fable",
    "am_michael",
    "am_fenrir",
    "am_puck",
    "af_heart",
    "af_bella",
)


def resolve_inside_root(value: str) -> Path:
    p = Path(value)
    if not p.is_absolute():
        p = ROOT / p
    p = p.resolve()
    p.relative_to(ROOT.resolve())
    return p


def load_ffmpeg() -> str:
    if DEPS_PATH.is_file():
        deps = json.loads(DEPS_PATH.read_text(encoding="utf-8-sig"))
        if deps.get("FFmpeg"):
            return deps["FFmpeg"]
    return "ffmpeg"


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return round(w.getnframes() / w.getframerate(), 3)


def run_edge(text: str, voice: str, rate: str, pitch: str, output: Path, timing_out: Path | None):
    try:
        import edge_tts
    except ImportError as exc:
        raise SystemExit("edge-tts is not installed. Run `python setup.py` first.") from exc

    async def synth(mp3_path: Path):
        comm = edge_tts.Communicate(text, voice=voice, rate=rate, pitch=pitch, boundary="WordBoundary")
        words = []
        with mp3_path.open("wb") as handle:
            async for item in comm.stream():
                if item["type"] == "audio":
                    handle.write(item["data"])
                elif item["type"] == "WordBoundary":
                    words.append({
                        "text": html.unescape(item["text"]),
                        "start": round(item["offset"] / 1e7, 4),
                        "end": round((item["offset"] + item["duration"]) / 1e7, 4),
                    })
        return words

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        mp3_path = Path(tmp) / "speech.mp3"
        words = asyncio.run(synth(mp3_path))
        if not mp3_path.is_file() or mp3_path.stat().st_size == 0:
            raise RuntimeError("Edge TTS returned empty audio.")
        if output.suffix.lower() == ".mp3":
            output.write_bytes(mp3_path.read_bytes())
        else:
            ffmpeg = load_ffmpeg()
            subprocess.run([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(mp3_path),
                "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le",
                str(output),
            ], check=True)

    if timing_out:
        timing_out.parent.mkdir(parents=True, exist_ok=True)
        timing_out.write_text(json.dumps({"engine": "edge", "voice": voice, "words": words}, indent=2) + "\n", encoding="utf-8")

    info = {"engine": "edge", "voice": voice, "output": output.relative_to(ROOT).as_posix()}
    if output.suffix.lower() == ".wav":
        info["duration_seconds"] = wav_duration(output)
        info["sample_rate"] = 24000
    if timing_out:
        info["word_timing"] = timing_out.relative_to(ROOT).as_posix()
        info["word_count"] = len(words)
    print(json.dumps(info, indent=2))


def run_kokoro(text: str, voice: str, speed: float, device_arg: str, output: Path, timing_out: Path | None, offline: bool):
    os.environ["HF_HOME"] = str(KOKORO_MODELS)
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if offline:
        os.environ["HF_HUB_OFFLINE"] = "1"
    try:
        from kokoro import KPipeline
        import numpy as np
        import soundfile as sf
        import torch
    except ImportError as exc:
        raise SystemExit("Kokoro is not installed. Run `python setup.py --with-kokoro` first.") from exc

    if device_arg == "auto":
        if torch.cuda.is_available():
            device = "cuda"
        elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            device = "mps"
        else:
            device = "cpu"
    else:
        device = device_arg

    pipe = KPipeline(lang_code=voice[0], repo_id="hexgrad/Kokoro-82M", device=device)
    chunks = []
    words = []
    cursor_sec = 0.0
    sr = 24000
    for result in pipe(text, voice=voice, speed=speed, split_pattern=r"\n+"):
        audio = result.audio
        if audio is None:
            continue
        if isinstance(audio, torch.Tensor):
            audio = audio.detach().cpu().numpy()
        arr = np.asarray(audio, dtype=np.float32).reshape(-1)
        for tok in getattr(result, "tokens", None) or []:
            if getattr(tok, "start_ts", None) is not None and getattr(tok, "end_ts", None) is not None:
                words.append({
                    "text": str(tok.text),
                    "start": round(cursor_sec + float(tok.start_ts), 4),
                    "end": round(cursor_sec + float(tok.end_ts), 4),
                })
        chunks.append(arr)
        cursor_sec += len(arr) / sr

    if not chunks:
        raise RuntimeError("Kokoro returned empty audio.")

    output.parent.mkdir(parents=True, exist_ok=True)
    samples = np.concatenate(chunks)
    sf.write(str(output), samples, sr, format="WAV", subtype="PCM_16")

    if timing_out:
        timing_out.parent.mkdir(parents=True, exist_ok=True)
        timing_out.write_text(json.dumps({"engine": "kokoro", "voice": voice, "device": device, "words": words}, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "engine": "kokoro",
        "voice": voice,
        "device": device,
        "output": output.relative_to(ROOT).as_posix(),
        "duration_seconds": wav_duration(output),
        "sample_rate": sr,
        **({"word_timing": timing_out.relative_to(ROOT).as_posix(), "word_count": len(words)} if timing_out else {}),
    }, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("edge", "kokoro"), default="edge")
    parser.add_argument("--list-voices", action="store_true")
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--text")
    src.add_argument("--script")
    parser.add_argument("--voice")
    parser.add_argument("--rate", default="+0%", help="Edge TTS rate, e.g. +5%% or -5%%")
    parser.add_argument("--pitch", default="+0Hz", help="Edge TTS pitch, e.g. -2Hz")
    parser.add_argument("--speed", type=float, default=1.0, help="Kokoro speed (0.5–2.0)")
    parser.add_argument("--device", choices=("auto", "cuda", "mps", "cpu"), default="auto", help="Kokoro compute device")
    parser.add_argument("--offline", action="store_true", help="Kokoro: force offline Hugging Face cache")
    parser.add_argument("--output", help="Output .wav (or .mp3 for edge) inside studio root")
    parser.add_argument("--word-timing", help="Optional JSON path to save word-level timestamps")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    if args.list_voices:
        print(json.dumps(EDGE_VOICES if args.engine == "edge" else KOKORO_VOICES, indent=2))
        return

    if (args.text is None and args.script is None) or not args.output:
        parser.error("Provide --text or --script, plus --output.")

    text = args.text if args.text is not None else resolve_inside_root(args.script).read_text(encoding="utf-8-sig")
    if not text.strip():
        parser.error("Narration text is empty.")

    output = resolve_inside_root(args.output)
    if output.exists() and not args.overwrite:
        raise SystemExit(f"Output already exists (pass --overwrite to replace): {output}")

    timing_out = resolve_inside_root(args.word_timing) if args.word_timing else None
    voice = args.voice or ("en-US-AndrewNeural" if args.engine == "edge" else "bm_george")

    if args.engine == "edge":
        run_edge(text, voice, args.rate, args.pitch, output, timing_out)
    else:
        if output.suffix.lower() != ".wav":
            parser.error("Kokoro output must be a .wav file.")
        if not 0.5 <= args.speed <= 2.0:
            parser.error("Kokoro --speed must be between 0.5 and 2.0.")
        run_kokoro(text, voice, args.speed, args.device, output, timing_out, args.offline)


if __name__ == "__main__":
    main()
