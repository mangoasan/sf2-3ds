#!/usr/bin/env python3
"""Compile minimal closed original fighter ModelScene XML sets into SFM1."""
import json
from sf2_recovery import ROOT, INPUT, sha256
from sf2_model_assets import compile_model_scene

MODELS_DIR = INPUT / "unpacked/files/assets/models"

FIGHTER_CONFIGS = [
    ("shadow", ["skeleton.xml", "body.xml", "head.xml"]),
    ("kenji", ["skeleton.xml", "body_kenji.xml", "head_kenji.xml"]),
    ("shadow_body_only", ["skeleton.xml", "body.xml"]),
    ("skeleton_only", ["skeleton.xml"]),
]


def main():
    destination = ROOT / "build/recovery/models"
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    for name, files in FIGHTER_CONFIGS:
        paths = [MODELS_DIR / fn for fn in files]
        data = compile_model_scene(paths)
        out_path = destination / f"{name}.sfm"
        out_path.write_bytes(data)
        records.append({
            "name": name,
            "compiled": out_path.name,
            "compiled_sha256": sha256(data),
            "bytes": len(data),
            "sources": [
                {"path": p.relative_to(ROOT).as_posix(), "sha256": sha256(p.read_bytes())}
                for p in paths
            ],
        })
    (destination / "manifest.json").write_text(json.dumps(records, indent=2) + "\n")
    print(f"Compiled {len(records)} original model sets: {destination}")


if __name__ == "__main__":
    main()
