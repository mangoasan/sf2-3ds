#!/usr/bin/env python3
"""Move event matcher 0x4a488368 (the event test of the candidate producer
0x4a4884f0) and the Move <Events> parser 0x4a47a2ac against the genuine SF2
1.9.38 ARM code.

Every <Events> element of the expanded moves.xml and the fixtures is parsed
by the genuine parser; the converter tools/sf2_move_event_assets.py must give
the same spec fields (type, Name, Type, Not, Player, RoundStageStart stage
0x4a4c562c(Name) with its log). Each spec is then matched by the genuine
0x4a488368 against events of every type (RoundStage payloads, live intervals
with matching / differing names and types) and compared with
sf2_move_event_match on native C and the ARM11 build; specs of the
still-unported matchers (KeyReleased, AnimationStart/End, Hit, Strike,
ModExpires) must be refused for an event of their own type before any write.
Not the candidate producer, not the selector, not a fight.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import struct
import subprocess
import ctypes as C
import xml.etree.ElementTree as ET
from collections import Counter

from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
from sf2_move_event_oracle import OriginalMoveEvents, EVENT_BOUNDARIES, UNPORTED_TYPES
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
    '<Events><RoundStageStart Name="StartStance"/><RoundStageStart Name="Fight" Not="1"/>'
    '<RoundStageStart Name="EndStance" Player="Enemy"/><RoundStageStart Name="TryOn" Not="true"/>'
    '<RoundStageStart Name="PeacefulStart"/><RoundStageStart Name="ShopPurchase"/><RoundStageStart Name="Foo"/><RoundStageStart Stage="Fight"/><RoundStageStart/>'
    '<RoundStageStart Name="fight"/></Events>',
    '<Events><IntervalEnd Name="Uninterrupt" Not="1"/><IntervalEnd Type="Attack"/>'
    '<IntervalEnd Type="Block" Name="Guard"/><IntervalEnd Type="Invulnerable" Name="Uninterrupt"/>'
    '<IntervalEnd Type="attack"/><IntervalEnd Type="Attacks"/><IntervalEnd Type="Foo" Name="X"/><IntervalEnd/>'
    '<IntervalEnd Type="Invulnerable" Not="yes"/><IntervalEnd Name="Uninterrupt" Player="Enemy"/></Events>',
    '<Events><KeyPressed Not="1"/><EveryFrame Not="true"/><Birth Player="Both"/><KeyPressed Not="yes"/>'
    '<Birth Not="0"/><KeyPressed Player="Null"/><EveryFrame Player="Child"/><Birth Player="Parent"/></Events>',
    '<Events><AnimationEnd Name="Idle"/><Hit Name="High"/><Strike/><KeyReleased/>'
    '<AnimationStart Name="X" Player="Enemy"/><ModExpires Name="M"/></Events>',
    '<Events/>',
]
STAGE_PAYLOADS = (0, 1, 2, 3, 7, -1, 0x7fffffff, -0x80000000)
INTERVAL_TYPES = (0, 4, 5, 6, 7, 0xffffffff)


def intervals_for(spec):
    name = spec['name']
    out = [(name, t) for t in INTERVAL_TYPES]
    out += [(name + b'x', 4), (name[:-1], 5), (b'', 6), (name.swapcase(), 4), (b'Other', 5), (b'Uninterrupt', 4)]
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
    lib_path = temp_path('libsf2-move-event-native' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    arm_path = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float
                                         else 'armv6k/sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(lib), T.ArmMachine(arm_path)]
    require('sf2_move_event_match' in machines[1].arm.symbols, 'ARM11 ELF lacks the event matcher')

    moves_path = INPUT / 'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves_path.read_bytes())
    root, _ = preprocess(ET.parse(moves_path).getroot())
    corpus = [(m.get('Name'), m.find('Events')) for m in root.find('Moves') if m.find('Events') is not None]
    items = corpus + [(f'fixture{i}', ET.fromstring(x)) for i, x in enumerate(FIXTURES)]

    oracle = OriginalMoveEvents()
    parsed = oracle.parse_events([e for _, e in items])
    digest = hashlib.sha256()
    stats = Counter()
    coverage = set()
    types = Counter()

    def put_spec(m, s):
        address = m.alloc(64)
        m.write(address, T.put_text(m, s['name']) +
                T.put_text(m, s['type_name']) +
                T.pack_struct([('I', s['type']), ('I', s['player']), ('i', s['stage']), ('B', s['negate']),
                               ('B', 0), ('B', 0), ('B', 0)], 4))
        return address

    def put_event(m, ev):
        interval = 0
        if 'interval' in ev:
            name, kind = ev['interval']
            interval = m.alloc(32)
            m.write(interval, T.put_text(m, name) + T.pack_struct([('I', kind)], 4))
        address = m.alloc(32)
        m.write(address, T.pack_struct([('P', interval), ('I', ev['type']), ('i', ev.get('stage', 0)),
                                        ('B', ev.get('chained', 0)), ('B', 0), ('B', 0), ('B', 0)], m.ptr))
        return address

    def c_match(spec, ev):
        got = []
        for m in machines:
            m.reset()
            sp, ep = put_spec(m, spec), put_event(m, ev)
            out = m.alloc(4)
            m.write(out, b'\xee' * 4)
            rc = m.call('sf2_move_event_match', 'ppp', sp, ep, out)
            got.append((rc, struct.unpack('<I', m.read(out, 4))[0]))
        require(got[0] == got[1], f'native {got[0]} != ARM11 {got[1]}')
        return got[0]

    def clean(s):
        return dict(type=s['type'], name=s['name'], type_name=s['type_name'], negate=s['negate'],
                    player=s['player'], stage=s['stage'] if s['type'] == 1 else 0)

    for index, ((label, element), (pointers, diagnostics)) in enumerate(zip(items, parsed)):
        require(len(pointers) == len(list(element)), f'{label}: spec count {len(pointers)}')
        expected_logs = 0
        for child, pointer in zip(element, pointers):
            genuine = oracle.read_spec(pointer)
            want = A.event_spec(child)
            expected_logs += want.pop('stage_logged')
            spec = clean(genuine)
            require(spec == want, f'{label}: converter differs for {child.tag}\n{spec}\n{want}')
            spec['address'] = pointer
            types[spec['type']] += 1
            stats['specs'] += 1
            events = [dict(type=t, stage=spec['stage'], chained=t & 1) for t in range(0, 17)]
            if spec['type'] == 1:
                events += [dict(type=1, stage=s, chained=s & 1) for s in (spec['stage'] + 1,) + STAGE_PAYLOADS]
            if spec['type'] == 12:
                events = [e for e in events if e['type'] != 12]
                events += [dict(type=12, interval=iv, chained=k & 1) for k, iv in enumerate(intervals_for(spec))]
                events += [dict(type=11, interval=iv) for iv in intervals_for(spec)[:2]]
            for ev in events:
                if ev['type'] == spec['type'] and spec['type'] in UNPORTED_TYPES:
                    rc, value = c_match(spec, ev)
                    require(rc == UNSUPPORTED and value == 0xeeeeeeee, f'{label}: unported type {spec["type"]} rc {rc}')
                    stats['unported_refused'] += 1
                    continue
                want_value = oracle.match_event(spec, ev)
                rc, value = c_match(spec, ev)
                require(rc == 0 and value == want_value,
                        f'{label}: {spec} / {ev}: C {rc} {value} != original {want_value}')
                stats['matches'] += 1
                stats['true_values'] += want_value
                same = ev['type'] == spec['type']
                stats['same_type'] += same
                coverage.add((spec['type'] if same else 'other', want_value, spec['negate']))
                digest.update(struct.pack('<5I', index, pointers.index(pointer), ev['type'],
                                          ev.get('stage', 0) & 0xffffffff, want_value))
                if 'interval' in ev:
                    digest.update(ev['interval'][0] + struct.pack('<I', ev['interval'][1]))
            if spec['type'] == 12:
                # IntervalStart shares the branch (jump table 11 and 12 -> 0x4a488404); its own spec cannot be
                # parsed by the oracle, so a copy of this genuine spec with +8 = 11 is matched.
                clone = 0x32002000
                oracle.uc.mem_write(clone, bytes(oracle.uc.mem_read(pointer, 0x40)))
                oracle.uc.mem_write(clone + 8, struct.pack('<I', 11))
                twin = dict(spec, type=11, address=clone)
                for k, iv in enumerate(intervals_for(spec)):
                    ev = dict(type=11, interval=iv)
                    want_value = oracle.match_event(twin, ev)
                    rc, value = c_match(twin, ev)
                    require(rc == 0 and value == want_value, f'{label}: IntervalStart twin {iv}: {rc} {value}')
                    stats['interval_start_twin'] += 1
                    coverage.add((11, want_value, spec['negate']))
                    digest.update(struct.pack('<3I', index, k, want_value))
        require(diagnostics.count('stage_unknown') == expected_logs and len(diagnostics) == expected_logs,
                f'{label}: parse logs {diagnostics} != {expected_logs} unknown stages')
        stats['stage_logs'] += expected_logs
        stats['event_lists'] += 1
        if (index + 1) % 200 == 0:
            print(f'  {index + 1}/{len(items)} Events lists', flush=True)

    missing = [k for k, v in oracle.event_hits.items() if v == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')
    for item in ((1, 0, 0), (1, 1, 0), (1, 0, 1), (1, 1, 1), (2, 1, 0), (2, 0, 1), (13, 1, 0), (14, 1, 0),
                 (12, 0, 0), (12, 1, 0), (12, 0, 1), (12, 1, 1), (11, 0, 0), (11, 1, 0), ('other', 0, 0)):
        require(item in coverage, f'coverage missing {item}; have {sorted(map(str, coverage))}')

    test_bin = temp_path('test-move-event' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_event.c'), '-lm',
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
        'spec_types': {str(k): v for k, v in sorted(types.items())},
        'coverage': sorted('='.join(map(str, item)) for item in coverage),
        'arm_boundaries_verified': len(EVENT_BOUNDARIES),
        'original_arm_boundaries': {k: hex(v) for k, v in EVENT_BOUNDARIES.items()},
        'original_arm_hit_counts': oracle.event_hits,
        'portable_arm32_layouts': {'event_spec': 32, 'event': 16},
        'original_functions_stubbed': False,
        'result_sha256': digest.hexdigest(),
        'native_sanitizers': 'ASan + UBSan passed',
        'source_files_unchanged': True,
        'source_sha256': moves_sha,
        'implementation_sha256': {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [ROOT / 'engine/include/sf2/move_event.h', ROOT / 'engine/src/move_event.c',
                      ROOT / 'engine/tests/test_move_event.c', ROOT / 'tools/sf2_move_event_oracle.py',
                      ROOT / 'tools/sf2_move_event_assets.py', ROOT / 'tools/verify-move-event.py',
                      ROOT / 'tools/sf2_move_transition_oracle.py']
        },
        'limitations': [
            'The event object (+8 payload, +0xc chained byte, +0x10 type) and the live interval (+0xc..+0x10 '
            'name, +0x18 type) are typed fixtures; the manager and ctx arguments of 0x4a488368 are poison values '
            'that the supported paths never read',
            'KeyReleased / AnimationStart / AnimationEnd (0x4a487fcc -> 0x4a484ab0), Hit / Strike (0x4a48449c) '
            'and ModExpires (0x4a484604) of the same type as the event are refused by C and not run',
            'IntervalStart specs cannot be parsed by the oracle (the post-parse static guard 0x4a79343c is not '
            'run); type 11 is checked on a copy of each genuine IntervalEnd spec with +8 = 11',
            'The converter covers the tags, Player strings and attributes of the corpus and the fixtures only',
            'FPSCR is 0; the bounded arena is reset after every call',
        ],
    }
    report_path = output / (args.report_name or f'move-event{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {stats['event_lists']} Events lists, {stats['specs']} specs, {stats['matches']} matches "
          f"({stats['same_type']} same type), {stats['unported_refused']} unported refusals, "
          f"{stats['stage_logs']} stage logs, digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
