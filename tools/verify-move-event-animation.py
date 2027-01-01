#!/usr/bin/env python3
"""Animation branch of the Move event matcher (0x4a488368 -> 0x4a487fcc ->
0x4a484ab0: KeyReleased, AnimationStart, AnimationEnd) against the genuine
SF2 1.9.38 ARM code.

The KeyReleased / AnimationStart / AnimationEnd specs of every <Events> of the
expanded moves.xml and of fixtures are parsed by the genuine 0x4a47a2ac and
checked against the converter; each is matched by the genuine 0x4a488368 on
typed ModelConditions contexts (Move names +0x14, animation names +0x20 /
+0x2c / +0x38 / +0x44) with and without a parent of the event's ModelObject,
and compared with sf2_move_event_match_context on native C and the ARM11
build. sf2_move_event_match (checkpointed in move-event) still refuses these
types. Not the candidate producer, not a fight.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import random
import struct
import subprocess
import ctypes as C
import xml.etree.ElementTree as ET
from collections import Counter

from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
from sf2_move_event_animation_oracle import OriginalMoveEventAnimation, ANIMATION_BOUNDARIES, ANIMATION_TYPES
import sf2_move_event_assets as A


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


T = _load('verify_move_transition', 'tools/verify-move-transition.py')
require = T.require
UNSUPPORTED = 6
FIXTURES = [
    '<Events><AnimationEnd Name="Idle"/><AnimationEnd Name="$Move"/><AnimationEnd Name="$Move" Not="1"/>'
    '<AnimationEnd/><AnimationEnd Name="Idle" Not="1"/><AnimationEnd Name="$move"/><AnimationEnd Name="$Mov"/></Events>',
    '<Events><AnimationStart Name="Walk" Player="Enemy"/><AnimationStart Name="Walk" Player="Enemy" Not="1"/>'
    '<AnimationStart Name="Hit" Player="Parent"/><AnimationStart Name="Hit" Player="Child"/>'
    '<AnimationStart Name="Idle" Player="Both"/><AnimationStart Name="Idle" Player="Null"/>'
    '<AnimationStart Name="Idle" Player="Null" Not="1"/><AnimationStart Player="Enemy"/></Events>',
    '<Events><KeyReleased Name="Idle"/><KeyReleased/><KeyReleased Name="$Move" Player="Enemy"/>'
    '<AnimationEnd Name="$Move" Player="Null"/><AnimationEnd Name="$Move" Player="Child" Not="yes"/></Events>',
]


def contexts_for(name, rng, count):
    pool = [name, name + b'x', name[:-1] or b'Z', b'Idle', b'', name.swapcase(), b'Walk', b'Hit', b'$Move']
    out = []
    for k in range(count):
        anims = [[rng.choice(pool) for _ in range(rng.choice((0, 1, 1, 2, 3)))] for _ in range(4)]
        if k % 3 == 0:
            slot = rng.randrange(4)
            anims[slot].insert(rng.randrange(len(anims[slot]) + 1), name)
        moves = [rng.choice(pool) for _ in range(rng.choice((0, 1, 2, 3)))]
        if k % 4 == 1 and any(anims):
            first = next(a[0] for a in anims if a)
            moves.insert(rng.randrange(len(moves) + 1), first)
        out.append(dict(intervals=[], moves=moves, animations=anims, physics=[0, 0, 0]))
    out.append(dict(intervals=[], moves=[], animations=[[], [], [], []], physics=[0, 0, 0]))
    out.append(dict(intervals=[], moves=[b''], animations=[[], [], [], []], physics=[0, 0, 0]))
    out.append(dict(intervals=[], moves=[name], animations=[[name]] * 4, physics=[0, 0, 0]))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    parser.add_argument('--arm-elf', type=lambda p: ROOT / p)
    parser.add_argument('--report-name')
    args = parser.parse_args()
    output = ROOT / 'build/recovery'
    output.mkdir(parents=True, exist_ok=True)
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    suffix = '-hardfp' if args.hard_float else ''
    lib_path = temp_path('libsf2-move-event-animation-native' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    arm_path = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float
                                         else 'armv6k/sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(lib), T.ArmMachine(arm_path)]
    require('sf2_move_event_match_context' in machines[1].arm.symbols, 'ARM11 ELF lacks the context matcher')

    moves_path = INPUT / 'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves_path.read_bytes())
    root, _ = preprocess(ET.parse(moves_path).getroot())
    corpus = [(m.get('Name'), m.find('Events')) for m in root.find('Moves') if m.find('Events') is not None]
    items = corpus + [(f'fixture{i}', ET.fromstring(x)) for i, x in enumerate(FIXTURES)]

    oracle = OriginalMoveEventAnimation()
    parsed = oracle.parse_events([e for _, e in items])
    digest = hashlib.sha256()
    rng = random.Random(0x4a487fcc)
    stats = Counter()
    coverage = set()
    players = Counter()

    def put_spec(m, s):
        address = m.alloc(64)
        m.write(address, T.put_text(m, s['name']) + T.put_text(m, s['type_name']) +
                T.pack_struct([('I', s['type']), ('I', s['player']), ('i', 0), ('B', s['negate']),
                               ('B', 0), ('B', 0), ('B', 0)], 4))
        return address

    def put_event(m, event_type):
        address = m.alloc(32)
        m.write(address, T.pack_struct([('P', 0), ('I', event_type), ('i', 0), ('B', 0), ('B', 0), ('B', 0),
                                        ('B', 0)], m.ptr))
        return address

    def c_match(spec, event_type, ctx, parent, old=False):
        got = []
        for m in machines:
            m.reset()
            sp, ep = put_spec(m, spec), put_event(m, event_type)
            cx, craw = T.put_context(m, ctx)
            out = m.alloc(4)
            m.write(out, b'\xee' * 4)
            if old:
                rc = m.call('sf2_move_event_match', 'ppp', sp, ep, out)
            else:
                rc = m.call('sf2_move_event_match_context', 'pppup', sp, ep, cx, parent, out)
            require(m.read(cx, len(craw)) == craw, f'{m.name}: context modified')
            got.append((rc, struct.unpack('<I', m.read(out, 4))[0]))
        require(got[0] == got[1], f'native {got[0]} != ARM11 {got[1]}')
        return got[0]

    for index, ((label, element), (pointers, diagnostics)) in enumerate(zip(items, parsed)):
        require(len(pointers) == len(list(element)), f'{label}: spec count')
        for position, (child, pointer) in enumerate(zip(element, pointers)):
            genuine = oracle.read_spec(pointer)
            want = A.event_spec(child)
            want.pop('stage_logged')
            spec = dict(type=genuine['type'], name=genuine['name'], type_name=genuine['type_name'],
                        negate=genuine['negate'], player=genuine['player'],
                        stage=genuine['stage'] if genuine['type'] == 1 else 0)
            require(spec == want, f'{label}: converter differs for {child.tag}\n{spec}\n{want}')
            if spec['type'] not in ANIMATION_TYPES:
                continue
            spec['address'] = pointer
            stats['specs'] += 1
            players[spec['player']] += 1
            ctx0 = dict(intervals=[], moves=[], animations=[[], [], [], []], physics=[0, 0, 0])
            rc, value = c_match(spec, spec['type'], ctx0, 0, old=True)
            require(rc == UNSUPPORTED and value == 0xeeeeeeee, f'{label}: checkpointed matcher accepted {spec}')
            for k, ctx in enumerate(contexts_for(spec['name'], rng, 6)):
                for parent in (0, 0x31415926):
                    want_value = oracle.match_animation(spec, spec['type'], ctx, parent)
                    rc, value = c_match(spec, spec['type'], ctx, parent)
                    require(rc == 0 and value == want_value,
                            f'{label}: {spec} ctx {ctx} parent {parent:#x}: C {rc} {value} != original {want_value}')
                    stats['matches'] += 1
                    stats['true_values'] += want_value
                    is_move = spec['name'] == b'$Move'
                    coverage.add((spec['player'], is_move, bool(parent), spec['negate'], want_value))
                    digest.update(struct.pack('<5I', index, position, k, parent, want_value))
            other = (spec['type'] + 1) % 16
            rc, value = c_match(spec, other, ctx0, 0)
            require(rc == 0 and value == 0, f'{label}: type mismatch gave {rc} {value}')
            stats['mismatch_zero'] += 1
        if (index + 1) % 200 == 0:
            print(f'  {index + 1}/{len(items)} Events lists', flush=True)

    missing = [k for k, v in oracle.animation_hits.items() if v == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')
    for item in ((1, False, False, 0, 1), (1, False, False, 0, 0), (1, True, False, 0, 1), (1, True, False, 0, 0),
                 (2, False, False, 0, 1), (2, False, True, 0, 0), (2, False, True, 1, 0), (3, False, False, 0, 1),
                 (4, False, False, 0, 1), (5, False, False, 0, 1), (0, False, False, 1, 1), (1, False, False, 1, 0)):
        require(item in coverage, f'coverage missing {item}; have {sorted(map(str, coverage))}')

    test_bin = temp_path('test-move-event-animation' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_event_animation.c'), '-lm',
                                               '-o', str(test_bin)], check=True)
    subprocess.run([str(test_bin)], check=True)

    arm_hash = sha256(arm_path.read_bytes())
    report = {
        'status': 'pass',
        'hard_float': bool(args.hard_float),
        'arm_float_abi': 'hardfp' if args.hard_float else 'softfp',
        'arm_elf_sha256': arm_hash,
        'armv6k_elf_sha256': arm_hash,
        'statistics': dict(sorted(stats.items())),
        'spec_players': {str(k): v for k, v in sorted(players.items())},
        'coverage': sorted('='.join(map(str, item)) for item in coverage),
        'arm_boundaries_verified': len(ANIMATION_BOUNDARIES),
        'original_arm_boundaries': {k: hex(v) for k, v in ANIMATION_BOUNDARIES.items()},
        'original_arm_hit_counts': oracle.animation_hits,
        'portable_arm32_layouts': {'event_spec': 32, 'event': 16, 'context': 124},
        'original_functions_stubbed': False,
        'result_sha256': digest.hexdigest(),
        'native_sanitizers': 'ASan + UBSan passed',
        'source_files_unchanged': True,
        'source_sha256': moves_sha,
        'implementation_sha256': {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [ROOT / 'engine/include/sf2/move_event.h', ROOT / 'engine/src/move_event.c',
                      ROOT / 'engine/tests/test_move_event_animation.c',
                      ROOT / 'tools/sf2_move_event_animation_oracle.py', ROOT / 'tools/sf2_move_event_oracle.py',
                      ROOT / 'tools/sf2_move_event_assets.py', ROOT / 'tools/verify-move-event-animation.py',
                      ROOT / 'tools/sf2_move_transition_oracle.py']
        },
        'limitations': [
            'The ModelConditions context (Move names +0x14, animation names +0x20..+0x44) and the event '
            '(+0 ModelObject with only +0x620 meaningful, +0x10 type) are typed fixtures; the manager argument is '
            'a poison value never read by this branch',
            'The parent of the event ModelObject is passed as a flag; the ModelObject and its producer are not '
            'ported',
            'Hit / Strike (0x4a48449c) and ModExpires (0x4a484604) remain refused',
            'FPSCR is 0; the bounded arena is reset after every call',
        ],
    }
    report_path = output / (args.report_name or f'move-event-animation{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {stats['specs']} animation specs, {stats['matches']} matches ({stats['true_values']} true), "
          f"digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
