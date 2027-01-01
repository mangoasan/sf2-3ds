#!/usr/bin/env python3
"""Round-start input block 4a40a028..4a40a0b4: original ARM, native and ARM11.

Consumer of the mode-1 pending key +0x25c: the genuine block of the Fight
member 4a40a010 enables every roster model (4a495138), raises the +0x1bc
controls byte (4a4bfec8) and replays each pending key through 4a495860 into
the real ModelController before storing -1. Scenarios chain the genuine
4a408088 / 4a416d8c in mode 1 (intro recording / cancel on key-up), the
block, and mode-2 input into live source Keys predicates. The unported mode
switch 4a409e4c is replaced by an explicit fixture store of Fight+0x134.
"""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import random
import struct
import xml.etree.ElementTree as ET
from sf2_recovery import ROOT, INPUT, sha256
from sf2_move_document import preprocess
from sf2_input_keys_assets import condition_keys
from sf2_input_round_start_oracle import OriginalRoundStart, ENTRY, TERMINAL

spec = importlib.util.spec_from_file_location('verify_input_dispatch', ROOT/'tools/verify-input-dispatch.py')
V = importlib.util.module_from_spec(spec); spec.loader.exec_module(V)
U, B, I = C.c_uint32, C.c_uint8, C.c_int32


class RoundStart(C.Structure):
    _fields_ = [('key', I*4), ('notification', V.H.Notification*4), ('produced', B*4)]
assert (C.sizeof(RoundStart), RoundStart.notification.offset, RoundStart.produced.offset) == (52, 16, 48)


class Portable(V.Portable):
    CONTROLS = 0x10408400
    ROUND_OUT = 0x10408500

    def __init__(self, hard):
        super().__init__(hard)
        self.lib.sf2_input_fight_round_start.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t, C.c_void_p, C.c_void_p]
        self.controls = B(0)

    def configure_controls(self, byte):
        self.controls.value = byte
        self.arm.uc.mem_write(self.CONTROLS-4, b'\x5a'*4+bytes([byte])+b'\x5a'*3)

    def set_mode(self, mode):
        self.fight.mode = mode
        self.arm.uc.mem_write(self.FIGHT, V.pack_fight(self.fight))

    def round_start(self, null_controls=False):
        out = RoundStart(); C.memset(C.byref(out), 0x5a, C.sizeof(out)); before = bytes(out)
        controls = None if null_controls else C.byref(self.controls)
        rc = self.lib.sf2_input_fight_round_start(C.byref(self.fight), C.byref(self.objects), self.count, controls, C.byref(out))
        self.arm.uc.mem_write(self.ROUND_OUT, b'\x5a'*52)
        arc = self.arm_call('sf2_input_fight_round_start', self.FIGHT, self.OBJECTS, self.count,
                            0 if null_controls else self.CONTROLS, self.ROUND_OUT)
        if rc != arc or bytes(self.arm.uc.mem_read(self.ROUND_OUT, 52)) != bytes(out):
            raise RuntimeError('Native/ARM11 round start differs')
        raw = bytes(self.arm.uc.mem_read(self.CONTROLS-4, 8))
        if raw[:4] != b'\x5a'*4 or raw[5:] != b'\x5a'*3 or raw[4] != self.controls.value:
            raise RuntimeError('Native/ARM11 controls byte differs')
        if rc:
            if bytes(out) != before: raise RuntimeError('Rejected round start wrote output')
            return 'fault', None
        f = self.fight; trace = [['enable', f.roster[i], 1] for i in range(f.roster_count)]
        trace.append(['controls', self.controls.value])
        for i in range(f.roster_count):
            if out.key[i] == -1: continue
            k = out.key[i] & 0xffffffff; obj = f.roster[i]
            trace.append(['forward', 'object_press', obj, k])
            if out.produced[i]: trace.append(['produce', 'press', obj, k])
            if out.notification[i].emitted: trace.append(['notify', obj, out.notification[i].channel])
        for i in range(f.roster_count, 4):
            if out.key[i] != -1 or out.produced[i] or out.notification[i].emitted: raise RuntimeError('Unused slot written')
        return 'ok', trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    original, portable = OriginalRoundStart(), Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(scenarios=0, operations=0, round_start_calls=0, round_start_faults=0, enables=0, replays=0,
                  replay_produced=0, replay_notifications=0, replay_gated=0, duplicate_roster_slots=0,
                  intro_recorded=0, intro_cancelled=0, fight_press=0, fight_release=0, other_calls=0,
                  missing_object_faults=0, generated_scenarios=0, source_moves=0, layout_predicate_cases=0,
                  layout_predicate_true=0, layout_predicate_false=0)
    def record(v): digest.update(json.dumps(v, separators=(',', ':')).encode())
    current = {}
    def start(objects, fight, globals_, controls=0):
        original.build(objects, fight, globals_); original.configure_controls(True, controls)
        portable.build(objects, fight, globals_); portable.configure_controls(controls)
        expected = original.state()
        if portable.compare() != expected: raise RuntimeError('Configuration differs')
        current.update(objects=objects, fight=dict(fight), globals=globals_, alive=True)
        counts['scenarios'] += 1
        record([objects, fight, list(globals_), controls, expected])
    def round_start(null_controls=False):
        before = original.state()
        if null_controls: original.configure_controls(False, 0)
        expected = original.round_start(); actual = portable.round_start(null_controls)
        counts['round_start_calls'] += 1
        if expected[0] == 'fault':
            # The original faults after earlier stores; C must reject first.
            if actual[0] != 'fault' or portable.compare() != before: raise RuntimeError('Round-start fault path differs')
            counts['round_start_faults'] += 1; current['alive'] = False
            record(['round_start', 'fault']); return
        if expected != actual: raise RuntimeError(f'Round-start trace mismatch: {expected} vs {actual}')
        after = original.state()
        if portable.compare() != after or original.controls() != portable.controls.value:
            raise RuntimeError('Round-start state mismatch')
        roster = current['fight']['roster'][:current['fight']['roster_count']]
        counts['duplicate_roster_slots'] += len(roster)-len(set(roster))
        for event in expected[1]:
            if event[0] == 'enable': counts['enables'] += 1
            if event[0] == 'forward': counts['replays'] += 1
            if event[0] == 'produce': counts['replay_produced'] += 1
            if event[0] == 'notify': counts['replay_notifications'] += 1
        counts['replay_gated'] = counts['replays']-counts['replay_produced']
        counts['operations'] += 1
        record(['round_start', expected, after, original.controls()])
    def step(op, *a):
        if op == 'round_start': return round_start(*a)
        before = original.state()
        if op in ('press', 'release'):
            expected = original.fight(op, *a); actual = portable.fight_call(op, *a); counts['fight_'+op] += 1
        elif op == 'mode':
            original.set_mode(a[0]); portable.set_mode(a[0]); current['fight']['mode'] = a[0]
            expected = actual = ('ok', [])
        elif op == 'enable':
            expected = original.set_enabled(*a); actual = portable.set_enabled(*a); counts['other_calls'] += 1
        elif op in ('object_press', 'object_release'):
            kind = op.split('_')[1]
            expected = original.object_call(kind, *a)
            actual = portable.object_call(kind, *a, current['globals'][1]); counts['other_calls'] += 1
        else:
            expected = original.controller_call(op, *a); actual = portable.controller_call(op, *a)
            counts['other_calls'] += 1
        after = original.state()
        if expected[0] == 'fault':
            if actual[0] != 'fault' or after != before: raise RuntimeError(f'Fault path differs {op}{a}')
            counts['missing_object_faults'] += 1; actual = expected = ('fault', None)
        if expected != actual: raise RuntimeError(f'Trace mismatch {op}{a}: {expected} vs {actual}')
        if portable.compare() != after: raise RuntimeError(f'State mismatch {op}{a}')
        if current['fight']['mode'] == 1 and expected[0] == 'ok':
            pb, pa = [o['pending'] for o in before], [o['pending'] for o in after]
            if op == 'press' and pb != pa: counts['intro_recorded'] += 1
            if op == 'release' and pb != pa: counts['intro_cancelled'] += 1
        counts['operations'] += 1
        record([op, list(a), expected, after])
    fight1 = dict(active=1, swap_keys=0, mode=1, player=[0, 1], roster=[0, 1, 0, 1], roster_count=2)
    # 1. Matrix: roster shapes (duplicates), pending values, gates, enable state,
    #    dirty controllers (held keys and published frames) before the reset.
    pendings = (-1, 13, 14, 15, 16, 17, 3, 9, 12, 0, 149, 150, 0x7fffffff, -2, -0x80000000)
    shapes = [(0, [0, 0, 0, 0]), (1, [0, 0, 0, 0]), (2, [0, 1, 0, 0]), (2, [1, 0, 0, 0]), (3, [0, 1, 0, 0]),
              (4, [0, 1, 2, 1]), (4, [2, 2, 2, 2]), (3, [2, 0, 1, 0])]
    rng = random.Random(19381000109440)
    for roster_count, roster in shapes:
        for gi, (flag, pair, magic_word, magic_global) in enumerate((
                (0, [0x3f800000, 0x3f800000], 0, 0), (1, [0x3f800000, 0x3f800000], 0, 1),
                (1, [0x7fc00000, 0x7fc00000], 0, 0), (1, [0x80000000, 0], 1, 0), (1, [1, 0], 0, 0))):
            for enabled in (0, 1):
                for dirty in (0, 1):
                    objs = [V.default_object(enabled=enabled, gate_flag=[flag]*4, gate_pair=[pair]*4,
                                             magic_word=magic_word, pending=rng.choice(pendings)) for _ in range(3)]
                    start(objs, dict(fight1, mode=2, roster=roster, roster_count=roster_count), (1, magic_global, 0),
                          rng.choice((0, 1, 0xa5)))
                    if dirty:
                        for i in range(3):
                            step('enable', i, 1); step('object_press', i, 3); step('object_press', i, 13)
                            step('publish', i); step('object_press', i, 14)
                    step('round_start')
                    for i in range(3): step('tick', i); step('publish', i)
                    step('round_start')  # second call: nothing pending, resets again
    # 2. Faults: NULL roster model at every slot, NULL +0x1bc object; C rejects first.
    for roster_count in (1, 2, 3, 4):
        for null_slot in range(roster_count):
            roster = [None if i == null_slot else i % 2 for i in range(4)]
            fight = dict(fight1, roster=roster, roster_count=roster_count)
            original.build([V.default_object(pending=13), V.default_object(pending=14)], fight, (1, 0, 0))
            original.configure_controls(True, 0)
            portable.build([V.default_object(pending=13), V.default_object(pending=14)],
                           dict(fight, roster=[2 if r is None else r for r in roster]), (1, 0, 0))
            portable.configure_controls(0)
            current.update(fight=dict(fight), objects=[1, 1], globals=(1, 0, 0)); counts['scenarios'] += 1
            round_start()
    for roster_count in (0, 2, 4):
        start([V.default_object(pending=13), V.default_object()], dict(fight1, roster_count=roster_count), (1, 0, 0))
        round_start(null_controls=True)
    # 3. Intro -> round start -> fight: project A/B layout through genuine
    #    mode-1 recording/cancel, the block, mode-2 input and real source Keys.
    source = INPUT/'unpacked/files/assets/animations/moves.xml'; before_source = sha256(source.read_bytes())
    root, _ = preprocess(ET.parse(source).getroot())
    A, Bk = portable.lib.sf2_input_3ds_action_key(0), portable.lib.sf2_input_3ds_action_key(1)
    moves = {'UpperCut': A, 'FrontKick': Bk, 'LowKick': Bk}
    directions = {'Up': 1, 'Forward': 3, 'Down': 5, 'Back': 7}
    evaluations = ((False, 1, 1, 0), (True, 1, 1, 0), (False, -1, 1, 0), (True, -1, 1, 1))
    def evaluate(name, tag):
        for published, direction, enabled, negate in evaluations:
            expected = original.evaluate(0, published, direction, enabled, negate)
            actual = portable.evaluate(0, published, direction, enabled, negate)
            if actual != expected: raise RuntimeError(f'Round start -> live Keys differs {name}')
            counts['layout_predicate_cases'] += 1
            counts['layout_predicate_true' if actual else 'layout_predicate_false'] += 1
            record([name, tag, published, direction, negate, actual])
    for name, action in moves.items():
        node = next(m for m in root.iter('Move') if m.get('Name') == name).find('Conditions/Keys')
        rows = original.load(node)
        if rows != condition_keys(node): raise RuntimeError('Original source Keys differ')
        portable.load_condition(rows); counts['source_moves'] += 1
        for dname, direction_key in directions.items():
            for swap in (0, 1):
                for intro in ('action', 'direction', 'cancelled', 'none'):
                    start([V.default_object(), V.default_object()], dict(fight1, swap_keys=swap), (1, 0, 0))
                    if intro == 'action': step('press', action, 0); step('press', direction_key, 0)
                    elif intro == 'direction': step('press', direction_key, 0); step('press', action, 0)
                    elif intro == 'cancelled': step('press', action, 0); step('release', action, 0)
                    step('mode', 2); step('round_start'); evaluate(name, [dname, swap, intro, 'replayed'])
                    step('press', direction_key, 0); step('press', action, 0); step('publish', 0)
                    evaluate(name, [dname, swap, intro, 'fight'])
                    step('release', action, 0); step('release', direction_key, 0); step('tick', 0)
    # 4. Generated sequences: modes 1/2/0 with the genuine dispatchers, repeated
    #    round starts, ticks/publishes, enables and direct filter calls.
    for g in range(64):
        n = 1+g % 3
        objs = [V.default_object(accepts=rng.choice((0, 1, 1)), enabled=rng.choice((0, 1)),
                                 pending=rng.choice((-1, -1, 13, 16, 3)), magic_word=rng.choice((0, 1)),
                                 gate_flag=[rng.choice((0, 1)) for _ in range(4)],
                                 gate_pair=[[rng.choice(V.FLOATS), rng.choice(V.FLOATS)] for _ in range(4)]) for _ in range(n)]
        fight = dict(active=rng.choice((1, 1, 0)), swap_keys=rng.choice((0, 1)), mode=rng.choice((1, 1, 2)),
                     player=[rng.randrange(n), rng.randrange(n)], roster=[rng.randrange(n) for _ in range(4)],
                     roster_count=rng.randrange(n+1))
        start(objs, fight, (rng.choice((0, 1)), rng.choice((0, 1)), 0), rng.choice((0, 1)))
        counts['generated_scenarios'] += 1
        for _ in range(90):
            op = rng.choice(('press', 'press', 'release', 'release', 'round_start', 'mode', 'tick', 'publish',
                             'enable', 'object_press'))
            key = rng.choice((rng.randrange(-2, 20), 13, 14, 15, 16, 17, 1, 3, 5, -1))
            index = rng.choice((0, 1, rng.randrange(n)))
            if op in ('press', 'release'):
                if fight['roster_count'] == 0 and index > 1: index = 0
                step(op, key, index)
            elif op == 'round_start': step(op)
            elif op == 'mode': step(op, rng.choice((1, 2, 0)))
            elif op == 'enable': step(op, rng.randrange(n), rng.choice((0, 1, 0x100)))
            elif op == 'object_press': step(op, rng.randrange(n), key)
            else: step(op, rng.randrange(n))
    portable.sanitizers(args.hard_float)
    hits = dict(original.round_hits, **{k: original.dispatch_hits[k] for k in (
                'fight_key_down', 'fight_key_up', 'object_accepts_input', 'object_press', 'object_release',
                'object_set_enabled', 'magic_global_flag')},
                **{'producer_'+k: original.history_hits.get(k, 0) for k in
                ('press', 'release', 'reset', 'tick', 'publish', 'subject_notify', 'controller_constructor')})
    if not all(hits.values()) or before_source != sha256(source.read_bytes()):
        raise RuntimeError(f'Missing ARM boundary/source mutated: {hits}')
    if not (counts['intro_recorded'] and counts['intro_cancelled'] and counts['replay_gated'] and counts['replay_notifications']):
        raise RuntimeError(f'Round-start paths not exercised: {counts}')
    paths = ['engine/include/sf2/input_dispatch.h', 'engine/src/input_dispatch.c', 'engine/tests/test_input_dispatch.c',
             'engine/include/sf2/input_history.h', 'engine/src/input_history.c', 'engine/src/input_keys.c',
             'engine/include/sf2/input_keys.h', 'tools/verify-input-round-start.py', 'tools/sf2_input_round_start_oracle.py',
             'tools/verify-input-dispatch.py', 'tools/sf2_input_dispatch_oracle.py', 'tools/verify-input-history.py',
             'tools/sf2_input_history_oracle.py', 'tools/sf2_input_keys_oracle.py', 'tools/sf2_input_keys_assets.py',
             'tools/sf2_move_document.py', 'tools/sf2_recovery.py']
    functions = INPUT/'decompiled/functions'
    decompiled = [functions/n for n in ('4a409e4c-FUN_4a409e4c.c', '4a4bfec8-FUN_4a4bfec8.c', '4a495138-FUN_4a495138.c',
                  '4a495860-FUN_4a495860.c', '4a408088-FUN_4a408088.c', '4a416d8c-FUN_4a416d8c.c')]
    report = dict(status='pass', hard_float=args.hard_float, **counts, result_sha256=digest.hexdigest(),
        original_arm_hit_counts=hits, arm_boundaries_verified=len(hits), original_functions_stubbed=False,
        internal_block=dict(member='0x4a40a010', entry=hex(ENTRY), terminal=hex(TERMINAL), live_in='r6=Fight',
                            block_sha256=sha256(original.block)),
        source_files_unchanged=True, native_sanitizers='ASan + UBSan passed', arm_elf_sha256=sha256(portable.elf.read_bytes()),
        portable_arm32_layouts=dict(object=5564, fight=20, dispatch=24, round_start=52),
        source_hashes={p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in (source, INPUT/'ShadowFight2.elf', *decompiled)},
        implementation_sha256={p: sha256((ROOT/p).read_bytes()) for p in paths},
        limitations=['Genuine internal block 4a40a028..4a40a0b4 only: entered with r6=Fight, stopped before the +0x86d/4a409b08 tail',
            'Mode switch 4a409e4c (per-model +0x154/+0x210, 4a700814 script event, 4a4863b8 queue) and 4a3fe73c are NOT executed; Fight+0x134 is an explicit fixture store',
            'Original faults on a NULL roster model / NULL +0x1bc object after earlier stores; C validates first and rejects without mutation',
            'Fight/ModelObject fields, +0x1bc object and globals are explicit state fixtures; real Subject with empty observer list',
            'A/B -> 13/14 is the project layout rule; directions are not mapped to 3DS buttons',
            'Only ConditionKeys are evaluated, not full Move Conditions/priorities/Actions; not connected to the fighter preview'])
    name = 'input-round-start'+('-hardfp' if args.hard_float else '')+'-validation.json'
    (ROOT/'build/recovery'/name).write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: report[k] for k in ('status', *counts, 'arm_boundaries_verified', 'result_sha256')}, indent=2), flush=True)


if __name__ == '__main__': main()
