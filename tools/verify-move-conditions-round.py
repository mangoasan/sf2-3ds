#!/usr/bin/env python3
"""Move Conditions RoundResult (0x4a463a78) and Bullets (0x4a459248) against the
genuine SF2 1.9.38 ARM code, on the <Conditions> of every Move.

The <Conditions> of every Move of the expanded moves.xml (and XML fixtures)
are parsed by the genuine parser (0x4a47a3e4 / factory 0x4a465374 through a
wrapper <Transition> of 0x4a47a7e0). Every top-level condition whose tree
holds only ported kinds must equal the offline converter. Conditions and
whole lists that contain RoundResult or Bullets are evaluated through the
genuine vtable +8 / 0x4a47ffe0 on typed ModelConditions contexts (+0x80,
bytes +0xb8 / +0xb9, counts +0xfc / +0x100, plus the earlier fields) and
compared with
sf2_move_condition_eval / sf2_move_conditions_eval on native C and the ARM11
build; lists with RoundResult or Bullets and still unported kinds must be refused by
C before any write. Two more Move-Condition kinds, not the selector or a
fight.
"""
import argparse
import copy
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
import sf2_move_transition_assets as A
from sf2_move_conditions_round_oracle import OriginalMoveConditionsRound, ROUND_BOUNDARIES


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MC = _load('verify_move_conditions', 'tools/verify-move-conditions.py')
T = MC.T
require = T.require
UNSUPPORTED = MC.UNSUPPORTED
NEW_KINDS = (0xc, 0xe)
LATER_KINDS = (7, 0xb)   # Health / PhysicsFrameNumber, ported after this verifier
FIXTURES = [
    '<Conditions><RoundResult Name="Victory"/><RoundResult Name="Defeat"/><RoundResult/><RoundResult Name="Draw"/>'
    '<RoundResult Name="Victory" Type="Timeout"/><RoundResult Name="Defeat" Type="Ringout"/>'
    '<RoundResult Type="Timeout" Not="1"/><RoundResult Name="Victory" Not="1"/><RoundResult Name="Defeat" Not="1"/>'
    '<RoundResult Name="Victor"/><RoundResult Type="Ringout" Not="1"/></Conditions>',
    '<Conditions><Bullets Type="MagicBullet" Min="1"/><Bullets Type="RaidChargeBullet" Min="1" Max="3"/>'
    '<Bullets Type="MagicBullet"/><Bullets Type="MagicBullet" Max="-1"/><Bullets Type="RaidChargeBullet" Not="1"/>'
    '<Bullets Type="MagicBullet" Min="-5" Max="5" Not="1"/></Conditions>',
    '<Conditions><Operator Type="Or"><RoundResult Name="Victory"/><Bullets Type="MagicBullet" Min="2"/></Operator>'
    '<Operator><RoundResult Name="Defeat" Not="1"/><Name Value="Shadow"/><Player Number="1"/></Operator></Conditions>',
]
ROUND_END = (0, 1, 2, 3, 4, 5, 6, -1)
OVER = (0, 1, 2)
WON = (0, 1, 3)


def bullets_for(conditions, rng):
    edges = {0, 1, -1, 2000000000}
    for c in A.walk(conditions):
        if c['kind'] == 0xe:
            edges |= {c['range_min'] - 1, c['range_min'], c['range_max'], c['range_max'] + 1}
    edges = sorted(e for e in edges if -0x80000000 <= e <= 0x7fffffff)
    return [(rng.choice(edges), rng.choice(edges)) for _ in range(9)] + [(e, e) for e in edges]


PLAYER_ONE = (0, 1, 2, 0xff)


def names_for(conditions, rng):
    names = sorted({c['name'] for c in A.walk(conditions) if c['kind'] == 0x11} | {b'Shadow'})
    out = [b''] + names
    for n in names:
        out += [n[:-1] if n else b'x', n + b'x', n.lower() if n != n.lower() else n.upper()]
    rng.shuffle(out)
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
    lib_path = temp_path('libsf2-move-conditions-round-native' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    arm_path = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float
                                         else 'armv6k/sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(lib), T.ArmMachine(arm_path)]

    moves_path = INPUT / 'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves_path.read_bytes())
    root, _ = preprocess(ET.parse(moves_path).getroot())
    corpus = [(m.get('Name'), m.find('Conditions')) for m in root.find('Moves') if m.find('Conditions') is not None]
    fixtures = [(f'fixture{i}', ET.fromstring(x)) for i, x in enumerate(FIXTURES)]
    items = corpus + fixtures

    def wrap(element):
        out = ET.Element('Transitions')
        record = ET.SubElement(out, 'Transition', FrameShift='0')
        record.append(copy.deepcopy(element))
        return out

    oracle = OriginalMoveConditionsRound()
    parsed = oracle.parse_conditions([wrap(e) for _, e in items])
    digest = hashlib.sha256()
    rng = random.Random(167)
    stats = dict(source_condition_lists=len(corpus), fixture_lists=len(fixtures), top_level_conditions=0,
                 ported_top_level=0, round_result=0, bullets=0, condition_evaluations=0, list_evaluations=0,
                 unsupported_lists_refused=0, true_values=0, predicate_calls=0, wrong_type_logs=0)
    coverage = set()
    kinds = Counter()

    def c_eval(m, kind, *a):
        res = m.alloc(16)
        m.write(res, b'\xee' * 12)
        if kind == 'one':
            rc = m.call('sf2_move_condition_eval', 'ppp', *a, res)
        else:
            rc = m.call('sf2_move_conditions_eval', 'pupp', *a, res)
        return rc, struct.unpack('<3I', m.read(res, 12))

    for index, ((label, element), (pointers, _log)) in enumerate(zip(items, parsed)):
        require(len(pointers) == 1, f'{label}: wrapper records')
        record = oracle.read_record(pointers[0])
        conditions = record['conditions']
        require(len(conditions) == len(list(element)), f'{label}: condition count')
        ported = []
        for child, cond in zip(element, conditions):
            stats['top_level_conditions'] += 1
            try:
                want = A.condition(child)
            except A.Unsupported:
                want = None
            if want is not None and any(k['kind'] in LATER_KINDS for k in A.walk([want])):
                want = None
            if MC.supported(cond):
                require(want is not None and T.strip(cond) == want,
                        f'{label}: converter differs\n{T.strip(cond)}\n{want}')
                ported.append(cond)
                stats['ported_top_level'] += 1
                for c in A.walk([cond]):
                    kinds[c['kind']] += 1
                    stats['round_result'] += c['kind'] == 0xc
                    stats['bullets'] += c['kind'] == 0xe
            else:
                require(want is None, f'{label}: converter accepts an unported tree {child.tag}')
        interesting = [c for c in ported if any(k['kind'] in NEW_KINDS for k in A.walk([c]))]
        all_supported = all(MC.supported(c) for c in conditions)
        if not interesting:
            continue
        if not all_supported:
            for m in machines:
                m.reset()
                bad = [copy.deepcopy(c) if MC.supported(c) else dict(kind=(2 if MC.unported_kind(c) in LATER_KINDS else MC.unported_kind(c)), negate=0, player=1,
                                                                    type=0, name=b'', has_name=0, no_animation=0,
                                                                    physics=0, children=[]) for c in conditions]
                array, count = T.put_list(m, bad)
                cx, _ = T.put_context(m, dict(intervals=[], moves=[], animations=[[], [], [], []],
                                              physics=[0, 0, 0], keys=[[], [], [], 0]))
                rc, _ = c_eval(m, 'list', array, count, cx)
                require(rc == UNSUPPORTED, f'{label}/{m.name}: unported list rc {rc}')
            stats['unsupported_lists_refused'] += 1
        base_contexts = T.contexts_for(ported, rng, 4)
        mods = MC.mods_for(ported, rng)
        keyinfos = MC.keys_for(ported, rng)
        names = names_for(ported, rng)
        counts = bullets_for(ported, rng)
        contexts = []
        for i, ctx in enumerate(base_contexts):
            for j in range(4):
                c = dict(ctx)
                k = index + i * 4 + j
                c['round_stage'] = MC.STAGES[k % len(MC.STAGES)]
                c['mods'] = mods[(index + i + j) % len(mods)]
                c['keys'] = keyinfos[k % len(keyinfos)]
                c['direction'] = MC.DIRECTIONS[(index + i + 2 * j) % len(MC.DIRECTIONS)]
                c['keys_orientation'] = (0, 0, 1, 2)[(index + j) % 4]
                c['keys_check'] = (1, 1, 0, 0x80)[(index + i) % 4]
                c['model_name'] = names[k % len(names)]
                c['player_one'] = PLAYER_ONE[(index + i + j) % len(PLAYER_ONE)]
                c['round_end'] = ROUND_END[(index + 3 * i + j) % len(ROUND_END)]
                c['round_over'] = OVER[(index + i + 2 * j) % len(OVER)]
                c['round_won'] = WON[(index + 2 * i + j) % len(WON)]
                c['bullets'] = counts[k % len(counts)]
                contexts.append(c)
        for m in machines:
            m.reset()
        placed_conditions = []
        for m in machines:
            ptrs = {}

            def place(c):
                ptrs[c['address']] = T.put_condition(m, c)
                for k in c['children']:
                    place(k)
            for c in interesting:
                place(c)
            lists = T.put_list(m, conditions) if all_supported else None
            placed_conditions.append((ptrs, lists))
        flat = [c for top in interesting for c in A.walk([top])]
        for ci, ctx in enumerate(contexts):
            oracle.put_context(ctx)
            placed = [T.put_context(m, ctx) for m in machines]
            for c in flat:
                want = oracle.eval_condition(c)
                for m, (ptrs, _), (cx, craw) in zip(machines, placed_conditions, placed):
                    rc, got = c_eval(m, 'one', ptrs[c['address']], cx)
                    require(rc == 0 and got == (want['value'], want['predicates'], want['diagnostics']),
                            f"{label}/ctx{ci}/{m.name}: {T.strip(c)} -> {rc} {got} != {want}")
                    require(m.read(cx, len(craw)) == craw, f'{label}/{m.name}: context mutated')
                stats['condition_evaluations'] += 1
                stats['true_values'] += want['value']
                stats['predicate_calls'] += want['predicates']
                stats['wrong_type_logs'] += want['diagnostics']
                coverage.add(('value', c['kind'], want['value']))
                if c['kind'] == 0xc:
                    coverage.add(('round', c['type'], c['round_type'], int(bool(ctx['round_over'])),
                                  int(bool(ctx['round_won'])), int(2 <= ctx['round_end'] <= 5), c['negate'],
                                  want['value']))
                if c['kind'] == 0xe:
                    count = ctx['bullets'][c['type']]
                    side = 'below' if count < c['range_min'] else 'above' if count > c['range_max'] else 'inside'
                    coverage.add(('bullets', c['type'], side, c['negate'], want['value']))
                digest.update(struct.pack('<4I', index, ci, want['value'], want['predicates']))
            if all_supported:
                want = oracle.eval_record(record)
                for m, (_, lists), (cx, _) in zip(machines, placed_conditions, placed):
                    rc, got = c_eval(m, 'list', lists[0], lists[1], cx)
                    require(rc == 0 and got == (want['value'], want['predicates'], want['diagnostics']),
                            f"{label}/ctx{ci}/{m.name}: list {rc} {got} != {want}")
                stats['list_evaluations'] += 1
                coverage.add(('list_value', want['value']))
                digest.update(struct.pack('<4I', index, ci, want['value'], want['predicates']) + b'L')
        digest.update(json.dumps([label, T.strip(interesting)], default=lambda b: b.hex()).encode())
        if (index + 1) % 200 == 0:
            print(f'  {index + 1}/{len(items)} Conditions lists', flush=True)

    missing = [k for k, v in oracle.round_hits.items() if v == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')
    for item in (('value', 0xc, 0), ('value', 0xc, 1), ('value', 0xe, 0), ('value', 0xe, 1), ('list_value', 0),
                 ('list_value', 1), ('round', 1, 0, 1, 1, 0, 0, 1), ('round', 1, 0, 1, 0, 0, 0, 0),
                 ('round', 2, 0, 1, 0, 0, 0, 1), ('round', 2, 0, 1, 1, 0, 0, 0), ('round', 0, 1, 1, 0, 1, 0, 1),
                 ('round', 0, 1, 1, 0, 0, 0, 0), ('round', 0, 0, 0, 0, 0, 0, 0), ('round', 1, 0, 0, 0, 0, 1, 1),
                 ('round', 0, 1, 1, 0, 0, 1, 2), ('round', 1, 0, 1, 1, 0, 1, 0), ('round', 2, 0, 1, 1, 0, 1, 3),
                 ('round', 0, 2, 1, 1, 1, 1, 2), ('round', 2, 2, 1, 1, 1, 0, 0), ('round', 1, 1, 1, 1, 1, 0, 1),
                 ('round', 1, 1, 1, 1, 0, 0, 0),
                 ('bullets', 0, 'inside', 0, 1), ('bullets', 0, 'below', 0, 0), ('bullets', 1, 'inside', 0, 1),
                 ('bullets', 1, 'below', 0, 0), ('bullets', 0, 'above', 0, 0), ('bullets', 1, 'inside', 1, 0),
                 ('bullets', 1, 'above', 1, 1), ('bullets', 0, 'below', 1, 1)):
        require(item in coverage, f'coverage missing {item}; have '
                + str(sorted(str(c) for c in coverage if c[0] in ('round', 'bullets'))))

    test_bin = temp_path('test-move-conditions-round' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_conditions_round.c'), '-lm',
                                               '-o', str(test_bin)], check=True)
    subprocess.run([str(test_bin)], check=True)

    arm_hash = sha256(arm_path.read_bytes())
    report = {
        'status': 'pass',
        'hard_float': bool(args.hard_float),
        'arm_float_abi': 'hardfp' if args.hard_float else 'softfp',
        'arm_elf_sha256': arm_hash,
        'armv6k_elf_sha256': arm_hash,
        'statistics': stats,
        'condition_kinds': {str(k): v for k, v in sorted(kinds.items())},
        'coverage': sorted('='.join(map(str, item)) for item in coverage),
        'arm_boundaries_verified': len(ROUND_BOUNDARIES),
        'original_arm_boundaries': {k: hex(v) for k, v in ROUND_BOUNDARIES.items()},
        'original_arm_hit_counts': oracle.round_hits,
        'portable_arm32_layouts': {'condition': 64, 'context': 124},
        'original_functions_stubbed': False,
        'result_sha256': digest.hexdigest(),
        'native_sanitizers': 'ASan + UBSan passed',
        'source_files_unchanged': True,
        'source_sha256': moves_sha,
        'implementation_sha256': {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [ROOT / 'engine/include/sf2/move_transition.h', ROOT / 'engine/src/move_transition.c',
                      ROOT / 'engine/tests/test_move_conditions_round.c',
                      ROOT / 'tools/sf2_move_conditions_round_oracle.py',
                      ROOT / 'tools/sf2_move_conditions_name_oracle.py', ROOT / 'tools/sf2_move_conditions_oracle.py',
                      ROOT / 'tools/sf2_move_transition_oracle.py', ROOT / 'tools/sf2_move_transition_assets.py',
                      ROOT / 'tools/verify-move-conditions-round.py', ROOT / 'tools/verify-move-conditions-name.py',
                      ROOT / 'tools/verify-move-conditions.py',
                      ROOT / 'tools/verify-move-transition.py']
        },
        'limitations': [
            'ModelConditions context (+0x80, +0xb8 / +0xb9, +0xfc / +0x100 and the fields of the earlier kinds) is a '
            'typed fixture; its producer (round state, bullet counters) is not ported',
            'Bullets Min is taken as parsed: the ctor zeroes it when byte 0x4a90ca34 is set; that byte is bss (0) at '
            'parse time and is asserted 0; unknown Bullets types are refused by the converter and C',
            'Move <Conditions> are parsed through a wrapper <Transition> by the genuine 0x4a47a7e0 / 0x4a47a3e4 / '
            'factory; the MoveInfo parser that stores them at +0x10 / +0x1c is not run',
            'Only lists that contain RoundResult or Bullets are evaluated here (earlier kinds: move-transition, '
            'move-conditions, move-conditions-name); lists with Distance, events and other kinds are refused by C',
            'FPSCR is 0; the bounded arena is reset after every predicate call',
        ],
    }
    report_path = output / (args.report_name or f'move-conditions-round{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {stats['source_condition_lists']} source lists, {stats['ported_top_level']}/"
          f"{stats['top_level_conditions']} ported top-level conditions, {stats['round_result']} RoundResult, "
          f"{stats['bullets']} Bullets, {stats['condition_evaluations']} predicate and "
          f"{stats['list_evaluations']} list evaluations, {stats['unsupported_lists_refused']} refused lists, "
          f"digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
