#!/usr/bin/env python3
"""Perk map/Trigger expression parameters/Rating preparation vs original ARM."""
import argparse
import copy
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256
from sf2_perk_assets import preprocess, specialize
from sf2_perk_runtime_assets import OriginalPerkRuntime
from sf2_move_assets import canonical
from sf2_attack_assets import float_bits
from verify_perk_runtime_native import PortablePerkRuntime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    out = ROOT / 'build/recovery'
    paths = [INPUT / 'unpacked/files/assets' / n for n in ('perks.xml', 'list.xml', 'internalSettings.xml')]
    paths += [INPUT / 'ShadowFight2.elf']
    hashes = {p: sha256(p.read_bytes()) for p in paths}
    definitions = list(preprocess(ET.parse(paths[0]).getroot()))
    original = OriginalPerkRuntime()
    original.prepare(paths[0].read_bytes())
    objects = original.load_cache()
    original.checkpoint()
    native = PortablePerkRuntime(definitions, args.hard_float)
    digest = hashlib.sha256()
    counts = dict(map_cases=0, chained_private_sources=0, expression_attributes=0,
                  rating_attributes=0, rating_records=0, trigger_records=0)

    def pairs(node):
        s = node.find('Set')
        return list(s.attrib.items()) if s is not None else []

    def check_triggers(obj, merged):
        source = merged.findall('Trigger')
        actual = original.loaded_triggers[obj]
        if len(actual) != len(source): raise RuntimeError('Trigger count differs')
        params = pairs(merged)
        def visit(before, after, root=False):
            tag, attrs, children = after
            if tag != before.tag or len(children) != len(before):
                raise RuntimeError('Trigger XML shape differs')
            values = dict(attrs)
            if set(values) != set(before.attrib): raise RuntimeError('Trigger attribute names differ')
            for key, value in before.attrib.items():
                expected = value if root else native.expand(value, params)
                if expected != values[key]:
                    raise RuntimeError(f'Perk {merged.get("Name")} / {tag}.{key}: {value!r} -> portable {expected!r}, original {values[key]!r}')
                if not root: counts['expression_attributes'] += 1
                digest.update(json.dumps([tag, key, value, expected], separators=(',', ':')).encode())
            for a, b in zip(before, children): visit(a, b)
        for a, b in zip(source, actual):
            visit(a, b, True)
            counts['trigger_records'] += 1

    def check_ratings(obj, merged):
        container = merged.find('RatingEvaluation')
        params = pairs(merged)
        expected = []
        if container is not None:
            for rating in container.findall('Rating'):
                values = {k:native.rating(v, params) for k,v in rating.attrib.items()}
                counts['rating_attributes'] += len(values)
                expected.append([values.get('Player', 'Me'), values.get('Damage', ''), values.get('Defense', ''),
                                 float_bits(values.get('Multiplier', '0')), values.get('EnemyAttribute', '')])
        actual = original.ratings(obj)
        if actual != expected: raise RuntimeError(f'Rating preparation differs {merged.get("Name")}: {actual} != {expected}')
        counts['rating_records'] += len(actual)
        digest.update(json.dumps(actual, separators=(',', ':')).encode())

    # All real cache Trigger attributes and Rating records, including inherited repetitions.
    for obj, node in zip(objects, definitions):
        check_triggers(obj, node)
        check_ratings(obj, node)

    listing = ET.parse(paths[1]).getroot().find('Items')
    requests = [n for item in listing for group in item if group.tag in ('Perks', 'Enchantments') for n in group]
    by_name = {n.get('Name'):i for i,n in enumerate(definitions)}
    # Full source item specializations exercise parameter values from list.xml too.
    for request in requests:
        if request.get('Name') not in by_name: continue
        original.rewind()
        obj = original.request(request)
        merged, _ = specialize(definitions[by_name[request.get('Name')]], request)
        check_triggers(obj, merged)
        check_ratings(obj, merged)

    variants = [[], [('ZNew','9'), ('Frames','123'), ('ANew','_Unknown'), ('Chance','.77')],
                [('z',''), ('a','first'), ('A','upper'), ('aa','prefix'), ('_x','name'), ('Aspect','4')]]
    for i, node in enumerate(definitions):
        for j, incoming in enumerate(variants):
            original.rewind()
            # Distinct runtime field, independent of cached definition ID/Set.
            source = objects[i]
            chained = j == 2 and i % 7 == 0
            if chained:
                request = ET.Element('Perk', Name=node.get('Name'))
                ET.SubElement(request, 'Set', Chance='.99', PreviousPrivate='discarded')
                source = original.request(request)
                counts['chained_private_sources'] += 1
            original.uc.mem_write(source + 0x24, struct.pack('<I', 0xdead0000 + i))
            rating = None if j == 0 else ET.fromstring('<RatingEvaluation><Rating Player="Me" Damage="_Chance" Defense="_Missing" Multiplier="1.25" EnemyAttribute="_Frames"/></RatingEvaluation>')
            if j == 2: rating[0].set('Damage', '_Chance+_Frames')
            obj = original.map_request(source, incoming, rating)
            request = ET.Element('Perk', Name=node.get('Name'))
            if incoming:
                setting = ET.SubElement(request, 'Set')
                for k,v in sorted(incoming, key=lambda p:p[0].encode()): setting.set(k,v)
            if rating is not None: request.append(copy.deepcopy(rating))
            # Direct map always specializes, but does not invent an empty Set XML node.
            merged, _ = specialize(node, request)
            values = pairs(merged)
            wanted = [i, int(node.get('ID')), 1, int(rating is not None and node.find('RatingEvaluation') is None), len(values)]
            plan, portable = native.map_plan(node.get('Name'), incoming, rating is not None)
            if plan != wanted or portable != values or original.pairs(obj) != [list(p) for p in values]:
                raise RuntimeError(f'map plan differs: {node.get("Name")}')
            if original.loaded_xml[obj] != canonical(merged): raise RuntimeError('map specialization XML differs')
            if obj in objects or original.uc.mem_read(obj + 0xdc, 1)[0] != 1:
                raise RuntimeError('map must create a private Perk')
            if original.read32(obj + 0x24) != 0xdead0000+i: raise RuntimeError('map source runtime field not copied')
            if original.read32(obj + 0x108) or original.read32(obj + 0x10c):
                raise RuntimeError('private Perk retained temporary XML documents')
            check_triggers(obj, merged)
            check_ratings(obj, merged)
            digest.update(json.dumps([wanted, values], separators=(',', ':')).encode())
            counts['map_cases'] += 1
        if (i+1)%25 == 0: print(f'Perk map: {i+1}/{len(definitions)}', flush=True)

    # Lexical and first-occurrence behavior that source data alone cannot distinguish.
    expression_fixtures = [
        ('_Chance+_Chance', [('Chance','.2')]),
        ('_A+_B', [('A','_B'), ('B','2')]),
        ('_A+_A', [('A','_A+1')]),
        ('_A+_AB', [('A','_AB'), ('AB','two')]),
        ('_Chance +\t _Frames', [('Chance','.2'),('Frames','300')]),
        ('"_Chance has spaces"', [('Chance','.2')]),
        ("'_Chance'", [('Chance','.2')]),
        ('?_Chance[Me].X+?Root[_A+?Foo[_B].X]+_C', [('A','1'),('B','2'),('C','3')]),
        ('_A._B+_A1+_A_B+_1', [('A._B','4'), ('A1','5'), ('A_B','6')]),
        ('(_A-(_B+_C))*2^_D|_E==_F', []), ('', []), ('_', []),
    ]
    for value, params in expression_fixtures:
        original.rewind()
        obj = objects[3]
        # Load a real Perk carrying just these parameters, then expand an arbitrary pugi attribute.
        request = ET.Element('Perk', Name=definitions[3].get('Name'))
        setting = ET.SubElement(request, 'Set')
        for k,v in params: setting.set(k,v)
        obj = original.request(request)
        doc = original.parse_document(ET.tostring(ET.Element('X', Value=value)), 0x10023000)
        holder = original.child(doc, 'X', 0x10006040)
        original.uc.mem_write(0x10007100, b'Value\0')
        attr = original.call(0x4a238800, holder, 0x10007100)
        original.uc.mem_write(0x10006050, struct.pack('<I', attr))
        original.call(0x4a6e0a30, obj, 0x10006050)
        expected = original.text(original.call(0x4a23846c, 0x10006050)).decode()
        result = native.expand(value, original.pairs(obj))
        if result != expected: raise RuntimeError(f'expression fixture differs {value!r}: {result!r} != {expected!r}')
        digest.update(json.dumps([value,result], separators=(',', ':')).encode())
    native.sanitizers()
    for p,h in hashes.items():
        if sha256(p.read_bytes()) != h: raise RuntimeError(f'source changed: {p}')
    implementation = ['tools/verify-perk-runtime.py','tools/verify_perk_runtime_native.py',
                      'tools/sf2_perk_runtime_assets.py','tools/sf2_perk_assets.py',
                      'engine/src/perk.c','engine/src/perk_expression.c',
                      'engine/include/sf2/perk.h','engine/include/sf2/perk_expression.h',
                      'engine/tests/test_perk_runtime.c','engine/Makefile']
    implementation += ['tools/'+p for p in ('sf2_recovery.py','sf2_move_assets.py','sf2_move_document.py',
        'sf2_item_data_assets.py','sf2_item_assets.py','sf2_action_assets.py','sf2_attack_assets.py','sf2_interval_assets.py')]
    implementation += ['engine/tests/arm_memory.c']
    report = dict(status='passed', **counts, expression_fixtures=len(expression_fixtures),
        result_sha256=digest.hexdigest(), source_files_unchanged=True,
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in implementation},
        armv6k_elf_sha256=sha256(native.arm_path.read_bytes()), arm_float_abi='hardfp' if args.hard_float else 'softfp',
        native_sanitizers='ASan + UBSan passed',
        original_execution=['real std::map insert/rebalance 0x4a19debc + iterator 0x4a76eac4',
          'full map specialization 0x4a6e1a84 / real constructor/parser/Trigger factories',
          'Trigger parameter expansion 0x4a6e0a30 + original expression tokenizer',
          'Rating preparation 0x4a6dae00 + actual stored fields', 'source field +0x24 copied; private temporary XML destroyed'],
        fixtures=['real cache/Settings/locale and arena inherited from Perk oracle',
          'map input keys unique, supplied in unsorted insertion order',
          'empty map creates private object; map on private source reopens cached definition'],
        limitations=['Parameter expansion and Rating data preparation, not numerical expression/rating evaluation',
          'C map returns plan only; no full Perk/Trigger/modifier/actor runtime or C++ lifetime',
          'ASCII source expression grammar tested; unsupported syntax rejected',
          'No ModelObject/pose-loop integration, GUI changes or complete game'])
    (out/('perk-runtime'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: {counts}', flush=True)


if __name__ == '__main__': main()
