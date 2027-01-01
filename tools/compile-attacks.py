#!/usr/bin/env python3
"""Compile original prepared Attack data; leave the original XML intact."""
import json
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT,INPUT,sha256
from sf2_move_document import preprocess
from sf2_attack_assets import attack_definition,compile_attacks


def main():
    source=INPUT/"unpacked/files/assets/animations/moves.xml"
    before=sha256(source.read_bytes())
    root,_=preprocess(ET.parse(source).getroot())
    rows=[attack_definition(node,move.get("Name")) for move in root.find("Moves")
          for node in move.findall("Intervals/*") if node.get("Type")=="Attack"]
    if len(rows)!=529 or [r["id"]for r in rows]!=list(range(529)):raise RuntimeError("unexpected Attack ID corpus")
    data=compile_attacks(rows)
    output=ROOT/"build/recovery";output.mkdir(parents=True,exist_ok=True)
    (output/"attacks.sfa").write_bytes(data)
    if before!=sha256(source.read_bytes()):raise RuntimeError("original XML changed")
    (output/"attacks-manifest.json").write_text(json.dumps({"format":"SFA1 (port-owned)","attacks":len(rows),
        "source_sha256":before,"source_files_unchanged":True,"compiled_sha256":sha256(data),"compiled_bytes":len(data)},indent=2)+"\n")
    print(f"Compiled {len(rows)} original Attack definitions: {len(data)} bytes; source unchanged")


if __name__=="__main__":main()
