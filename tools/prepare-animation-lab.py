#!/usr/bin/env python3
"""Package five original motion clips for the 3DS animation verification app."""
import argparse
import json
import shutil
import struct
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from sf2_recovery import ROOT, INPUT, ANIMATIONS, OriginalLoader, sha256
from sf2_scene_assets import compile_scene
from sf2_move_assets import expand_move
from sf2_move_document import preprocess
from sf2_attack_assets import attack_definition,compile_attacks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    destination = args.destination
    romfs = destination / "romfs"
    (romfs / "original").mkdir(parents=True, exist_ok=True)
    (destination / "source").mkdir(parents=True, exist_ok=True)
    scene_path = INPUT / "unpacked/files/assets/models/skeleton.xml"
    scene = compile_scene(scene_path)
    (romfs / "scene.sfs").write_bytes(scene)
    names = [node.tag for node in ET.parse(scene_path).getroot().find("Nodes")]
    node_ids = {name: i for i, name in enumerate(names)}
    edge_names = {node.tag for node in ET.parse(scene_path).getroot().find("Edges")}
    moves_path = INPUT / "unpacked/files/assets/animations/moves.xml"
    document = ET.parse(moves_path).getroot()
    moves = {node.get("Name"): node for node in document.iter("Move")}
    templates = document.find("Templates")
    prepared,_=preprocess(document)
    attacks=[attack_definition(node,move.get("Name")) for move in prepared.find("Moves")
             for node in move.findall("Intervals/*") if node.get("Type")=="Attack"]
    attack_blob=compile_attacks(attacks)
    (romfs/"attacks.sfa").write_bytes(attack_blob)

    def mirror_id(name):
        if name and name[-2:] in ("_1", "_2"):
            return node_ids.get(name[:-1] + ("2" if name[-1] == "1" else "1"), 0xffffffff)
        return 0xffffffff

    clips = []
    selected = ("StanceIdle", "UpperCut", "FrontKick", "MagicDeathRayPlayer", "RangedShurikenPlayer")
    for name in selected:
        move, template_order = expand_move(moves[name], templates)
        filename = move.get("FileName")
        data = (ANIMATIONS / filename).read_bytes()
        frame_count, node_count = struct.unpack_from("<I", data)[0], struct.unpack_from("<I", data, 5)[0]
        if node_count != 67:
            raise ValueError("preview clip does not match standard skeleton")
        first = int(move.get("FirstFrame") or "0")
        last = int(move.get("EndFrame") or "0") or frame_count - 1
        mid = int(move.get("MidFrames") or "0")
        if not 0 <= first <= last < min(frame_count, 256):
            raise ValueError("unsupported preview frame range")
        align = move.find("Align")
        if align is None:
            raise ValueError("preview clip has no resolved Align")
        pivot, position = align.find("Pivot"), align.find("Position")
        if pivot.get("Object") != "Nodes" or position.get("Object") != "Pivot" or position.get("Player", "Me") != "Me":
            raise ValueError("preview supports only the selected Nodes -> Me.Pivot alignments")
        pivot_name = pivot.attrib["Part"]
        spec = [1, 4, node_ids[pivot_name], mirror_id(pivot_name), 0xffffffff, 0xffffffff,
                1, 1, sum({"X": 1, "Y": 2, "Z": 4}[axis] for axis in align.get("Axis", "X|Y|Z").split("|")),
                0, 0, float(position.get("ShiftX", "0")), float(position.get("ShiftY", "0")), 0xffffffff]
        mirror_name = move.get("MirrorNode")
        record = {"name": name, "file": filename, "sha256": sha256(data), "crc32": zlib.crc32(data),
                  "bytes": len(data), "first": first, "last": last, "mid_frames": mid,
                  "mirror_anchor": node_ids[mirror_name] if mirror_name else 0xffffffff,
                  "pivot": node_ids[pivot_name], "alignment": spec, "template_order": template_order}
        ids=[index for index,row in enumerate(attacks) if row["owner"]==name]
        if ids and ids!=list(range(ids[0],ids[0]+len(ids))):raise ValueError("noncontiguous selected Attack range")
        record["attack_first"]=ids[0] if ids else 0
        record["attack_count"]=len(ids)
        record["attack_windows"]=[{"id":attacks[i]["id"],"start":attacks[i]["start"],"end":attacks[i]["end"],
                                   "parts":attacks[i]["parts"],
                                   "resolved_parts":sum(part in edge_names for part in attacks[i]["parts"])} for i in ids]
        clips.append(record)
        shutil.copyfile(ANIMATIONS / filename, romfs / "original" / filename)
        if sha256((romfs / "original" / filename).read_bytes()) != record["sha256"]:
            raise RuntimeError("asset copy changed")
    oracle = OriginalLoader(INPUT / "ShadowFight2.elf")
    decoded = oracle.decode((ANIMATIONS / clips[0]["file"]).read_bytes())["points"]
    first = clips[0]["first"]
    a = decoded[first * 67 * 12:(first * 67 + 1) * 12]
    b = decoded[(first + 1) * 67 * 12:((first + 1) * 67 + 1) * 12]
    golden = oracle.lerp(0x4a21cc0c, a, b, struct.unpack("<I", struct.pack("<f", 0.1))[0])
    pivot_index = node_ids["NPivot"]
    pivot = decoded[(first * 67 + pivot_index) * 12:(first * 67 + pivot_index + 1) * 12]
    oracle.uc.mem_write(0x10002000, a)
    oracle.uc.mem_write(0x10002010, pivot)
    oracle.call(0x4a21c898, 0x10002000, struct.unpack("<I", struct.pack("<f", 5.0))[0], 0x10002010)
    rotation_golden = bytes(oracle.uc.mem_read(0x10002000, 12))

    def integer(value):
        return f"{value}u"

    def floating(value):
        text = format(value, ".9g")
        return text + ("f" if "." in text or "e" in text else ".0f")

    lines = ["// Generated from original SF2 1.9.38 assets; do not hand-edit.", "#pragma once",
             '#include "sf2/animation_step.h"',
             "struct LabClip { const char *name, *file; uint32_t first, last, mid_frames, mirror_anchor, pivot, crc, bytes, attack_first, attack_count; Sf2AnimAlignSpec align; };",
             f"constexpr uint32_t kSceneCRC = {zlib.crc32(scene)}u;",
             f"constexpr uint32_t kAttackCRC = {zlib.crc32(attack_blob)}u;",
             "constexpr uint32_t kLerpGolden[3] = {" + ",".join(integer(v) for v in struct.unpack("<3I", golden)) + "};",
             f"constexpr uint32_t kRotationPivot = {pivot_index}u;",
             "constexpr uint32_t kRotationGolden[3] = {" + ",".join(integer(v) for v in struct.unpack("<3I", rotation_golden)) + "};",
             "constexpr LabClip kClips[] = {"]
    for clip in clips:
        spec = clip["alignment"]
        fields = [json.dumps(clip["name"]), json.dumps("romfs:/original/" + clip["file"])]
        fields += [integer(clip[key]) for key in ("first", "last", "mid_frames", "mirror_anchor", "pivot", "crc32", "bytes", "attack_first", "attack_count")]
        fields.append("{" + ",".join([integer(v) for v in spec[:11]] + [floating(v) for v in spec[11:13]] + [integer(spec[13])]) + "}")
        lines.append("    {" + ",".join(fields) + "},")
    lines.append("};")
    (destination / "source/generated_assets.h").write_text("\n".join(lines) + "\n")
    manifest = {"source_version": "1.9.38 / 1000109", "scene_source_sha256": sha256(scene_path.read_bytes()),
                "moves_source_sha256":sha256(moves_path.read_bytes()),
                "scene_compiled_sha256": sha256(scene), "scene_crc32": zlib.crc32(scene), "clips": clips,
                "abi_lerp_golden_bits": list(struct.unpack("<3I", golden)),
                "abi_rotation_golden_bits": list(struct.unpack("<3I", rotation_golden)),
                "attack_data_sha256":sha256(attack_blob),"attack_data_crc32":zlib.crc32(attack_blob),
                "attack_data_count":len(attacks),
                "limitation": "Original per-Move XML expansion is restored; the preview consumes selected base fields, not the complete runtime Move interpreter"}
    (destination / "assets-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Prepared {len(clips)} original clips and standard skeleton: {romfs}")


if __name__ == "__main__":
    main()
