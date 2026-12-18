#!/usr/bin/env python3
"""Cross-platform, idempotent setup and doctor script for Animation Studio."""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEPS_DIR = ROOT / "engine" / "dependencies"
DEPS_JSON = ROOT / "config" / "dependencies.json"
REGISTRY_JSON = ROOT / "assets" / "registry.json"
REGISTRY_EXAMPLE = ROOT / "assets" / "registry.example.json"
CORE_VENV = DEPS_DIR / ".venv"
KOKORO_DIR = DEPS_DIR / "kokoro"
KOKORO_VENV = KOKORO_DIR / ".venv"
ASR_DIR = DEPS_DIR / "lourd-asr"
ASR_VENV = ASR_DIR / ".venv"

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"


def venv_python(venv_dir: Path) -> Path:
    return venv_dir / ("Scripts/python.exe" if IS_WIN else "bin/python")


def run_cmd(cmd: list[str], cwd: Path = ROOT, env: dict | None = None, check: bool = True) -> subprocess.CompletedProcess:
    print(f"  $ {' '.join(str(c) for c in cmd)}", flush=True)
    return subprocess.run([str(c) for c in cmd], cwd=str(cwd), env=env, check=check)


def which_any(*names: str) -> str | None:
    for name in names:
        found = shutil.which(name)
        if found:
            return str(Path(found).resolve())
    return None


def find_in_tree(base: Path, filename: str, max_depth: int = 5) -> str | None:
    if not base.is_dir():
        return None
    base_parts = len(base.parts)
    for root, dirs, files in os.walk(base):
        depth = len(Path(root).parts) - base_parts
        if depth > max_depth:
            dirs[:] = []
            continue
        for f in files:
            if f.lower() == filename.lower():
                return str((Path(root) / f).resolve())
    return None


def find_ffmpeg_pair(args) -> tuple[str | None, str | None]:
    ff_name = "ffmpeg.exe" if IS_WIN else "ffmpeg"
    fp_name = "ffprobe.exe" if IS_WIN else "ffprobe"

    ff = args.ffmpeg or os.environ.get("FFMPEG_PATH")
    fp = args.ffprobe or os.environ.get("FFPROBE_PATH")
    if args.ffmpeg_dir:
        d = Path(args.ffmpeg_dir).expanduser().resolve()
        ff = ff or str(d / ff_name)
        fp = fp or str(d / fp_name)

    ff = str(Path(ff).resolve()) if ff and Path(ff).is_file() else None
    fp = str(Path(fp).resolve()) if fp and Path(fp).is_file() else None

    if not ff:
        ff = which_any("ffmpeg")
    if not fp:
        fp = which_any("ffprobe")

    if not ff:
        ff = find_in_tree(DEPS_DIR / "ffmpeg", ff_name)
    if not fp and ff:
        sibling = Path(ff).parent / fp_name
        if sibling.is_file():
            fp = str(sibling)

    search_dirs: list[Path] = []
    if IS_MAC:
        search_dirs += [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    elif IS_WIN:
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        search_dirs += [
            Path("C:/ffmpeg/bin"),
            Path("C:/ProgramData/chocolatey/bin"),
            Path.home() / "scoop/shims",
            local / "Microsoft/WinGet/Links",
        ]
        winget_pkgs = local / "Microsoft/WinGet/Packages"
        if not ff and winget_pkgs.is_dir():
            for pkg in winget_pkgs.glob("*FFmpeg*"):
                hit = find_in_tree(pkg, ff_name, max_depth=4)
                if hit:
                    ff = hit
                    sib = Path(hit).parent / fp_name
                    if sib.is_file():
                        fp = fp or str(sib)
                    break

    for d in search_dirs:
        if not ff and (d / ff_name).is_file():
            ff = str((d / ff_name).resolve())
        if not fp and (d / fp_name).is_file():
            fp = str((d / fp_name).resolve())

    if ff and not fp:
        sib = Path(ff).parent / fp_name
        if sib.is_file():
            fp = str(sib)

    return ff, fp


def find_browser(args) -> str | None:
    override = args.browser or os.environ.get("CHROME_PATH") or os.environ.get("BROWSER_PATH")
    if override and Path(override).is_file():
        return str(Path(override).resolve())

    candidates: list[str] = []
    if IS_WIN:
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        la = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            rf"{pf}\Google\Chrome\Application\chrome.exe",
            rf"{pf86}\Google\Chrome\Application\chrome.exe",
            rf"{la}\Google\Chrome\Application\chrome.exe",
            rf"{pf}\Microsoft\Edge\Application\msedge.exe",
            rf"{pf86}\Microsoft\Edge\Application\msedge.exe",
            rf"{pf}\BraveSoftware\Brave-Browser\Application\brave.exe",
            rf"{la}\BraveSoftware\Brave-Browser\Application\brave.exe",
            rf"{la}\Chromium\Application\chrome.exe",
        ]
    elif IS_MAC:
        home = str(Path.home())
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            f"{home}/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
    else:
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser", "microsoft-edge"):
            hit = shutil.which(name)
            if hit:
                candidates.append(hit)

    for c in candidates:
        if c and Path(c).is_file():
            return str(Path(c).resolve())
    return None


def has_nvidia_gpu() -> bool:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return False
    res = subprocess.run([smi, "-L"], capture_output=True, text=True)
    return res.returncode == 0 and "GPU" in res.stdout


def detect_nvenc(ffmpeg: str | None) -> bool:
    if not ffmpeg or not has_nvidia_gpu():
        return False
    res = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True)
    return res.returncode == 0 and "h264_nvenc" in res.stdout


def find_compatible_kokoro_python() -> list[str] | None:
    if (3, 10) <= sys.version_info[:2] <= (3, 12):
        return [sys.executable]
    if IS_WIN and shutil.which("py"):
        for ver in ("-3.12", "-3.11", "-3.10"):
            res = subprocess.run(["py", ver, "-c", "import sys; print(sys.executable)"], capture_output=True, text=True)
            if res.returncode == 0 and res.stdout.strip():
                return [res.stdout.strip()]
    else:
        for name in ("python3.12", "python3.11", "python3.10"):
            hit = shutil.which(name)
            if hit:
                return [hit]
    return None


def try_install_ffmpeg() -> bool:
    if IS_WIN and shutil.which("winget"):
        print("Installing FFmpeg via winget...")
        res = run_cmd([
            "winget", "install", "-e", "--id", "Gyan.FFmpeg",
            "--accept-source-agreements", "--accept-package-agreements",
        ], check=False)
        return res.returncode == 0
    if IS_MAC and shutil.which("brew"):
        print("Installing FFmpeg via Homebrew...")
        res = run_cmd(["brew", "install", "ffmpeg"], check=False)
        return res.returncode == 0
    return False


def print_missing_hints(missing: list[str]):
    print("\nMissing system prerequisites:", file=sys.stderr)
    for item in missing:
        print(f"  - {item}", file=sys.stderr)
    print("\nInstall commands:", file=sys.stderr)
    if IS_WIN:
        print("  winget install OpenJS.NodeJS.LTS Gyan.FFmpeg Google.Chrome", file=sys.stderr)
    elif IS_MAC:
        print("  brew install node ffmpeg && brew install --cask google-chrome", file=sys.stderr)
    else:
        print("  sudo apt-get update && sudo apt-get install -y nodejs npm ffmpeg chromium", file=sys.stderr)
    print("\nOr pass explicit paths: python setup.py --ffmpeg-dir <dir> --browser <path>", file=sys.stderr)


def collect_status(args) -> dict:
    existing = json.loads(DEPS_JSON.read_text(encoding="utf-8-sig")) if DEPS_JSON.is_file() else {}
    def saved(key: str) -> str | None:
        val = existing.get(key)
        return str(Path(val).resolve()) if val and Path(val).is_file() else None

    node = args.node or which_any("node") or saved("Node")
    npm = which_any("npm.cmd", "npm") if IS_WIN else which_any("npm")
    ff, fp = find_ffmpeg_pair(args)
    ff = ff or saved("FFmpeg")
    fp = fp or saved("FFprobe")
    browser = find_browser(args) or saved("Browser")
    nvenc = detect_nvenc(ff)
    vpy = venv_python(CORE_VENV)
    kpy = venv_python(KOKORO_VENV)
    apy = venv_python(ASR_VENV)
    return {
        "platform": platform.platform(),
        "python": sys.executable,
        "python_version": platform.python_version(),
        "node": node,
        "npm": npm,
        "ffmpeg": ff,
        "ffprobe": fp,
        "browser": browser,
        "nvenc": nvenc,
        "nvidia_gpu": has_nvidia_gpu(),
        "node_modules_ready": (DEPS_DIR / "node_modules" / "puppeteer-core").is_dir() and (DEPS_DIR / "node_modules" / "three").is_dir(),
        "core_venv_ready": vpy.is_file(),
        "kokoro_ready": kpy.is_file(),
        "asr_ready": apy.is_file(),
        "dependencies_json": DEPS_JSON.is_file(),
        "registry_json": REGISTRY_JSON.is_file(),
    }


def write_deps_json(status: dict):
    DEPS_JSON.parent.mkdir(parents=True, exist_ok=True)
    vpy = venv_python(CORE_VENV)
    kpy = venv_python(KOKORO_VENV)
    apy = venv_python(ASR_VENV)
    data = {
        "Node": status["node"],
        "Python": status["python"],
        "VenvPython": str(vpy.resolve()) if vpy.is_file() else None,
        "FFmpeg": status["ffmpeg"],
        "FFprobe": status["ffprobe"],
        "Browser": status["browser"],
        "NVENC": bool(status["nvenc"]),
        "KokoroPython": str(kpy.resolve()) if kpy.is_file() else None,
        "AsrPython": str(apy.resolve()) if apy.is_file() else None,
    }
    DEPS_JSON.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {DEPS_JSON.relative_to(ROOT).as_posix()}")


def install_kokoro():
    print("\n[Optional] Setting up local Kokoro TTS...")
    base = find_compatible_kokoro_python()
    if not base:
        raise SystemExit("Kokoro requires Python 3.10–3.12 (PyTorch/kokoro wheels). Install Python 3.12 and re-run with --with-kokoro.")
    KOKORO_DIR.mkdir(parents=True, exist_ok=True)
    kpy = venv_python(KOKORO_VENV)
    if not kpy.is_file():
        run_cmd([*base, "-m", "venv", str(KOKORO_VENV)])
    run_cmd([str(kpy), "-m", "pip", "install", "--upgrade", "pip"])
    if not IS_MAC and has_nvidia_gpu():
        print("NVIDIA GPU detected — installing PyTorch with CUDA 12.8...")
        run_cmd([str(kpy), "-m", "pip", "install", "--index-url", "https://download.pytorch.org/whl/cu128", "torch==2.8.0+cu128"])
    else:
        print("No NVIDIA CUDA GPU detected — installing standard PyTorch (MPS on Apple Silicon, CPU otherwise)...")
        run_cmd([str(kpy), "-m", "pip", "install", "torch"])
    run_cmd([str(kpy), "-m", "pip", "install", "-r", str(DEPS_DIR / "requirements-kokoro.txt")])

    env = os.environ.copy()
    env["HF_HOME"] = str(KOKORO_DIR / "models")
    env["HF_HUB_DISABLE_TELEMETRY"] = "1"
    run_cmd([
        str(kpy), "-c",
        'from huggingface_hub import hf_hub_download; r="hexgrad/Kokoro-82M"; '
        '[hf_hub_download(r,f) for f in ["config.json","kokoro-v1_0.pth"]+'
        '["voices/"+v+".pt" for v in ["bm_george","am_michael","af_heart","af_bella"]]]',
    ], env=env)
    print("Kokoro setup complete.")


def install_asr():
    print("\n[Optional] Setting up local faster-whisper ASR...")
    ASR_DIR.mkdir(parents=True, exist_ok=True)
    apy = venv_python(ASR_VENV)
    if not apy.is_file():
        run_cmd([sys.executable, "-m", "venv", str(ASR_VENV)])
    run_cmd([str(apy), "-m", "pip", "install", "--upgrade", "pip"])
    run_cmd([str(apy), "-m", "pip", "install", "-r", str(DEPS_DIR / "requirements-asr.txt")])
    model_dir = ASR_DIR / "models" / "small"
    if not (model_dir / "model.bin").is_file():
        run_cmd([
            str(apy), "-c",
            f'from faster_whisper.utils import download_model; download_model("small", output_dir={str(model_dir)!r})',
        ])
    print("ASR setup complete.")


def run_verification(verify_tts: bool, keep_smoke: bool, software_webgl: bool):
    print("\n[Verify] Running editorial unit tests...")
    run_cmd([sys.executable, "skills/lourd-history-editorial/tests/test_editorial.py"])

    smoke_audit = ROOT / "cache" / "smoke-audit.png"
    smoke_mp4 = ROOT / "cache" / "smoke-test.mp4"
    smoke_json = ROOT / "cache" / "smoke-test.json"
    smoke_tts = ROOT / "cache" / "smoke-tts.wav"
    sw_flag = ["--software-webgl"] if software_webgl else []

    print("\n[Verify] Running smoke audit contact sheet...")
    run_cmd([
        sys.executable, "studio.py", "audit",
        "--scene", "projects/standalone/scenes/smoke-test/scene.html",
        "--times", "0.2,0.8",
        "--resolution", "720p",
        "--output", "cache/smoke-audit.png",
        *sw_flag,
    ])
    if not smoke_audit.is_file() or smoke_audit.stat().st_size == 0:
        raise SystemExit("Smoke audit failed: contact sheet was not created.")

    print("\n[Verify] Running 1-second smoke render...")
    run_cmd([
        sys.executable, "studio.py", "render",
        "--scene", "projects/standalone/scenes/smoke-test/scene.html",
        "--duration", "1",
        "--fps", "6",
        "--resolution", "720p",
        "--output", "cache/smoke-test.mp4",
        *sw_flag,
    ])
    if not smoke_mp4.is_file() or smoke_mp4.stat().st_size == 0:
        raise SystemExit("Smoke render failed: MP4 was not created.")
    if smoke_json.is_file():
        meta = json.loads(smoke_json.read_text(encoding="utf-8"))
        if meta.get("scene_errors") or meta.get("failed_resources"):
            raise SystemExit(f"Smoke render reported errors: {meta}")

    if verify_tts:
        print("\n[Verify] Running Edge TTS smoke test...")
        if smoke_tts.exists():
            smoke_tts.unlink()
        run_cmd([
            sys.executable, "studio.py", "tts",
            "--text", "Animation Studio is ready.",
            "--output", "cache/smoke-tts.wav",
        ])
        if not smoke_tts.is_file() or smoke_tts.stat().st_size == 0:
            raise SystemExit("TTS smoke test failed: WAV was not created.")

    if not keep_smoke:
        for p in (smoke_audit, smoke_mp4, smoke_json, smoke_tts):
            if p.exists():
                p.unlink()

    print("\nPASS: All setup verification checks succeeded.")


def main() -> int:
    if sys.version_info < (3, 11):
        print(f"Python 3.11+ is required (found {platform.python_version()}).", file=sys.stderr)
        return 1

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--doctor", action="store_true", help="Inspect current setup without modifying anything")
    parser.add_argument("--auto", action="store_true", help="Attempt to install missing system FFmpeg via winget/brew")
    parser.add_argument("--ffmpeg", help="Explicit path to ffmpeg executable")
    parser.add_argument("--ffprobe", help="Explicit path to ffprobe executable")
    parser.add_argument("--ffmpeg-dir", help="Directory containing ffmpeg and ffprobe")
    parser.add_argument("--browser", help="Explicit path to Chrome/Edge/Brave/Chromium")
    parser.add_argument("--node", help="Explicit path to node executable")
    parser.add_argument("--with-kokoro", action="store_true", help="Also install optional local Kokoro TTS (~8 GB CUDA / ~2 GB CPU)")
    parser.add_argument("--with-asr", action="store_true", help="Also install optional faster-whisper ASR (~800 MB)")
    parser.add_argument("--with-natural-earth", action="store_true", help="Download starter Natural Earth 50m world boundaries (~3 MB)")
    parser.add_argument("--verify-tts", action="store_true", help="Also run an online Edge TTS smoke check during verification")
    parser.add_argument("--software-webgl", action="store_true", help="Use SwiftShader WebGL during smoke verification")
    parser.add_argument("--skip-verify", action="store_true", help="Skip smoke render verification")
    parser.add_argument("--keep-smoke", action="store_true", help="Keep cache/smoke-* verification files")
    parser.add_argument("--reinstall", action="store_true", help="Force reinstall of Node and Python packages")
    args = parser.parse_args()

    status = collect_status(args)
    if args.doctor:
        print(json.dumps(status, indent=2))
        ready = all([
            status["node"], status["ffmpeg"], status["ffprobe"], status["browser"],
            status["node_modules_ready"], status["core_venv_ready"], status["dependencies_json"],
        ])
        return 0 if ready else 1

    if args.auto and (not status["ffmpeg"] or not status["ffprobe"]):
        if try_install_ffmpeg():
            status = collect_status(args)

    missing = []
    if not status["node"] or not status["npm"]:
        missing.append("Node.js (with npm)")
    if not status["ffmpeg"] or not status["ffprobe"]:
        missing.append("FFmpeg and FFprobe")
    if not status["browser"]:
        missing.append("Chromium-based browser (Chrome, Edge, Brave, or Chromium)")
    if missing:
        print_missing_hints(missing)
        return 1

    print("[1/4] Initializing workspace directories & asset registry...")
    for rel in ("assets", "cache", "logs", "output", "projects/standalone/scenes"):
        (ROOT / rel).mkdir(parents=True, exist_ok=True)
    if not REGISTRY_JSON.is_file() and REGISTRY_EXAMPLE.is_file():
        shutil.copyfile(REGISTRY_EXAMPLE, REGISTRY_JSON)

    print("\n[2/4] Installing Node dependencies (puppeteer-core, three)...")
    if args.reinstall or not status["node_modules_ready"]:
        if (DEPS_DIR / "package-lock.json").is_file():
            run_cmd([status["npm"], "ci"], cwd=DEPS_DIR)
        else:
            run_cmd([status["npm"], "install"], cwd=DEPS_DIR)
    else:
        print("  Already installed (pass --reinstall to refresh).")

    print("\n[3/4] Installing core Python dependencies (edge-tts, Pillow)...")
    vpy = venv_python(CORE_VENV)
    if not vpy.is_file():
        run_cmd([sys.executable, "-m", "venv", str(CORE_VENV)])
    if args.reinstall or not status["core_venv_ready"]:
        run_cmd([str(vpy), "-m", "pip", "install", "--upgrade", "pip"])
        run_cmd([str(vpy), "-m", "pip", "install", "-r", str(DEPS_DIR / "requirements-core.txt")])
    else:
        run_cmd([str(vpy), "-m", "pip", "install", "-q", "-r", str(DEPS_DIR / "requirements-core.txt")])

    if args.with_kokoro:
        install_kokoro()
    if args.with_asr:
        install_asr()

    print("\n[4/4] Writing config/dependencies.json...")
    status = collect_status(args)
    write_deps_json(status)

    if args.with_natural_earth:
        print("\n[Optional] Fetching Natural Earth 50m country boundaries...")
        run_cmd([sys.executable, "studio.py", "assets", "natural-earth"])

    if not args.skip_verify:
        run_verification(args.verify_tts, args.keep_smoke, args.software_webgl)

    print("\nSetup complete! See AGENTS.md or README.md to start creating animations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
