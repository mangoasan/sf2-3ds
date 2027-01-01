#!/usr/bin/env python3
"""Move Conditions RoundStage (0x4a4634fc), ModExists (0x4a461cc0) and Keys
(0x4a45c438) against the genuine SF2 1.9.38 ARM code, on the <Conditions> of
every Move.

The <Conditions> element of every Move of the expanded moves.xml (and XML
fixtures) is parsed by the genuine parser (0x4a47a3e4 / factory 0x4a465374,
routed through a wrapper <Transition> of 0x4a47a7e0). Every top-level
condition whose tree holds only ported kinds (CurrentAnimation,
CurrentInterval, Operator, RoundStage, ModExists, Keys) must equal the
offline converter and is evaluated through its genuine vtable +8 on typed
ModelConditions contexts (round stage +0xa4, mod vectors +0xc8 / +0xd4,
current KeyInfo *(+0x0) with gate byte +0x40, direction +0x84, check +0xa8),
compared with sf2_move_condition_eval; whole lists of ported kinds are
compared through 0x4a47ffe0 with sf2_move_conditions_eval, and lists with
other kinds must be refused by C before any write. Native C and the ARM11
build (softfp or hardfp) are both compared. This verifies three more
Move-Condition kinds, not the remaining kinds, the selector or a fight.
"""
import argparse
import copy
import ctypes as C
import hashlib
import importlib.util
import json
import os
import random
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter

from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
import sf2_move_transition_assets as A
from sf2_move_conditions_oracle import OriginalMoveConditions, CONDITION_BOUNDARIES

ARGUMENT, UNSUPPORTED = 2, 6
_spec = importlib.util.spec_from_file_location('verify_move_transition', ROOT / 'tools/verify-move-transition.py')
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)
require = T.require

FIXTURES = [
    '<Conditions><RoundStage Name="Fight"/><RoundStage Name="StartStance"/><RoundStage Name="EndStance"/>'
    '<RoundStage Name="TryOn"/><RoundStage Name="PeacefulStart"/><RoundStage Name=""/><RoundStage/>'
    '<RoundStage Name="Fight" Not="1"/><RoundStage Name="fight"/><RoundStage Name="Fighter"/></Conditions>',
    '<Conditions><ModExists Name="RockOn"/><ModExists Name="RockOn" Not="1"/><ModExists Player="Enemy" Name="Shield"/>'
    '<ModExists Player="Both" Name="Shield"/><ModExists Player="Parent" Name="RockOn"/><ModExists Name=""/>'
    '<ModExists/><ModExists Name="RockOn" Perk="Rock"/><ModExists Name="RockOn" Perk="Other"/>'
    '<ModExists Player="Both" Name="Concussion" Perk="Steel" Not="y"/><ModExists Player="Null" Name="RockOn"/>'
    '</Conditions>',
    '<Conditions><Operator Type="Or"><RoundStage Name="Fight"/><ModExists Name="RockOn"/></Operator>'
    '<Operator><RoundStage Name="EndStance" Not="1"/><ModExists Player="Enemy" Name="Shield" Not="1"/>'
    '<CurrentAnimation Name="Alpha"/></Operator></Conditions>',
    '<Conditions><Keys><Key Type="Forward" PressType="Tap"/><Key Type="Punch" PressType="Tap"/></Keys>'
    '<Keys Not="1"><Key Type="Back" PressType="Hold"/></Keys><Keys/>'
    '<Keys><Key Type="Kick" PressType="Tap"/><Key Type="Kick" PressType="Tap"/><Key Type="Up-Back" '
    'PressType="Release"/><Key Type="Down" PressType="Hold"/><Key Type="Kick" PressType="Hold"/></Keys>'
    '<Operator Type="Or"><Keys><Key Type="Down-Forward" PressType="Tap"/></Keys><RoundStage Name="Fight"/>'
    '</Operator></Conditions>',
]
KEY_KIND = 4
DIRECTIONS = (-1, 0, 1, 5, -0x80000000, 0x7fffffff)
STAGES = (0, 1, 2, 3, 7, 4, 5, 6, -1, 0x7fffffff)


def supported(c):
    return not c.get('unsupported') and all(supported(k) for k in c['children'])


def unported_kind(c):
    if c.get('unsupported'):
        return c['kind']
    for k in c['children']:
        found = unported_kind(k)
        if found is not None:
            return found
    return None


# Kinds ported after this verifier (verify-move-conditions-name.py covers
# them). Here they stay outside the verified set, so this report's digest and
# statistics are unchanged; refusal checks substitute Distance (still unported).
LATER_KINDS = (6, 0x11, 0xc, 0xe, 7, 0xb)   # Name/Player: -name; RoundResult/Bullets: -round
REFUSAL_SUBSTITUTE = 2


def converted(element):
    try:
        out = A.condition(element)
    except A.Unsupported:
        return None
    return None if any(c['kind'] in LATER_KINDS for c in A.walk([out])) else out


def refusal_kind(kind):
    return REFUSAL_SUBSTITUTE if kind in LATER_KINDS else kind


def mods_for(conditions, rng):
    names = sorted({c['name'] for c in A.walk(conditions) if c['kind'] == 0x14} | {b'RockOn', b'Shield'})
    perks = sorted({c.get('perk', b'') for c in A.walk(conditions) if c['kind'] == 0x14} | {b'', b'Rock'})

    def variant(n):
        return rng.choice((n, n[:-1] if n else b'x', n + b'x'))
    return [([(rng.choice(perks), variant(rng.choice(names))) for _ in range(rng.randrange(4))],
             [(rng.choice(perks), variant(rng.choice(names))) for _ in range(rng.randrange(4))]) for _ in range(3)] + \
        [([], []), ([(p, n) for p in perks for n in names], [(p, n) for p in perks for n in names]),
         ([(b'Rock', n) for n in names], [(b'Steel', n) for n in names]),
         ([(b'', n) for n in names], [(b'Rock', n) for n in names])]


def keys_for(conditions, rng):
    """Current KeyInfo variants built from the Keys conditions of a list."""
    sets = [k for c in A.walk(conditions) if c['kind'] == KEY_KIND for k in c['keys']]
    every = [list(range(1, 19))] * 3
    out = [[[], [], []], every[:], [every[0] * 2, every[1] * 2, every[2] * 2]]
    for direct in sets:
        lists = [list(direct[0]), list(direct[1]), list(direct[2])]
        out.append(lists)
        out.append([row + [rng.randrange(1, 19)] for row in lists])
        trimmed = [row[:] for row in lists]
        filled = [i for i, row in enumerate(trimmed) if row]
        if filled:
            row = trimmed[rng.choice(filled)]
            row.pop(rng.randrange(len(row)))
            out.append(trimmed)
        out.append([rng.sample(row, len(row)) for row in lists])
    for _ in range(3):
        out.append([[rng.randrange(1, 19) for _ in range(rng.randrange(4))] for _ in range(3)])
    return [rows + [rng.randrange(2)] for rows in out]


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
    lib_path = temp_path('libsf2-move-conditions-native' + suffix + '.so')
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

    oracle = OriginalMoveConditions()
    parsed = oracle.parse_conditions([wrap(e) for _, e in items])
    digest = hashlib.sha256()
    rng = random.Random(163)
    stats = dict(source_condition_lists=len(corpus), fixture_lists=len(fixtures), top_level_conditions=0,
                 ported_top_level=0, round_stage=0, mod_exists=0, keys=0, condition_evaluations=0,
                 list_evaluations=0,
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
            want = converted(child)
            if supported(cond):
                require(want is not None and T.strip(cond) == want,
                        f'{label}: converter differs\n{T.strip(cond)}\n{want}')
                ported.append(cond)
                stats['ported_top_level'] += 1
            else:
                require(want is None, f'{label}: converter accepts an unported tree {child.tag}')
            for c in A.walk([cond]) if supported(cond) else []:
                kinds[c['kind']] += 1
                if c['kind'] == 1:
                    stats['round_stage'] += 1
                if c['kind'] == 0x14:
                    stats['mod_exists'] += 1
                if c['kind'] == KEY_KIND:
                    stats['keys'] += 1
        new_kinds = (1, 0x14, KEY_KIND)
        interesting = [c for c in ported if any(k['kind'] in new_kinds for k in A.walk([c]))]
        all_supported = all(supported(c) for c in conditions)
        if not interesting and not (all_supported and any(c['kind'] in new_kinds for c in A.walk(conditions))):
            if not all_supported:
                # C must refuse the full list before any evaluation
                for m in machines:
                    m.reset()
                    bad = [copy.deepcopy(c) if supported(c) else dict(kind=refusal_kind(unported_kind(c)), negate=0, player=1, type=0,
                                                                     name=b'', has_name=0, no_animation=0,
                                                                     physics=0, children=[]) for c in conditions]
                    array, count = T.put_list(m, bad)
                    cx, _ = T.put_context(m, dict(intervals=[], moves=[], animations=[[], [], [], []],
                                                  physics=[0, 0, 0]))
                    rc, _ = c_eval(m, 'list', array, count, cx)
                    require(rc == UNSUPPORTED, f'{label}/{m.name}: unported list rc {rc}')
                stats['unsupported_lists_refused'] += 1
            continue
        base_contexts = T.contexts_for(ported or conditions, rng, 4)
        mods = mods_for(ported, rng)
        keyinfos = keys_for(ported, rng)
        contexts = []
        for i, ctx in enumerate(base_contexts):
            for j in range(3):
                c = dict(ctx)
                c['round_stage'] = STAGES[(index + i * 3 + j) % len(STAGES)]
                c['mods'] = mods[(index + i + j) % len(mods)]
                c['keys'] = keyinfos[(index + i * 3 + j) % len(keyinfos)]
                c['direction'] = DIRECTIONS[(index + i + 2 * j) % len(DIRECTIONS)]
                c['keys_orientation'] = (0, 0, 1, 2)[(index + j) % 4]
                c['keys_check'] = 0 if (i * 3 + j) % 6 == 5 else (1, 1, 0x80)[(index + i) % 3]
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
                if c['kind'] == 1:
                    coverage.add(('stage', ctx['round_stage'] if ctx['round_stage'] in (1, 2, 3, 7) else 'other',
                                  want['value']))
                if c['kind'] == 0x14:
                    coverage.add(('mod_player', c['player'], want['value']))
                    coverage.add(('mod_perk', bool(c.get('perk')), want['value']))
                if c['kind'] == KEY_KIND:
                    branch = 'direct' if ctx['keys_orientation'] or ctx['direction'] >= 1 else 'mirrored'
                    coverage.add(('keys', branch, int(bool(ctx['keys_check'])), c['negate'], want['value']))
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

    missing = [k for k, v in oracle.condition_hits.items() if v == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')
    for item in (('value', 1, 0), ('value', 1, 1), ('value', 0x14, 0), ('value', 0x14, 1), ('list_value', 0),
                 ('list_value', 1), ('stage', 1, 1), ('stage', 2, 1), ('stage', 3, 1), ('stage', 7, 1),
                 ('stage', 'other', 0), ('mod_player', 1, 1), ('mod_player', 2, 1), ('mod_player', 5, 1),
                 ('mod_perk', True, 1), ('mod_perk', True, 0),
                 ('keys', 'direct', 1, 0, 1), ('keys', 'direct', 1, 0, 0), ('keys', 'mirrored', 1, 0, 1),
                 ('keys', 'mirrored', 1, 0, 0), ('keys', 'direct', 0, 0, 1), ('keys', 'mirrored', 0, 0, 1),
                 ('keys', 'direct', 1, 1, 0), ('keys', 'direct', 1, 1, 1), ('keys', 'direct', 0, 1, 0)):
        require(item in coverage, f'coverage missing {item}')

    test_bin = temp_path('test-move-conditions' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_conditions.c'), '-lm',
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
        'arm_boundaries_verified': len(CONDITION_BOUNDARIES),
        'original_arm_boundaries': {k: hex(v) for k, v in CONDITION_BOUNDARIES.items()},
        'original_arm_hit_counts': oracle.condition_hits,
        'portable_arm32_layouts': {'condition': 64, 'context': 124, 'mod': 16, 'mod_list': 8},
        'original_functions_stubbed': False,
        'result_sha256': digest.hexdigest(),
        'native_sanitizers': 'ASan + UBSan passed',
        'source_files_unchanged': True,
        'source_sha256': moves_sha,
        'implementation_sha256': {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [ROOT / 'engine/include/sf2/move_transition.h', ROOT / 'engine/src/move_transition.c',
                      ROOT / 'engine/tests/test_move_conditions.c', ROOT / 'tools/sf2_move_conditions_oracle.py',
                      ROOT / 'tools/sf2_move_transition_oracle.py', ROOT / 'tools/sf2_move_transition_assets.py',
                      ROOT / 'tools/verify-move-conditions.py', ROOT / 'tools/verify-move-transition.py',
                      ROOT / 'engine/include/sf2/input_keys.h', ROOT / 'engine/src/input_keys.c',
                      ROOT / 'tools/sf2_input_keys_assets.py']
        },
        'limitations': [
            'ModelConditions context (+0xa4 round stage, +0xc8/+0xd4 mod vectors, current KeyInfo *(+0x0) / +0x84 / '
            '+0xa8 and the fields of the transition oracle) is a typed fixture; its producer (input history -> '
            'KeyInfo) is not ported here',
            'C refuses context KeyInfo lists longer than SF2_MOVE_CONDITION_KEYS_CAPACITY (64), a port limit',
            'Move <Conditions> are parsed through a wrapper <Transition> by the genuine 0x4a47a7e0 / 0x4a47a3e4 / '
            'factory; the MoveInfo parser that stores them at +0x10 / +0x1c is not run',
            'Only CurrentAnimation / CurrentInterval / Operator / RoundStage / ModExists / Keys are ported; lists '
            'with Distance, events and the other kinds are refused by C before any write',
            'Parse-time logs of conditions of other kinds are recorded; evaluation allows only the CurrentAnimation '
            'wrong-type log',
            'FPSCR is 0; the bounded arena is reset after every predicate call',
        ],
    }
    report_path = output / (args.report_name or f'move-conditions{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {stats['source_condition_lists']} source lists, {stats['ported_top_level']}/"
          f"{stats['top_level_conditions']} ported top-level conditions, {stats['round_stage']} RoundStage, "
          f"{stats['mod_exists']} ModExists, {stats['keys']} Keys, {stats['condition_evaluations']} predicate and "
          f"{stats['list_evaluations']} list evaluations, {stats['unsupported_lists_refused']} refused lists, "
          f"digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
