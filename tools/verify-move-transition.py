#!/usr/bin/env python3
"""Move transitions 0x4a483b00 with Conditions 0x4a47ffe0 against the genuine
SF2 1.9.38 ARM code.

Every <Transitions> element of the expanded original moves.xml (and XML
fixtures for the remaining branches) is parsed by the genuine parser
0x4a47a7e0 / factory 0x4a465374 / constructors; the offline converter
sf2_move_transition_assets must reproduce each record and condition. The
genuine predicates (CurrentAnimation 0x4a45973c, CurrentInterval
0x4a45b390, Operator 0x4a45cfb4) and 0x4a47ffe0 are then evaluated on typed
ModelConditions contexts and compared with sf2_move_condition_eval /
sf2_move_conditions_eval, and 0x4a483b00 -> 0x4a494ab8 is compared with
sf2_move_transition_select (deferred-Move fields, offset, nodes, matched
record, tests, predicate calls, diagnostics). Native C and the ARM11 build
(softfp or hardfp) are both compared; refusals happen before any write.
This verifies the transition entry of the selector, not the selector or a
complete fight.
"""
import argparse
import copy
import ctypes as C
import hashlib
import json
import math
import os
import random
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_move_document import preprocess
import sf2_move_transition_assets as A
from sf2_move_transition_oracle import OriginalMoveTransition, TRANSITION_BOUNDARIES

ARGUMENT, UNSUPPORTED = 2, 6
NONE = 0xffffffff


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def pack_struct(fields, ptr):
    """(code, value): P pointer, I/i 32-bit, B byte; C layout for ptr size."""
    out = bytearray()
    widest = 1
    for code, value in fields:
        size = ptr if code == 'P' else (1 if code == 'B' else 4)
        widest = max(widest, size)
        out.extend(bytes(-len(out) % size))
        fmt = {'P': 'Q' if ptr == 8 else 'I', 'I': 'I', 'i': 'i', 'B': 'B'}[code]
        out.extend(struct.pack('<' + fmt, value & ((1 << (8 * (ptr if code == 'P' else 4))) - 1)
                               if code in 'PI' else value))
    out.extend(bytes(-len(out) % widest))
    return bytes(out)


def fbits(value):
    return struct.unpack('<I', struct.pack('<f', value))[0]


# ---------------------------------------------------------------- machines

class NativeMachine:
    name = 'native'
    ptr = 8

    def __init__(self, lib, size=8 << 20):
        self.lib = lib
        self.buf = C.create_string_buffer(size)
        self.base = C.addressof(self.buf)
        self.size = size
        self.reset()

    def reset(self):
        C.memset(self.buf, 0xcd, self.size)
        self.cursor = 0

    def alloc(self, n):
        self.cursor = (self.cursor + 15) & ~15
        address = self.base + self.cursor
        self.cursor += max(n, 4)
        require(self.cursor <= self.size, 'native arena exhausted')
        return address

    def write(self, address, data):
        C.memmove(address, bytes(data), len(data))

    def read(self, address, n):
        return C.string_at(address, n)

    def call(self, name, sig, *args):
        fn = getattr(self.lib, name)
        fn.restype = C.c_int
        fn.argtypes = [{'p': C.c_void_p, 'u': C.c_uint32, 'i': C.c_int32}[c] for c in sig]
        return fn(*[a if c != 'p' else (a or None) for c, a in zip(sig, args)])


class ArmMachine:
    name = 'arm11'
    ptr = 4
    BASE, LIMIT = 0x10100000, 0x10800000

    def __init__(self, path):
        self.arm = Arm11Reader(path)
        for symbol in ('sf2_move_condition_eval', 'sf2_move_conditions_eval', 'sf2_move_transition_select'):
            require(symbol in self.arm.symbols, f'ARM11 ELF lacks {symbol}')
        self.reset()

    def reset(self):
        self.arm.uc.mem_write(self.BASE, b'\xcd' * (self.LIMIT - self.BASE))
        self.cursor = self.BASE

    def alloc(self, n):
        self.cursor = (self.cursor + 15) & ~15
        address = self.cursor
        self.cursor += max(n, 4)
        require(self.cursor <= self.LIMIT, 'arm arena exhausted')
        return address

    def write(self, address, data):
        self.arm.uc.mem_write(address, bytes(data))

    def read(self, address, n):
        return bytes(self.arm.uc.mem_read(address, n))

    def call(self, name, sig, *args):
        return self.arm.call(self.arm.symbols[name], *[a & 0xffffffff for a in args])


# ---------------------------------------------------------------- portable layouts

def put_text(m, text):
    if not text:
        return pack_struct([('P', 0), ('I', 0)], m.ptr)
    address = m.alloc(len(text))
    m.write(address, text)
    return pack_struct([('P', address), ('I', len(text))], m.ptr)


def put_keyinfo(m, info):
    """Sf2KeyInfo: (tap, hold, release, disjoint); 32-bit key values."""
    raw = b''
    for values in info[:3]:   # Sf2KeyList, tail-padded on its own
        address = 0
        if values:
            address = m.alloc(4 * len(values))
            m.write(address, struct.pack('<%dI' % len(values), *values))
        raw += pack_struct([('P', address), ('I', len(values))], m.ptr)
    raw += struct.pack('<I', info[3])
    return raw + bytes(-len(raw) % m.ptr)


def put_condition_keys(m, keys):
    if keys is None:
        return 0
    raw = put_keyinfo(m, keys[0]) + put_keyinfo(m, keys[1])
    raw += pack_struct([('B', keys[2] if len(keys) > 2 else 0xa5), ('B', 0x5a), ('B', 0xc3), ('B', 0x69)], m.ptr)
    raw += bytes(-len(raw) % m.ptr)
    address = m.alloc(len(raw))
    m.write(address, raw)
    return address


def put_condition(m, c):
    children = [put_condition(m, child) for child in c['children']]
    array = 0
    if children:
        array = m.alloc(m.ptr * len(children))
        m.write(array, b''.join(pack_struct([('P', a)], m.ptr) for a in children))
    raw = (pack_struct([('P', array)], m.ptr) + put_text(m, c['name'] if c['has_name'] or c['kind'] != 10 else b'') +
           struct.pack('<4I4B', c['kind'], c['player'], c['type'], len(children), c['negate'], c['has_name'],
                       c['no_animation'], c['physics']))
    raw += bytes(-len(raw) % m.ptr) + put_text(m, c.get('perk', b''))
    raw += pack_struct([('P', put_condition_keys(m, c.get('keys')))], m.ptr)
    raw += struct.pack('<Iii', c.get('round_type', 0), c.get('range_min', 0), c.get('range_max', 0))
    raw += struct.pack('<II', c.get('min_bits', 0), c.get('max_bits', 0))
    raw += bytes(-len(raw) % m.ptr)
    address = m.alloc(len(raw))
    m.write(address, raw)
    return address


def put_list(m, conditions):
    pointers = [put_condition(m, c) for c in conditions]
    if not pointers:
        return 0, 0
    array = m.alloc(m.ptr * len(pointers))
    m.write(array, b''.join(pack_struct([('P', a)], m.ptr) for a in pointers))
    return array, len(pointers)


def put_transitions(m, records):
    raws = []
    for r in records:
        array, count = put_list(m, r['conditions'])
        raws.append(pack_struct([('P', array), ('I', count), ('i', r['frame']), ('B', r['frame_shift']),
                                 ('B', 0x5a), ('B', 0xc3), ('B', 0x69)], m.ptr))
    if not raws:
        return 0
    address = m.alloc(sum(len(r) for r in raws))
    m.write(address, b''.join(raws))
    return address


def put_context(m, ctx):
    def text_list(names):
        items = b''.join(put_text(m, n) for n in names)
        if not names:
            return pack_struct([('P', 0), ('I', 0)], m.ptr)
        address = m.alloc(len(items))
        m.write(address, items)
        return pack_struct([('P', address), ('I', len(names))], m.ptr)

    intervals, count = 0, 0
    if ctx['intervals']:
        rows = b''.join(put_text(m, name) + struct.pack('<I', kind) + bytes(-(len(put_text(m, b'')) + 4) % m.ptr)
                        for name, kind in ctx['intervals'])
        intervals = m.alloc(len(rows))
        m.write(intervals, rows)
        count = len(ctx['intervals'])
    def mod_list(mods):
        if not mods:
            return pack_struct([('P', 0), ('I', 0)], m.ptr)
        rows = b''.join(put_text(m, perk) + put_text(m, name) for perk, name in mods)
        address = m.alloc(len(rows))
        m.write(address, rows)
        return pack_struct([('P', address), ('I', len(mods))], m.ptr)

    raw = (pack_struct([('P', intervals), ('I', count)], m.ptr) + text_list(ctx['moves']) +
           b''.join(text_list(ctx['animations'][i]) for i in range(4)) + bytes(ctx['physics']) + b'\x77' +
           struct.pack('<i', ctx.get('round_stage', 0)))
    raw += bytes(-len(raw) % m.ptr)
    raw += b''.join(mod_list(ctx.get('mods', ([], []))[k]) for k in range(2))
    keys = 0
    if ctx.get('keys') is not None:
        info = put_keyinfo(m, ctx['keys'])
        keys = m.alloc(len(info))
        m.write(keys, info)
    raw += pack_struct([('P', keys), ('i', ctx.get('direction', 0)), ('B', ctx.get('keys_orientation', 0)),
                        ('B', ctx.get('keys_check', 0)), ('B', 0x5a), ('B', 0xc3)], m.ptr)
    raw += bytes(-len(raw) % m.ptr)
    raw += put_text(m, ctx.get('model_name', b'')) + bytes([ctx.get('player_one', 0), 0x5a, 0xc3, 0x69])
    raw += struct.pack('<3i', ctx.get('round_end', 0), *ctx.get('bullets', (0, 0)))
    raw += bytes([ctx.get('round_over', 0), ctx.get('round_won', 0), 0x5a, 0xc3])
    raw += struct.pack('<IIi', ctx.get('health_bits', 0), ctx.get('max_health_bits', 0x3f800000),
                       ctx.get('physics_frame', 0))
    raw += bytes(-len(raw) % m.ptr)
    address = m.alloc(len(raw))
    m.write(address, raw)
    return address, raw


# ---------------------------------------------------------------- fixtures

FIXTURES = [
    # Player / Physics / $Move / $NoAnimation$ / Not of CurrentAnimation
    '<Transitions><Transition FrameShift="2"><Conditions>'
    '<CurrentAnimation Name="Alpha"/><CurrentAnimation Player="Enemy" Name="Beta"/>'
    '<CurrentAnimation Player="Parent" Name="Gamma"/><CurrentAnimation Player="Child" Name="Delta"/>'
    '<CurrentAnimation Player="Both" Name="Alpha"/><CurrentAnimation Player="Null" Name="Alpha"/>'
    '<CurrentAnimation Player="Bogus" Name="Alpha"/><CurrentAnimation Player="" Name="Alpha"/>'
    '</Conditions></Transition></Transitions>',
    '<Transitions><Transition FirstFrame="7"><Conditions>'
    '<CurrentAnimation/><CurrentAnimation Physics="1"/><CurrentAnimation Player="Enemy" Physics="true"/>'
    '<CurrentAnimation Player="Parent" Physics="yes"/><CurrentAnimation Player="Child" Physics="0"/>'
    '<CurrentAnimation Player="Both" Physics="T"/><CurrentAnimation Player="Null" Not="1"/>'
    '</Conditions></Transition></Transitions>',
    '<Transitions><Transition FrameShift="-3"><Conditions>'
    '<CurrentAnimation Name="$Move"/><CurrentAnimation Player="Enemy" Name="$Move" Not="1"/>'
    '<CurrentAnimation Name="$NoAnimation$"/><CurrentAnimation Player="Parent" Name="$NoAnimation$" Not="t"/>'
    '<CurrentAnimation Name=""/><CurrentAnimation Name="$Mov"/><CurrentAnimation Player="Child" Name="$Move"/>'
    '<CurrentAnimation Player="Both" Name="$NoAnimation$"/>'
    '</Conditions></Transition></Transitions>',
    # CurrentInterval Name/Type/Not
    '<Transitions><Transition><Conditions>'
    '<CurrentInterval Name="SemiUninterrupt"/><CurrentInterval Type="Block"/>'
    '<CurrentInterval Type="Attack" Not="1"/><CurrentInterval Type="Invulnerable" Name="Shield"/>'
    '<CurrentInterval/><CurrentInterval Name="" Not="1"/><CurrentInterval Player="Enemy" Name="Throwable"/>'
    '<CurrentInterval Type="Block" Name="Guard" Not="y"/>'
    '</Conditions></Transition></Transitions>',
    # Operator And/Or, empty, nested, lowercase "or", Not, skipped tags
    '<Transitions><Transition FrameShift="1"><Conditions>'
    '<Operator Type="Or"><CurrentAnimation Name="Alpha"/><CurrentInterval Name="StepStart"/></Operator>'
    '<Operator><CurrentAnimation Name="Alpha"/><CurrentInterval Name="StepStart"/></Operator>'
    '<Operator Type="Or"/><Operator/><Operator Type="or"><CurrentAnimation Name="Beta"/></Operator>'
    '<Operator Type="Or" Not="1"><Operator><CurrentAnimation Name="Alpha"/>'
    '<Operator Type="Or"><CurrentInterval Type="Block"/><CurrentAnimation Player="Enemy" Name="Beta"/>'
    '</Operator></Operator><CurrentAnimation Player="Both"/></Operator>'
    '<Operator Type="Or"><CurrentAnimation Name="Gamma"/></Operator>'
    '</Conditions></Transition></Transitions>',
    # Record forms: FirstFrame + FrameShift, neither, no/empty Conditions, several records
    '<Transitions>'
    '<Transition FirstFrame="4" FrameShift="9"><Conditions><CurrentAnimation Name="Alpha"/></Conditions></Transition>'
    '<Transition><Conditions><CurrentInterval Name="StepStart"/></Conditions></Transition>'
    '<Transition FirstFrame="-1"/>'
    '<Transition FrameShift="2147483647"><Conditions/></Transition>'
    '</Transitions>',
    '<Transitions>'
    '<Transition FrameShift="1"><Conditions><CurrentAnimation Name="Alpha"/>'
    '<CurrentInterval Name="SemiUninterrupt"/></Conditions></Transition>'
    '<Transition FrameShift="3"><Conditions><CurrentAnimation Player="Enemy" Name="Beta"/></Conditions></Transition>'
    '<Transition FirstFrame="-2147483648"><Conditions><CurrentInterval Type="Block" Not="1"/></Conditions>'
    '</Transition>'
    '</Transitions>',
]

POOL = [b'', b'Alpha', b'Beta', b'Gamma', b'Delta', b'Alphb', b'Alph', b'Idle', b'ForwardStep', b'$Move',
        b'StepStart', b'SemiUninterrupt', b'Shield', b'Guard', b'Throwable', b'Uninterrupt']
TYPES = (0, 4, 5, 6, 1, 0xffffffff)


def names_of(conditions):
    animations, intervals = set(), set()
    for c in A.walk(conditions):
        if c['kind'] == 10 and c['has_name']:
            animations.add(c['name'])
        if c['kind'] == 9:
            intervals.add((c['name'], c['type']))
    return sorted(animations), sorted(intervals)


def variants(name):
    out = {name}
    if name:
        out |= {name[:-1], name + b'x', name[:-1] + bytes([name[-1] ^ 1])}
    return out


def contexts_for(conditions, rng, count):
    animations, intervals = names_of(conditions)
    pool = sorted(set(POOL) | {v for n in animations for v in variants(n)} |
                  {v for n, _ in intervals for v in variants(n)})
    out = []
    # Everything named present for every player, intervals of every listed type.
    out.append(dict(intervals=[(n if n else b'Any', t) for n, t in intervals] + [(b'SemiUninterrupt', 0)],
                    moves=list(animations[:1]), animations=[list(animations)] * 4, physics=[1, 1, 1]))
    out.append(dict(intervals=None, moves=[], animations=[[], [], [], []], physics=[0, 0, 0]))
    out.append(dict(intervals=[], moves=[b'Alpha'], animations=[[b'Alpha'], [], [b'Gamma'], []], physics=[0, 1, 0]))
    while len(out) < count:
        def names(n):
            return [rng.choice(pool) for _ in range(rng.randrange(n))]
        out.append(dict(
            intervals=None if rng.random() < 0.15 else [(rng.choice(pool), rng.choice(TYPES))
                                                        for _ in range(rng.randrange(4))],
            moves=names(4), animations=[names(4) for _ in range(4)],
            physics=[rng.choice((0, 1, 2, 0xff)) for _ in range(3)]))
    return out


def expected_parse_log(element):
    """Diagnostics the converter predicts for the genuine parse (multiset)."""
    log = Counter()

    def visit(parent):
        for child in parent:
            if child.tag == 'Operator':
                visit(child)
            if child.get('Player') is not None and child.get('Player') not in A.PLAYER:
                log['player_unknown'] += 1

    for record in element:
        found = record.find('Conditions')
        if found is not None:
            visit(found)
    return log


def strip(x):
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if k != 'address'}
    if isinstance(x, list):
        return [strip(i) for i in x]
    return x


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
    lib_path = temp_path('libsf2-move-transition-native' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    arm_path = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float
                                         else 'armv6k/sf2-animation-armv6k.elf')
    machines = [NativeMachine(lib), ArmMachine(arm_path)]

    moves_path = INPUT / 'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves_path.read_bytes())
    root, _ = preprocess(ET.parse(moves_path).getroot())
    corpus = [(m.get('Name'), m.find('Transitions')) for m in root.find('Moves') if m.find('Transitions') is not None]
    fixtures = [(f'fixture{i}', ET.fromstring(x)) for i, x in enumerate(FIXTURES)]
    items = corpus + fixtures

    oracle = OriginalMoveTransition()
    parsed = oracle.parse_all([copy.deepcopy(e) for _, e in items])
    digest = hashlib.sha256()
    rng = random.Random(159)
    stats = dict(source_transitions_elements=len(corpus), source_records=0, source_conditions=0,
                 fixture_elements=len(fixtures), fixture_records=0, condition_evaluations=0,
                 list_evaluations=0, selections=0, matched=0, unmatched=0, shifts=0, nodes_shifted=0,
                 records_tested=0, predicate_calls=0, wrong_type_logs=0, refusals=0,
                 parse_logs=dict(player_unknown=0))
    coverage = set()
    kinds = Counter()

    records_of = []
    for (label, element), (pointers, log) in zip(items, parsed):
        records = [oracle.read_record(p) for p in pointers]
        converted = A.transitions(element)
        require(strip(records) == converted, f'{label}: converter differs from 0x4a47a7e0\n'
                                             f'{strip(records)}\n{converted}')
        require(Counter(log) == expected_parse_log(element), f'{label}: parse log {log}')
        for d in log:
            stats['parse_logs'][d] += 1
        is_source = not label.startswith('fixture')
        stats['source_records' if is_source else 'fixture_records'] += len(records)
        for c in A.walk(records):
            kinds[c['kind']] += 1
            stats['source_conditions'] += int(is_source)
            coverage.add(('kind', c['kind']))
            coverage.add(('player', c['kind'], c['player']))
        for r in records:
            coverage.add(('frame_shift', r['frame_shift']))
        digest.update(json.dumps([label, strip(records)], default=lambda b: b.hex()).encode())
        records_of.append((label, records))
    require(stats['source_records'] == 172, f"source records {stats['source_records']}")

    nodes_base = [((fbits(1.5 + i), fbits(-2.25 * i), fbits(0.125 * i)), (fbits(9.0), fbits(-9.0), fbits(i)))
                  for i in range(6)]
    velocities = [(0.0, 0.0, 0.0), (1.5, -0.25, 3.0), (5e-7, 4e-7, 1.0), (0.0, float('nan'), 0.0),
                  (-0.75, 0.0, -0.5)]
    signs = (0, 1, 0xffffffff, 0x101)

    def c_eval(m, kind, *args):
        res = m.alloc(16)
        m.write(res, b'\xee' * 12)
        if kind == 'one':
            rc = m.call('sf2_move_condition_eval', 'ppp', *args, res)
        else:
            rc = m.call('sf2_move_conditions_eval', 'pupp', *args, res)
        return rc, struct.unpack('<3I', m.read(res, 12))

    for index, (label, records) in enumerate(records_of):
        all_conditions = [c for r in records for c in r['conditions']]
        contexts = contexts_for(all_conditions, rng, 10 if not label.startswith('fixture') else 24)
        for m in machines:
            m.reset()
        layouts = []
        for m in machines:
            condition_ptrs = {}

            def place(c):
                condition_ptrs[c['address']] = put_condition(m, c)
                for child in c['children']:
                    place(child)
            for r in records:
                for c in r['conditions']:
                    place(c)
            lists = [put_list(m, r['conditions']) for r in records]
            layouts.append((condition_ptrs, lists))
        flat = [c for r in records for c in A.walk(r['conditions'])]
        for ci, ctx in enumerate(contexts):
            oracle.put_context(ctx)
            placed = [put_context(m, ctx) for m in machines]
            # every condition, nested ones included, through its own vtable +8
            for c in flat:
                want = oracle.eval_condition(c)
                for m, (cptrs, _), (cx, craw) in zip(machines, layouts, placed):
                    # placement of a nested condition: re-place it standalone (same bytes)
                    ptr = cptrs.get(c['address']) or put_condition(m, c)
                    rc, got = c_eval(m, 'one', ptr, cx)
                    require(rc == 0, f'{label}/ctx{ci}/{m.name}: rc {rc}')
                    require(got == (want['value'], want['predicates'], want['diagnostics']),
                            f"{label}/ctx{ci}/{m.name}: {strip(c)} -> {got} != {want}")
                    require(m.read(cx, len(craw)) == craw, f'{label}/{m.name}: context mutated')
                stats['condition_evaluations'] += 1
                stats['wrong_type_logs'] += want['diagnostics']
                coverage.add(('value', c['kind'], want['value']))
                digest.update(struct.pack('<4I', index, ci, want['value'], want['predicates']))
            for ri, r in enumerate(records):
                want = oracle.eval_record(r)
                for m, (_, lists), (cx, _) in zip(machines, layouts, placed):
                    array, count = lists[ri]
                    rc, got = c_eval(m, 'list', array, count, cx)
                    require(rc == 0 and got == (want['value'], want['predicates'], want['diagnostics']),
                            f"{label}/r{ri}/ctx{ci}/{m.name}: list {rc} {got} != {want}")
                stats['list_evaluations'] += 1
                coverage.add(('list_value', want['value']))
                digest.update(struct.pack('<5I', index, ri, ci, want['value'], want['predicates']))

        # ---------------- 0x4a483b00 -> 0x4a494ab8 on the Move's records
        for si, ctx in enumerate(contexts[:3] + contexts[3 + index % 3:4 + index % 3]):
            vel = velocities[(index + si) % len(velocities)]
            vbits = tuple(fbits(v) for v in vel)
            sign = signs[(index * 3 + si) % len(signs)]
            prior = (rng.getrandbits(32) if si % 2 else 0, rng.getrandbits(32), rng.getrandbits(32),
                     rng.getrandbits(8), rng.choice((-1, 0, 5, -0x80000000)))
            nodes = [(tuple((v + si * 0x10000) & 0xffffffff for v in p), q) for p, q in nodes_base]
            oracle.put_context(ctx)
            oracle.prepare_model(nodes, prior)
            want = oracle.select(records, vbits, sign)
            pend = want['pending']
            want_pending = (struct.unpack_from('<I', pend, 0)[0], struct.unpack_from('<I', pend, 4)[0],
                            struct.unpack_from('<I', pend, 8)[0], struct.unpack_from('<i', pend, 16)[0], pend[12])
            for m in machines:
                m.reset()
                cx, craw = put_context(m, ctx)
                transitions = put_transitions(m, records)
                fields = m.alloc(128)
                m.write(fields, pack_struct([('P', 0), ('P', 0), ('I', OriginalMoveTransition.MOVE)] +
                                            [('I', 0)] * 11 + [('I', b) for b in vbits] + [('I', 0)] * 3, m.ptr))
                move = m.alloc(16)
                m.write(move, pack_struct([('P', fields), ('I', 0)], m.ptr))
                node_mem = m.alloc(64 * len(nodes))
                for i, (p, q) in enumerate(nodes):
                    m.write(node_mem + 64 * i, struct.pack('<2I6I5I12B', 0, 0, *p, *q, 0, 0, 0, 0, 0, *([0] * 12)))
                scene = m.alloc(64)
                m.write(scene, pack_struct([('P', node_mem), ('I', len(nodes)), ('P', 0), ('I', 0), ('P', 0),
                                            ('P', 0), ('P', 0), ('P', 0)], m.ptr))
                target = m.alloc(64)
                m.write(target, pack_struct([('P', 0), ('P', 0), ('P', scene), ('P', 0), ('P', 0)], m.ptr))
                pending = m.alloc(32)
                prior_raw = struct.pack('<3Ii', prior[0], prior[1], prior[2], prior[4]) + bytes([prior[3], 1, 2, 3])
                m.write(pending, prior_raw)
                result = m.alloc(64)
                # refusals before writes: NULL Move; unsupported kind; NULL context with conditions
                snapshot = (m.read(pending, 20), m.read(node_mem, 64 * len(nodes)))
                rc = m.call('sf2_move_transition_select', 'ppppupup', pending, target, 0, transitions,
                            len(records), cx, sign, result)
                require(rc == ARGUMENT, f'{label}/{m.name}: NULL Move rc {rc}')
                if any(r['conditions'] for r in records):
                    rc = m.call('sf2_move_transition_select', 'ppppupup', pending, target, move, transitions,
                                len(records), 0, sign, result)
                    require(rc == ARGUMENT, f'{label}/{m.name}: NULL context rc {rc}')
                    bad = copy.deepcopy(records)
                    first = next(r for r in bad if r['conditions'])
                    first['conditions'][-1]['kind'] = 2   # Distance: not ported
                    first['conditions'][-1]['children'] = []
                    bad_ptr = put_transitions(m, bad)
                    rc = m.call('sf2_move_transition_select', 'ppppupup', pending, target, move, bad_ptr,
                                len(bad), cx, sign, result)
                    require(rc == UNSUPPORTED, f'{label}/{m.name}: unsupported kind rc {rc}')
                require(snapshot == (m.read(pending, 20), m.read(node_mem, 64 * len(nodes))),
                        f'{label}/{m.name}: refusal wrote')
                m.write(result, b'\xee' * 48)
                rc = m.call('sf2_move_transition_select', 'ppppupup', pending, target, move, transitions,
                            len(records), cx, sign, result)
                require(rc == 0, f'{label}/sel{si}/{m.name}: rc {rc}')
                p_move, p_sign, p_710, p_frame = struct.unpack('<3Ii', m.read(pending, 16))
                p_resume = m.read(pending, 17)[16]
                require((p_move, p_sign, p_710, p_frame, p_resume) == want_pending,
                        f'{label}/sel{si}/{m.name}: pending {(p_move, p_sign, p_710, p_frame, p_resume)} '
                        f'!= {want_pending}')
                raw = m.read(result, 48)
                offset = raw[0:12]
                nodes_shifted, shifted = struct.unpack_from('<IB', raw, 12)
                value, preds, diags, t_index, tested, frame = struct.unpack_from('<3IIIi', raw, 20)
                resume = raw[44]
                require(bool(shifted) == (want['shift'] is not None), f'{label}/sel{si}/{m.name}: shift decision')
                if shifted:
                    require(offset == want['shift'] and nodes_shifted == len(nodes),
                            f'{label}/sel{si}/{m.name}: offset')
                got_nodes = [m.read(node_mem + 64 * i + 8, 24) for i in range(len(nodes))]
                require(got_nodes == want['nodes'], f'{label}/sel{si}/{m.name}: nodes differ')
                want_index = NONE if want['index'] is None else want['index']
                require((t_index, tested, preds, diags) == (want_index, want['tests'], want['predicates'],
                                                            want['diagnostics']),
                        f"{label}/sel{si}/{m.name}: selection {(t_index, tested, preds, diags)} != {want}")
                require(frame == want_pending[3] and resume == want_pending[4] and value == int(want_index != NONE),
                        f'{label}/sel{si}/{m.name}: setter arguments')
                require(m.read(cx, len(craw)) == craw, f'{label}/{m.name}: context mutated')
            stats['refusals'] += 1
            stats['selections'] += 1
            stats['matched' if want['index'] is not None else 'unmatched'] += 1
            stats['records_tested'] += want['tests']
            stats['predicate_calls'] += want['predicates']
            if want['shift'] is not None:
                stats['shifts'] += 1
                stats['nodes_shifted'] += len(nodes)
            coverage.add(('selected', want['index'] is not None))
            coverage.add(('shifted', want['shift'] is not None))
            coverage.add(('first_match_later', (want['index'] or 0) > 0))
            digest.update(json.dumps([label, si, list(want_pending), want['index'], want['tests'],
                                      want['predicates'], want['shift'].hex() if want['shift'] else None]).encode())
            digest.update(b''.join(want['nodes']))
        if (index + 1) % 25 == 0:
            print(f'  {index + 1}/{len(records_of)} Transitions elements', flush=True)

    missing = [k for k, v in oracle.transition_hits.items() if v == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')
    for item in (('kind', 8), ('kind', 9), ('kind', 10), ('frame_shift', 0), ('frame_shift', 1),
                 ('selected', True), ('selected', False), ('shifted', True), ('shifted', False),
                 ('first_match_later', True), ('list_value', 0), ('list_value', 1),
                 ('value', 8, 0), ('value', 8, 1), ('value', 9, 0), ('value', 9, 1), ('value', 10, 0),
                 ('value', 10, 1)):
        require(item in coverage, f'coverage missing {item}')
    require(stats['wrong_type_logs'] > 0 and all(stats['parse_logs'].values()), 'diagnostic paths not reached')

    test_bin = temp_path('test-move-transition' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_transition.c'), '-lm',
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
        'arm_boundaries_verified': len(TRANSITION_BOUNDARIES),
        'original_arm_boundaries': {k: hex(v) for k, v in TRANSITION_BOUNDARIES.items()},
        'original_arm_hit_counts': oracle.transition_hits,
        'portable_arm32_layouts': {'text': 8, 'condition': 64, 'live_interval': 12, 'text_list': 8,
                                   'context': 124, 'transition': 16, 'condition_result': 12,
                                   'transition_result': 48},
        'original_functions_stubbed': False,
        'result_sha256': digest.hexdigest(),
        'native_sanitizers': 'ASan + UBSan passed',
        'source_files_unchanged': True,
        'source_sha256': moves_sha,
        'implementation_sha256': {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [ROOT / 'engine/include/sf2/move_transition.h', ROOT / 'engine/src/move_transition.c',
                      ROOT / 'engine/tests/test_move_transition.c', ROOT / 'tools/sf2_move_transition_oracle.py',
                      ROOT / 'tools/sf2_move_transition_assets.py', ROOT / 'tools/verify-move-transition.py',
                      ROOT / 'tools/sf2_input_keys_oracle.py', ROOT / 'tools/sf2_move_document.py']
        },
        'limitations': [
            'ModelConditions context (+0x8 intervals, +0x14 Move names, +0x20..+0x50 animation names, '
            '+0xac..+0xae physics) is a typed fixture; its producer 0x4a495f80 / the selector are not ported',
            'Live Interval objects own only +0xc/+0x10 name and +0x18 type',
            'ModelObject, Move (+0x94, +0xd8), MoveInfo (+0x40 vector) and the node vector of ModelAnimation '
            '+0xdc are fixtures; the records and conditions are the genuine parser objects',
            'Only CurrentAnimation / CurrentInterval / Operator (every kind in the original transitions) are '
            'ported; other Move-Condition kinds are refused before any write',
            'C receives offline-converted records; the converter is proven equal to the genuine parse',
            'CurrentInterval with an unknown Type (field left unwritten by 0x4a45b4f4) is refused by the converter',
            'Log 0x4a1d5570 (wrong Player type in CurrentAnimation, unknown Player) is recorded and skipped',
            'Unknown tags construct the event condition 0x4a45aee0 (enum miss -> 0x15); converter refuses them',
            'FPSCR is 0 as in the other oracles; the bounded arena has no reuse',
        ],
    }
    report_path = output / (args.report_name or f'move-transition{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {stats['source_records']} source records ({stats['source_conditions']} conditions), "
          f"{stats['condition_evaluations']} predicate and {stats['list_evaluations']} list evaluations, "
          f"{stats['selections']} selections ({stats['matched']} matched, {stats['shifts']} shifts), "
          f"digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
