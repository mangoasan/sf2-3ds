#!/usr/bin/env python3
"""Outer Move selector 0x4a487ac0 (with the random generator 0x4a20ef80 and
the physical-Move setter 0x4a494b54) against the genuine SF2 1.9.38 ARM code.

1. 0x4a20ef80 / 0x4a20f450 are called directly on the state object
   0x4a8faea0 for chosen and random (state, n) pairs, including the states
   whose first step rounds to 1.0f, and compared with sf2_random_scaled /
   sf2_random_next.
2. Selector scenarios: genuine Transitions records of the expanded
   moves.xml (genuine parser, proven equal to the converter by
   verify-move-transition.py) on fixture Moves, candidate lists with ties,
   physical Moves, several ModelConditions contexts and models. The original
   runs from the entry of 0x4a487ac0 to its return (or to 0x4a4872c0 /
   std::out_of_range, where C must refuse before any write) and is compared
   with sf2_move_select_apply: random draws, top-set sizes, chosen
   candidates, 0x4a483b00 calls (context, Move, sign, matched record,
   tests, predicates), deferred-Move fields, node shifts, the physical
   fields +0x218/+0x21c/+0x220, +0x228/+0x22c and the random state.
Native C and the ARM11 build (softfp or hardfp) are both compared. This
verifies the outer selector level, not the inner selector 0x4a4872c0, the
candidate producer 0x4a489afc or a complete fight.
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

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_move_document import preprocess
import sf2_move_transition_assets as A
from sf2_move_select_oracle import OriginalMoveSelect, SELECT_BOUNDARIES, RNG_STATE, CAND

ARGUMENT, UNSUPPORTED = 2, 6
NONE = 0xffffffff

_spec = importlib.util.spec_from_file_location('verify_move_transition', ROOT / 'tools/verify-move-transition.py')
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)
require, pack_struct, fbits = T.require, T.pack_struct, T.fbits

SYMBOLS = ('sf2_random_next', 'sf2_random_scaled', 'sf2_move_select_apply', 'sf2_move_transition_check')


class ArmMachine(T.ArmMachine):
    def __init__(self, path):
        self.arm = Arm11Reader(path)
        for symbol in SYMBOLS:
            require(symbol in self.arm.symbols, f'ARM11 ELF lacks {symbol}')
        self.reset()


def lcg(x):
    return (x * 0x41c64e6d + 0x3039) & 0x7fffffff


INV = pow(0x41c64e6d, -1, 1 << 31)


def seed_before(target):
    """The state whose next LCG step is target."""
    return ((target - 0x3039) * INV) & 0x7fffffff


# ---------------------------------------------------------------- C layouts

def put_move_fields(m, move_id, velocity_bits):
    fields = m.alloc(128)
    m.write(fields, pack_struct([('P', 0), ('P', 0), ('I', move_id)] + [('I', 0)] * 11 +
                                [('I', b) for b in velocity_bits] + [('I', 0)] * 3, m.ptr))
    play = m.alloc(16)
    m.write(play, pack_struct([('P', fields), ('I', 0)], m.ptr))
    return play


def put_select_move(m, move, move_id):
    play = put_move_fields(m, move_id, move['velocity_bits'])
    transitions = T.put_transitions(m, move['records'])
    raw = pack_struct([('P', play), ('P', transitions), ('I', len(move['records'])), ('I', move_id + 0xa8),
                       ('i', move['priority']), ('I', move['word_5c']), ('B', move['physical']),
                       ('B', 0x11), ('B', 0x22), ('B', 0x33)], m.ptr)
    address = m.alloc(len(raw))
    m.write(address, raw)
    return address


def put_model(m, model):
    nodes = model['nodes']
    node_mem = m.alloc(64 * max(len(nodes), 1))
    for i, (p, q) in enumerate(nodes):
        m.write(node_mem + 64 * i, struct.pack('<2I6I5I12B', 0, 0, *p, *q, 0, 0, 0, 0, 0, *([0] * 12)))
    scene = m.alloc(64)
    m.write(scene, pack_struct([('P', node_mem if nodes else 0), ('I', len(nodes)), ('P', 0), ('I', 0), ('P', 0),
                                ('P', 0), ('P', 0), ('P', 0)], m.ptr))
    target = m.alloc(64)
    m.write(target, pack_struct([('P', 0), ('P', 0), ('P', scene), ('P', 0), ('P', 0)], m.ptr))
    p = model['pending']
    pending = m.alloc(32)
    m.write(pending, struct.pack('<3Ii', p[0], p[1], p[2], p[4]) + bytes([p[3], 1, 2, 3]))
    s = model['state']
    state = m.alloc(32)
    m.write(state, struct.pack('<4IB3B', *struct.unpack_from('<2I', s, 0), *struct.unpack_from('<2I', s, 0x10),
                               s[8], 0x44, 0x55, 0x66))
    return dict(pending=pending, target=target, state=state, node_mem=node_mem, count=len(nodes))


def build(m, scenario):
    m.reset()
    contexts = [T.put_context(m, ctx)[0] for ctx in scenario['contexts']]
    ctx_array = m.alloc(m.ptr * max(len(contexts), 1))
    m.write(ctx_array, b''.join(pack_struct([('P', a)], m.ptr) for a in contexts))
    moves = [put_select_move(m, mv, OriginalMoveSelect.MOVES + j * 0x400) for j, mv in enumerate(scenario['moves'])]
    models = [put_model(m, md) for md in scenario['models']]
    models_raw = b''.join(pack_struct([('P', md['pending']), ('P', md['target']), ('P', md['state'])], m.ptr)
                          for md in models)
    models_array = m.alloc(max(len(models_raw), 4))
    m.write(models_array, models_raw)
    lists_raw = b''
    for items in scenario['lists']:
        raw = b''.join(pack_struct([('P', moves[c['move']] if c['move'] is not None else 0), ('I', c['sign']),
                                    ('I', c['context']), ('I', c['word_10']), ('I', c['word_14']),
                                    ('B', c['byte_8']), ('B', c['chained']), ('B', 0x5a), ('B', 0xa5)], m.ptr)
                       for c in items)
        array = 0
        if raw:
            array = m.alloc(len(raw))
            m.write(array, raw)
        lists_raw += pack_struct([('P', array), ('I', len(items))], m.ptr)
    lists = m.alloc(max(len(lists_raw), 4))
    m.write(lists, lists_raw)
    rng = m.alloc(4)
    m.write(rng, struct.pack('<I', scenario['seed']))
    results = m.alloc(64 * max(len(scenario['lists']), 1))
    m.write(results, b'\xee' * 64 * max(len(scenario['lists']), 1))
    return dict(ctx_array=ctx_array, contexts=len(contexts), models_array=models_array, models=models,
                lists=lists, rng=rng, results=results)


def snapshot(m, b):
    out = [m.read(b['rng'], 4), m.read(b['results'], 64)]
    for md in b['models']:
        out += [m.read(md['pending'], 20), m.read(md['state'], 20), m.read(md['node_mem'], 64 * max(md['count'], 1))]
    return out


def call_apply(m, b, scenario, model_count=None, context_count=None):
    return m.call('sf2_move_select_apply', 'pupupupp', b['models_array'],
                  len(scenario['models']) if model_count is None else model_count, b['lists'],
                  len(scenario['lists']), b['ctx_array'], b['contexts'] if context_count is None else context_count,
                  b['rng'], b['results'])


# ---------------------------------------------------------------- expectations

def expected_from(oracle_result, scenario, bases):
    """Per non-empty list, the original's (top, random, chosen, call) in order."""
    events = list(oracle_result['events'])
    out = []
    for li, items in enumerate(scenario['lists']):
        if not items:
            out.append(None)
            continue
        if not events:
            out.append('stopped')
            continue
        top = events.pop(0)
        require(top['kind'] == 'top', f'event order {top}')
        rnd = events.pop(0)
        require(rnd['kind'] == 'random', f'event order {rnd}')
        entry = dict(top=top['count'], random=rnd['value'], chosen=None, call=None)
        if events and events[0]['kind'] == 'chosen':
            address = events.pop(0)['candidate']
            entry['chosen'] = (address - bases[li]) // CAND
            if events and events[0]['kind'] in ('transition', 'physical'):
                entry['call'] = events.pop(0)
        out.append(entry)
    require(not events, f'unconsumed events {events}')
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
    lib_path = temp_path('libsf2-move-select-native' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    lib.sf2_random_next.restype = C.c_uint32
    lib.sf2_random_next.argtypes = [C.c_void_p]
    lib.sf2_random_scaled.restype = C.c_uint32
    lib.sf2_random_scaled.argtypes = [C.c_void_p, C.c_uint32]
    arm_path = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float
                                         else 'armv6k/sf2-animation-armv6k.elf')
    native, arm = T.NativeMachine(lib), ArmMachine(arm_path)
    machines = [native, arm]

    oracle = OriginalMoveSelect()
    digest = hashlib.sha256()
    rng = random.Random(161)
    stats = dict(random_pairs=0, random_rounding_to_one=0, random_at_or_above_n=0, scenarios=0, lists=0,
                 empty_lists=0, transitions=0, physical=0, ties=0, matched=0, shifts=0, nodes_shifted=0,
                 records_tested=0, predicate_calls=0, wrong_type_logs=0, out_of_range_stops=0,
                 floor_stops=0, chained_stops=0, refusal_checks=0)
    coverage = set()

    # ---------------- 1. random generator
    def c_random(m, seed, n):
        state = m.alloc(4)
        m.write(state, struct.pack('<I', seed))
        if m is native:
            value = lib.sf2_random_scaled(state, n)
        else:
            value = m.arm.call(m.arm.symbols['sf2_random_scaled'], state, n)
        after = struct.unpack('<I', m.read(state, 4))[0]
        m.write(state, struct.pack('<I', seed))
        step = lib.sf2_random_next(state) if m is native else m.arm.call(m.arm.symbols['sf2_random_next'], state)
        return value, after, step, struct.unpack('<I', m.read(state, 4))[0]

    seeds = [0, 1, 0x7fffffff, 0x80000000, 0xffffffff, 12345, seed_before(0x7fffffff), seed_before(0x7fffffc0),
             seed_before(0x7fffffbf), seed_before(0), seed_before(1), seed_before(0x40000000)]
    seeds += [rng.getrandbits(32) for _ in range(160)] + [seed_before(0x7fffffc0 + rng.randrange(64))
                                                         for _ in range(24)]
    ns = [0, 1, 2, 3, 5, 7, 16, 255, 1000, 0x7fffffff, 0x80000000, 0xfffffffe, 0xffffffff, 16777217]
    for m in machines:
        m.reset()
    for seed in seeds:
        for n in ns + [rng.getrandbits(rng.choice((4, 16, 32))) for _ in range(4)]:
            want = oracle.random_direct(seed, n)
            for m in machines:
                got = c_random(m, seed, n)
                require(got == want, f'random {m.name} seed={seed:#x} n={n:#x}: {got} != {want}')
            stats['random_pairs'] += 1
            if lcg(seed) >= 0x7fffffc0:
                stats['random_rounding_to_one'] += 1
            if n and want[0] >= n:
                stats['random_at_or_above_n'] += 1
                coverage.add('random_at_or_above_n')
            digest.update(struct.pack('<6I', seed & 0xffffffff, n, *want))
        for m in machines:
            m.reset()

    # ---------------- 2. selector scenarios
    moves_path = INPUT / 'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves_path.read_bytes())
    root, _ = preprocess(ET.parse(moves_path).getroot())
    corpus = [(m.get('Name'), m.find('Transitions'), m.get('Priority')) for m in root.find('Moves')
              if m.find('Transitions') is not None]
    fixtures = [(f'fixture{i}', ET.fromstring(x), None) for i, x in enumerate(T.FIXTURES)]
    items = corpus + fixtures
    parsed = oracle.parse_all([copy.deepcopy(e) for _, e, _ in items])
    pool = []
    for (label, element, priority), (pointers, _) in zip(items, parsed):
        records = [oracle.read_record(p) for p in pointers]
        require(T.strip(records) == A.transitions(element), f'{label}: converter differs')
        pool.append(dict(label=label, records=records,
                         priority=int(priority) if priority not in (None, '') else 0))
    pool.append(dict(label='no-transitions', records=[], priority=0))
    require(len(corpus) == 150, f'{len(corpus)} source Transitions elements')

    velocities = [(0.0, 0.0, 0.0), (1.5, -0.25, 3.0), (5e-7, 4e-7, 1.0), (0.0, float('nan'), 0.0),
                  (-0.75, 0.0, -0.5)]
    priorities = (0, 1, 2, 10, 110, 120, 130, 500, -1, -2000000000, 0x7fffffff, -0x80000000)

    def make_scenario(index):
        kind = ('normal', 'normal', 'normal', 'normal', 'normal', 'normal', 'out_of_range', 'floor',
                'chained', 'normal')[index % 10]
        chosen = [pool[(index * 7 + k * 13) % len(pool)] for k in range(rng.randrange(2, 7))]
        moves = []
        for k, base in enumerate(chosen):
            prio = base['priority'] if rng.random() < 0.5 else rng.choice(priorities)
            if kind == 'floor':
                prio = rng.choice((-2000000001, -0x80000000))
            moves.append(dict(label=base['label'], records=base['records'], priority=prio,
                              word_5c=rng.getrandbits(32), physical=int(rng.random() < 0.25),
                              velocity_bits=tuple(fbits(v) for v in velocities[(index + k) % len(velocities)])))
        conditions = [c for mv in moves for r in mv['records'] for c in r['conditions']]
        contexts = T.contexts_for(conditions, rng, 3 + rng.randrange(2))[:rng.randrange(1, 4)]
        model_count = rng.randrange(1, 4)
        models = []
        for mi in range(model_count):
            nodes = [((fbits(1.5 + i + mi), fbits(-2.25 * i), fbits(0.125 * i)), (fbits(9.0), fbits(-9.0), fbits(i)))
                     for i in range(rng.randrange(0, 5))]
            models.append(dict(nodes=nodes,
                               pending=(rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
                                        rng.getrandbits(8), rng.choice((-1, 0, 5))),
                               state=bytes(rng.getrandbits(8) for _ in range(0x18))))
        lists = []
        for mi in range(model_count):
            count = 0 if rng.random() < 0.12 else rng.randrange(1, 6)
            if kind in ('out_of_range', 'floor', 'chained') and mi == 0:
                count = max(count, 1)
            lists.append([dict(move=rng.randrange(len(moves)), sign=rng.choice((0, 1, 0xffffffff, 0x101)),
                               byte_8=rng.getrandbits(8), chained=0, context=rng.randrange(len(contexts)),
                               word_10=rng.getrandbits(32), word_14=rng.getrandbits(32)) for _ in range(count)])
        if kind == 'chained':
            lists[0][rng.randrange(len(lists[0]))]['chained'] = rng.choice((1, 0x80))
        # ties: duplicate a priority across candidates of the first list
        if lists[0] and rng.random() < 0.6 and kind != 'floor':
            top = max(moves[c['move']]['priority'] for c in lists[0])
            for mv in moves:
                if rng.random() < 0.5:
                    mv['priority'] = top
        seed = rng.getrandbits(32)
        if kind == 'out_of_range':
            seed = seed_before(0x7fffffc0 + rng.randrange(64))
        return dict(kind=kind, moves=moves, contexts=contexts, models=models, lists=lists, seed=seed)

    count = 0
    index = 0
    while count < 360:
        scenario = make_scenario(index)
        index += 1
        oracle.put_contexts(scenario['contexts'])
        oracle.put_moves(scenario['moves'])
        oracle.put_models(scenario['models'])
        oracle.put_lists(scenario['lists'])
        bases = [a[0] if a else 0 for a in oracle.candidate_addresses]
        record_pointers = [r['address'] for mv in scenario['moves'] for r in mv['records']]
        want = oracle.run(scenario['seed'], record_pointers)
        expect = expected_from(want, scenario, bases)
        stop = want['stop']
        if scenario['kind'] == 'out_of_range' and stop is None:
            continue    # the first list was not the one rounding to 1 (seed consumed elsewhere) - redraw
        count += 1
        stats['scenarios'] += 1
        coverage.add(('stop', stop))
        for m in machines:
            b = build(m, scenario)
            before = snapshot(m, b)
            rc = call_apply(m, b, scenario)
            if stop is not None:
                require(rc == UNSUPPORTED, f's{index}/{m.name}: stop {stop} -> rc {rc}')
                require(snapshot(m, b) == before, f's{index}/{m.name}: refusal wrote')
                continue
            require(rc == 0, f's{index}/{m.name}: rc {rc}')
            require(struct.unpack('<I', m.read(b['rng'], 4))[0] == want['seed_after'],
                    f's{index}/{m.name}: random state')
            diagnostics = 0
            for li, items in enumerate(scenario['lists']):
                raw = m.read(b['results'] + 64 * li, 64)
                chosen, top, rnd = struct.unpack_from('<3I', raw, 48)
                applied = raw[60]
                e = expect[li]
                if e is None:
                    require((chosen, applied) == (NONE, 0), f's{index}/{m.name}/l{li}: empty list result')
                    continue
                require((top, rnd, chosen) == (e['top'], e['random'], e['chosen']),
                        f"s{index}/{m.name}/l{li}: {(top, rnd, chosen)} != {(e['top'], e['random'], e['chosen'])}")
                call = e['call']
                cand = items[chosen]
                move = scenario['moves'][cand['move']]
                require(call['move'] == OriginalMoveSelect.MOVES + cand['move'] * 0x400 and
                        call['model'] == oracle.model_address(li), f's{index}/l{li}: call target')
                if call['kind'] == 'transition':
                    require(applied == 1 and not move['physical'], f's{index}/{m.name}/l{li}: applied {applied}')
                    require(call['context'] == oracle.context_address(cand['context']) and
                            call['sign'] == cand['sign'], f's{index}/l{li}: transition arguments')
                    offset = raw[0:12]
                    nodes_shifted, shifted = struct.unpack_from('<IB', raw, 12)
                    value, preds, diags, t_index, tested, frame = struct.unpack_from('<3IIIi', raw, 20)
                    pointers = [r['address'] for r in move['records']]
                    want_index = NONE if call['match'] is None else pointers.index(call['match'])
                    require((t_index, tested, preds) == (want_index, call['tests'], call['predicates']),
                            f"s{index}/{m.name}/l{li}: transition {(t_index, tested, preds)} != {call}")
                    require(bool(shifted) == (call['shift'] is not None) and
                            (not shifted or offset == call['shift']), f's{index}/{m.name}/l{li}: shift')
                    diagnostics += diags
                else:
                    require(applied == 2 and move['physical'] and call['byte'] == cand['byte_8'],
                            f's{index}/{m.name}/l{li}: physical')
            require(diagnostics == len(want['diagnostics']), f's{index}/{m.name}: diagnostics')
            for mi, md in enumerate(b['models']):
                orig = want['models'][mi]['raw']
                p_move, p_sign, p_710, p_frame = struct.unpack('<3Ii', m.read(md['pending'], 16))
                p_resume = m.read(md['pending'], 17)[16]
                o = (struct.unpack_from('<3I', orig, 0x708) + (struct.unpack_from('<i', orig, 0x718)[0],) +
                     (orig[0x714],))
                require((p_move, p_sign, p_710, p_frame, p_resume) == o, f's{index}/{m.name}/m{mi}: pending')
                st = m.read(md['state'], 17)
                s_vals = struct.unpack_from('<4I', st, 0) + (st[16],)
                o_vals = (struct.unpack_from('<I', orig, 0x218)[0], struct.unpack_from('<I', orig, 0x21c)[0],
                          struct.unpack_from('<I', orig, 0x228)[0], struct.unpack_from('<I', orig, 0x22c)[0],
                          orig[0x220])
                require(s_vals == o_vals, f's{index}/{m.name}/m{mi}: state {s_vals} != {o_vals}')
                got_nodes = [m.read(md['node_mem'] + 64 * i + 8, 24) for i in range(md['count'])]
                require(got_nodes == want['models'][mi]['nodes'], f's{index}/{m.name}/m{mi}: nodes')
        # statistics / coverage from the original
        if stop == 'out_of_range':
            stats['floor_stops' if any(e and e != 'stopped' and e['top'] == 0 for e in expect)
                  else 'out_of_range_stops'] += 1
        elif stop == 'chained':
            stats['chained_stops'] += 1
            detail = want['stop_detail']
            require(detail['model'] == oracle.model_address(0) and detail['manager'] == oracle.MANAGER,
                    f's{index}: 0x4a4872c0 arguments')
            require(len(detail['candidates']) == CAND * (sum(1 for c in scenario['lists'][0] if c['chained']) + 1),
                    f's{index}: chained vector size')
        for li, e in enumerate(expect):
            if e is None:
                stats['empty_lists'] += 1
                continue
            if e == 'stopped':
                continue
            stats['lists'] += 1
            if e['top'] > 1:
                stats['ties'] += 1
                coverage.add('tie')
            if e['call'] is None:
                continue
            if e['call']['kind'] == 'transition':
                stats['transitions'] += 1
                stats['records_tested'] += e['call']['tests']
                stats['predicate_calls'] += e['call']['predicates']
                if e['call']['match'] is not None:
                    stats['matched'] += 1
                if e['call']['shift'] is not None:
                    stats['shifts'] += 1
                    stats['nodes_shifted'] += len(scenario['models'][li]['nodes'])
                coverage.add(('transition_matched', e['call']['match'] is not None))
                coverage.add(('shifted', e['call']['shift'] is not None))
            else:
                stats['physical'] += 1
                coverage.add('physical')
            if e['chosen'] and e['chosen'] > 0:
                coverage.add('chosen_later')
        stats['wrong_type_logs'] += len(want['diagnostics'])
        digest.update(json.dumps([scenario['kind'], stop, want['seed_after'],
                                  [e if not isinstance(e, dict) else
                                   {k: (v if not isinstance(v, dict) else
                                        {kk: (vv.hex() if isinstance(vv, bytes) else vv) for kk, vv in v.items()})
                                    for k, v in e.items()} for e in expect]]).encode())
        for md in want['models']:
            digest.update(md['raw'][0x218:0x230] + md['raw'][0x708:0x71c] + b''.join(md['nodes']))

        # ---------------- C-only refusals before any write
        if stop is None and count % 3 == 0:
            for m in machines:
                b = build(m, scenario)
                before = snapshot(m, b)
                nonempty = [li for li, it in enumerate(scenario['lists']) if it]
                if nonempty:
                    rc = call_apply(m, b, scenario, model_count=nonempty[-1])
                    require(rc == ARGUMENT, f's{index}/{m.name}: short models rc {rc}')
                transition_lists = [li for li, e in enumerate(expect)
                                    if isinstance(e, dict) and e['call'] and e['call']['kind'] == 'transition']
                if transition_lists:
                    rc = call_apply(m, b, scenario, context_count=0)
                    require(rc == ARGUMENT, f's{index}/{m.name}: no contexts rc {rc}')
                bad = copy.deepcopy(scenario)
                for it in bad['lists']:
                    if it:
                        it[-1]['move'] = None
                if nonempty:
                    bb = build(m, bad)
                    bbefore = snapshot(m, bb)
                    rc = call_apply(m, bb, bad)
                    require(rc == ARGUMENT and snapshot(m, bb) == bbefore, f's{index}/{m.name}: NULL Move rc {rc}')
                require(snapshot(m, b) == before, f's{index}/{m.name}: refusal wrote')
            stats['refusal_checks'] += 1
        if count % 60 == 0:
            print(f'  {count} selector scenarios', flush=True)

    missing = [k for k, v in oracle.select_hits.items() if v == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')
    for item in (('stop', None), ('stop', 'out_of_range'), ('stop', 'chained'), 'tie', 'physical',
                 ('transition_matched', True), ('transition_matched', False), ('shifted', True),
                 ('shifted', False), 'chosen_later', 'random_at_or_above_n'):
        require(item in coverage, f'coverage missing {item}')
    require(stats['floor_stops'] and stats['out_of_range_stops'] and stats['empty_lists'], 'stop paths not reached')

    test_bin = temp_path('test-move-select' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_select.c'), '-lm',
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
        'coverage': sorted('='.join(map(str, item)) if isinstance(item, tuple) else item for item in coverage),
        'arm_boundaries_verified': len(SELECT_BOUNDARIES),
        'original_arm_boundaries': {k: hex(v) for k, v in SELECT_BOUNDARIES.items()},
        'original_arm_hit_counts': oracle.select_hits,
        'portable_arm32_layouts': {'select_move': 28, 'candidate': 24, 'candidate_list': 8, 'select_state': 20,
                                   'select_model': 12, 'select_result': 64},
        'original_functions_stubbed': False,
        'result_sha256': digest.hexdigest(),
        'native_sanitizers': 'ASan + UBSan passed',
        'source_files_unchanged': True,
        'source_sha256': moves_sha,
        'implementation_sha256': {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [ROOT / 'engine/include/sf2/move_select.h', ROOT / 'engine/src/move_select.c',
                      ROOT / 'engine/include/sf2/random.h', ROOT / 'engine/src/random.c',
                      ROOT / 'engine/tests/test_move_select.c', ROOT / 'tools/sf2_move_select_oracle.py',
                      ROOT / 'tools/verify-move-select.py', ROOT / 'tools/sf2_move_transition_oracle.py',
                      ROOT / 'tools/verify-move-transition.py']
        },
        'limitations': [
            'Chained candidates (+9) reach the inner selector 0x4a4872c0, which is not ported: the oracle stops '
            'at its entry, C refuses with SF2_ANIM_UNSUPPORTED before any write',
            'std::out_of_range of the top vector (random index rounding to the top size, or every priority below '
            '-2000000000) stops the oracle; C refuses before any write while the original had applied the '
            'earlier lists and then throws',
            'The debug log 0x4a483b90 is gated by the shipped bss zero 0x4a90cc6b and is not reproduced',
            'MoveManager, models vector, ModelObjects, Moves (+0x5c, +0x68, +0x94, +0x99, +0xd8), MoveInfo '
            'transition vectors, candidate vectors and ModelConditions contexts are fixtures; priorities come '
            'from the Priority attribute or chosen values, physical bytes are chosen; the records and '
            'conditions are the genuine parser objects',
            'The candidate producer 0x4a489afc, the MoveManager update 0x4a489fa0 and ModelConditions '
            'producer 0x4a495f80 are not ported',
            'FPSCR is 0 as in the other oracles (no subnormal value occurs in 0x4a20ef80)',
        ],
    }
    report_path = output / (args.report_name or f'move-select{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {stats['random_pairs']} random pairs, {stats['scenarios']} selector scenarios "
          f"({stats['lists']} lists, {stats['ties']} ties, {stats['transitions']} transitions, "
          f"{stats['physical']} physical, {stats['out_of_range_stops']}+{stats['floor_stops']} out_of_range, "
          f"{stats['chained_stops']} chained), digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
