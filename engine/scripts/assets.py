"""Manage the animation studio's shared, attributed asset registry."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from datetime import datetime, timezone
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "assets" / "registry.json"
CACHE = ROOT / "cache" / "downloads"
ASSET_TYPES = ("maps", "satellite", "boundaries", "images", "archival", "video", "fonts", "audio", "music", "icons")
NATURAL_EARTH = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson"
LIMIT = 256 * 1024 * 1024


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def registry():
    return json.loads(REGISTRY.read_text(encoding="utf-8")) if REGISTRY.exists() else {"assets": []}


def path_under(parent, name):
    path = (parent / name).resolve()
    path.relative_to(parent.resolve())
    return path


def add(args):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", args.id):
        raise ValueError("Use a lowercase asset ID with letters, digits or hyphens.")
    if not re.fullmatch(r"\.[a-z0-9]{1,12}", args.extension):
        raise ValueError("Specify the file extension, for example .geojson.")
    if args.url and (urlsplit(args.url).scheme != "https" or urlsplit(args.url).username):
        raise ValueError("Use a public HTTPS asset URL.")
    CACHE.mkdir(parents=True, exist_ok=True)
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    lock_path = CACHE / "asset-registry.lock"
    with lock_path.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        data = registry()
        for item in data["assets"]:
            existing = path_under(ROOT / "assets", Path(item["path"]).relative_to("assets"))
            if item["id"] == args.id or (args.url and item["source_url"] == args.url):
                if not existing.is_file() or sha256(existing) != item["sha256"]:
                    raise ValueError(f"Registered asset is missing or modified: {item['path']}")
                if item["id"] == args.id and args.url and item["source_url"] != args.url:
                    raise ValueError("This asset ID already belongs to another source.")
                return item, True
        with tempfile.TemporaryDirectory(dir=CACHE) as directory:
            candidate = Path(directory) / "asset"
            if args.file:
                with args.file.open("rb") as source, candidate.open("wb") as out:
                    shutil.copyfileobj(source, out)
            else:
                req = Request(args.url, headers={"User-Agent": "AnimationStudio/1.0"})
                with urlopen(req, timeout=45) as source, candidate.open("wb") as out:
                    if urlsplit(source.url).scheme != "https":
                        raise ValueError("The download redirected away from HTTPS.")
                    total = 0
                    while chunk := source.read(1024 * 1024):
                        total += len(chunk)
                        if total > LIMIT:
                            raise ValueError("Asset exceeds the 256 MiB download limit.")
                        out.write(chunk)
            digest = sha256(candidate)
            match = next((item for item in data["assets"] if item["sha256"] == digest), None)
            if match:
                target = path_under(ROOT / "assets", Path(match["path"]).relative_to("assets"))
                if not target.is_file() or sha256(target) != digest:
                    raise ValueError(f"Registered asset is missing or modified: {match['path']}")
            else:
                target = path_under(ROOT / "assets", Path(args.type) / (args.id + args.extension))
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    if not target.is_file() or sha256(target) != digest:
                        raise FileExistsError(f"Refusing to overwrite {target}")
                else:
                    with candidate.open("rb") as source, target.open("xb") as out:
                        shutil.copyfileobj(source, out)
            item = {
                "id": args.id, "path": target.relative_to(ROOT).as_posix(), "source_url": args.url or None,
                "type": args.type, "added_at": datetime.now(timezone.utc).isoformat(),
                "license": args.license, "attribution": args.attribution,
                "sha256": digest, "subjects": args.subjects, "coordinates": args.coordinates,
            }
            data["assets"].append(item)
            pending = Path(directory) / "registry.json"
            pending.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            pending.replace(REGISTRY)
            return item, bool(match)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    sub.add_parser("natural-earth")
    srch = sub.add_parser("search")
    srch.add_argument("query", nargs="?", default="")
    srch.add_argument("--type", choices=ASSET_TYPES)
    asset = sub.add_parser("add")
    asset.add_argument("--id", required=True)
    asset.add_argument("--type", choices=ASSET_TYPES, required=True)
    asset.add_argument("--url")
    asset.add_argument("--file", type=Path)
    asset.add_argument("--extension", required=True)
    asset.add_argument("--license", required=True)
    asset.add_argument("--attribution", required=True)
    asset.add_argument("--subjects", nargs="*", default=[])
    asset.add_argument("--coordinates", type=float, nargs="+", default=[])
    args = parser.parse_args()
    if args.command == "list":
        print(json.dumps(registry(), indent=2, ensure_ascii=False))
        return
    if args.command == "search":
        q = args.query.casefold().strip()
        items = registry().get("assets", [])
        if args.type:
            items = [i for i in items if i.get("type") == args.type]
        if q:
            items = [
                i for i in items
                if q in i.get("id", "").casefold()
                or q in i.get("attribution", "").casefold()
                or any(q in s.casefold() for s in i.get("subjects", []))
            ]
        print(json.dumps({"assets": items}, indent=2, ensure_ascii=False))
        return
    if args.command == "natural-earth":
        args = argparse.Namespace(
            id="natural-earth-50m-countries", type="boundaries", extension=".geojson",
            url=NATURAL_EARTH, file=None, license="Public domain",
            attribution="Made with Natural Earth", subjects=["world", "country boundaries"], coordinates=[],
        )
    if not args.url and not args.file:
        parser.error("Supply --url or --file.")
    item, reused = add(args)
    print(json.dumps({"reused": reused, **item}, ensure_ascii=False))


if __name__ == "__main__":
    main()

