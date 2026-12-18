"""Cross-platform render, audit contact-sheet, and live preview CLI."""

import argparse
import http.server
import json
import math
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RENDERER_DIR = ROOT / "engine" / "renderer"
DEPS_PATH = ROOT / "config" / "dependencies.json"
STUDIO_PATH = ROOT / "config" / "studio.json"
PUPPETEER_ENTRY = ROOT / "engine" / "dependencies" / "package.json"

ASPECT_DIMENSIONS = {
    ("16:9", "720p"): (1280, 720),
    ("16:9", "1080p"): (1920, 1080),
    ("16:9", "4k"): (3840, 2160),
    ("9:16", "720p"): (720, 1280),
    ("9:16", "1080p"): (1080, 1920),
    ("9:16", "4k"): (2160, 3840),
    ("1:1", "720p"): (720, 720),
    ("1:1", "1080p"): (1080, 1080),
    ("1:1", "4k"): (2160, 2160),
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_deps() -> dict:
    if not DEPS_PATH.is_file():
        raise SystemExit("Missing config/dependencies.json. Run `python setup.py` first.")
    return load_json(DEPS_PATH)


def resolve_inside_root(value: str) -> Path:
    p = Path(value)
    if not p.is_absolute():
        p = ROOT / p
    p = p.resolve()
    try:
        p.relative_to(ROOT.resolve())
    except ValueError as exc:
        raise SystemExit(f"Path must be inside studio root: {value}") from exc
    return p


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "application/javascript",
        ".mjs": "application/javascript",
        ".json": "application/json",
        ".geojson": "application/geo+json",
        ".svg": "image/svg+xml",
        ".woff2": "font/woff2",
        ".wasm": "application/wasm",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        if self.path.split("?", 1)[0] == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, format, *args):
        pass


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_server(port: int = 0):
    server = ThreadedHTTPServer(("127.0.0.1", port), QuietHandler)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, actual_port


def pick_dimensions(args) -> tuple[int, int]:
    if args.width and args.height:
        return int(args.width), int(args.height)
    key = (args.aspect, args.resolution.lower())
    if key not in ASPECT_DIMENSIONS:
        raise SystemExit(f"Unsupported aspect/resolution combination: {key}")
    return ASPECT_DIMENSIONS[key]


def run_capture(
    deps: dict,
    scene_rel: str,
    frames_dir: Path,
    profile_dir: Path,
    width: int,
    height: int,
    fps: int,
    total: int,
    fmt: str,
    sample_times: list[float] | None = None,
    software_webgl: bool = False,
) -> dict:
    server, port = start_server(0)
    base = f"http://127.0.0.1:{port}/"
    url = base + urllib.parse.quote(scene_rel.replace("\\", "/").lstrip("/"), safe="/")
    cmd = [
        deps["Node"],
        str(RENDERER_DIR / "render.mjs"),
        deps["Browser"],
        url,
        base,
        str(frames_dir),
        str(width),
        str(height),
        str(fps),
        str(total),
        str(profile_dir),
        str(PUPPETEER_ENTRY),
        fmt,
        json.dumps(sample_times) if sample_times is not None else "",
        "1" if software_webgl else "0",
    ]
    probe = {}
    preview = {}
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(RENDERER_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            stripped = line.strip()
            if stripped.startswith("STUDIO_PROBE "):
                probe = json.loads(stripped[len("STUDIO_PROBE "):])
            elif stripped.startswith("STUDIO_PREVIEW "):
                preview = json.loads(stripped[len("STUDIO_PREVIEW "):])
            elif stripped:
                print(stripped, flush=True)
        code = proc.wait()
        if code != 0:
            raise SystemExit(f"Frame capture failed with exit code {code}")
    finally:
        server.shutdown()
        server.server_close()
    return {"probe": probe, "preview": preview}


def probe_video(ffprobe: str, path: Path) -> dict:
    res = subprocess.run(
        [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)


def cmd_render(args):
    deps = load_deps()
    scene_arg = args.scene
    audio_arg = args.audio
    fps = args.fps
    width, height = pick_dimensions(args)
    total_frames = args.frames

    if args.manifest:
        mpath = resolve_inside_root(args.manifest)
        manifest = load_json(mpath)
        scene_arg = scene_arg or manifest["scene"]
        audio_arg = audio_arg or manifest.get("audio")
        fps = int(manifest.get("fps", fps))
        if not args.width and "width" in manifest:
            width = int(manifest["width"])
        if not args.height and "height" in manifest:
            height = int(manifest["height"])
        if total_frames is None:
            total_frames = int(manifest["frames"]) if "frames" in manifest else None

    if not scene_arg:
        raise SystemExit("Provide --scene (or --manifest with a scene field).")

    scene_path = resolve_inside_root(scene_arg)
    if not scene_path.is_file():
        raise SystemExit(f"Scene file not found: {scene_path}")
    scene_rel = scene_path.relative_to(ROOT).as_posix()

    if total_frames is None:
        if args.duration is None:
            raise SystemExit("Provide --duration (seconds) or --frames.")
        total_frames = max(1, round(float(args.duration) * fps))

    audio_path = resolve_inside_root(audio_arg) if audio_arg else None
    if audio_path and not audio_path.is_file():
        raise SystemExit(f"Audio file not found: {audio_path}")

    fmt = args.format.lower()
    if args.output:
        out_path = resolve_inside_root(args.output)
    else:
        stem = scene_path.parent.name if scene_path.stem == "scene" else scene_path.stem
        ext = "" if fmt == "png" else f".{fmt}"
        out_path = (ROOT / "output" / f"{stem}{ext}").resolve()

    job_id = args.job_id or f"job-{uuid.uuid4().hex[:8]}"
    frames_dir = ROOT / "cache" / "frames" / job_id
    profile_dir = ROOT / "cache" / "browser" / job_id
    shutil.rmtree(frames_dir, ignore_errors=True)
    shutil.rmtree(profile_dir, ignore_errors=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    started = time.time()
    print(f"Rendering {scene_rel} ({width}x{height} @ {fps}fps, {total_frames} frames, {fmt})...")
    meta = run_capture(
        deps, scene_rel, frames_dir, profile_dir, width, height, fps, total_frames, fmt,
        software_webgl=args.software_webgl,
    )

    try:
        if fmt == "png":
            if out_path.exists():
                shutil.rmtree(out_path)
            shutil.copytree(frames_dir, out_path)
            used_codec = "png"
        elif fmt == "webm":
            out_path.parent.mkdir(parents=True, exist_ok=True)
            cmd = [
                deps["FFmpeg"], "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-framerate", str(fps),
                "-i", str(frames_dir / "frame-%06d.png"),
            ]
            if audio_path:
                cmd += ["-i", str(audio_path)]
            cmd += [
                "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "24",
                *(["-c:a", "libopus", "-af", "apad", "-shortest"] if audio_path else []),
                str(out_path),
            ]
            subprocess.run(cmd, check=True)
            used_codec = "libvpx-vp9"
        else:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            candidates = []
            if args.codec != "auto":
                candidates.append(args.codec)
            else:
                if deps.get("NVENC"):
                    candidates.append("h264_nvenc")
                elif sys.platform == "darwin":
                    candidates.append("h264_videotoolbox")
            if "libx264" not in candidates:
                candidates.append("libx264")

            used_codec = None
            for codec in candidates:
                cmd = [
                    deps["FFmpeg"], "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                    "-framerate", str(fps),
                    "-i", str(frames_dir / "frame-%06d.png"),
                ]
                if audio_path:
                    cmd += ["-i", str(audio_path)]
                cmd += ["-c:v", codec]
                if codec == "libx264":
                    cmd += ["-preset", "medium", "-crf", "16"]
                elif codec == "h264_videotoolbox":
                    cmd += ["-b:v", "12M"]
                cmd += [
                    "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart",
                    *(["-c:a", "aac", "-b:a", "192k", "-af", "apad", "-shortest"] if audio_path else []),
                    str(out_path),
                ]
                res = subprocess.run(cmd)
                if res.returncode == 0:
                    used_codec = codec
                    break
                print(f"Encoder {codec} failed, trying fallback...", flush=True)
            if not used_codec:
                raise SystemExit("FFmpeg encoding failed for all attempted codecs.")

        elapsed = round(time.time() - started, 2)
        summary = {
            "output": str(out_path.relative_to(ROOT).as_posix()),
            "codec": used_codec,
            "width": width,
            "height": height,
            "fps": fps,
            "frames": total_frames,
            "elapsed_seconds": elapsed,
            "probe": meta["probe"],
            "scene_errors": meta["preview"].get("sceneErrors", []),
            "failed_resources": meta["preview"].get("failedResources", []),
        }
        if out_path.is_file():
            summary["size_bytes"] = out_path.stat().st_size
            info = probe_video(deps["FFprobe"], out_path)
            summary["duration_seconds"] = float(info.get("format", {}).get("duration", 0))
            sidecar = out_path.with_suffix(".json")
            sidecar.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(summary, indent=2))
    finally:
        if not args.keep_cache:
            shutil.rmtree(frames_dir, ignore_errors=True)
            shutil.rmtree(profile_dir, ignore_errors=True)


def cmd_audit(args):
    deps = load_deps()
    scene_path = resolve_inside_root(args.scene)
    if not scene_path.is_file():
        raise SystemExit(f"Scene file not found: {scene_path}")
    scene_rel = scene_path.relative_to(ROOT).as_posix()
    times = [float(t.strip()) for t in args.times.split(",") if t.strip()]
    if not times:
        raise SystemExit("Provide at least one timestamp via --times.")
    width, height = pick_dimensions(args)
    out_path = resolve_inside_root(args.output or "cache/audit-sheet.png")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    job_id = f"audit-{uuid.uuid4().hex[:8]}"
    frames_dir = ROOT / "cache" / "frames" / job_id
    profile_dir = ROOT / "cache" / "browser" / job_id
    frames_dir.mkdir(parents=True, exist_ok=True)

    try:
        meta = run_capture(
            deps, scene_rel, frames_dir, profile_dir, width, height, args.fps,
            max(1, round((max(times) + 1.0) * args.fps)), "png",
            sample_times=times, software_webgl=args.software_webgl,
        )
        cols = min(4, len(times))
        rows = math.ceil(len(times) / cols)
        tile_w = 480 if width >= height else 270
        tile_h = -2
        subprocess.run([
            deps["FFmpeg"], "-hide_banner", "-loglevel", "error", "-y",
            "-framerate", "1",
            "-i", str(frames_dir / "frame-%06d.png"),
            "-vf", f"scale={tile_w}:{tile_h},tile={cols}x{rows}",
            "-frames:v", "1",
            str(out_path),
        ], check=True)
        print(json.dumps({
            "contact_sheet": out_path.relative_to(ROOT).as_posix(),
            "times": times,
            "probe": meta["probe"],
            "diagnostics": meta["preview"],
        }, indent=2))
    finally:
        if not args.keep_cache:
            shutil.rmtree(frames_dir, ignore_errors=True)
            shutil.rmtree(profile_dir, ignore_errors=True)


def cmd_preview(args):
    scene_path = resolve_inside_root(args.scene)
    if not scene_path.is_file():
        raise SystemExit(f"Scene file not found: {scene_path}")
    scene_rel = scene_path.relative_to(ROOT).as_posix()
    server, port = start_server(args.port)
    url = f"http://127.0.0.1:{port}/{urllib.parse.quote(scene_rel, safe='/')}"
    print(f"Previewing: {url}", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


def add_common_video_args(p: argparse.ArgumentParser, defaults: dict):
    p.add_argument("--fps", type=int, default=int(defaults.get("defaultFps", 30)))
    p.add_argument("--aspect", choices=("16:9", "9:16", "1:1"), default=defaults.get("defaultAspect", "16:9"))
    p.add_argument("--resolution", choices=("720p", "1080p", "4k"), default=defaults.get("defaultResolution", "1080p"))
    p.add_argument("--width", type=int)
    p.add_argument("--height", type=int)
    p.add_argument("--software-webgl", action="store_true", help="Force SwiftShader software WebGL (useful on headless servers)")
    p.add_argument("--keep-cache", action="store_true")


def main():
    defaults = load_json(STUDIO_PATH) if STUDIO_PATH.is_file() else {}
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    r = sub.add_parser("render", help="Render an HTML scene to MP4, WebM, or PNG sequence")
    r.add_argument("--scene", help="Path to scene.html (relative to studio root)")
    r.add_argument("--manifest", help="Optional render-manifest.json")
    r.add_argument("--output", help="Output file (or directory for png format)")
    r.add_argument("--duration", type=float, help="Duration in seconds")
    r.add_argument("--frames", type=int, help="Exact frame count")
    r.add_argument("--audio", help="Optional narration/mix audio file (WAV, MP3, etc.)")
    r.add_argument("--format", choices=("mp4", "webm", "png"), default=defaults.get("defaultFormat", "mp4"))
    r.add_argument("--codec", choices=("auto", "h264_nvenc", "h264_videotoolbox", "libx264"), default="auto")
    r.add_argument("--job-id")
    add_common_video_args(r, defaults)
    r.set_defaults(func=cmd_render)

    a = sub.add_parser("audit", help="Capture a tiled contact sheet and diagnostics for sample timestamps")
    a.add_argument("--scene", required=True)
    a.add_argument("--times", required=True, help="Comma-separated timestamps in seconds, e.g. 0.5,2.0,4.5")
    a.add_argument("--output", help="Output image path (default: cache/audit-sheet.png)")
    add_common_video_args(a, defaults)
    a.set_defaults(func=cmd_audit)

    pv = sub.add_parser("preview", help="Serve the studio locally to preview a scene in your browser")
    pv.add_argument("--scene", required=True)
    pv.add_argument("--port", type=int, default=0)
    pv.set_defaults(func=cmd_preview)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
