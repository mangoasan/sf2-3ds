#!/usr/bin/env python3
"""Compare every Move's XML template expansion with original ARM code."""
import copy
import hashlib
import json
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT, INPUT, sha256
from sf2_move_assets import OriginalMoveXML, canonical, expand_move


def first_difference(wanted, actual, path="Move"):
    if type(wanted) != type(actual): return f"{path}: different types"
    if isinstance(wanted, list):
        if len(wanted) != len(actual): return f"{path}: lengths {len(wanted)} != {len(actual)}"
        for i, (a, b) in enumerate(zip(wanted, actual)):
            if a != b: return first_difference(a, b, f"{path}/{i}")
    elif wanted != actual:
        return f"{path}: {wanted!r} != {actual!r}"
    return None


def fixtures():
    templates = ET.fromstring('''<Templates>
      <Template Name="Left" Template="Ancestor" Priority="10" Flag="left">
        <Events><L/></Events><Align Mark="left"/>
        <Tactics><Conditions><LeftCondition/></Conditions></Tactics>
      </Template>
      <Template Name="Right" Template="Ancestor" Priority="20" Flag="right">
        <Events><R/></Events><Align Mark="right"/>
        <Tactics><Conditions><RightCondition/></Conditions></Tactics>
      </Template>
      <Template Name="Ancestor" Priority="30" Extra="ancestor">
        <Events><Parent/></Events><Intervals><Interval Name="Throwable"/></Intervals>
        <Actions><Action/></Actions><Velocity Mark="parent"/>
      </Template>
    </Templates>''')
    cases = [
        '<Move Name="Diamond" Template="Left|Right"/>',
        '<Move Name="Local" Template="Left|Right" Priority="" Flag="local"><Events><Local/></Events><Align Mark="local"/></Move>',
        '<Move Name="Rewrite" Template="Left|Right"><Events RewriteTemplates="1"><Only/></Events><Intervals RewriteTemplates="yes"/></Move>',
        '<Move Name="Tactics" Template="Left|Right"><Tactics><Conditions><Local/></Conditions></Tactics></Move>',
        '<Move Name="Duplicate" Template="Right|Left|Right|Unknown"/>',
        '<Move Name="Missing" Template="Unknown"/>',
        '<Move Name="Empty" Template=""/>',
        '<Move Name="None"/>',
        '<Move Name="Text" Template="Left"><Actions><Item/>`\n  <Other>alpha &amp; beta</Other></Actions></Move>',
    ]
    return [(ET.fromstring(text), templates) for text in cases]


def main():
    output = ROOT / "build/recovery"
    output.mkdir(parents=True, exist_ok=True)
    source = INPUT / "unpacked/files/assets/animations/moves.xml"
    source_hash = sha256(source.read_bytes())
    original_hash = sha256((INPUT / "ShadowFight2.elf").read_bytes())
    root = ET.parse(source).getroot()
    templates = root.find("Templates")
    moves = root.find("Moves")
    if len(moves) != 903 or len(templates) != 112: raise RuntimeError("unexpected original Move corpus")
    original = OriginalMoveXML()
    original.allocation_fill = 0xa5
    digest, records, expanded = hashlib.sha256(), [], ET.Element("Moves")

    def compare(move, parents):
        before = ET.tostring(move), ET.tostring(parents)
        result, order = expand_move(move, parents)
        actual = original.expand(move, parents)
        normalized = canonical(result)
        difference = first_difference(normalized, actual)
        if difference:
            (output / "move-mismatch.json").write_text(json.dumps({"move": move.get("Name"),
                "portable": normalized, "original": actual, "difference": difference}, indent=2) + "\n")
            raise RuntimeError(difference + " in " + move.get("Name"))
        if before != (ET.tostring(move), ET.tostring(parents)): raise RuntimeError("source trees changed")
        payload = json.dumps(actual, ensure_ascii=False, separators=(",", ":")).encode()
        digest.update(payload)
        return result, order, sha256(payload)

    for index, move in enumerate(moves):
        result, order, result_hash = compare(move, templates)
        expanded.append(result)
        records.append({"name": move.get("Name"), "template_order": order,
                        "expanded_sha256": result_hash, "nodes": sum(1 for _ in result.iter())})
        if (index + 1) % 50 == 0: print(f"Original Move template expansion: {index + 1}/903", flush=True)
    synthetic = fixtures()
    for move, parents in synthetic: compare(move, parents)
    # Unsafe graphs are rejected instead of entering the original BFS loop.
    cyclic = ET.fromstring('<Templates><Template Name="A" Template="B"/><Template Name="B" Template="A"/></Templates>')
    try: expand_move(ET.fromstring('<Move Name="Cycle" Template="A"/>'), cyclic)
    except ValueError: pass
    else: raise RuntimeError("template cycle was accepted")
    if source_hash != sha256(source.read_bytes()): raise RuntimeError("original XML changed")
    ET.indent(expanded)
    ET.ElementTree(expanded).write(output / "expanded-moves.xml", encoding="utf-8", xml_declaration=True)
    report = {"moves_compared": len(records), "source_templates": len(templates),
        "synthetic_cases_compared": len(synthetic), "expanded_nodes_compared": sum(x["nodes"] for x in records),
        "result_sha256": digest.hexdigest(), "source_sha256": source_hash, "original_elf_sha256": original_hash,
        "original_execution": ["pugixml 0x4a23a0cc", "template closure 0x4a472a4c",
            "stable deduplication 0x4a473ff8", "template merge 0x4a4727a4", "full per-Move expansion 0x4a4743c8"],
        "adapters": ["bounded new/delete arena"], "original_allocator_fill": "0xA5",
        "source_files_unchanged": True, "cycles_rejected": True,
        "implementation_sha256": {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in
            [ROOT / "tools/sf2_move_assets.py", ROOT / "tools/sf2_interval_assets.py", ROOT / "tools/sf2_recovery.py",
             ROOT / "tools/verify-moves.py"]},
        "limitations": ["Offline XML preprocessing; not the complete C++ Move/Template or condition interpreter",
                        "Per-Move expansion; global Attack ID assignment and trigger registration remain",
                        "No runtime combat, damage or physics is executed", "Duplicate template names are rejected"]}
    (output / "move-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "move-corpus.json").write_text(json.dumps(records, indent=2) + "\n")
    print(f"PASS: {len(records)} original Move expansions, {len(synthetic)} conflict fixtures", flush=True)


if __name__ == "__main__": main()
