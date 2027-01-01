#!/usr/bin/env python3
"""Compare full original moves.xml preprocessing and global Attack IDs."""
import json
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT, INPUT, sha256
from sf2_move_assets import canonical
from sf2_move_document import OriginalMoveDocument, preprocess


def main():
    output = ROOT / "build/recovery"
    source = INPUT / "unpacked/files/assets/animations/moves.xml"
    raw = source.read_bytes()
    digest = sha256(raw)
    native, ids = preprocess(ET.fromstring(raw))
    print("Executing original full XML preparation and global Attack ID assignment", flush=True)
    original = OriginalMoveDocument()
    original.allocation_fill = 0xa5
    expected = original.prepare(raw)
    actual = canonical(native)
    if expected != actual:
        (output / "move-document-mismatch.json").write_text(json.dumps({"original":expected,"portable":actual},indent=2)+"\n")
        raise RuntimeError("full Move document differs; inspect move-document-mismatch.json")
    if sha256(source.read_bytes()) != digest: raise RuntimeError("source XML changed")
    payload = json.dumps(expected,ensure_ascii=False,separators=(",",":")).encode()
    report = {"source_sha256":digest,"source_files_unchanged":True,
        "moves_compared":len(native.find("Moves")),"templates_compared":len(native.find("Templates")),
        "triggers_compared":len(native.find("Triggers")),"attack_ids_compared":ids,
        "xml_nodes_compared":sum(1 for _ in native.iter()),"result_sha256":sha256(payload),
        "original_execution":["pugixml 0x4a23a0cc","full preprocessing 0x4a474864","global Attack IDs 0x4a472430"],
        "original_allocator_fill":"0xA5","original_host_arena_allocation_bytes":sum(original.allocations),
        "implementation_sha256":{p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in
            [ROOT/"tools/sf2_move_assets.py",ROOT/"tools/sf2_move_document.py",ROOT/"tools/verify-move-document.py",
             ROOT/"tools/sf2_interval_assets.py",ROOT/"tools/sf2_recovery.py"]},
        "limitations":["Offline XML preparation; C++ Move/Template loading and trigger registration remain",
                       "Host oracle allocation volume is not peak live memory or the proposed 3DS memory budget",
                       "No combat, damage or complete game scene executes"]}
    (output/"move-document-validation.json").write_text(json.dumps(report,indent=2)+"\n")
    ET.indent(native)
    ET.ElementTree(native).write(output/"moves-prepared.xml",encoding="utf-8",xml_declaration=True)
    print(f"PASS: full moves.xml / {report['moves_compared']} Moves / {ids} global Attack IDs / {report['triggers_compared']} triggers",flush=True)


if __name__=="__main__":main()
