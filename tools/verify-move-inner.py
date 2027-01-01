#!/usr/bin/env python3
"""AI-independent pieces of the inner Move selector 0x4a4872c0 against the
genuine SF2 1.9.38 ARM code: exclusions 0x4a46ccc4, phase 1 and the path
that applies nothing (0x4a485b80 -> NULL), the Keys lookup 0x4a46b980 and
the Keys comparison 0x4a45c494 (vtable +0x20).

* 0x4a46ccc4 is called directly on Move-pointer vectors.
* 0x4a4872c0 runs from its entry to its return on fixture Moves and
  candidate vectors; the work vector is observed at the entry of 0x4a485b80
  and must equal sf2_move_inner_exclude; with an enemy present and a
  non-empty work vector the run stops at the AI state builder 0x4a44218c
  and C must refuse SF2_ANIM_UNSUPPORTED (as for a kept Move with Tactics).
* 0x4a46b980 runs on the genuine Conditions vector of every Move's
  <Conditions> (and fixtures), 0x4a45c494 on every Keys condition found
  against direct / mirrored sets of other genuine Keys conditions.

Native C and the ARM11 build (softfp or hardfp) must agree. Not the AI, not
the Keys filter / priority / apply of phase 3, not a fight.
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
from sf2_move_inner_oracle import OriginalMoveInner, INNER_BOUNDARIES


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


T = _load('verify_move_transition', 'tools/verify-move-transition.py')
require = T.require
UNSUPPORTED = 6
FIXTURES = [
    '<Conditions><Operator><Operator Type="Or"><Keys><Key Type="Kick" PressType="Tap"/></Keys></Operator>'
    '</Operator><Keys><Key Type="Punch" PressType="Tap"/></Keys></Conditions>',
    '<Conditions><Distance Min="0" Max="10"><From Player="Me" Object="Pivot"/><To Player="Enemy" Object="Pivot"/>'
    '</Distance><Keys Not="1"><Key Type="Back" PressType="Hold"/><Key Type="Kick" PressType="Tap"/></Keys></Conditions>',
    '<Conditions><Operator><CurrentAnimation Name="Idle"/></Operator><Operator Type="Or"><RoundStage Name="Fight"/>'
    '</Operator></Conditions>',
    '<Conditions><Operator/><Operator><Operator><Operator><Keys><Key Type="Up" PressType="Release"/></Keys>'
    '</Operator></Operator></Operator><Keys/></Conditions>',
    '<Conditions/>',
]
POOL = 24


def blank(c):
    out = dict(kind=c['kind'], negate=c.get('negate', 0), player=c.get('player', 0), type=c.get('type', 0),
               name=c.get('name', b''), has_name=c.get('has_name', 0), no_animation=c.get('no_animation', 0),
               physics=c.get('physics', 0), children=c['children'], address=c['address'])
    for key in ('perk', 'keys', 'round_type', 'range_min', 'range_max', 'min_bits', 'max_bits'):
        if key in c:
            out[key] = c[key]
    return out


def place(m, c, ptrs, keys_at):
    """T.put_condition that records the address of every node and Keys block."""
    children = [place(m, child, ptrs, keys_at) for child in c['children']]
    array = 0
    if children:
        array = m.alloc(m.ptr * len(children))
        m.write(array, b''.join(T.pack_struct([('P', a)], m.ptr) for a in children))
    name = c['name'] if c['has_name'] or c['kind'] != 10 else b''
    raw = (T.pack_struct([('P', array)], m.ptr) + T.put_text(m, name) +
           struct.pack('<4I4B', c['kind'], c['player'], c['type'], len(children), c['negate'], c['has_name'],
                       c['no_animation'], c['physics']))
    raw += bytes(-len(raw) % m.ptr) + T.put_text(m, c.get('perk', b''))
    keys = 0
    if c.get('keys') is not None:
        keys = T.put_condition_keys(m, c['keys'] + [c['negate']])
        keys_at[c['address']] = keys
    raw += T.pack_struct([('P', keys)], m.ptr)
    raw += struct.pack('<Iii', c.get('round_type', 0), c.get('range_min', 0), c.get('range_max', 0))
    raw += struct.pack('<II', c.get('min_bits', 0), c.get('max_bits', 0))
    raw += bytes(-len(raw) % m.ptr)
    address = m.alloc(len(raw))
    m.write(address, raw)
    ptrs[c['address']] = address
    return address


def keyinfo_size(ptr):
    return len(T.put_keyinfo(_Null(ptr), [[], [], [], 0]))


class _Null:
    def __init__(self, ptr):
        self.ptr = ptr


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
    lib_path = temp_path('libsf2-move-inner-native' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    arm_path = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float
                                         else 'armv6k/sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(lib), T.ArmMachine(arm_path)]
    for m in machines[1:]:
        for symbol in ('sf2_move_exclusion_allows', 'sf2_move_inner_exclude', 'sf2_move_inner_select_idle',
                       'sf2_move_keys_find', 'sf2_move_keys_compare'):
            require(symbol in m.arm.symbols, f'ARM11 ELF lacks {symbol}')

    oracle = OriginalMoveInner()
    digest = hashlib.sha256()
    rng = random.Random(0x4a4872c0)
    stats = Counter()
    coverage = set()

    # ------------------------------------------------------------ 0x4a46ccc4
    def put_moves(m, n):
        return [m.alloc(32) for _ in range(n)]

    def put_exclusions(m, moves, items, extra=None):
        if not items:
            return T.pack_struct([('P', 0), ('I', 0)], m.ptr)

        def resolve(i):
            if i is None:
                return 0
            if i < len(moves):
                return moves[i]
            if i not in extra:        # a Move that is not a candidate's
                extra[i] = m.alloc(32)
            return extra[i]
        array = m.alloc(m.ptr * len(items))
        m.write(array, b''.join(T.pack_struct([('P', resolve(i))], m.ptr) for i in items))
        return T.pack_struct([('P', array), ('I', len(items))], m.ptr)

    for trial in range(1200):
        n = rng.choice((0, 1, 1, 2, 3, 5, 8, 13))
        items = [rng.randrange(POOL) for _ in range(n)]
        if rng.random() < 0.1:
            items.append(None)
        other = rng.randrange(POOL) if rng.random() < 0.92 else None
        want = oracle.exclusion_allows([oracle.move_address(i) if i is not None else 0 for i in items],
                                       oracle.move_address(other) if other is not None else 0)
        for m in machines:
            m.reset()
            moves = put_moves(m, POOL)
            lst = m.alloc(2 * m.ptr)
            m.write(lst, put_exclusions(m, moves, items))
            out = m.alloc(4)
            m.write(out, b'\xee' * 4)
            rc = m.call('sf2_move_exclusion_allows', 'ppp', lst, moves[other] if other is not None else 0, out)
            got = struct.unpack('<I', m.read(out, 4))[0]
            require(rc == 0 and got == want, f'exclusion {trial}/{m.name}: {rc} {got} != {want}')
        stats['exclusion_calls'] += 1
        stats['exclusion_rejects'] += want == 0
        coverage.add(('exclusion', want, n == 0))
        digest.update(struct.pack('<3I', trial, want, n))

    # ------------------------------------------------------------ 0x4a4872c0
    def put_inner(m, moves, scenario):
        mv = put_moves(m, len(scenario['moves']))
        extra = {}
        info = b''
        cands = b''
        for j, move_index, sign, b8, chained, ctx, w10, w14 in scenario['cands']:
            spec = scenario['moves'][move_index]
            info += put_exclusions(m, mv, spec['exclusions'], extra)
            info += T.pack_struct([('P', 0), ('I', 0)], m.ptr)
            tactics = 0
            if spec['tactics']:
                tactics = m.alloc(m.ptr * spec['tactics'])
            info += T.pack_struct([('P', tactics), ('I', spec['tactics'])], m.ptr)
            cands += T.pack_struct([('P', mv[move_index]), ('I', sign), ('I', ctx), ('I', w10), ('I', w14),
                                    ('B', b8), ('B', chained), ('B', 0), ('B', 0)], m.ptr)
        count = len(scenario['cands'])
        ca = m.alloc(max(len(cands), 4))
        m.write(ca, cands)
        ia = m.alloc(max(len(info), 4))
        m.write(ia, info)
        work = m.alloc(4 * max(count, 1))
        return ca, ia, count, work

    def random_scenario(k):
        n_moves = rng.choice((1, 2, 3, 4, 6, 8, 12))
        moves = []
        for j in range(n_moves):
            ex = []
            for _ in range(rng.choice((0, 0, 0, 1, 1, 2, 3))):
                ex.append(rng.randrange(n_moves + 2) if rng.random() < 0.8 else j)
            ex = [x if x < n_moves else 0x100 + x for x in ex]
            moves.append(dict(exclusions=ex, tactics=rng.choice((0,) * 9 + (1, 3))))
        n_cands = rng.choice((0, 1, 2, 3, 4, 5, 7, 10, 14))
        cands = [(i, rng.randrange(n_moves), rng.choice((1, 0xffffffff, 0)), rng.randrange(2), rng.randrange(2),
                  rng.randrange(4), 0x1000 + i, rng.randrange(1 << 32)) for i in range(n_cands)]
        return dict(moves=moves, cands=cands, enemy=rng.random() < 0.35)

    scenarios = [
        # A rejected, B kept, C excludes A: the compacted vector no longer holds A
        dict(moves=[dict(exclusions=[1], tactics=0), dict(exclusions=[], tactics=0),
                    dict(exclusions=[0], tactics=0)],
             cands=[(0, 0, 1, 0, 0, 0, 0x1000, 0), (1, 1, 1, 0, 0, 0, 0x1001, 0), (2, 2, 1, 0, 0, 0, 0x1002, 0)],
             enemy=False),
        dict(moves=[dict(exclusions=[0], tactics=0)], cands=[(0, 0, 1, 0, 0, 0, 0x1000, 0)], enemy=True),
        dict(moves=[dict(exclusions=[], tactics=0)], cands=[], enemy=True),
        dict(moves=[dict(exclusions=[], tactics=0)], cands=[(0, 0, 1, 0, 0, 0, 0x1000, 0)], enemy=True),
        dict(moves=[dict(exclusions=[], tactics=2)], cands=[(0, 0, 1, 0, 0, 0, 0x1000, 0)], enemy=False),
    ] + [random_scenario(k) for k in range(700)]

    for index, scenario in enumerate(scenarios):
        plain = [dict(exclusions=[x if x < 0x100 else 0x30000 + x for x in m['exclusions']], tactics=0)
                 for m in scenario['moves']]
        cands = [(mi, sign, b8, ch, ctx, w10, w14) for _, mi, sign, b8, ch, ctx, w10, w14 in scenario['cands']]
        run = oracle.run_inner(plain, cands, scenario['enemy'])
        kept = run['observed']
        require(kept is not None, f'scenario {index}: 0x4a485b80 not reached')
        tactic_kept = any(scenario['moves'][scenario['cands'][i][1]]['tactics'] for i in kept)
        refused = tactic_kept or (bool(kept) and scenario['enemy'])
        require((run['stop'] == 'ai') == (bool(kept) and scenario['enemy']), f'scenario {index}: stop {run}')
        require(run['calls']['brain_decide'] == (1 if kept else 0), f'scenario {index}: brain calls')
        for m in machines:
            m.reset()
            ca, ia, count, work = put_inner(m, None, scenario)
            outs = m.alloc(8)
            m.write(outs, b'\xee' * 8)
            rc = m.call('sf2_move_inner_exclude', 'ppuppp', ca, ia, count, work, outs, outs + 4)
            got_kept, got_calls = struct.unpack('<2I', m.read(outs, 8))
            got = list(struct.unpack(f'<{got_kept}I', m.read(work, 4 * got_kept))) if got_kept else []
            require(rc == 0 and got == kept and got_calls == run['calls']['exclusion'],
                    f'scenario {index}/{m.name}: exclude {rc} {got} {got_calls} != {kept} {run["calls"]["exclusion"]}')
            res = m.alloc(16)
            m.write(res, b'\xee' * 16)
            rc = m.call('sf2_move_inner_select_idle', 'ppuupp', ca, ia, count, 1 if scenario['enemy'] else 0, work, res)
            raw = m.read(res, 16)
            if refused:
                require(rc == UNSUPPORTED and raw == b'\xee' * 16, f'scenario {index}/{m.name}: idle rc {rc}')
            else:
                k, f, calls, brain = struct.unpack('<3IB', raw[:13])
                require(rc == 0 and (k, f, calls, brain) == (len(kept), len(kept), run['calls']['exclusion'],
                                                               1 if kept else 0),
                        f'scenario {index}/{m.name}: idle {rc} {(k, f, calls, brain)}')
        stats['inner_runs'] += 1
        stats['candidates'] += len(cands)
        stats['kept'] += len(kept)
        stats['rejected'] += len(cands) - len(kept)
        stats['exclusion_tests_in_runs'] += run['calls']['exclusion']
        stats['ai_stops'] += run['stop'] == 'ai'
        stats['refused_tactics'] += tactic_kept
        stats['idle_applied_nothing'] += not refused
        coverage.add(('inner', 'empty' if not cands else ('none_kept' if not kept else
                      ('all_kept' if len(kept) == len(cands) else 'some_kept')), run['stop'] or 'idle'))
        digest.update(json.dumps([index, kept, run['calls']['exclusion'], run['stop'], refused]).encode())
    # compaction detail: the third candidate of scenario 0 survives only because A was overwritten
    require(oracle.run_inner([dict(exclusions=[1], tactics=0), dict(exclusions=[], tactics=0),
                              dict(exclusions=[0], tactics=0)],
                             [(0, 1, 0, 0, 0, 0x1000, 0), (1, 1, 0, 0, 0, 0x1001, 0), (2, 1, 0, 0, 0, 0x1002, 0)],
                             False)['observed'] == [1, 2], 'compaction scenario changed')

    # ------------------------------------------------------------ 0x4a46b980 / 0x4a45c494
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

    parsed = oracle.parse_conditions([wrap(e) for _, e in items])
    found_keys = []
    for index, ((label, element), (pointers, _log)) in enumerate(zip(items, parsed)):
        require(len(pointers) == 1, f'{label}: wrapper records')
        record = oracle.read_record(pointers[0])
        conditions = [blank(c) for c in record['conditions']]

        def deep(c):
            return dict(blank(c), children=[deep(k) for k in c['children']])
        conditions = [deep(c) for c in record['conditions']]
        want = oracle.keys_find(pointers[0] + 8)
        for m in machines:
            m.reset()
            ptrs, keys_at = {}, {}
            addresses = [place(m, c, ptrs, keys_at) for c in conditions]
            array = 0
            if addresses:
                array = m.alloc(m.ptr * len(addresses))
                m.write(array, b''.join(T.pack_struct([('P', a)], m.ptr) for a in addresses))
            out = m.alloc(m.ptr)
            m.write(out, b'\xee' * m.ptr)
            rc = m.call('sf2_move_keys_find', 'pup', array, len(addresses), out)
            got = struct.unpack('<Q' if m.ptr == 8 else '<I', m.read(out, m.ptr))[0]
            require(rc == 0 and got == (ptrs[want] if want else 0),
                    f'{label}/{m.name}: keys_find {rc} {got:#x} != {want:#x}')
        depth = None
        if want:
            def where(cs, d):
                for c in cs:
                    if c['address'] == want:
                        return d
                    if c['kind'] == 8:
                        r = where(c['children'], d + 1)
                        if r is not None:
                            return r
                return None
            depth = where(conditions, 0)
            found_keys.append((label, want, conditions))
        stats['keys_lookups'] += 1
        stats['keys_found'] += bool(want)
        coverage.add(('find', depth if depth is None else min(depth, 2)))
        digest.update(json.dumps([label, depth]).encode())

    # unique genuine Keys objects, with their parsed sets
    keys_objects = {}
    for label, address, conditions in found_keys:
        def grab(cs):
            for c in cs:
                if c['address'] == address:
                    return c
                r = grab(c['children'])
                if r:
                    return r
        keys_objects[address] = grab(conditions)
    others = sorted(keys_objects)
    rng.shuffle(others)
    others = others[:10]
    flags_ = (1, 0, 0x80000000)
    for ai, address in enumerate(sorted(keys_objects)):
        cond = keys_objects[address]
        for oi, other_address in enumerate(others + [address]):
            other = keys_objects[other_address]
            for mirrored in (0, 1):
                for flag in flags_:
                    want = oracle.keys_compare(address, other_address + (0x58 if mirrored else 0x14), flag)
                    for m in machines:
                        m.reset()
                        ptrs, keys_at = {}, {}
                        a = place(m, cond, ptrs, keys_at)
                        place(m, dict(other, address=-1), ptrs, keys_at)
                        other_info = keys_at[-1] + (keyinfo_size(m.ptr) if mirrored else 0)
                        out = m.alloc(4)
                        m.write(out, b'\xee' * 4)
                        rc = m.call('sf2_move_keys_compare', 'ppup', a, other_info, flag, out)
                        got = struct.unpack('<I', m.read(out, 4))[0]
                        require(rc == 0 and got == want,
                                f'keys_compare {ai}/{oi}/{mirrored}/{flag:#x}/{m.name}: {rc} {got} != {want}')
                    stats['keys_comparisons'] += 1
                    stats['keys_compare_true'] += want
                    coverage.add(('compare', bool(flag), cond['negate'], want))
                    digest.update(struct.pack('<5I', ai, oi, mirrored, flag, want))

    missing = [k for k, v in oracle.inner_hits.items() if v == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')
    for item in (('exclusion', 0, False), ('exclusion', 1, False), ('exclusion', 1, True),
                 ('inner', 'empty', 'idle'), ('inner', 'none_kept', 'idle'), ('inner', 'some_kept', 'idle'),
                 ('inner', 'all_kept', 'idle'), ('inner', 'some_kept', 'ai'), ('inner', 'all_kept', 'ai'),
                 ('find', None), ('find', 0), ('find', 1), ('find', 2),
                 ('compare', True, 0, 1), ('compare', True, 0, 0), ('compare', True, 1, 1), ('compare', True, 1, 0),
                 ('compare', False, 0, 1), ('compare', False, 1, 0)):
        require(item in coverage, f'coverage missing {item}; have {sorted(map(str, coverage))}')

    test_bin = temp_path('test-move-inner' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_inner.c'), '-lm',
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
        'coverage': sorted('='.join(map(str, item)) for item in coverage),
        'arm_boundaries_verified': len(INNER_BOUNDARIES),
        'original_arm_boundaries': {k: hex(v) for k, v in INNER_BOUNDARIES.items()},
        'original_arm_hit_counts': oracle.inner_hits,
        'portable_arm32_layouts': {'exclusion_list': 8, 'inner_info': 24, 'inner_result': 16},
        'original_functions_stubbed': False,
        'result_sha256': digest.hexdigest(),
        'native_sanitizers': 'ASan + UBSan passed',
        'source_files_unchanged': True,
        'source_sha256': moves_sha,
        'implementation_sha256': {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [ROOT / 'engine/include/sf2/move_inner.h', ROOT / 'engine/src/move_inner.c',
                      ROOT / 'engine/tests/test_move_inner.c', ROOT / 'tools/sf2_move_inner_oracle.py',
                      ROOT / 'tools/verify-move-inner.py', ROOT / 'tools/verify-move-transition.py']
        },
        'limitations': [
            'The AI pick 0x4a485b80 -> 0x4a442298 is ported only where it returns NULL (empty work vector, or the '
            'brain model has no enemy); with an enemy the original enters the AI state builder 0x4a44218c / '
            'decision 0x4a435a14 (not ported) and C refuses SF2_ANIM_UNSUPPORTED',
            'Phase 2 (Tactics: ModelConditions +0x14 / +0x84 via 0x4a46b334 / +0x88 fill and 0x4a46a5c4 with '
            'Distance and SetDirection points) is not ported; a kept Move with Tactics is refused',
            'Phase 3 (Keys filter over the original candidates with 0x4a45c494, priorities, 0x4a20ef80, apply) '
            'is not ported as a whole; only 0x4a46b980 and 0x4a45c494 are verified on their own',
            'Moves, exclusion vectors (their producer is not identified), MoveInfo vectors, candidates, the '
            'ModelObject, brain and enemy are fixtures; Conditions are the genuine parser objects',
            'FPSCR is 0; the bounded arena is reset after every call',
        ],
    }
    report_path = output / (args.report_name or f'move-inner{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {stats['exclusion_calls']} exclusion calls, {stats['inner_runs']} inner runs "
          f"({stats['kept']}/{stats['candidates']} kept, {stats['ai_stops']} AI stops, {stats['refused_tactics']} "
          f"Tactics refusals), {stats['keys_lookups']} Keys lookups ({stats['keys_found']} found), "
          f"{stats['keys_comparisons']} Keys comparisons, digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
