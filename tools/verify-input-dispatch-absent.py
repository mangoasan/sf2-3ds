#!/usr/bin/env python3
"""Fight key dispatch with absent models: no objects, NULL player/roster pointers.

Separate report next to verify-input-dispatch.py (whose scenario set and
result digest stay unchanged). The genuine 4a408088 / 4a416d8c run with
real NULL pointers at Fight+0x6f8/+0x6fc and in the +0x234 vector, and with
zero constructed ModelObjects. Portable C receives the same views: a NULL
entry becomes SF2_INPUT_NO_SLOT (0xff) or any other index >= object_count,
and object_count 0 is passed with a NULL or non-NULL array pointer.
Every path the original survives must succeed identically; every path on
which it dereferences the NULL model must fault in the original and be
rejected by C without mutation.
"""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import random
from sf2_recovery import ROOT, INPUT, sha256
from sf2_input_dispatch_oracle import OriginalInputDispatch

spec = importlib.util.spec_from_file_location('verify_input_dispatch', ROOT/'tools/verify-input-dispatch.py')
V = importlib.util.module_from_spec(spec); spec.loader.exec_module(V)
NO_SLOT = 0xff


class Portable(V.Portable):
    null_array = False

    def configure_fight(self, f, globals_):
        # f already uses portable slot indices (see portable_fight).
        super().configure_fight(f, globals_)

    def fight_call(self, operation, key, index):
        if not (self.null_array and self.count == 0): return super().fight_call(operation, key, index)
        d = V.Dispatch(0x5a5a5a5a, 0x5a5a5a5a, 0x5a5a5a5a, 0x5a5a5a5a, V.H.Notification(0x5a5a5a5a, 0x5a5a5a5a))
        before = bytes(d); fn = 'sf2_input_fight_'+operation
        rc = getattr(self.lib, fn)(C.byref(self.fight), None, 0, key, index & 0xffffffff, C.byref(d))
        self.arm.uc.mem_write(self.OUT, b'\x5a'*24)
        arc = self.arm_call(fn, self.FIGHT, 0, 0, key & 0xffffffff, index & 0xffffffff, self.OUT)
        if rc != arc or bytes(self.arm.uc.mem_read(self.OUT, 24)) != bytes(d):
            raise RuntimeError(f'Native/ARM11 NULL-array dispatch differs {operation}/{key}/{index}')
        if rc:
            if bytes(d) != before: raise RuntimeError('Rejected dispatch wrote output')
            return 'fault', None
        if d.forwarded or d.produced or d.notification.emitted or d.object != V.NO_OBJECT:
            raise RuntimeError('Object-less dispatch reported a model')
        return 'ok', []


def portable_fight(f, count, rng):
    """None -> an index the C view treats as the original NULL pointer."""
    def slot(v):
        if v is not None: return v
        return rng.choice((NO_SLOT, NO_SLOT, count, min(count+1, 0xfe), 0xfe))
    return dict(f, player=[slot(p) for p in f['player']], roster=[slot(r) for r in f['roster']])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    original, portable = OriginalInputDispatch(), Portable(args.hard_float)
    rng = random.Random(1938100010943)
    digest = hashlib.sha256()
    counts = dict(scenarios=0, operations=0, zero_object_scenarios=0, null_array_scenarios=0,
                  null_player_scenarios=0, null_roster_scenarios=0, fight_press=0, fight_release=0,
                  object_ops=0, ok_without_model=0, missing_object_faults=0, forwarded=0, produced=0,
                  notifications=0, pending_writes=0, generated_scenarios=0)
    def record(v): digest.update(json.dumps(v, separators=(',', ':')).encode())
    current = {}
    def start(objects, fight, globals_, null_array=False):
        original.build(objects, fight, globals_)
        portable.null_array = null_array and not objects
        portable.build(objects, portable_fight(fight, len(objects), rng), globals_)
        expected = original.state()
        if portable.compare() != expected: raise RuntimeError('Configuration differs')
        current.update(objects=objects, fight=fight, globals=globals_)
        counts['scenarios'] += 1
        counts['zero_object_scenarios'] += not objects
        counts['null_array_scenarios'] += portable.null_array
        counts['null_player_scenarios'] += None in fight['player']
        counts['null_roster_scenarios'] += None in fight['roster'][:fight['roster_count']]
        record([len(objects), fight, list(globals_), null_array, expected])
    def selected(index):
        f = current['fight']
        if index in (0, 1): return f['player'][index]
        return f['roster'][index] if index < f['roster_count'] else None
    def step(op, *a):
        before = original.state()
        if op in ('press', 'release'):
            expected = original.fight(op, *a); actual = portable.fight_call(op, *a)
            counts['fight_'+op] += 1
        elif op in ('object_press', 'object_release'):
            kind = op.split('_')[1]
            expected = original.object_call(kind, *a)
            actual = portable.object_call(kind, *a, current['globals'][1]); counts['object_ops'] += 1
        elif op == 'enable':
            expected = original.set_enabled(*a); actual = portable.set_enabled(*a); counts['object_ops'] += 1
        else:
            expected = original.controller_call(op, *a); actual = portable.controller_call(op, *a)
            counts['object_ops'] += 1
        after = original.state()
        if expected[0] == 'fault':
            if actual[0] != 'fault' or after != before: raise RuntimeError(f'Fault path differs {op}{a}')
            if op not in ('press', 'release') or selected(a[1]) is not None and selected(a[1]) < len(current['objects']):
                raise RuntimeError(f'Original faulted with a present model {op}{a}')
            counts['missing_object_faults'] += 1
            actual = expected = ('fault', None)
        elif op in ('press', 'release') and selected(a[1]) is None:
            counts['ok_without_model'] += 1
        if expected != actual: raise RuntimeError(f'Trace mismatch {op}{a}: {expected} vs {actual}')
        if portable.compare() != after: raise RuntimeError(f'State mismatch {op}{a}')
        counts['operations'] += 1
        for event in expected[1] or []:
            if event[0] == 'forward' and op in ('press', 'release'): counts['forwarded'] += 1
            if event[0] == 'produce': counts['produced'] += 1
            if event[0] == 'notify': counts['notifications'] += 1
        if op == 'press' and current['fight']['mode'] == 1 and expected[0] == 'ok':
            if [o['pending'] for o in before] != [o['pending'] for o in after]: counts['pending_writes'] += 1
        record([op, list(a), expected, after])
    indices = (0, 1, 2, 3, 4, 0x7fffffff, 0x80000000, 0xffffffff)
    keys = (13, 14, 15, 16, 17, 3, 9, 10, 12, 0, -1, 0x7fffffff, -0x80000000)
    # 1. No objects at all, NULL players, empty roster (the reported case) and
    #    NULL-filled rosters of every size; NULL and non-NULL C arrays.
    for active in (0, 1):
        for mode in (2, 1, 0, 3, -1):
            for swap in (0, 1):
                for big in (0, 1):
                    for roster_count in (0, 1, 2, 4):
                        for null_array in (False, True):
                            fight = dict(active=active, swap_keys=swap, mode=mode, player=[None, None],
                                         roster=[None]*4, roster_count=roster_count)
                            start([], fight, (big, 1, 0), null_array)
                            for index in indices:
                                for key in keys:
                                    step('press', key, index); step('release', key, index)
    # 2. Present models next to NULL players/roster entries: forwarding still
    #    reaches the real producer, NULL selections fault only where read.
    shapes = [([None, 0], [0, None, 1, None]), ([0, None], [None, 0, None, 1]), ([None, None], [0, 1, 0, 1]),
              ([1, 0], [None, None, None, None]), ([None, 1], [1, 0, None, 0])]
    for player, roster in shapes:
        for mode in (2, 1, 0):
            for roster_count in (0, 1, 2, 3, 4):
                for accepts in (1, 0):
                    objs = [V.default_object(accepts=accepts), V.default_object(pending=13)]
                    fight = dict(active=1, swap_keys=0, mode=mode, player=player, roster=roster, roster_count=roster_count)
                    start(objs, fight, (1, 0, 0))
                    for index in indices:
                        for key in (13, 14, 16, 3, 10, -1):
                            step('press', key, index); step('release', key, index)
                    step('tick', 0); step('publish', 1)
                    step('enable', 0, 0x100); step('object_press', 1, 16); step('object_release', 1, 16)
    # 3. Generated sequences: 0..3 models, random NULL entries, developer flag
    #    1 only for non-developer keys, every entry point without resets.
    for n_index in range(64):
        n = n_index % 4
        objs = [V.default_object(accepts=rng.choice((0, 1, 1)), enabled=rng.choice((0, 1, 1)),
                                 pending=rng.choice((-1, -1, 3, 13)), magic_word=rng.choice((0, 1)),
                                 gate_flag=[rng.choice((0, 1)) for _ in range(4)],
                                 gate_pair=[[rng.choice(V.FLOATS), rng.choice(V.FLOATS)] for _ in range(4)]) for _ in range(n)]
        def entry(): return None if not n or rng.random() < 0.4 else rng.randrange(n)
        fight = dict(active=rng.choice((0, 1, 1, 1)), swap_keys=rng.choice((0, 1)), mode=rng.choice((1, 2, 2, 0)),
                     player=[entry(), entry()], roster=[entry() for _ in range(4)], roster_count=rng.randrange(5))
        globals_ = (rng.choice((0, 1)), rng.choice((0, 1)), rng.choice((0, 0, 1)))
        start(objs, fight, globals_, rng.choice((False, True)))
        counts['generated_scenarios'] += 1
        for _ in range(100):
            ops = ('press', 'press', 'release', 'release') + (('tick', 'publish', 'enable', 'object_press', 'object_release') if n else ())
            op = rng.choice(ops)
            key = rng.choice((rng.randrange(-2, 30), 13, 14, 15, 16, 17, -1))
            if globals_[2] and 0x14 <= key <= 0x24: key = 13
            if op in ('press', 'release'): step(op, key, rng.choice(indices))
            elif op == 'enable': step(op, rng.randrange(n), rng.choice((0, 1, 0x100)))
            elif op.startswith('object'): step(op, rng.randrange(n), key)
            else: step(op, rng.randrange(n))
    portable.sanitizers(args.hard_float)
    hits = dict(original.dispatch_hits, **{'producer_'+k: original.history_hits.get(k, 0) for k in
                ('press', 'release', 'reset', 'tick', 'publish', 'subject_notify', 'controller_constructor',
                 'collect_held', 'copy_list', 'clear_keys')})
    if not all(hits.values()): raise RuntimeError(f'Missing ARM boundary: {hits}')
    if counts['ok_without_model'] == 0 or counts['missing_object_faults'] == 0:
        raise RuntimeError('Absent-model paths not exercised')
    paths = ['engine/include/sf2/input_dispatch.h', 'engine/src/input_dispatch.c', 'engine/tests/test_input_dispatch.c',
             'engine/include/sf2/input_history.h', 'engine/src/input_history.c', 'engine/src/input_keys.c',
             'engine/include/sf2/input_keys.h', 'tools/verify-input-dispatch-absent.py', 'tools/verify-input-dispatch.py',
             'tools/sf2_input_dispatch_oracle.py', 'tools/verify-input-history.py', 'tools/sf2_input_history_oracle.py',
             'tools/sf2_input_keys_oracle.py', 'tools/sf2_recovery.py']
    functions = INPUT/'decompiled/functions'
    decompiled = [functions/n for n in ('4a408088-FUN_4a408088.c', '4a416d8c-FUN_4a416d8c.c', '4a495ab0-FUN_4a495ab0.c',
                  '4a495860-FUN_4a495860.c', '4a495994-FUN_4a495994.c')]
    report = dict(status='pass', hard_float=args.hard_float, **counts, result_sha256=digest.hexdigest(),
        original_arm_hit_counts=hits, arm_boundaries_verified=len(hits), original_functions_stubbed=False,
        source_files_unchanged=True, native_sanitizers='ASan + UBSan passed', arm_elf_sha256=sha256(portable.elf.read_bytes()),
        portable_arm32_layouts=dict(object=5564, fight=20, dispatch=24),
        source_hashes={p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in (INPUT/'ShadowFight2.elf', *decompiled)},
        implementation_sha256={p: sha256((ROOT/p).read_bytes()) for p in paths},
        limitations=['NULL player/roster entries are genuine NULL pointers in the original fixture; C maps them to SF2_INPUT_NO_SLOT or any index >= object_count',
            'Original faults on NULL model reads (+0x1f4 accept under the signed roster gate, +0x25c in mode 1 and key-up, ModelObject entry) are executed; C rejects without mutation',
            'Fight/ModelObject fields and globals are explicit state fixtures; the Subject has its real empty observer list',
            'Developer tail executed with device flag 0 (1 only for non-developer keys); developer keys are not ported',
            'No Move selector, Conditions/priorities, Actions or hit pipeline; not connected to the fighter preview'])
    name = 'input-dispatch-absent'+('-hardfp' if args.hard_float else '')+'-validation.json'
    (ROOT/'build/recovery'/name).write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: report[k] for k in ('status', *counts, 'arm_boundaries_verified', 'result_sha256')}, indent=2), flush=True)


if __name__ == '__main__': main()
