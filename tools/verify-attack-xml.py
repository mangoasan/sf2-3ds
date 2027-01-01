#!/usr/bin/env python3
"""Compare all prepared Attack subclass payloads with original ARM loaders."""
import hashlib
import json
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT,INPUT,sha256
from sf2_move_document import preprocess
from sf2_attack_assets import OriginalAttacks,attack_definition


def main():
    source=INPUT/"unpacked/files/assets/animations/moves.xml"
    digest=sha256(source.read_bytes())
    root,_=preprocess(ET.parse(source).getroot())
    original=OriginalAttacks();original.allocation_fill=0xa5
    rows=[];results=hashlib.sha256()
    for move in root.find("Moves"):
        for node in move.findall("Intervals/*"):
            if node.get("Type")!="Attack":continue
            expected=original.load_attack(node,move.get("Name"))
            native=attack_definition(node,move.get("Name"))
            if native!=expected:
                mismatch={key:{"original":expected[key],"portable":native[key]}for key in expected if native[key]!=expected[key]}
                raise RuntimeError(f"Attack mismatch {move.get('Name')}/{node.get('ID')}: {mismatch}")
            rows.append(native)
            results.update(json.dumps(expected,sort_keys=True,separators=(",",":")).encode())
            if len(rows)%50==0:print(f"Original Attack XML: {len(rows)}/529",flush=True)
    cases=[
        '<Interval Type="Attack"/>',
        '<Interval Type="Attack" Start="1" End="10" NoEffect="1"><IgnoresBlock Name="A||B|"/><IgnoresInvulnerable Name="|X"/><AttackingParts><Edge Name="Foo_1"/><Edge Name=""/></AttackingParts><Hit Name="H" Start="2" End="9"/><Damage Value="0.125" NoCritical="Yes" BodyPart="Body"><Damage Type="WeaponDamage" Shift="-2.5"/><Defense Type="BodyDefense" Shift="3.5"/></Damage><Impulse X="2" Y="-3" Z="4"/><Combo Time="7"/></Interval>',
        '<Interval Type="Attack" Start="2" End="5"><IgnoresBlock/><IgnoresInvulnerable/><Hit Name="First" Start="2" End="4"/><Hit Name="Second" Start="3" End="5"/><AttackingParts><Edge Name="A_1"/>`<Edge Name="A_2"/></AttackingParts></Interval>'
    ]
    for text in cases:
        node=ET.fromstring(text);expected=original.load_attack(node,"fixture");native=attack_definition(node,"fixture")
        if native!=expected:raise RuntimeError("synthetic Attack mismatch: "+str({k:(native[k],expected[k])for k in native if native[k]!=expected[k]}))
        results.update(json.dumps(expected,sort_keys=True,separators=(",",":")).encode())
    if digest!=sha256(source.read_bytes()):raise RuntimeError("source XML changed")
    output=ROOT/"build/recovery"
    report={"source_attacks_compared":len(rows),"synthetic_attacks_compared":len(cases),"source_sha256":digest,
        "source_files_unchanged":True,"result_sha256":results.hexdigest(),
        "original_execution":["constructor 0x4a47042c","base parse 0x4a46fc80","Attack virtual parse 0x4a471420","Damage/Defense factors 0x4a4709f8"],
        "original_allocator_fill":"0xA5","original_loaders_stubbed":False,
        "parts_compared":sum(len(r["parts"])for r in rows),"hits_compared":sum(len(r["hits"])for r in rows),
        "damage_factors_compared":sum(len(r["damage_factors"])for r in rows),"defense_factors_compared":sum(len(r["defense_names"])for r in rows),
        "implementation_sha256":{p.relative_to(ROOT).as_posix():sha256(p.read_bytes())for p in
            [ROOT/"tools/sf2_attack_assets.py",ROOT/"tools/sf2_move_document.py",ROOT/"tools/sf2_move_assets.py",ROOT/"tools/verify-attack-xml.py"]},
        "limitations":["Attack data load only; no damage evaluation, collision or complete actor lifecycle",
                       "Runtime modifiers and fields not written by this loader are not inferred"]}
    (output/"attack-xml-validation.json").write_text(json.dumps(report,indent=2)+"\n")
    (output/"attack-corpus.json").write_text(json.dumps(rows,indent=2)+"\n")
    print(f"PASS: {len(rows)} original Attack payloads, {len(cases)} synthetic cases",flush=True)


if __name__=="__main__":main()
