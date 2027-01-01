#!/usr/bin/env python3
"""Original Fight key dispatch -> ModelObject filters -> producer, native and ARM11."""
import argparse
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
from sf2_input_keys_assets import condition_keys
from sf2_input_dispatch_oracle import OriginalInputDispatch, BOUNDARIES, PRODUCER

spec = importlib.util.spec_from_file_location('verify_input_history', ROOT/'tools/verify-input-history.py')
H = importlib.util.module_from_spec(spec); spec.loader.exec_module(H)
U, B, P, I = C.c_uint32, C.c_uint8, C.c_void_p, C.c_int32


class Object(C.Structure):
    _fields_ = [('controller', H.State), ('gate_pair', (U*2)*4), ('magic_word', U), ('opaque_664', U),
                ('pending_key', I), ('gate_flag', B*4), ('enabled', B), ('accepts_input', B), ('reserved', B*2)]
class Fight(C.Structure):
    _fields_ = [('mode', I), ('roster_count', U), ('roster', B*4), ('player', B*2), ('active', B),
                ('swap_keys', B), ('big_buttons', B), ('magic_global', B), ('reserved', B*2)]
class Dispatch(C.Structure):
    _fields_ = [('key', I), ('object', U), ('forwarded', U), ('produced', U), ('notification', H.Notification)]
assert (C.sizeof(Object), Object.gate_pair.offset, Object.pending_key.offset, Object.gate_flag.offset,
        C.sizeof(Fight), Fight.player.offset, C.sizeof(Dispatch)) == (5564, 5512, 5552, 5556, 20, 12, 24)
OBJECT_SIZE, MAX_OBJECTS = 5564, 4
NO_OBJECT = 0xffffffff
FLOATS = (0x00000000, 0x80000000, 0x3f800000, 0x40000000, 0x7fc00000, 0xffc00001, 0x7f800000,
          0xff800000, 0x00000001, 0x80000001, 0x7f7fffff, 0x3f800001)


def pack_object(o):
    data = bytearray(H.pack_state(o.controller))
    for pair in o.gate_pair: data.extend(struct.pack('<2I', *pair))
    data.extend(struct.pack('<2Ii4B4B', o.magic_word, o.opaque_664, o.pending_key, *o.gate_flag,
                            o.enabled, o.accepts_input, *o.reserved))
    assert len(data) == OBJECT_SIZE
    return bytes(data)


def unpack_object(data):
    pending, = struct.unpack_from('<i', data, 5552)
    return dict(controller=H.unpack_state(data[:5512]), enabled=data[5560], pending=pending,
                opaque_664=struct.unpack_from('<I', data, 5548)[0])


def object_value(o):
    return dict(controller=H.state_value(o.controller), enabled=o.enabled, pending=o.pending_key,
                opaque_664=o.opaque_664)


def pack_fight(f):
    return struct.pack('<iI4B2B4B2B', f.mode, f.roster_count, *f.roster, *f.player, f.active, f.swap_keys,
                       f.big_buttons, f.magic_global, *f.reserved)


class Portable:
    OBJECTS = 0x10400004
    FIGHT = 0x10408000
    OUT = 0x10408100
    COND = 0x10409000

    def __init__(self, hard, elf=None):
        self.flags = [os.environ.get('CC', 'clang'), '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wconversion',
                      '-I', str(ROOT/'engine/include')]
        self.sources = [str(ROOT/'engine/src'/n) for n in ('input_dispatch.c', 'input_history.c', 'input_keys.c')]
        so = temp_path('libsf2-input-dispatch'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2', '-shared', '-fPIC', *self.sources, '-o', str(so)], check=True)
        self.lib = C.CDLL(str(so))
        L = self.lib
        L.sf2_input_object_init.argtypes = [P]
        L.sf2_input_object_set_enabled.argtypes = [P, U]
        L.sf2_input_object_press.argtypes = [P, B, U, P, P]
        L.sf2_input_object_release.argtypes = [P, U, P, P]
        for n in ('press', 'release'): getattr(L, 'sf2_input_fight_'+n).argtypes = [P, P, C.c_size_t, I, U, P]
        L.sf2_input_history_tick.argtypes = [P]; L.sf2_input_history_publish.argtypes = [P]
        L.sf2_input_frame_view.argtypes = [P, P]
        L.sf2_condition_keys_eval.argtypes = [P, P, P, C.c_size_t, P]
        L.sf2_input_3ds_action_key.argtypes = [U]; L.sf2_input_3ds_action_key.restype = I
        self.elf = elf or ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.elf)
        self.objects = (Object*MAX_OBJECTS)()
        self.fight = Fight()
        self.count = 0

    def sym(self, name): return self.arm.symbols[name]

    def build(self, objects, fight, globals_):
        self.count = len(objects)
        self.arm.uc.mem_write(self.OBJECTS-4, b'\x5a'*(OBJECT_SIZE*MAX_OBJECTS+8))
        for i, spec_ in enumerate(objects):
            o = self.objects[i]
            self.lib.sf2_input_object_init(C.byref(o))
            self.arm.call(self.sym('sf2_input_object_init'), self.OBJECTS+i*OBJECT_SIZE)
            self.configure_object(i, spec_)
        self.configure_fight(fight, globals_)
        self.compare()

    def configure_object(self, i, s):
        o = self.objects[i]
        o.accepts_input, o.enabled, o.pending_key = s['accepts'], s['enabled'], s['pending']
        o.opaque_664, o.magic_word = s['opaque_664'], s['magic_word']
        for k in range(4):
            o.gate_flag[k] = s['gate_flag'][k]; o.gate_pair[k][0], o.gate_pair[k][1] = s['gate_pair'][k]
        o.reserved[:] = [0x5a, 0x5a]
        self.arm.uc.mem_write(self.OBJECTS+i*OBJECT_SIZE, pack_object(o))

    def configure_fight(self, f, globals_):
        x = self.fight
        x.mode, x.roster_count, x.active, x.swap_keys = f['mode'], f['roster_count'], f['active'], f['swap_keys']
        x.roster[:] = (list(f['roster'])+[0]*4)[:4]; x.player[:] = f['player']
        x.big_buttons, x.magic_global = globals_[0], globals_[1]; x.reserved[:] = [0x5a, 0x5a]
        self.arm.uc.mem_write(self.FIGHT, pack_fight(x))

    def compare(self):
        native = [object_value(self.objects[i]) for i in range(self.count)]
        data = bytes(self.arm.uc.mem_read(self.OBJECTS, OBJECT_SIZE*self.count))
        arm = [unpack_object(data[i*OBJECT_SIZE:(i+1)*OBJECT_SIZE]) for i in range(self.count)]
        if native != arm: raise RuntimeError('Native/ARM11 input objects differ')
        if bytes(self.arm.uc.mem_read(self.OBJECTS-4, 4)) != b'\x5a'*4: raise RuntimeError('ARM object canary modified')
        return native

    def fight_call(self, operation, key, index):
        d = Dispatch(0x5a5a5a5a, 0x5a5a5a5a, 0x5a5a5a5a, 0x5a5a5a5a, H.Notification(0x5a5a5a5a, 0x5a5a5a5a))
        before = bytes(d)
        fn = 'sf2_input_fight_'+operation
        rc = getattr(self.lib, fn)(C.byref(self.fight), C.byref(self.objects), self.count, key, index & 0xffffffff, C.byref(d))
        self.arm.uc.mem_write(self.OUT, b'\x5a'*24)
        arc = self.arm_call(fn, self.FIGHT, self.OBJECTS, self.count, key & 0xffffffff, index & 0xffffffff, self.OUT)
        out = bytes(self.arm.uc.mem_read(self.OUT, 24))
        if rc != arc or out != bytes(d): raise RuntimeError(f'Native/ARM11 dispatch differs {operation}/{key}/{index}')
        if rc:
            if bytes(d) != before: raise RuntimeError('Rejected dispatch wrote output')
            return 'fault', None
        trace = []
        if d.forwarded:
            name = 'object_press' if operation == 'press' else 'object_release'
            trace.append(['forward', name, d.object, d.key & 0xffffffff])
        if d.produced: trace.append(['produce', operation, d.object, d.key & 0xffffffff])
        if d.notification.emitted: trace.append(['notify', d.object, d.notification.channel])
        return 'ok', trace

    def arm_call(self, fn, *args):
        return self.arm.call(self.sym(fn), *args) & 0xffffffff

    def object_call(self, operation, i, key, magic_global):
        n, produced = H.Notification(0x5a5a5a5a, 0x5a5a5a5a), U(0x5a5a5a5a)
        nout, pout = self.OUT, self.OUT+8
        self.arm.uc.mem_write(self.OUT, b'\x5a'*12)
        o = C.byref(self.objects[i]); ao = self.OBJECTS+i*OBJECT_SIZE
        if operation == 'press':
            rc = self.lib.sf2_input_object_press(o, magic_global, key & 0xffffffff, C.byref(n), C.byref(produced))
            arc = self.arm_call('sf2_input_object_press', ao, magic_global, key & 0xffffffff, nout, pout)
        else:
            rc = self.lib.sf2_input_object_release(o, key & 0xffffffff, C.byref(n), C.byref(produced))
            arc = self.arm_call('sf2_input_object_release', ao, key & 0xffffffff, nout, pout)
        if rc or arc or list(struct.unpack('<3I', self.arm.uc.mem_read(self.OUT, 12))) != [n.emitted, n.channel, produced.value]:
            raise RuntimeError('Native/ARM11 object filter differs')
        trace = [['forward', 'object_'+operation, i, key & 0xffffffff]]
        if produced.value: trace.append(['produce', operation, i, key & 0xffffffff])
        if n.emitted: trace.append(['notify', i, n.channel])
        return 'ok', trace

    def set_enabled(self, i, value):
        rc = self.lib.sf2_input_object_set_enabled(C.byref(self.objects[i]), value & 0xffffffff)
        arc = self.arm_call('sf2_input_object_set_enabled', self.OBJECTS+i*OBJECT_SIZE, value & 0xffffffff)
        if rc or arc: raise RuntimeError('Input enable rejected')
        return 'ok', []

    def controller_call(self, operation, i):
        fn = 'sf2_input_history_'+operation
        rc = getattr(self.lib, fn)(C.byref(self.objects[i].controller))
        arc = self.arm_call(fn, self.OBJECTS+i*OBJECT_SIZE)
        if rc or arc: raise RuntimeError('Controller operation rejected')
        return 'ok', []

    def load_condition(self, rows):
        infos, arrays, armdata = [], [], bytearray()
        for side, row in enumerate(rows):
            lists = []
            for index, values in enumerate(row[:3]):
                a = (U*len(values))(*values); arrays.append(a)
                lists.append(H.KeyList(C.addressof(a), len(a)))
                ptr = self.COND+0x100+side*0x1000+index*0x400
                if values: self.arm.uc.mem_write(ptr, struct.pack('<'+'I'*len(values), *values))
                armdata.extend(struct.pack('<2I', ptr, len(values)))
            infos.append(H.Info(*lists, row[3])); armdata.extend(struct.pack('<I', row[3]))
        self.arrays = arrays; self.condition = H.Condition(*infos, 0, (B*3)(0x5a, 0x5a, 0x5a))
        self.arm.uc.mem_write(self.COND, bytes(armdata)+b'\0\x5a\x5a\x5a')

    def evaluate(self, i, published, direction, enabled, negate):
        o = self.objects[i]; f = o.controller.published if published else o.controller.current
        view = H.Info(); rc = self.lib.sf2_input_frame_view(C.byref(f), C.byref(view))
        af = self.OBJECTS+i*OBJECT_SIZE+(3648 if published else 1804)
        av = self.COND+0x2200; ctx = av+0x100; scratch = ctx+0x100; out = scratch+0x100
        arc = self.arm_call('sf2_input_frame_view', af, av)
        if rc or arc: raise RuntimeError('Input frame view rejected')
        context = H.Context(C.addressof(view), direction, f.orientation, enabled, (B*2)(0x5a, 0x5a))
        self.condition.negate = negate
        self.arm.uc.mem_write(self.COND+56, bytes([negate]))
        self.arm.uc.mem_write(ctx, struct.pack('<Ii4B', av, direction, f.orientation, enabled, 0x5a, 0x5a))
        used, output = (B*150)(), U(0xa5a5a5a5)
        rc = self.lib.sf2_condition_keys_eval(C.byref(self.condition), C.byref(context), used, 150, C.byref(output))
        arc = self.arm_call('sf2_condition_keys_eval', self.COND, ctx, scratch, 150, out)
        if rc or arc or output.value != self.arm.read32(out): raise RuntimeError('Native/ARM11 live predicate differs')
        return output.value

    def sanitizers(self, hard):
        binary = temp_path('test-input-dispatch-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer', *self.sources,
                       str(ROOT/'engine/tests/test_input_dispatch.c'), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


def default_object(**k):
    o = dict(accepts=1, enabled=1, pending=-1, opaque_664=0xa5a5a5a5, magic_word=0,
             gate_flag=[0, 0, 0, 0], gate_pair=[[0x3f800000, 0x3f800000]]*4)
    o.update(k); return o


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    original, portable = OriginalInputDispatch(), Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(scenarios=0, operations=0, fight_press=0, fight_release=0, object_filter_calls=0,
                  enable_calls=0, controller_calls=0, forwarded=0, produced=0, press_notifications=0,
                  release_notifications=0, pending_writes=0, missing_object_faults=0, swapped_keys=0,
                  generated_scenarios=0, source_moves=0, layout_predicate_cases=0, layout_predicate_true=0,
                  layout_predicate_false=0)
    def record(v): digest.update(json.dumps(v, separators=(',', ':')).encode())
    current = {}
    def start(objects, fight, globals_):
        original.build(objects, fight, globals_); portable.build(objects, fight, globals_)
        expected = original.state()
        if portable.compare() != expected: raise RuntimeError('Input object configuration differs')
        current.update(objects=objects, fight=fight, globals=globals_)
        counts['scenarios'] += 1; record(expected)
    def step(op, *a):
        before = original.state()
        if op in ('press', 'release'):
            expected = original.fight(op, *a); actual = portable.fight_call(op, *a)
            counts['fight_'+op] += 1
        elif op in ('object_press', 'object_release'):
            kind = op.split('_')[1]
            expected = original.object_call(kind, *a)
            actual = portable.object_call(kind, *a, current['globals'][1]); counts['object_filter_calls'] += 1
        elif op == 'enable':
            expected = original.set_enabled(*a); actual = portable.set_enabled(*a); counts['enable_calls'] += 1
        else:
            expected = original.controller_call(op, *a); actual = portable.controller_call(op, *a)
            counts['controller_calls'] += 1
        after = original.state()
        if expected[0] == 'fault':
            if actual[0] != 'fault' or after != before: raise RuntimeError(f'Fault path differs {op}{a}')
            counts['missing_object_faults'] += 1
            actual = expected = ('fault', None)
        if expected != actual: raise RuntimeError(f'Dispatch trace mismatch {op}{a}: {expected} vs {actual}')
        if portable.compare() != after: raise RuntimeError(f'Dispatch state mismatch {op}{a}')
        counts['operations'] += 1
        for event in expected[1] or []:
            if event[0] == 'forward' and op in ('press', 'release'): counts['forwarded'] += 1
            if event[0] == 'produce': counts['produced'] += 1
            if event[0] == 'notify': counts['press_notifications' if event[2] == 0 else 'release_notifications'] += 1
        if op == 'press' and current['fight']['mode'] == 1 and expected[0] == 'ok':
            if [o['pending'] for o in before] != [o['pending'] for o in after]: counts['pending_writes'] += 1
        record([op, list(a), expected, after])
    fight2 = dict(active=1, swap_keys=0, mode=2, player=[0, 1], roster=[0, 1, 2, 3], roster_count=2)
    keys = list(range(-2, 41))+[0x7fffffff, -0x80000000, 150, 151]
    # 1. Direct ModelObject gates: every key over flag/value/magic combinations.
    pairs = [(a, b) for a in FLOATS for b in (a, 0x3f800000, 0x80000000, 0x00000000)]
    for gi, (flags, pair) in enumerate([([1, 1, 1, 1], p) for p in pairs]+[([0, 0, 0, 0], (0x7fc00000, 1))]):
        for magic_word, magic_global in ((0, 0), (1, 0), (0, 1), (0x80000000, 0)):
            obj = default_object(gate_flag=flags, gate_pair=[list(pair)]*4, magic_word=magic_word, enabled=gi % 5 != 4)
            start([obj], fight2, (1, magic_global, 0))
            for key in (13, 14, 15, 16, 17, 18, 12, 0, -1):
                step('object_press', 0, key)
            for key in (13, 14, 15, 16, 17, 18):
                step('object_release', 0, key)
            step('tick', 0)
    # 2. Fight dispatch matrix: swap/accept/big/mode/enabled/index/developer flag.
    for swap in (0, 1):
        for accepts in (0, 1):
            for big in (0, 1):
                for mode in (0, 1, 2, 3, -1):
                    for developer in (0, 1):
                        objs = [default_object(accepts=accepts), default_object(accepts=1-accepts, enabled=0),
                                default_object(), default_object(pending=7)]
                        fight = dict(fight2, swap_keys=swap, mode=mode, roster_count=4)
                        start(objs, fight, (big, 0, developer))
                        for index in (0, 1, 2, 3):
                            for key in keys:
                                if developer and 0x14 <= key <= 0x24: continue
                                step('press', key, index)
                                if swap and accepts and key in range(1, 13): counts['swapped_keys'] += 1
                            for key in keys:
                                if developer and 0x14 <= key <= 0x24: continue
                                step('release', key, index)
                            step('tick', index)
                            step('publish', index)
    # 3. Missing objects, signed index gate, roster sizes, inactive fight.
    for active in (0, 1):
        for mode in (1, 2, 0):
            for count in (0, 1, 2, 3, 4):
                fight = dict(fight2, active=active, mode=mode, roster_count=count, roster=[2, 1, 0, 2])
                start([default_object(), default_object(), default_object()], fight, (1, 1, 0))
                for index in (0, 1, 2, 3, 4, 5, 0x7fffffff, 0x80000000, 0xffffffff):
                    for key in (13, 3, -1, 10):
                        step('press', key, index); step('release', key, index)
                step('enable', 0, 0); step('press', 13, 0); step('enable', 0, 0x100); step('press', 13, 0)
    # 4. Enable values and pending-key recording across modes.
    for value in (0, 1, 0xff, 0x100, 0x80000000, 0xffffffff):
        start([default_object(pending=-1), default_object(pending=13)], dict(fight2, mode=1), (1, 0, 0))
        for key in (3, 13, 5, -1, 13):
            step('press', key, 0); step('press', key, 1)
        step('release', 13, 1); step('release', 3, 0); step('release', -1, 0)
        step('enable', 0, value); step('enable', 1, value)
        step('object_press', 0, 13); step('object_release', 0, 13)
    # 5. Generated sequences mixing every entry point without resets.
    rng = random.Random(1938100010941)
    for index in range(96):
        n = 1+index % 4
        objs = [default_object(accepts=rng.choice((0, 1, 1, 255)), enabled=rng.choice((0, 1, 1, 2)),
                               pending=rng.choice((-1, -1, 3, 13)), magic_word=rng.choice((0, 0, 1)),
                               gate_flag=[rng.choice((0, 1, 255)) for _ in range(4)],
                               gate_pair=[[rng.choice(FLOATS), rng.choice(FLOATS)] for _ in range(4)]) for _ in range(n)]
        roster_count = rng.randrange(n+1)
        fight = dict(active=rng.choice((0, 1, 1, 1)), swap_keys=rng.choice((0, 1, 2)), mode=rng.choice((1, 2, 2, 2, 0)),
                     player=[rng.randrange(n), rng.randrange(n)], roster=[rng.randrange(n) for _ in range(4)],
                     roster_count=roster_count)
        start(objs, fight, (rng.choice((0, 1)), rng.choice((0, 1)), rng.choice((0, 0, 1))))
        counts['generated_scenarios'] += 1
        for _ in range(120):
            op = rng.choice(('press', 'press', 'press', 'release', 'release', 'tick', 'publish', 'enable',
                             'object_press', 'object_release'))
            key = rng.choice((rng.randrange(-2, 30), 13, 14, 15, 16, 17, 1, 3, 5))
            if current['globals'][2] and op == 'release' and 0x14 <= key <= 0x24: key = 13
            if op in ('press', 'release'):
                index = rng.choice((0, 1, rng.randrange(n) if roster_count else 0, rng.randrange(6)))
                step(op, key, index)
            elif op == 'enable': step(op, rng.randrange(n), rng.choice((0, 1, 0x100, 0xffffffff)))
            elif op.startswith('object'): step(op, rng.randrange(n), key)
            else: step(op, rng.randrange(n))
    # 6. Project 3DS action layout -> Fight -> filters -> producer -> real source Keys.
    layout = [portable.lib.sf2_input_3ds_action_key(i) for i in range(6)]
    arm_layout = [portable.arm_call('sf2_input_3ds_action_key', i) for i in range(6)]
    if layout != [13, 14, 16, 15, -1, -1] or [v if v < 0x80000000 else v-(1 << 32) for v in arm_layout] != layout:
        raise RuntimeError('3DS action layout differs')
    source = INPUT/'unpacked/files/assets/animations/moves.xml'; before_source = sha256(source.read_bytes())
    root, _ = preprocess(ET.parse(source).getroot())
    A, Bk = layout[0], layout[1]
    moves = {'UpperCut': [A], 'FrontKick': [Bk], 'LowKick': [Bk]}
    directions = {'Up': 1, 'Forward': 3, 'Down': 5, 'Back': 7}
    for name, actions in moves.items():
        node = next(m for m in root.iter('Move') if m.get('Name') == name).find('Conditions/Keys')
        rows = original.load(node)
        if rows != condition_keys(node): raise RuntimeError('Original source Keys differ')
        portable.load_condition(rows); counts['source_moves'] += 1
        for direction_key in directions.values():
            for swap in (0, 1):
                for gate_open in (1, 0):
                    pair = [0x3f800000, 0x3f800000] if gate_open else [0x3f000000, 0x3f800000]
                    obj = default_object(gate_flag=[1, 1, 1, 1], gate_pair=[pair]*4)
                    start([obj, default_object()], dict(fight2, swap_keys=swap), (1, 0, 0))
                    for op, key in [('press', direction_key)]+[('press', k) for k in actions]+[('publish', None)]:
                        step(op, key, 0) if key is not None else step(op, 0)
                        for published, direction, enabled, negate in ((False, 1, 1, 0), (True, 1, 1, 0), (False, -1, 1, 0), (True, -1, 1, 1)):
                            expected = original.evaluate(0, published, direction, enabled, negate)
                            actual = portable.evaluate(0, published, direction, enabled, negate)
                            if actual != expected: raise RuntimeError(f'Layout -> live Keys differs {name}')
                            counts['layout_predicate_cases'] += 1
                            counts['layout_predicate_true' if actual else 'layout_predicate_false'] += 1
                            record([name, direction_key, swap, gate_open, published, direction, negate, actual])
                    step('release', direction_key, 0); step('tick', 0)
    portable.sanitizers(args.hard_float)
    hits = dict(original.dispatch_hits, **{'producer_'+k: original.history_hits.get(k, 0) for k in
                ('press', 'release', 'reset', 'tick', 'publish', 'subject_notify', 'controller_constructor',
                 'collect_held', 'copy_list', 'clear_keys')})
    if not all(hits.values()) or before_source != sha256(source.read_bytes()):
        raise RuntimeError(f'Missing ARM boundary/source mutated: {hits}')
    paths = ['engine/include/sf2/input_dispatch.h', 'engine/src/input_dispatch.c', 'engine/tests/test_input_dispatch.c',
             'engine/include/sf2/input_history.h', 'engine/src/input_history.c', 'engine/src/input_keys.c',
             'engine/include/sf2/input_keys.h', 'tools/verify-input-dispatch.py', 'tools/sf2_input_dispatch_oracle.py',
             'tools/verify-input-history.py', 'tools/sf2_input_history_oracle.py', 'tools/sf2_input_keys_oracle.py',
             'tools/sf2_input_keys_assets.py', 'tools/sf2_move_document.py', 'tools/sf2_recovery.py']
    functions = INPUT/'decompiled/functions'
    decompiled = [functions/n for n in ('4a408088-FUN_4a408088.c', '4a416d8c-FUN_4a416d8c.c', '4a495860-FUN_4a495860.c',
                  '4a495994-FUN_4a495994.c', '4a495138-FUN_4a495138.c', '4a495ab0-FUN_4a495ab0.c',
                  '4a67ab68-FUN_4a67ab68.c', '4a6ae0f0-FUN_4a6ae0f0.c', '4a416ba0-FUN_4a416ba0.c', '4a1c7510-FUN_4a1c7510.c')]
    report = dict(status='pass', hard_float=args.hard_float, **counts, result_sha256=digest.hexdigest(),
        original_arm_hit_counts=hits, arm_boundaries_verified=len(hits), original_functions_stubbed=False,
        source_files_unchanged=True, native_sanitizers='ASan + UBSan passed', arm_elf_sha256=sha256(portable.elf.read_bytes()),
        portable_arm32_layouts=dict(object=5564, fight=20, dispatch=24),
        source_hashes={p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in (source, INPUT/'ShadowFight2.elf', *decompiled)},
        implementation_sha256={p: sha256((ROOT/p).read_bytes()) for p in paths},
        limitations=['Fight/ModelObject fields and globals 4a8f4072/4a90ca34/4a8fa441 are explicit state fixtures, not replies',
            'Bounded roster (4) and 150-button controller; caller-owned objects; no reentry/concurrent mutation',
            'Developer tail 4a416ba0 executed with device flag 4a8fa441=0 (and =1 only for non-developer keys); developer keys not ported',
            'Missing-object paths: original faults (executed), C rejects before mutation',
            'Pending key +0x25c recorded only; its consumer and ModelObject update 4a49b21c remain open',
            'A/B/X/Y -> 13/14/16/15 is a project layout rule, not original code; directions are not mapped to 3DS buttons',
            'Real Subject has an empty observer list; no Move selector, Conditions/priorities, Actions or hit pipeline',
            'Not connected to fighter preview; C++ allocator arena has no reuse, not a device memory budget'])
    name = 'input-dispatch'+('-hardfp' if args.hard_float else '')+'-validation.json'
    (ROOT/'build/recovery'/name).write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: report[k] for k in ('status', *counts, 'arm_boundaries_verified', 'result_sha256')}, indent=2), flush=True)


if __name__ == '__main__': main()
