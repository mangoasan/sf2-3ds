#!/usr/bin/env python3
"""Export inspectable Unity resources; keep undecoded objects in their source bundles."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import warnings
from zipfile import ZipFile
from pathlib import PurePosixPath

import UnityPy


def safe_name(value):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value))[:100] or "unnamed"


def write_bytes(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("import_dir", type=Path)
    args = parser.parse_args()
    raw = args.import_dir / "raw" / "assets"
    exports = args.import_dir / "exported"
    # Read the actual player version; bundle headers in this APK have version 0.0.0.
    managers = (raw / "bin/Data/globalgamemanagers").read_bytes()
    match = re.search(rb"20\d{2}\.\d+\.\d+[abfp]\d+\x00", managers[:512])
    if not match:
        raise RuntimeError("Cannot establish Unity version from globalgamemanagers")
    version = match.group()[:-1].decode("ascii")
    UnityPy.config.FALLBACK_UNITY_VERSION = version
    warnings.filterwarnings("ignore", message="No valid Unity version found.*")
    records, bundle_errors = [], []
    types, successful = Counter(), Counter()
    bundles = sorted(raw.rglob("*.bundle"))
    decodable = {"TextAsset", "Texture2D", "Sprite", "Mesh", "AnimationClip", "AudioClip"}
    for number, bundle in enumerate(bundles, 1):
        relative = bundle.relative_to(raw).as_posix()
        try:
            env = UnityPy.load(str(bundle))
        except Exception as error:
            bundle_errors.append({"bundle": relative, "error": str(error)})
            continue
        for obj in env.objects:
            kind = obj.type.name
            types[kind] += 1
            record = {"bundle": relative, "file": obj.assets_file.name,
                      "path_id": obj.path_id, "type": kind}
            records.append(record)
            if kind not in decodable:
                continue
            try:
                data = obj.parse_as_object()
                name = getattr(data, "m_Name", "unnamed")
                record["name"] = name
                file_id = hashlib.sha256(obj.assets_file.name.encode()).hexdigest()[:8]
                prefix = exports / bundle.stem / kind / f"{file_id}-{obj.path_id}-{safe_name(name)}"
                paths = []
                if kind == "TextAsset":
                    content = data.m_Script
                    if isinstance(content, str):
                        content = content.encode("utf-8", "surrogateescape")
                    extension = ".zip" if content.startswith(b"PK\x03\x04") else ".txt"
                    path = Path(str(prefix) + extension)
                    write_bytes(path, content)
                    paths.append(path)
                    if extension == ".zip":
                        with ZipFile(path) as archive:
                            for info in archive.infolist():
                                member = PurePosixPath(info.filename)
                                if member.is_absolute() or ".." in member.parts or "\\" in info.filename:
                                    raise ValueError(f"Unsafe nested archive entry: {info.filename}")
                                if not info.is_dir():
                                    child = Path(str(prefix) + ".contents").joinpath(*member.parts)
                                    write_bytes(child, archive.read(info))
                                    paths.append(child)
                elif kind in {"Texture2D", "Sprite"}:
                    if kind == "Texture2D" and (data.m_Width == 0 or data.m_Height == 0):
                        record["skipped"] = "Empty runtime-generated texture (no pixels in APK)"
                        continue
                    path = Path(str(prefix) + ".png")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    data.image.save(path)
                    paths.append(path)
                elif kind == "Mesh":
                    path = Path(str(prefix) + ".obj")
                    write_bytes(path, data.export().encode("utf-8"))
                    paths.append(path)
                elif kind == "AnimationClip":
                    path = Path(str(prefix) + ".json")
                    write_bytes(path, json.dumps(obj.parse_as_dict(), ensure_ascii=True).encode())
                    paths.append(path)
                elif kind == "AudioClip":
                    for sample, content in data.samples.items():
                        path = Path(str(prefix) + "-" + safe_name(sample))
                        write_bytes(path, content)
                        paths.append(path)
                if paths:
                    record["exported"] = [p.relative_to(args.import_dir).as_posix() for p in paths]
                    successful[kind] += 1
                else:
                    record["decode_error"] = "No decoded data returned"
            except Exception as error:
                record["decode_error"] = f"{type(error).__name__}: {error}"
        print(f"[{number}/{len(bundles)}] {bundle.name}", flush=True)
    report = {"unity_version": version, "unitypy_version": UnityPy.__version__,
              "bundles": len(bundles), "object_types": dict(types),
              "exported_types": dict(successful), "bundle_errors": bundle_errors,
              "objects": records}
    (args.import_dir / "unity-manifest.json").write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n")
    print(json.dumps({key: value for key, value in report.items() if key != "objects"}, indent=2))
    print("Decode errors:", sum("decode_error" in r for r in records))
    return 1 if bundle_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
