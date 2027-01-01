#!/usr/bin/env python3
"""Real nonempty Perk cache/instances vs portable selection and Set overlay."""
import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256
from sf2_move_assets import canonical
from sf2_attack_assets import guest_string
from sf2_perk_assets import OriginalPerks, preprocess, specialize
from sf2_item_data_assets import expected as expected_item_data


class Text(C.Structure):
    _fields_ = [('data', C.c_void_p), ('length', C.c_size_t)]
class Parameter(C.Structure):
    _fields_ = [('name', Text), ('value', Text)]
class Definition(C.Structure):
    _fields_ = [('name', Text), ('id', C.c_uint32), ('has_rating', C.c_uint32),
                ('parameters', C.c_void_p), ('parameter_count', C.c_uint32)]
class Request(C.Structure):
    _fields_ = [('name', Text), ('has_set', C.c_uint32), ('has_rating', C.c_uint32),
                ('parameters', C.c_void_p), ('parameter_count', C.c_uint32)]


def pairs(node):
    setting = node.find('Set')
    return list(map(list, setting.attrib.items())) if setting is not None else []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    output = ROOT / 'build/recovery'
    paths = [INPUT / 'unpacked/files/assets' / name for name in
             ('perks.xml', 'list.xml', 'internalSettings.xml')]
    paths.append(INPUT / 'ShadowFight2.elf')
    hashes = {p:sha256(p.read_bytes()) for p in paths}
    definitions = list(preprocess(ET.parse(paths[0]).getroot()))
    by_name = {n.get('Name'):i for i, n in enumerate(definitions)}
    listing = ET.parse(paths[1]).getroot().find('Items')
    requests = [n for item in listing for group in item if group.tag in ('Perks', 'Enchantments') for n in group]
    source_count = len(requests)
    # Shared definitions, including those never referenced by catalog items.
    requests = [ET.Element('Perk', Name=n.get('Name')) for n in definitions] + requests
    fixtures = [
        '<Perk Name="PERK_HELM_BREAKER"><Set Chance="0.77" Frames="123" New="_Unknown"/></Perk>',
        '<Perk Name="PERK_HELM_BREAKER"><Set/></Perk>',
        '<Perk Name="PERK_DOUBLE_SWEEP"><Set X=""/></Perk>',
        '<Perk Name="PERK_DOUBLE_SWEEP"><RatingEvaluation/></Perk>',
        '<Perk Name="PERK_HELM_BREAKER" Description="override"><RatingEvaluation><Rating Damage="_Missing" Multiplier="1.25"/></RatingEvaluation></Perk>',
        '<Perk Name="PERK_ITEM_SPECIAL_LIFESTEAL"><RatingEvaluation><Rating Damage="ignored" Multiplier="99"/></RatingEvaluation></Perk>',
        '<Perk Name="PERK_HELM_BREAKER" Description="ignored without specialization"/>',
        '<Perk Name="PERK_HELM_BREAKER" Description=""><Set/></Perk>',
        '<Perk Name="PERK_ITEM_SPECIAL_PRECISION_RANGED "/>',
        '<Perk Name="missing"/>', '<Perk/>',
    ]
    requests += [ET.fromstring(s) for s in fixtures]
    original = OriginalPerks()
    original.prepare(paths[0].read_bytes())
    objects = original.load_cache()
    if len(objects) != len(definitions):
        raise RuntimeError('original Perk definition count differs')
    loaded_triggers = sum(len(v) for v in original.loaded_triggers.values())
    for obj, node in zip(objects, definitions):
        if original.loaded_xml[obj] != canonical(node) or original.pairs(obj) != pairs(node):
            raise RuntimeError(f'original Perk definition/Set differs: {node.get("Name")}')
        if original.read32(obj + 0x20) != int(node.get('ID')) or original.uc.mem_read(obj + 0xdc, 1)[0]:
            raise RuntimeError('original definition ID/ownership flag differs')
        if len(original.loaded_triggers[obj]) != len(node.findall('Trigger')):
            raise RuntimeError('original trigger factory count differs')
    original.checkpoint()

    module = ROOT / 'engine/src/perk.c'
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-I', str(ROOT / 'engine/include')]
    library = output / ('libsf2-perk' + suffix + '.so')
    subprocess.run(flags + ['-O2', '-shared', '-fPIC', str(module), '-o', str(library)], check=True)
    native = C.CDLL(str(library))
    native.sf2_perk_instance_plan.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32, C.c_void_p, C.c_void_p, C.c_size_t]
    arm_path = output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    arm = Arm11Reader(arm_path)
    keep = []
    def text(value):
        data = value.encode(); buf = C.create_string_buffer(data); keep.append(buf)
        return Text(C.addressof(buf), len(data))
    def native_pairs(values):
        a = (Parameter * len(values))(*(Parameter(text(k), text(v)) for k, v in values))
        keep.append(a)
        return a
    arm_string = 0x10500000
    def arm_text(value):
        nonlocal arm_string
        data = value.encode(); pointer = arm_string
        arm.uc.mem_write(pointer, data + b'\0'); arm_string += len(data) + 1
        return pointer, len(data)
    def arm_pairs(values, pointer):
        if values:
            arm.uc.mem_write(pointer, b''.join(struct.pack('<4I', *arm_text(k), *arm_text(v)) for k, v in values))
        return pointer if values else 0
    ndefs = (Definition * len(definitions))()
    records = []
    param_address = 0x10410000
    for i, node in enumerate(definitions):
        values = pairs(node); np = native_pairs(values)
        rating = int(node.find('RatingEvaluation') is not None)
        ndefs[i] = Definition(text(node.get('Name')), int(node.get('ID')), rating,
                              C.addressof(np) if values else 0, len(values))
        records.append(struct.pack('<6I', *arm_text(node.get('Name')), int(node.get('ID')), rating,
                                   arm_pairs(values, param_address), len(values)))
        param_address += len(values) * 16
    arm.uc.mem_write(0x10400000, b''.join(records))
    digest = hashlib.sha256()
    missing = specialized = shared = parameter_values = rating_instances = 0
    source_missing = []
    prepared = []
    for i, request in enumerate(requests):
        original.rewind()
        obj = original.request(request)
        name = request.get('Name', '')
        index = by_name.get(name)
        if bool(obj) != (index is not None):
            raise RuntimeError(f'original exact Perk lookup differs: {name!r}')
        has_set = int(request.find('Set') is not None)
        has_rating = int(request.find('RatingEvaluation') is not None)
        incoming = pairs(request)
        np = native_pairs(incoming)
        nrequest = Request(text(name), has_set, has_rating, C.addressof(np) if incoming else 0, len(incoming))
        arm_string = 0x10600000
        packed = struct.pack('<6I', *arm_text(name), has_set, has_rating,
                             arm_pairs(incoming, 0x10460000), len(incoming))
        arm.uc.mem_write(0x10430000, packed)
        nout = (C.c_uint32 * 5)(*[0xa5a5a5a5]*5)
        nparams = (Parameter * 128)()
        arm.uc.mem_write(0x10440000, bytes([0xa5]) * 20)
        result = native.sf2_perk_instance_plan(nout, ndefs, len(definitions), C.byref(nrequest), nparams, 128)
        arm_result = arm.call(arm.symbols['sf2_perk_instance_plan'], 0x10440000, 0x10400000,
                             len(definitions), 0x10430000, 0x10450000, 128)
        if result != (0 if obj else 1) or arm_result != result:
            raise RuntimeError('portable Perk lookup status differs')
        if obj:
            base = definitions[index]
            merged, private = specialize(base, request)
            values = pairs(merged)
            plan = [index, int(base.get('ID')), int(private),
                    int(has_rating and base.find('RatingEvaluation') is None), len(values)]
            if original.read32(obj + 0x20) != plan[1]:
                raise RuntimeError('original instance ID differs')
            if original.pairs(obj) != values:
                raise RuntimeError(f'original Set parameters differ: {name!r}')
            if private:
                if obj in objects or original.loaded_xml[obj] != canonical(merged):
                    raise RuntimeError('original private specialization XML differs')
                specialized += 1
            else:
                if obj != objects[index]: raise RuntimeError('original shared Perk identity differs')
                shared += 1
            if original.uc.mem_read(obj + 0xdc, 1)[0] != int(private):
                raise RuntimeError('original ownership flag differs')
            if len(original.loaded_triggers[obj]) != len(merged.findall('Trigger')):
                raise RuntimeError('original specialized trigger count differs')
            description = base.get('Description', '')
            if private and request.get('Description', ''): description = request.get('Description')
            if guest_string(original, obj + 0x84) != description:
                raise RuntimeError('original Description override differs')
            ratings = merged.find('RatingEvaluation')
            rating_count = len(ratings.findall('Rating')) if ratings is not None else 0
            if (original.read32(obj + 0xf0) - original.read32(obj + 0xec)) // 4 != rating_count:
                raise RuntimeError('original rating selection differs')
            rating_instances += rating_count
            actual_params = [[C.string_at(p.name.data, p.name.length).decode(),
                              C.string_at(p.value.data, p.value.length).decode()] for p in nparams[:len(values)]]
            arm_plan = list(struct.unpack('<5I', arm.uc.mem_read(0x10440000, 20)))
            arm_params = []
            for j in range(len(values)):
                a, b, c, d = struct.unpack('<4I', arm.uc.mem_read(0x10450000 + j * 16, 16))
                arm_params.append([bytes(arm.uc.mem_read(a, b)).decode(), bytes(arm.uc.mem_read(c, d)).decode()])
            if list(nout) != plan or arm_plan != plan or actual_params != values or arm_params != values:
                raise RuntimeError(f'portable instance plan differs: {name!r}')
            parameter_values += len(values)
            digest.update(json.dumps([i, plan, values], separators=(',', ':')).encode())
        else:
            missing += 1
            if len(definitions) <= i < len(definitions) + source_count: source_missing.append(name)
            if list(nout) != [0xa5a5a5a5]*5 or bytes(arm.uc.mem_read(0x10440000, 20)) != bytes([0xa5])*20:
                raise RuntimeError('missing Perk modified output')
            digest.update(json.dumps([i, name, None]).encode())
        if (i + 1) % 50 == 0: print(f'Perk instances: {i+1}/{len(requests)}', flush=True)
    # Full ItemInfo with the real nonempty definition cache. In particular,
    # verify clone pointer identity instead of assuming deep Perk copies.
    item_perks = item_enchantments = descriptors = clone_shared_refs = 0
    def vector(address):
        return [original.read32(p) for p in range(original.read32(address), original.read32(address + 4), 4)]
    for i, item in enumerate(listing):
        original.rewind()
        document = original.parse_document(ET.tostring(item), 0x10022000)
        pointer = original.read32(original.child(document, 'Item', 0x10006030))
        obj = original.OBJECT
        original.uc.mem_write(obj, bytes([0xa5])*600)
        original.call(0x4a258770, obj, pointer, 0x10009080, 0x10009080)
        wanted_flat = expected_item_data(item, original.definitions, 'android', 0)
        if original.read_data(obj, item) != wanted_flat:
            raise RuntimeError('nonempty Perk cache changed flat Item fields')
        vectors = []
        for offset, group in ((0x10, 'Perks'), (0x1c, 'Enchantments')):
            refs = list(item.find(group)) if item.find(group) is not None else []
            resolved = [r for r in refs if r.get('Name', '') in by_name]
            live = vector(obj + offset)
            if len(live) != len(resolved): raise RuntimeError('Item live Perk vector count differs')
            for p, request in zip(live, resolved):
                index = by_name[request.get('Name')]
                merged, private = specialize(definitions[index], request)
                if original.pairs(p) != pairs(merged) or original.uc.mem_read(p + 0xdc, 1)[0] != int(private):
                    raise RuntimeError('Item instance parameters/flag differ')
                if not private and p != objects[index]: raise RuntimeError('Item shared definition identity differs')
                digest.update(json.dumps([i, group, index, private, original.pairs(p)], separators=(',', ':')).encode())
            vectors.append(live)
            if offset == 0x10: item_perks += len(live)
            else: item_enchantments += len(live)
        live_descriptors = vector(obj + 0x34)
        refs = list(item.find('Enchantments')) if item.find('Enchantments') is not None else []
        if len(live_descriptors) != len(refs): raise RuntimeError('Item descriptor count differs')
        for p, request in zip(live_descriptors, refs):
            types = [guest_string(original, q) for q in range(original.read32(p + 12), original.read32(p + 16), 12)]
            parameters = [[guest_string(original, q), guest_string(original, q + 12)]
                          for q in range(original.read32(p + 24), original.read32(p + 28), 24)]
            if guest_string(original, p) != request.get('Name', '') or types != [s for s in request.get('ItemType', '').split('|') if s] or parameters != pairs(request):
                raise RuntimeError('original Enchantment descriptor differs')
            descriptors += 1
        clone = original.call(0x4a25acd8, obj)
        if original.read_data(clone, item, True) != wanted_flat: raise RuntimeError('Item clone flat fields differ')
        for offset, live in zip((0x10, 0x1c), vectors):
            if vector(clone + offset) != live: raise RuntimeError('Item clone changed Perk pointer identity')
            if live and original.read32(clone + offset) == original.read32(obj + offset):
                raise RuntimeError('Item clone reused the source vector storage')
            clone_shared_refs += len(live)
        if vector(clone + 0x34): raise RuntimeError('base Item clone unexpectedly retained live descriptors')
        if (i + 1) % 100 == 0: print(f'Items with real Perks + clones: {i+1}/{len(listing)}', flush=True)
    for node in definitions:
        prepared.append({'name':node.get('Name'), 'id':int(node.get('ID')), 'parameters':pairs(node),
                         'has_rating':node.find('RatingEvaluation') is not None,
                         'source_xml':ET.tostring(node, encoding='unicode')})
    prepared_path = output / 'perks-prepared.json'
    prepared_path.write_text(json.dumps({'format':'prepared Perk definitions; combat interpreter remains',
                                       'source_sha256':hashes[paths[0]], 'definitions':prepared}, ensure_ascii=False, indent=2)+'\n')
    exe = output / ('test-perk' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g', str(module),
                           str(ROOT / 'engine/tests/test_perk.c'), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
    for p, h in hashes.items():
        if sha256(p.read_bytes()) != h: raise RuntimeError('original Perk/Item/Settings XML changed')
    report = {
        'source_files_unchanged':True, 'source_hashes':{p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        'perk_definitions_loaded':len(objects), 'real_definition_trigger_constructions':loaded_triggers,
        'catalog_references':source_count, 'instance_cases':len(requests), 'extra_fixtures':len(fixtures),
        'specialized_instances':specialized, 'shared_instances':shared, 'missing_instances':missing,
        'unresolved_catalog_names':source_missing, 'parameter_values_compared':parameter_values,
        'rating_records_compared':rating_instances, 'result_sha256':digest.hexdigest(),
        'full_catalog_items_and_clones':len(listing), 'item_live_perk_references':item_perks,
        'item_live_enchantment_references':item_enchantments, 'enchantment_descriptors':descriptors,
        'cloned_perk_pointer_identities':clone_shared_refs, 'clone_descriptor_vectors_empty':len(listing),
        'prepared_data_sha256':sha256(prepared_path.read_bytes()),
        'armv6k_elf_sha256':sha256(arm_path.read_bytes()), 'arm_float_abi':'hardfp' if args.hard_float else 'softfp',
        'native_sanitizers':'ASan + UBSan passed',
        'original_execution':['full perks.xml preparation 0x4a6fa328', 'full cache loader 0x4a6b9500',
            'Perk constructor/parser 0x4a6dbcc0/0x4a6e0f48', 'real expression substitution and Trigger factories',
            'strict lookup 0x4a6afad8', 'Item reference loader 0x4a256af0',
            'real specialization 0x4a6e1a60/0x4a6e16fc and temporary XML destruction',
            'full catalog ItemInfo 0x4a258770 + base clone 0x4a25acd8 with live Perks',
            'Enchantment descriptor constructor 0x4a70a24c'],
        'fixtures':['real 21 Settings Attribute definitions', 'real C++ locale initializer 0x4a77537c',
            'optional weak pthread hook disabled in isolated single-thread environment',
            'new/delete bounded arena adapters filled 0xA5; per-request cache/global snapshots restored',
            'strict source name with trailing space is missing; never trimmed',
            'empty Set/RatingEvaluation causes specialization; Description-only does not'],
        'implementation_sha256':{p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in [
            ROOT / 'tools/verify-perks.py', ROOT / 'tools/sf2_perk_assets.py', ROOT / 'tools/sf2_item_data_assets.py',
            ROOT / 'tools/sf2_item_assets.py', ROOT / 'tools/sf2_action_assets.py', ROOT / 'tools/sf2_move_assets.py',
            ROOT / 'tools/sf2_move_document.py', ROOT / 'tools/sf2_recovery.py', ROOT / 'tools/sf2_attack_assets.py',
            ROOT / 'tools/sf2_interval_assets.py',
            module, ROOT / 'engine/include/sf2/perk.h', ROOT / 'engine/tests/test_perk.c']},
        'limitations':['C implements exact instance selection/Set plan only; not full Perk/Enchantment runtime',
            'Original Trigger factories execute, combat events/modifiers/effects are not activated by this test',
            'Rating selection/count checked; combat rating evaluation and map variant 0x4a6e1a84 remain',
            'Original cache is nonempty here; older item-data/model-assets reports retain their explicit empty-cache fixture',
            'No C++ shared/private ownership implementation, combined ModelObject, game launch or GUI validation']}
    (output / ('perk'+suffix+'-validation.json')).write_text(json.dumps(report, indent=2)+'\n')
    print(f'PASS: {len(objects)} real Perk definitions / {len(requests)} original/native/ARM11 plans / '
          f'{specialized} private instances / {missing} missing', flush=True)


if __name__ == '__main__': main()
