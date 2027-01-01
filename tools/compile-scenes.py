#!/usr/bin/env python3
"""Compile supported original skeleton Scene XML into portable SFS1 assets."""
import json
from sf2_recovery import ROOT, INPUT, sha256
from sf2_scene_assets import compile_scene


def main():
    destination = ROOT / "build/recovery/scenes"
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    for path in sorted((INPUT / "unpacked").glob("*/assets/models/skeleton*.xml")):
        data = compile_scene(path)
        name = path.relative_to(INPUT / "unpacked").parts[0] + "__" + path.stem + ".sfs"
        (destination / name).write_bytes(data)
        records.append({"source": path.relative_to(ROOT).as_posix(), "compiled": name,
                        "source_sha256": sha256(path.read_bytes()), "compiled_sha256": sha256(data), "bytes": len(data)})
    (destination / "manifest.json").write_text(json.dumps(records, indent=2) + "\n")
    print(f"Compiled {len(records)} original skeletons: {destination}")


if __name__ == "__main__":
    main()
