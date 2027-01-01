#!/usr/bin/env python3
"""Extract local game data and one native ABI, preserving APK provenance."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path, PurePosixPath
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("--abi", default="armeabi-v7a", choices=["armeabi-v7a", "arm64-v8a"])
    args = parser.parse_args()
    digest = sha256(args.apk)
    destination = ROOT / "input" / digest[:16]
    raw = destination / "raw"
    records = []
    with ZipFile(args.apk) as archive:
        for info in archive.infolist():
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in info.filename:
                raise ValueError(f"Unsafe APK entry: {info.filename}")
            selected = (info.filename.startswith("assets/") or
                        info.filename.startswith(f"lib/{args.abi}/") or
                        info.filename == "AndroidManifest.xml") and not info.is_dir()
            records.append({"path": info.filename, "bytes": info.file_size,
                            "crc32": f"{info.CRC:08x}", "extracted": selected})
            if selected:
                target = raw.joinpath(*path.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
    # Exhausting each ZipExtFile also validates its CRC against the central directory.
    report = {"source_apk": str(args.apk.resolve()), "sha256": digest,
              "native_abi": args.abi, "entries": records}
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "apk-manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(destination)
    print(f"Extracted {sum(r['extracted'] for r in records)} entries; source SHA-256: {digest}")


if __name__ == "__main__":
    main()
