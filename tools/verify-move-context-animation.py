#!/usr/bin/env python3
"""0x4a485020 -> prepared context -> genuine animation event matcher.

Sequential typed model/physics/Move fixtures exercise every branch and all
four destination slots. Source Move names seed fixture text, not complete
parsed/living Move objects. The downstream specs are genuinely parsed.
"""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from unicorn import UC_HOOK_MEM_WRITE

from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
from sf2_move_context_animation_oracle import OriginalMoveContextAnimation, BOUNDARIES, BASE
import sf2_move_event_assets as A

loader = importlib.util.spec_from_file_location('verify_move_transition', ROOT / 'tools/verify-move-transition.py')
T = importlib.util.module_from_spec(loader)
loader.loader.exec_module(T)
require = T.require


def put_list(m, names):
    raw = b''.join(T.put_text(m, name) for name in names)
    items = m.alloc(len(raw))
    m.write(items, raw)
    return T.pack_struct([('P', items), ('I', len(names))], m.ptr)


def read_list(m, address):
    items = int.from_bytes(m.read(address, m.ptr), 'little')
    count = int.from_bytes(m.read(address + m.ptr, 4), 'little')
    result = []
    for k in range(count):
        p = items + k * m.ptr * 2
        text = int.from_bytes(m.read(p, m.ptr), 'little')
        size = int.from_bytes(m.read(p + m.ptr, 4), 'little')
        result.append(m.read(text, size))
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hard-float', action='store_true')
    p.add_argument('--arm-elf', type=lambda s: ROOT / s)
    p.add_argument('--report-name')
    args = p.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    output = ROOT / 'build/recovery'
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-move-context-animation' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(C.CDLL(str(lib))), T.ArmMachine(arm)]
    moves = INPUT / 'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves.read_bytes())
    root, _ = preprocess(ET.parse(moves).getroot())
    corpus = [m.find('Events') for m in root.find('Moves') if m.find('Events') is not None]
    fixture = ET.Element('Events')
    for kind in ('KeyReleased', 'AnimationStart', 'AnimationEnd'):
        for player in ('Me', 'Enemy', 'Parent', 'Child', 'Both', 'Null'):
            for name in ('', 'UpperCut', '$Move'):
                for negate in ('0', '1'):
                    ET.SubElement(fixture, kind, Name=name, Player=player, Not=negate)
    oracle = OriginalMoveContextAnimation()
    parsed = oracle.parse_events(corpus + [fixture])
    specs, anchors = [], []
    for elem, (pointers, _) in zip(corpus + [fixture], parsed):
        for child, pointer in zip(elem, pointers):
            if child.tag not in ('KeyReleased', 'AnimationStart', 'AnimationEnd'):
                continue
            s = oracle.read_spec(pointer)
            wanted = A.event_spec(child)
            wanted.pop('stage_logged')
            wanted['stage'] = 0
            fields = {key: s[key] for key in wanted}
            fields['stage'] = 0
            require(fields == wanted, 'event converter differs from genuine parser')
            specs.append(s)
            if elem is fixture:
                anchors.append(s)
    ctx = dict(intervals=[], moves=[b'UpperCut', b'StanceIdle', b''],
               animations=[[b'UpperCut'], [b'StanceIdle'], [b'Parent'], [b'Child']], physics=[0, 0, 0])
    oracle.put_context(ctx)
    states = []
    for m in machines:
        m.reset()
        cp, raw = T.put_context(m, ctx)
        data = m.alloc(4 * (16 + m.ptr))
        m.write(data, b'\xa5' * (4 * (16 + m.ptr)))
        states.append((cp, len(raw), data))
    digest, stats, coverage = hashlib.sha256(), Counter(), set()

    def compare_names():
        got = []
        for m, (cp, _, _) in zip(machines, states):
            got.append([read_list(m, cp + (2 + slot) * m.ptr * 2) for slot in range(4)])
        require(got[0] == got[1] == [oracle.names(k) for k in range(4)], 'prepared names differ')
        return got[0]

    def match(s):
        for parent in (0, 1):
            expected = oracle.match_prepared(s, parent)
            for m, (cp, size, _) in zip(machines, states):
                sp, ep, out = m.alloc(96), m.alloc(32), m.alloc(4)
                m.write(sp, T.put_text(m, s['name']) + T.put_text(m, s['type_name']) +
                        struct.pack('<IIi4B', s['type'], s['player'], 0, s['negate'], 0, 0, 0))
                m.write(ep, T.pack_struct([('P', 0), ('I', s['type']), ('i', 0), ('I', 0)], m.ptr))
                before = m.read(cp, size)
                rc = m.call('sf2_move_event_match_context', 'pppup', sp, ep, cp, parent, out)
                require(rc == 0 and m.read(out, 4) == struct.pack('<I', expected), 'prepared event match differs')
                require(m.read(cp, size) == before, 'matcher modified context')
            stats['matches'] += 1
            stats['true_values'] += expected
            digest.update(struct.pack('<4I', s['type'], s['player'], parent, expected))

    source_names = [m.get('Name').encode() for m in root.find('Moves')]
    for index, name in enumerate(source_names):
        branch, slot = index % 7, index % 4
        model = None if branch == 0 else dict(active=0 if branch < 4 else (1, 2, 255)[branch - 4],
            physics_names=[] if branch == 4 else [name + b'x', b'UpperCut', b'', b'A\0B'],
            move_names=None if branch == 1 else ([] if branch == 2 else [name, b'UpperCut', name]),
            words=[(index * 0x9e3779b9) & 0xffffffff, 0xffffffff - index])
        expected = oracle.prepare(slot, model)
        for m, (cp, size, data) in zip(machines, states):
            mp = 0
            if model is not None:
                # Poison the unselected list to prove it is not read.
                physics = put_list(m, model['physics_names']) if model['active'] else T.pack_struct([('P', 0x5a5a5a50), ('I', 999)], m.ptr)
                move_list = 0x5a5a5a54 if model['active'] else 0
                if not model['active'] and model['move_names'] is not None:
                    raw = put_list(m, model['move_names'])
                    move_list = m.alloc(len(raw))
                    m.write(move_list, raw)
                raw = physics + T.pack_struct([('P', move_list), ('P', BASE + 0x3f8),
                    ('I', model['words'][0]), ('I', model['words'][1]), ('B', model['active']),
                    ('B', 0), ('B', 0), ('B', 0)], m.ptr)
                mp = m.alloc(len(raw))
                m.write(mp, raw)
            np, dp = cp + (2 + slot) * m.ptr * 2, data + slot * (16 + m.ptr)
            before = m.read(cp, size)
            writes = []
            hook = None
            if m.ptr == 4:
                hook = m.arm.uc.hook_add(UC_HOOK_MEM_WRITE,
                    lambda uc, access, address, width, value, _: writes.append((address - dp, width)),
                    begin=dp, end=dp + 19)
            try:
                rc = m.call('sf2_move_context_animation_names', 'ppp', np, dp, mp)
            finally:
                if hook is not None:
                    m.arm.uc.hook_del(hook)
            require(rc == 0, 'preparation refused valid fixture')
            if model is not None:
                require(m.read(mp, len(raw)) == raw, 'borrowed model view modified')
            if m.ptr == 4:
                require(writes == expected['writes'], 'ARM11 metadata store order differs')
            after = m.read(cp, size)
            off = np - cp
            require(before[:off] + before[off + 2 * m.ptr:] == after[:off] + after[off + 2 * m.ptr:], 'other context fields changed')
            actual_data = struct.unpack('<4I', m.read(dp, 16)) + (int.from_bytes(m.read(dp + 16, m.ptr), 'little'),)
            # The NULL path preserves native pointer-width poison.
            want = expected['data']
            if want[4] == 0xa5a5a5a5:
                want = want[:4] + (int.from_bytes(b'\xa5' * m.ptr, 'little'),)
            require(actual_data == want, 'data fields differ')
        names = compare_names()
        coverage.add(f'{branch}=slot{slot}')
        stats['prepare_steps'] += 1
        stats['metadata_stores'] += len(expected['writes'])
        for texts in names:
            digest.update(struct.pack('<I', len(texts)))
            for text in texts:
                digest.update(struct.pack('<I', len(text)) + text)
        digest.update(struct.pack('<5I', *expected['data']))
        match(specs[index % len(specs)])
        for k in range(6):
            match(anchors[(index * 6 + k) % len(anchors)])
    for s in specs:
        match(s)
    for m, (cp, size, data) in zip(machines, states):
        require(m.call('sf2_move_context_animation_names', 'ppp', 0, 0, 0) == 0, 'NULL model path dereferences outputs')
        bad_text = m.alloc(m.ptr * 2)
        m.write(bad_text, T.pack_struct([('P', 0), ('I', 1)], m.ptr))
        for bad_items in (0, bad_text):
            raw = T.pack_struct([('P', bad_items), ('I', 1)], m.ptr)
            raw += T.pack_struct([('P', 0x5a5a5a54), ('P', 0), ('I', 7), ('I', 9),
                                 ('B', 1), ('B', 0), ('B', 0), ('B', 0)], m.ptr)
            mp = m.alloc(len(raw))
            m.write(mp, raw)
            before = m.read(cp, size), m.read(data, 16 + m.ptr)
            require(m.call('sf2_move_context_animation_names', 'ppp', cp + m.ptr * 4, data, mp) == 2,
                    'malformed selected list accepted')
            require(before == (m.read(cp, size), m.read(data, 16 + m.ptr)), 'refusal wrote destination')
    stats['invalid_selected_refused'] = 2
    stats['specs'] = len(specs)
    stats['fixture_specs'] = len(anchors)
    require(len(coverage) == 28, 'missing branch/slot combinations')
    require(all(oracle.prepare_hits.values()), f'missing ARM boundaries {oracle.prepare_hits}')
    require(moves_sha == sha256(moves.read_bytes()), 'source changed')
    test = temp_path('test-move-context-animation' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
        list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_context_animation.c'), '-lm', '-o', str(test)], check=True)
    subprocess.run([str(test)], check=True)
    paths = ['engine/include/sf2/move_context.h', 'engine/src/move_context.c', 'engine/tests/test_move_context_animation.c',
        'tools/sf2_move_context_animation_oracle.py', 'tools/verify-move-context-animation.py',
        'tools/sf2_move_event_animation_oracle.py', 'tools/sf2_move_event_oracle.py', 'tools/sf2_move_transition_oracle.py',
        'tools/sf2_move_event_assets.py', 'tools/verify-move-transition.py', 'engine/src/move_event.c']
    armhash = sha256(arm.read_bytes())
    report = dict(status='pass', hard_float=args.hard_float, arm_float_abi='hardfp' if args.hard_float else 'softfp',
        arm_elf_sha256=armhash, armv6k_elf_sha256=armhash, statistics=dict(sorted(stats.items())), coverage=sorted(coverage),
        arm_boundaries_verified=len(BOUNDARIES), original_arm_boundaries={k:hex(v) for k,v in BOUNDARIES.items()},
        original_arm_hit_counts=oracle.prepare_hits, portable_arm32_layouts=dict(model=28,data=20,text_list=8,context=124),
        original_functions_stubbed=False, result_sha256=digest.hexdigest(), native_sanitizers='ASan + UBSan passed',
        source_files_unchanged=True, source_sha256=moves_sha, implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in paths},
        limitations=['ModelObject/physics/ModelAnimation/Move fields and source names are typed fixtures; no full lifecycle or name parser',
            'Only 0x4a485020 is executed, not 0x4a4853d0, 0x4a486d88 or candidate producer 0x4a4884f0',
            'C borrows immutable names and the opaque field reference; original C++ copies strings. Allocator adapter does not prove ownership or 3DS budgets',
            'The downstream event specs are genuine; other ModelConditions fields and event model parent remain fixtures; FPSCR=0'])
    (output / (args.report_name or 'move-context-animation' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print(f'PASS: {dict(stats)}, digest={digest.hexdigest()}', flush=True)


if __name__ == '__main__':
    main()
