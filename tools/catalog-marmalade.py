#!/usr/bin/env python3
"""Catalog extracted game data, verify readable formats, and assemble the C dump."""

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET
import zlib

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def parse_xml(data):
    encoding = re.search(rb'encoding=["\']([^"\']+)', data[:200])
    text = data.decode(encoding.group(1).decode() if encoding else "utf-8-sig")
    try:
        return ET.fromstring(text), False
    except ET.ParseError as error:
        if "junk after document element" not in str(error): raise
        # The engine accepts several top-level elements in file lists and defaults.
        fragment = re.sub(r"<\?xml[^?]*\?>", "", text)
        return ET.fromstring("<SF2Document>" + fragment + "</SF2Document>"), True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", type=Path, default=ROOT / "input/marmalade-1.9.38")
    args = parser.parse_args()
    game = args.game_dir.resolve()
    sources = [("apk", game / "assets")]
    sources += [(p.name, p) for p in sorted((game / "unpacked").iterdir()) if p.is_dir()]
    records, errors, xml_notes = [], [], []
    xml_tags, extensions = Counter(), Counter()
    decoded_atf = 0
    for source, folder in sources:
        for path in sorted(folder.rglob("*")):
            if not path.is_file(): continue
            content = path.read_bytes()
            extension = path.suffix.lower()
            extensions[extension] += 1
            record = {"source": source, "file": path.relative_to(game).as_posix(),
                      "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
            records.append(record)
            try:
                if extension == ".xml":
                    try:
                        tree, fragment = parse_xml(content)
                        record["xml_root"] = tree.tag
                        if fragment:
                            record["xml_compatibility_note"] = "Multiple top-level elements in original file"
                        xml_tags.update(e.tag for e in tree.iter())
                    except ET.ParseError as error:
                        if "duplicate attribute" not in str(error): raise
                        record["xml_compatibility_note"] = str(error)
                    if "xml_compatibility_note" in record:
                        xml_notes.append({"file": record["file"], "note": record["xml_compatibility_note"]})
                elif extension in {".png", ".jpg"}:
                    with Image.open(path) as image:
                        record["image_size"] = list(image.size)
                        image.verify()
                elif extension == ".atf":
                    data = zlib.decompress(content)
                    destination = game / "decoded-atf" / source / path.relative_to(folder)
                    destination = destination.with_suffix(".bin")
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(data)
                    record["decoded_file"] = destination.relative_to(game).as_posix()
                    record["decoded_bytes"] = len(data)
                    record["atf_version"] = struct.unpack_from("<I", data)[0]
                    header_version = record["atf_version"]
                    name_count = 2 if header_version == 1 else 1 if header_version == 2 else 0
                    weapon_names = data[4:].split(b"\0", name_count)[:name_count]
                    record["weapon_names"] = [name.decode("ascii") for name in weapon_names]
                    decoded_atf += 1
            except Exception as error:
                record["format_error"] = f"{type(error).__name__}: {error}"
                errors.append({"file": record["file"], "error": record["format_error"]})
        print(f"Catalogued {source}", flush=True)
    resource_report = {"source_file_count": len(records), "file_types": dict(extensions),
                       "unique_sha256_count": len({r['sha256'] for r in records}),
                       "atf_decoded_count": decoded_atf, "format_errors": errors,
                       "xml_compatibility_notes": xml_notes,
                       "xml_tags": dict(xml_tags), "files": records}
    (game / "catalog.json").write_text(json.dumps(resource_report, indent=2, ensure_ascii=True) + "\n")

    decompiled = game / "decompiled"
    functions = list(csv.DictReader((decompiled / "functions.tsv").open(), delimiter="\t", quoting=csv.QUOTE_NONE))
    combined = decompiled / "ShadowFight2.decompiled.c"
    with combined.open("w") as output:
        output.write("/* Shadow Fight 2 1.9.38, recovered with Ghidra 12.2.\n"
                     "   This is inspection pseudocode. Types, globals, function boundaries and ABI require review.\n"
                     "   A successful decompilation does not establish recompilability or behavioral equivalence. */\n\n")
        for function in sorted(functions, key=lambda r: r["address"]):
            if function["status"] == "exported":
                output.write((decompiled / function["file"]).read_text())
                output.write("\n\n")
    base = game / "unpacked/files/assets"
    moves = ET.parse(base / "animations/moves.xml")
    stories = {}
    for path in sorted((base / "quest_extensions").glob("zone_*/story.xml")):
        stories[path.parent.name] = len(ET.parse(path).findall(".//Quest"))
    summary = {"discovered_functions": len(functions),
               "decompiled_functions": sum(r["status"] == "exported" for r in functions),
               "combined_c_bytes": combined.stat().st_size,
               "catalogued_files": len(records), "unique_files_by_sha256": resource_report["unique_sha256_count"],
               "format_error_count": len(errors), "decoded_atf_files": decoded_atf,
               "xml_compatibility_note_count": len(xml_notes),
               "moves": len(moves.findall(".//Move")), "move_templates": len(moves.findall(".//Template")),
               "animation_bins": len(list((game / "unpacked/animations").rglob("*.bin"))),
               "base_quests": len(ET.parse(base / "quests.xml").findall(".//Quest")),
               "story_quests_by_zone": stories,
               "input_key_types": dict(Counter(e.get("Type", "") for e in moves.findall(".//Key")))}
    (game / "research-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
