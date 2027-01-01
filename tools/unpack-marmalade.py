#!/usr/bin/env python3
"""Unpack and verify all original 1.9.38 archives using dzip-cli 0.5.0."""

import argparse
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import struct
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def directory(data):
    if data[:4] != b"DTRZ":
        raise ValueError("Not a Derbh archive")
    count, folder_count = struct.unpack_from("<HH", data, 4)
    position = 9
    names = []
    for _ in range(count):
        end = data.index(b"\0", position)
        names.append((data[position:end].decode("latin1"), end - 1))
        position = end + 1
    folders = [""]
    for _ in range(folder_count - 1):
        end = data.index(b"\0", position)
        folders.append(data[position:end].decode("latin1").replace("\\", "/"))
        position = end + 1
    entries = []
    for name, last_character in names:
        folder = struct.unpack_from("<H", data, position)[0]
        position += 2
        chunks = []
        while True:
            chunk = struct.unpack_from("<H", data, position)[0]
            position += 2
            if chunk == 65535:
                break
            chunks.append(chunk)
        path = PurePosixPath(folders[folder], name)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(f"Unsafe entry {path}")
        entries.append({"path": path.as_posix(), "name_last_offset": last_character, "chunks": chunks})
    volumes, chunk_count = struct.unpack_from("<HH", data, position)
    if volumes != 1:
        raise ValueError(f"Unexpected split volume count: {volumes}")
    position += 4
    chunks = [struct.unpack_from("<IIII", data, position + index * 16) for index in range(chunk_count)]
    for entry in entries:
        entry["expected_bytes"] = sum(chunks[index][2] for index in entry["chunks"])
        entry["methods"] = sorted({chunks[index][3] for index in entry["chunks"]})
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", type=Path, default=ROOT / "input/marmalade-1.9.38")
    parser.add_argument("--dzip", type=Path, default=ROOT / ".tools/dzip/dzip-cli")
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location("vita_prepare", ROOT / "reference/shadowfight2-vita/scripts/make_game_data.py")
    preparation = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(preparation)
    game = args.game_dir.resolve()
    base_paths = [entry["path"] for entry in directory((game / "assets/files.dz").read_bytes())]
    archives = [("files", game / "assets/files.dz"), ("animations", game / "assets/animations.dz")]
    restored = game / "original-packs"
    restored.mkdir(exist_ok=True)
    for name, _, expected_md5 in preparation.PACKS:
        path = game / (name + ".dz")
        content = bytearray(path.read_bytes())
        # The Vita preparation tool hides colliding files by changing their last
        # character to '~'. Recover the original CDN bytes for research/export.
        if hashlib.md5(content).hexdigest() != expected_md5:
            for entry in directory(content):
                if entry["path"].endswith("~"):
                    matches = [p for p in base_paths if p[:-1] == entry["path"][:-1]]
                    if len(matches) != 1:
                        raise ValueError(f"Ambiguous original path: {entry['path']}")
                    content[entry["name_last_offset"]] = ord(matches[0][-1])
            if hashlib.md5(content).hexdigest() != expected_md5:
                raise ValueError(f"Original CDN checksum mismatch: {name}")
            path = restored / path.name
            path.write_bytes(content)
        archives.append((name, path))

    report = {"dzip_version": subprocess.check_output([str(args.dzip), "--version"], text=True).strip(),
              "archives": [], "files": []}
    for name, archive in archives:
        content = archive.read_bytes()
        entries = directory(content)
        output = game / "unpacked" / name
        result = subprocess.run([str(args.dzip), "extract", str(archive), "--output", str(output)],
                                capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(f"{archive.name}: {result.stderr}")
        for entry in entries:
            path = output.joinpath(*PurePosixPath(entry["path"]).parts)
            data = path.read_bytes()
            if len(data) != entry["expected_bytes"]:
                raise ValueError(f"Size mismatch: {path}: {len(data)} != {entry['expected_bytes']}")
            report["files"].append({"archive": name, "path": entry["path"], "bytes": len(data),
                                    "sha256": hashlib.sha256(data).hexdigest(), "methods": entry["methods"]})
        report["archives"].append({"name": name, "file": str(archive.relative_to(game)),
                                   "sha256": hashlib.sha256(content).hexdigest(), "files": len(entries),
                                   "verified_decoded_sizes": True})
        print(f"{name}: {len(entries)} files; decoded sizes verified", flush=True)
        (game / "resources-manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    report["file_types"] = dict(Counter(Path(entry["path"]).suffix.lower() for entry in report["files"]))
    report["total_files"] = len(report["files"])
    report["decoded_bytes"] = sum(entry["bytes"] for entry in report["files"])
    (game / "resources-manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: report[key] for key in ["total_files", "decoded_bytes", "file_types"]}, indent=2))


if __name__ == "__main__":
    main()
