#!/usr/bin/env python3
"""Compare full Perk XML preparation with the actual original ARM code."""
import json
import xml.etree.ElementTree as ET
from sf2_recovery import ROOT, INPUT, sha256
from sf2_move_assets import canonical
from sf2_perk_assets import OriginalPerks, preprocess


def main():
    output = ROOT / 'build/recovery'
    source = INPUT / 'unpacked/files/assets/perks.xml'
    raw = source.read_bytes()
    original_elf = INPUT / 'ShadowFight2.elf'
    original_elf_hash = sha256(original_elf.read_bytes())
    fixtures = [
        '<Perks><Perk Name="A" X="a"><Set V="a"/><Trigger Name="a"/></Perk>'
        '<Perk Name="B" X="b"><Set V="b" W="b"/><Trigger Name="b"/></Perk>'
        '<Perk Name="C" Template="A|B|A" X=""><Set V=""/><Trigger Name="c"/></Perk></Perks>',
        '<Perks><Perk Name="A" Template="B|C"><Set A="1"/></Perk>'
        '<Perk Name="B" Template="D"><Trigger Name="b"/></Perk>'
        '<Perk Name="C" Template="D"><Trigger Name="c"/></Perk>'
        '<Perk Name="D"><Trigger Name="d"/></Perk></Perks>',
        '<Perks><Perk Name="A"/><Perk Name="B" Template="A"/>'
        '<Perk Name="C" Template="B"><RatingEvaluation><Rating Damage="x"/></RatingEvaluation></Perk>'
        '<Perk Name="D" Template="C"/></Perks>',
        '<Perks><Other Name="ignored"/><Perk Name="A"><Trigger>`<Actions/></Trigger></Perk>'
        '<Perk Name="B" Template="||A||"><Set/></Perk><Perk Name="C" Template=""/></Perks>',
    ]
    results = []
    native = None
    original = None
    for index, data in enumerate([raw] + [s.encode() for s in fixtures]):
        prepared = preprocess(ET.fromstring(data))
        oracle = OriginalPerks()
        actual = oracle.prepare(data)
        expected = canonical(prepared)
        if actual != expected:
            (output / 'perk-document-mismatch.json').write_text(json.dumps(
                {'case':index, 'original':actual, 'portable':expected}, indent=2) + '\n')
            raise RuntimeError(f'Perk preparation differs in case {index}')
        results.append(actual)
        if index == 0:
            native, original = prepared, oracle
        print(f'Perk XML: case {index} / {len(actual[2])} root children', flush=True)
    # Unsafe original recursion/ambiguous names are refused before mutation.
    invalid = ['<Perks><Perk Name="A" Template="A"/></Perks>',
               '<Perks><Perk Name="A" Template="Missing"/></Perks>',
               '<Perks><Perk Name="A"/><Perk Name="A"/></Perks>',
               '<Perks><Perk Name="A" ID="99"/></Perks>']
    for text in invalid:
        try:
            preprocess(ET.fromstring(text))
        except ValueError:
            continue
        raise RuntimeError('unsafe template input accepted')
    if source.read_bytes() != raw:
        raise RuntimeError('original perks.xml changed')
    if sha256(original_elf.read_bytes()) != original_elf_hash:
        raise RuntimeError('original ARM image changed')
    prepared_path = output / 'perks-prepared.xml'
    ET.ElementTree(native).write(prepared_path, encoding='utf-8', xml_declaration=True)
    report = {
        'source_files_unchanged':True,
        'source_hashes':{source.relative_to(ROOT).as_posix():sha256(raw),
                         original_elf.relative_to(ROOT).as_posix():original_elf_hash},
        'perk_definitions':len(native.findall('Perk')), 'extra_fixtures':len(fixtures),
        'unsafe_inputs_rejected':len(invalid),
        'expanded_triggers':sum(1 for _ in native.iter('Trigger')),
        'xml_nodes_compared':sum(1 for _ in native.iter()),
        'result_sha256':sha256(json.dumps(results, ensure_ascii=False, separators=(',', ':')).encode()),
        'prepared_xml_sha256':sha256(prepared_path.read_bytes()),
        'original_host_arena_allocation_bytes':sum(original.allocations),
        'original_execution':['pugixml 0x4a23a0cc', 'full 0x4a6fa328',
                              'recursive 0x4a6f9abc', 'Trigger/Set merge 0x4a6f9884'],
        'fixtures':['allocator fill 0xA5', 'existing empty debug-output global; no file writes',
                    'full source XML; in-place definition order and repeated inherited triggers preserved'],
        'implementation_sha256':{p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in [
            ROOT / 'tools/verify-perk-document.py', ROOT / 'tools/sf2_perk_assets.py',
            ROOT / 'tools/sf2_item_data_assets.py', ROOT / 'tools/sf2_item_assets.py',
            ROOT / 'tools/sf2_action_assets.py', ROOT / 'tools/sf2_move_assets.py',
            ROOT / 'tools/sf2_move_document.py', ROOT / 'tools/sf2_recovery.py',
            ROOT / 'tools/sf2_attack_assets.py', ROOT / 'tools/sf2_interval_assets.py']},
        'limitations':['Offline XML preparation, not an effect interpreter or C++ Perk runtime',
                       'Missing templates/duplicate definitions/cycles refused; no malformed XML compatibility claim',
                       'Host arena allocation sum is not peak live memory or a 3DS memory budget',
                       'Full game, ModelObject and GUI unchanged by this check']}
    (output / 'perk-document-validation.json').write_text(json.dumps(report, indent=2) + '\n')
    print(f'PASS: full perks.xml / {report["perk_definitions"]} definitions / '
          f'{report["expanded_triggers"]} expanded triggers / {len(fixtures)} fixtures', flush=True)


if __name__ == '__main__':
    main()
