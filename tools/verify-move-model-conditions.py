#!/usr/bin/env python3
"""Conditions of a Move evaluated for a ModelObject, 0x4a46a62c, against the
genuine SF2 1.9.38 ARM code (Player -> ModelObject 0x4a496700, ModelConditions
+0x2a4, event link +0x7c / event+4, Player forced to 1, Operator 0x4a45d404 /
0x4a45d328 on the caller's context).

The <Conditions> of every Move of the expanded moves.xml (and fixtures) are
parsed by the genuine parser; lists made only of ported kinds are evaluated
by the genuine 0x4a46a62c on fixture ModelObjects (self, enemy, parent, child
with their own typed ModelConditions) with and without an event, and compared
with sf2_move_conditions_eval_model on native C and the ARM11 build; lists
with unported kinds must be refused before any write. Not the candidate
producer, not a fight.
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
from sf2_move_model_conditions_oracle import OriginalMoveModelConditions, MODEL_BOUNDARIES, SLOTS, EVENT


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


N = _load('verify_move_conditions_numeric', 'tools/verify-move-conditions-numeric.py')
MC, R, T = N.MC, N.R, N.T
require = T.require
UNSUPPORTED = MC.UNSUPPORTED
EVENT_ID = 0x13579bdf
FIXTURES = [
    '<Conditions><CurrentAnimation Player="Enemy" Name="Idle"/><Operator Player="Enemy"><CurrentAnimation Name="Idle"/>'
    '</Operator><RoundStage Name="Fight"/></Conditions>',
    '<Conditions><RoundStage Name="Fight" Player="Parent"/><CurrentAnimation Player="Child" Name="Walk"/>'
    '<ModExists Name="MOD_TITAN" Player="Enemy" Not="1"/></Conditions>',
    '<Conditions><Operator Type="Or" Player="Child"><CurrentAnimation Player="Enemy" Name="Idle"/>'
    '<Health Max="0"/></Operator><Name Value="Shadow" Player="Enemy"/></Conditions>',
    '<Conditions><RoundStage Name="Fight"/><RoundStage Name="Fight" Player="Both"/></Conditions>',
    '<Conditions><Player Number="1" Player="Null"/></Conditions>',
    '<Conditions><CurrentInterval Name="Uninterrupt" Not="1" Player="Enemy"/><Operator><Operator Type="Or">'
    '<CurrentAnimation Name="$Move" Player="Parent"/><CurrentInterval Type="Attack"/></Operator></Operator></Conditions>',
    '<Conditions/>',
]
CONFIGS = [
    {'self': {}},
    {'self': {'enemy': 'enemy'}, 'enemy': {'enemy': 'self'}},
    {'self': {'enemy': 'enemy', 'parent': 'parent'}, 'enemy': {'enemy': 'self'}},
    {'self': {'enemy': 'enemy', 'children': ['child']}, 'enemy': {'enemy': 'self'}},
    {'self': {'enemy': 'enemy', 'parent': 'parent', 'children': ['enemy', 'child']}, 'enemy': {'enemy': 'self'}},
    {'self': {'parent': 'parent', 'children': []}},
]


def contexts_for(ported, index, rng):
    """The context family of verify-move-conditions-numeric for one list."""
    base_contexts = T.contexts_for(ported, rng, 4)
    mods = MC.mods_for(ported, rng)
    keyinfos = MC.keys_for(ported, rng)
    names = N.names_for(ported, rng)
    counts = R.bullets_for(ported, rng)
    healths = N.healths_for(ported, rng)
    frames = N.frames_for(ported, rng)
    out = []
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
            c['player_one'] = N.PLAYER_ONE[(index + i + j) % len(N.PLAYER_ONE)]
            c['round_end'] = R.ROUND_END[(index + 3 * i + j) % len(R.ROUND_END)]
            c['round_over'] = R.OVER[(index + i + 2 * j) % len(R.OVER)]
            c['round_won'] = R.WON[(index + 2 * i + j) % len(R.WON)]
            c['bullets'] = counts[k % len(counts)]
            c['health_bits'], c['max_health_bits'] = healths[k % len(healths)]
            c['physics_frame'] = frames[k % len(frames)]
            out.append(c)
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
    lib_path = temp_path('libsf2-move-model-conditions-native' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    arm_path = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float
                                         else 'armv6k/sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(lib), T.ArmMachine(arm_path)]
    require('sf2_move_conditions_eval_model' in machines[1].arm.symbols, 'ARM11 ELF lacks the model evaluator')

    moves_path = INPUT / 'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves_path.read_bytes())
    root, _ = preprocess(ET.parse(moves_path).getroot())
    corpus = [(m.get('Name'), m.find('Conditions')) for m in root.find('Moves') if m.find('Conditions') is not None]
    items = corpus + [(f'fixture{i}', ET.fromstring(x)) for i, x in enumerate(FIXTURES)]

    def wrap(element):
        out = ET.Element('Transitions')
        record = ET.SubElement(out, 'Transition', FrameShift='0')
        record.append(copy.deepcopy(element))
        return out

    oracle = OriginalMoveModelConditions()
    parsed = oracle.parse_conditions([wrap(e) for _, e in items])
    digest = hashlib.sha256()
    rng = random.Random(0x4a46a62c)
    stats = Counter()
    coverage = set()
    players = Counter()

    for index, ((label, element), (pointers, _log)) in enumerate(zip(items, parsed)):
        require(len(pointers) == 1, f'{label}: wrapper records')
        record = oracle.read_record(pointers[0])
        conditions = record['conditions']
        for c in conditions:
            players[c['player'] if not c.get('unsupported') else 'unported'] += 1
        stats['lists'] += 1
        if not all(MC.supported(c) for c in conditions):
            for m in machines:
                m.reset()
                bad = [copy.deepcopy(c) if MC.supported(c) else dict(kind=MC.unported_kind(c), negate=0, player=1,
                       type=0, name=b'', has_name=0, no_animation=0, physics=0, children=[]) for c in conditions]
                array, count = T.put_list(m, bad)
                model = m.alloc(5 * m.ptr)
                cx, _ = T.put_context(m, dict(intervals=[], moves=[], animations=[[], [], [], []],
                                              physics=[0, 0, 0], keys=[[], [], [], 0]))
                link = m.alloc(4)
                m.write(model, T.pack_struct([('P', cx), ('P', 0), ('P', 0), ('P', 0), ('P', link)], m.ptr))
                res = m.alloc(32)
                m.write(res, b'\xee' * 32)
                m.write(link, b'\xa5' * 4)
                rc = m.call('sf2_move_conditions_eval_model', 'pupup', array, count, model, EVENT_ID, res)
                require(rc == UNSUPPORTED and m.read(res, 4) == b'\xee' * 4 and m.read(link, 4) == b'\xa5' * 4,
                        f'{label}/{m.name}: unported list rc {rc}')
            stats['unsupported_lists_refused'] += 1
            continue
        contexts = contexts_for(conditions, index, rng)
        for config_index, links in enumerate(CONFIGS):
            present = {'self'} | {v for rel in links.values() for k, v in rel.items() if k != 'children'} | \
                {c for rel in links.values() for c in rel.get('children', [])}
            for event in (0, 1):
                k = (config_index * 2 + event) * 3
                ctxs = {slot: contexts[(k + SLOTS.index(slot) * 5) % len(contexts)] for slot in present}
                oracle.put_models(ctxs, links)
                want = oracle.eval_model(pointers[0] + 8, conditions, event)
                for m in machines:
                    m.reset()
                    array, count = T.put_list(m, conditions)
                    structs = {slot: m.alloc(5 * m.ptr) for slot in SLOTS}
                    slots = {}
                    for slot in SLOTS:
                        cx = T.put_context(m, ctxs[slot])[0] if slot in ctxs else 0
                        link = m.alloc(4)
                        m.write(link, b'\xa5' * 4)
                        slots[slot] = link
                        rel = links.get(slot, {})
                        kids = rel.get('children', [])
                        m.write(structs[slot], T.pack_struct(
                            [('P', cx), ('P', structs[rel['enemy']] if rel.get('enemy') else 0),
                             ('P', structs[rel['parent']] if rel.get('parent') else 0),
                             ('P', structs[kids[-1]] if kids else 0), ('P', link)], m.ptr))
                    res = m.alloc(48)
                    m.write(res, b'\xee' * 48)
                    rc = m.call('sf2_move_conditions_eval_model', 'pupup', array, count, structs['self'],
                                EVENT_ID if event else 0, res)
                    raw = m.read(res, 5 * 4 + 2 * m.ptr)
                    value, preds, diags, plogs, evaluated = struct.unpack_from('<5I', raw)
                    ptr_off = 20 + (-20 % m.ptr)
                    ev_ptr = int.from_bytes(raw[ptr_off:ptr_off + m.ptr], 'little')
                    ev_slot = next((s for s in SLOTS if structs[s] == ev_ptr), None) if ev_ptr else None
                    got_links = {s: m.read(slots[s], 4) == struct.pack('<I', EVENT_ID) for s in SLOTS}
                    want_links = {s: want['links'][s] == EVENT for s in SLOTS}
                    require(rc == 0 and (value, preds, diags, plogs) ==
                            (want['value'], want['predicates'], want['diagnostics'], want['player_logs']),
                            f'{label}/cfg{config_index}/ev{event}/{m.name}: {rc} {(value, preds, diags, plogs)} '
                            f'!= {want}')
                    require(got_links == want_links and ev_slot == want['event_model'],
                            f'{label}/cfg{config_index}/ev{event}/{m.name}: links {got_links} {ev_slot} != '
                            f'{want_links} {want["event_model"]}')
                    for s in SLOTS:
                        if not got_links[s]:
                            require(m.read(slots[s], 4) == b'\xa5' * 4, f'{label}/{m.name}: stray link write')
                    if not event:
                        require(ev_ptr == 0 and not any(got_links.values()), f'{label}/{m.name}: event without event')
                stats['evaluations'] += 1
                stats['true_values'] += want['value']
                stats['predicate_calls'] += want['predicates']
                stats['player_logs'] += want['player_logs']
                stats['wrong_type_logs'] += want['diagnostics']
                stats['links'] += sum(1 for s in SLOTS if want['links'][s] == EVENT)
                coverage.add(('value', want['value'], event))
                if want['event_model']:
                    coverage.add(('event_model', want['event_model']))
                if want['player_logs']:
                    coverage.add(('player_log', want['value']))
                digest.update(json.dumps([index, config_index, event, want['value'], want['predicates'],
                                          want['player_logs'], want['event_model'],
                                          sorted(s for s in SLOTS if want['links'][s] == EVENT)]).encode())
        stats['evaluated_lists'] += 1
        if (index + 1) % 200 == 0:
            print(f'  {index + 1}/{len(items)} Conditions lists', flush=True)

    missing = [k for k, v in oracle.model_hits.items() if v == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')
    for item in (('value', 0, 0), ('value', 1, 0), ('value', 0, 1), ('value', 1, 1), ('event_model', 'self'),
                 ('event_model', 'enemy'), ('event_model', 'parent'), ('event_model', 'child'), ('player_log', 0)):
        require(item in coverage, f'coverage missing {item}; have {sorted(map(str, coverage))}')

    test_bin = temp_path('test-move-model-conditions' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_model_conditions.c'), '-lm',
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
        'top_level_players': {str(k): v for k, v in sorted(players.items(), key=lambda kv: str(kv[0]))},
        'coverage': sorted('='.join(map(str, item)) for item in coverage),
        'arm_boundaries_verified': len(MODEL_BOUNDARIES),
        'original_arm_boundaries': {k: hex(v) for k, v in MODEL_BOUNDARIES.items()},
        'original_arm_hit_counts': oracle.model_hits,
        'portable_arm32_layouts': {'model': 20, 'result': 24},
        'original_functions_stubbed': False,
        'result_sha256': digest.hexdigest(),
        'native_sanitizers': 'ASan + UBSan passed',
        'source_files_unchanged': True,
        'source_sha256': moves_sha,
        'implementation_sha256': {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [ROOT / 'engine/include/sf2/move_model_conditions.h', ROOT / 'engine/src/move_model_conditions.c',
                      ROOT / 'engine/include/sf2/move_transition.h', ROOT / 'engine/src/move_transition.c',
                      ROOT / 'engine/tests/test_move_model_conditions.c',
                      ROOT / 'tools/sf2_move_model_conditions_oracle.py',
                      ROOT / 'tools/sf2_move_conditions_numeric_oracle.py',
                      ROOT / 'tools/verify-move-model-conditions.py', ROOT / 'tools/verify-move-conditions-numeric.py']
        },
        'limitations': [
            'ModelObjects (+0x1e4 / +0x620 / +0x274 child vector) and their ModelConditions at +0x2a4 are typed '
            'fixtures; the ModelConditions producer is not ported',
            'The event object is an opaque fixture (only +4 is written); event conditions (kind 0x15) and the '
            'event-child rerouting of 0x4a45d328 are refused with the other unported kinds (Distance, Direction, '
            'Item/Weapon/Screen, Birth, ModelMirrored)',
            'Move <Conditions> are parsed through a wrapper <Transition>; the move argument of 0x4a46a62c is not '
            'read because the vector is passed explicitly',
            'FPSCR is 0; the bounded arena is reset after every call',
        ],
    }
    report_path = output / (args.report_name or f'move-model-conditions{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {stats['lists']} lists ({stats['evaluated_lists']} evaluated, {stats['unsupported_lists_refused']} "
          f"refused), {stats['evaluations']} evaluations, {stats['links']} links, {stats['player_logs']} player logs, "
          f"digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
