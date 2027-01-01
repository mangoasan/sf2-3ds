#!/usr/bin/env python3
"""Deferred Move path of ModelObject::update 0x4a49b21c against the genuine
SF2 1.9.38 ARM code: 0x4a494c18 -> vtable+0xc 0x4a4940bc -> 0x4a4511a4, then
the verified frame prelude and pose-gated block, up to 0x4a49b308.

Each scenario starts the genuine pose loop on a real Shadow/Kenji Move,
advances it, builds the ModelObject fixture around it (genuine vtable,
controller from 0x4a48dcc0) and copies the complete guest state (264-byte
ModelAnimation, working frames, curve vectors, ModelScene nodes, live
interval/edge vectors, ModelObject fields, gates, controller) into the
portable C. Then the original update runs from its entry and native C and
the ARM11 build (softfp or hardfp) must reproduce every field, the
notification stream (channels 0..4), the call path and the diagnostics bit
for bit, frame after frame. States that reach unported code (+0x218 ->
0x4a4950d4, the +0x6f8 physics arm -> 0x4a4a0bd0, the idle start
0x4a49aff0) are probed on the original and must be refused by C with no
write. The direct virtual 0x4a4940bc (as called by 0x4a4a1138) is compared
separately.
"""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_model_assets import compile_model_scene
from sf2_attack_assets import compile_attacks as build_attacks_image
from sf2_model_animation_play_oracle import FOREIGN_PRIORITY
from sf2_model_update_play_oracle import OriginalModelUpdatePlay, UPDATE_BOUNDARIES


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VP = load('verify_model_animation_play', 'tools/verify-model-animation-play.py')
H = load('verify_input_history', 'tools/verify-input-history.py')
PL = VP.PL
NONE = 0xffffffff
ANCHOR_MISSING = 0xfffffffe
ENDED = 116
NODE_STRIDE = 64
STORAGE_POINTS = 0x100000 // 12
CURVE_POINTS = 0x100000 // 12
BUF_CAP = 64
CONTROLLER_SIZE = 5512
ARGUMENT, UNSUPPORTED = 2, 6


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def fbits(value):
    return struct.unpack('<I', struct.pack('<f', value))[0]


# ---------------------------------------------------------------- layouts

def pack_struct(fields, ptr):
    """fields: (code, value); P pointer, Z size_t, I/i/f 32-bit, B byte. C layout for ptr size."""
    out = bytearray()
    widest = 1
    for code, value in fields:
        size = ptr if code in 'PZ' else (1 if code == 'B' else 4)
        widest = max(widest, size)
        out.extend(bytes(-len(out) % size))
        fmt = {'P': 'Q' if ptr == 8 else 'I', 'Z': 'Q' if ptr == 8 else 'I',
               'I': 'I', 'i': 'i', 'f': 'f', 'B': 'B'}[code]
        out.extend(struct.pack('<' + fmt, value))
    out.extend(bytes(-len(out) % widest))
    return bytes(out)


def state_bytes(st):
    p = st['pending']
    pr = st['prelude']
    g = st['gates']
    return (struct.pack('<I', st['transition']) + struct.pack('<3IiB3x', p[0], p[1], p[2], p[4], p[3]) +
            struct.pack('<2I', *st['members']) + struct.pack('<i5I2B2x', *pr) + struct.pack('<4B', *g, 0))


def unpack_state(raw):
    transition, = struct.unpack_from('<I', raw, 0)
    move, sign, w710, frame, resume = struct.unpack_from('<3IiB', raw, 4)
    members = list(struct.unpack_from('<2I', raw, 24))
    prelude = list(struct.unpack_from('<i5I2B', raw, 32))
    gates = list(raw[60:63])
    return dict(transition=transition, pending=[move, sign, w710, resume, frame], members=members,
                prelude=prelude, gates=gates)


def unpack_result(raw):
    play = struct.unpack_from('<I4B3I5B', raw, 0)
    return dict(flushed=play[0], played=play[1], empty=play[2], priority=play[3], sign_diag=play[4],
                returned=play[5], sign=play[6], seed=play[7], physics_cleared=play[8], default_sign=play[9],
                member_cleared=play[10], play_called=play[11], pending_cleared=play[12],
                prelude=list(raw[28:32]), pose=list(raw[36:41]), latch_checked=raw[44])


# ---------------------------------------------------------------- machines

class NativeMachine:
    name = 'native'
    ptr = 8

    def __init__(self, lib, size=6 << 20):
        self.lib = lib
        self.buf = C.create_string_buffer(size)
        self.base = C.addressof(self.buf)
        self.size = size
        self.events = []

        @PL.EVENT_FN
        def on_event(ctx, loop, channel, payload, acts_ptr, count):
            acts = tuple(C.cast(acts_ptr, C.POINTER(C.c_uint32))[i] for i in range(count)) if count else ()
            playing, pending, changed = struct.unpack('<3I', C.string_at(loop + 104, 12))
            self.events.append((channel, payload, acts, playing, pending, changed))

        self.on_event = on_event
        self.observer_fn = C.cast(on_event, C.c_void_p).value
        self.reset()

    def reset(self):
        C.memset(self.buf, 0, self.size)
        self.cursor = 0

    def alloc(self, n):
        self.cursor = (self.cursor + 15) & ~15
        address = self.base + self.cursor
        self.cursor += max(n, 4)
        require(self.cursor <= self.size, 'native arena exhausted')
        return address

    def write(self, address, data):
        C.memmove(address, data, len(data))

    def read(self, address, n):
        return C.string_at(address, n)

    def call(self, name, sig, *args):
        fn = getattr(self.lib, name)
        fn.restype = C.c_int
        fn.argtypes = [{'p': C.c_void_p, 'u': C.c_uint32, 'i': C.c_int32, 'z': C.c_size_t}[c] for c in sig]
        return fn(*[a if c != 'p' else (a or None) for c, a in zip(sig, args)])


class ArmMachine:
    name = 'arm11'
    ptr = 4
    BASE, LIMIT = 0x10100000, 0x10800000
    STUB = 0x10002800

    def __init__(self, path):
        self.arm = Arm11Reader(path)
        self.events = []
        self.arm.uc.mem_write(self.STUB, b'\x1e\xff\x2f\xe1' * 4)
        self.arm.uc.hook_add(UC_HOOK_CODE, self._on_event, begin=self.STUB, end=self.STUB)
        self.observer_fn = self.STUB
        for symbol in ('sf2_model_update_frame', 'sf2_model_object_play', 'sf2_model_object_pending_play'):
            require(symbol in self.arm.symbols, f'ARM11 ELF lacks {symbol}')
        self.reset()

    def _on_event(self, uc, address, size, ctx):
        loop = uc.reg_read(UC_ARM_REG_R1)
        channel, payload = uc.reg_read(UC_ARM_REG_R2), uc.reg_read(UC_ARM_REG_R3)
        acts_ptr, count = struct.unpack('<2I', uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 8))
        acts = tuple(struct.unpack(f'<{count}I', uc.mem_read(acts_ptr, count * 4))) if count else ()
        playing, pending, changed = struct.unpack('<3I', uc.mem_read(loop + 104, 12))
        self.events.append((channel, payload, acts, playing, pending, changed))

    def reset(self):
        self.arm.uc.mem_write(self.BASE, bytes(self.LIMIT - self.BASE))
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


# ---------------------------------------------------------------- portable world

class World:
    """One machine's copy of the scenario: built from genuine guest state."""

    def __init__(self, m, sfm_bytes, meta):
        self.m = m
        m.reset()
        p = m.ptr
        self.node_count = meta['node_count']
        sfm = m.alloc(len(sfm_bytes))
        m.write(sfm, sfm_bytes)
        self.asset, self.runtime = m.alloc(512), m.alloc(1024)
        require(m.call('sf2_model_scene_open', 'ppz', self.asset, sfm, len(sfm_bytes)) == 0,
                f'{m.name}: model open')
        caps, tris = max(1, meta['capsule_count']), max(1, meta['triangle_count'])
        self.nodes = m.alloc(self.node_count * NODE_STRIDE)
        edges, capsules = m.alloc(meta['edge_count'] * 64), m.alloc(caps * 32)
        triangles, pairs = m.alloc(tris * 20), m.alloc(self.node_count * 8)
        require(m.call('sf2_model_scene_build', 'pppzpzpzpzpzp', self.asset, self.runtime, self.nodes,
                       self.node_count, edges, meta['edge_count'], capsules, caps, triangles, tris, pairs,
                       self.node_count, 0) == 0, f'{m.name}: model build')
        self.base_nodes = m.read(self.nodes, self.node_count * NODE_STRIDE)
        self.storage = m.alloc(STORAGE_POINTS * 12)
        self.curves = m.alloc(CURVE_POINTS * 12)
        self.working = m.alloc(32)
        self.animation = m.alloc(264)
        self.lists = [m.alloc(BUF_CAP * 4) for _ in range(4)]
        self.buffers = m.alloc(64)
        m.write(self.buffers, pack_struct([(c, v) for a in self.lists for c, v in (('P', a), ('Z', BUF_CAP))], p))
        self.observer = m.alloc(16)
        m.write(self.observer, pack_struct([('P', 0), ('P', m.observer_fn)], p))
        self.mview = m.alloc(16)
        m.write(self.mview, pack_struct([('P', self.runtime), ('I', NONE)], p))
        self.controller = m.alloc(CONTROLLER_SIZE)
        m.call('sf2_input_history_init', 'p', self.controller)   # void
        self.state = m.alloc(64)
        self.result = m.alloc(64)
        self.scene = m.alloc(64)
        self.target = m.alloc(64)
        self.frame = m.alloc(96)
        self.inputs = m.alloc(64)
        self.moves = {}

    def add_move(self, key, mv_rows, anim_bytes, fields, spec, byte_9c):
        """Sf2PoseMove rows plus the play Move (Sf2ModelAnimationMove + Sf2ModelPlayMove)."""
        m, p = self.m, self.m.ptr
        rows = mv_rows
        ivs = m.alloc(len(rows['ivs']))
        if rows['ivs']:
            m.write(ivs, rows['ivs'])
        iv_atk = m.alloc(4 * len(rows['iv_atk']))
        if rows['iv_atk']:
            m.write(iv_atk, struct.pack(f"<{len(rows['iv_atk'])}I", *rows['iv_atk']))
        acts = m.alloc(len(rows['acts']))
        if rows['acts']:
            m.write(acts, rows['acts'])
        attacks = 0
        if rows['sfa']:
            sfa = m.alloc(len(rows['sfa']))
            m.write(sfa, rows['sfa'])
            attacks = m.alloc(128)
            require(m.call('sf2_attacks_open', 'ppz', attacks, sfa, len(rows['sfa'])) == 0, f'{m.name}: sfa')
        pose = m.alloc(64)
        m.write(pose, pack_struct([('I', rows['first']), ('I', rows['last']), ('P', ivs if rows['iv_count'] else 0),
                                   ('I', rows['iv_count']), ('P', attacks), ('P', iv_atk if attacks else 0),
                                   ('P', acts if rows['act_count'] else 0), ('I', rows['act_count'])], p))
        data = m.alloc(len(anim_bytes))
        m.write(data, anim_bytes)
        anim = m.alloc(32)
        require(m.call('sf2_anim_open', 'ppz', anim, data, len(anim_bytes)) == 0, f'{m.name}: anim open')
        spec_addr = m.alloc(64)
        m.write(spec_addr, VP.spec_bytes(spec))
        mfields = m.alloc(128)
        m.write(mfields, pack_struct([('P', anim), ('P', spec_addr)] + [('I', fields[k]) for k in VP.MOVE_INTS] +
                                     [('f', v) for v in fields['velocity']] +
                                     [('f', v) for v in fields['acceleration']], p))
        pmove = m.alloc(16)
        m.write(pmove, pack_struct([('P', mfields), ('I', byte_9c)], p))
        self.moves[key] = dict(pose=pose, play=pmove)

    def load_state(self, pre, curves, records, pairs, actors, st):
        m, p = self.m, self.m.ptr
        m.write(self.nodes, VP.scene_nodes_image(records, self.base_nodes))
        m.write(self.animation, pre['animation'])
        if pre['points']:
            m.write(self.storage, pre['points'])
        m.write(self.working, pack_struct([('P', self.storage), ('I', pre['frames']), ('I', pre['per']),
                                           ('I', 0), ('I', 0)], p))
        if curves:
            m.write(self.curves, curves)
        for address, values in zip(self.lists, (pre['active'], pre['ending'], pre['attacking'], ())):
            m.write(address, struct.pack(f'<{BUF_CAP}I', *(list(values) + [0] * (BUF_CAP - len(values)))))
        flat = [v for pair in pairs for v in pair]
        pairs_addr = m.alloc(4 * max(1, len(flat)))
        if flat:
            m.write(pairs_addr, struct.pack(f'<{len(flat)}I', *flat))
        views = []
        for slot in ('enemy', 'parent'):
            actor = actors[slot]
            if actor is None:
                views.append(0)
                continue
            image = VP.actor_nodes_image(actor['nodes'])
            nodes = m.alloc(len(image))
            if image:
                m.write(nodes, image)
            view = m.alloc(64)
            m.write(view, pack_struct([('P', nodes if actor['nodes'] else 0), ('I', len(actor['nodes'])),
                                       ('I', actor['pivot']), ('I', actor['mirrored'])] +
                                      [('f', v) for v in actor['alignment']] + [('f', v) for v in actor['walls']] +
                                      [('I', 1)], p))
            views.append(view)
        m.write(self.scene, pack_struct([('P', self.nodes), ('I', self.node_count), ('P', pairs_addr),
                                         ('I', len(pairs)), ('P', self.storage), ('Z', STORAGE_POINTS),
                                         ('P', views[0]), ('P', views[1])], p))
        m.write(self.target, pack_struct([('P', self.animation), ('P', self.working), ('P', self.scene),
                                          ('P', self.buffers), ('P', self.observer)], p))
        m.write(self.state, state_bytes(st))
        m.write(self.controller, H.pack_state(st['controller_struct']))

    def update(self, current, pending, frame_time, factor):
        m, p = self.m, self.m.ptr
        m.write(self.frame, pack_struct([('P', self.animation), ('P', self.working), ('P', self.nodes),
                                         ('I', self.node_count), ('P', self.curves), ('Z', CURVE_POINTS),
                                         ('I', 0), ('P', self.moves[current]['pose']), ('P', self.mview),
                                         ('P', self.buffers), ('P', self.observer)], p))
        pm = self.moves.get(pending)
        m.write(self.inputs, pack_struct([('P', self.target), ('P', self.frame), ('P', pm['play'] if pm else 0),
                                          ('P', pm['pose'] if pm else 0), ('P', self.nodes),
                                          ('I', self.node_count), ('I', frame_time), ('I', factor),
                                          ('P', self.controller)], p))
        m.write(self.result, b'\xee' * 48)
        m.events.clear()
        rc = m.call('sf2_model_update_frame', 'ppp', self.state, self.inputs, self.result)
        return rc, self.observed()

    def pending_only(self, pending):
        m = self.m
        m.write(self.result, b'\xee' * 28)
        m.events.clear()
        pm = self.moves[pending]['play'] if pending else 0
        rc = m.call('sf2_model_object_pending_play', 'pppppp', self.state + 4, self.state + 60, self.state + 24,
                    self.target, pm, self.result)
        return rc, self.observed()

    def virtual(self, move, sign, resume, frame):
        m = self.m
        m.write(self.result, b'\xee' * 28)
        m.events.clear()
        st = unpack_state(m.read(self.state, 64))
        gates = m.alloc(4)
        m.write(gates, bytes(st['gates']) + b'\0')
        members = self.state + 24
        rc = m.call('sf2_model_object_play', 'ppppuuip', gates, members, self.target,
                    self.moves[move]['play'], sign, resume, frame, self.result)
        return rc, self.observed()

    def observed(self):
        m, p = self.m, self.m.ptr
        animation = m.read(self.animation, 264)
        ac, ec, kc = struct.unpack_from('<3I', animation, 160)
        frames, per = struct.unpack('<2I', m.read(self.working + p, 8))

        def lst(address, n):
            return list(struct.unpack(f'<{n}I', m.read(address, 4 * n))) if n else []

        return dict(animation=animation, frames=frames, per=per,
                    points=m.read(self.storage, frames * per * 12) if frames else b'',
                    nodes=VP.scene_nodes_records(m.read(self.nodes, self.node_count * NODE_STRIDE),
                                                 self.node_count),
                    active=lst(self.lists[0], ac), ending=lst(self.lists[1], ec),
                    attacking=lst(self.lists[2], kc), events=list(m.events),
                    state=unpack_state(m.read(self.state, 64)),
                    controller=H.unpack_state(m.read(self.controller, CONTROLLER_SIZE)),
                    result=m.read(self.result, 48))


# ---------------------------------------------------------------- guest helpers

def guest_curves(o, loop_bytes):
    """+0x118 element vectors as the node-major C curve buffer."""
    samples = struct.unpack_from('<I', loop_bytes, 84)[0]     # player.curve_samples
    sample_index = struct.unpack_from('<I', loop_bytes, 40)[0]  # player.step.sample_index
    pb = o.PB_ADDR
    begin, end = o.read32(pb + 0x118), o.read32(pb + 0x11c)
    out = bytearray()
    for e in range(begin, end, 12):
        b, en = o.read32(e), o.read32(e + 4)
        data = bytes(o.uc.mem_read(b, en - b)) if en > b else b''
        if samples and sample_index < samples:
            require(len(data) == samples * 12, 'curve element size differs from curve_samples')
        out.extend(data[:samples * 12].ljust(samples * 12, b'\0'))
    return bytes(out)


def controller_struct(snapshot):
    ctrl = H.State()
    for i, (physical, logical, held) in enumerate(snapshot['buttons']):
        ctrl.buttons[i].physical, ctrl.buttons[i].logical, ctrl.buttons[i].held = physical, logical, held
    ctrl.button_count = len(snapshot['buttons'])
    for name in ('current', 'published'):
        frame = getattr(ctrl, name)
        rows = snapshot[name]
        for k, key in enumerate(('tap', 'hold', 'release')):
            for j, v in enumerate(rows[k]):
                getattr(frame, key)[j] = v
            setattr(frame, key + '_count', len(rows[k]))
        frame.disjoint = rows[3]
        for j, v in enumerate(rows[4]):
            frame.opaque[j] = v
        frame.orientation = rows[5]
    for j, v in enumerate(snapshot['recent']):
        ctrl.recent[j] = v
    ctrl.recent_count = len(snapshot['recent'])
    ctrl.frame_ticks, ctrl.recent_ticks = snapshot['frame_ticks'], snapshot['recent_ticks']
    return ctrl


class DiagCase:
    def __init__(self, spec, move, pairs):
        self.spec, self.move, self.pairs = spec, move, pairs


def expected_path(pre_state, res, transition_ok=True):
    path = ['pending'] if transition_ok else []
    if res['physics_cleared']:
        path.append('physics_clear')
    if pre_state['pending'][0]:
        path.append('virtual')
    if res['default_sign']:
        path.append('default_sign')
    if res['member_cleared']:
        path.append('member_clear')
    if res['play_called']:
        path += ['play_log', 'play']
    if res['latch_checked']:
        path.append('current_move')
    return path


def expected_prelude_trace(res):
    trace = ['frame_time'] * (1 if res['prelude'][1] else 2)
    if res['prelude'][2]:
        trace.append('bounds_query')
    if res['prelude'][3]:
        trace.append('bounds_write')
    return trace


POSE_NAMES = ('pose', 'tick', 'playing', 'physics_query', 'physics_frame')


def compare(label, got, want, keys):
    # With zero working frames the original views vector is empty (no node
    # count); the portable Sf2AnimWorking keeps node_count, which is unused.
    if got.get('frames') == 0 and want.get('frames') == 0:
        got = dict(got, per=want['per'])
    VP.compare(label, got, want, keys)


# ---------------------------------------------------------------- scenarios

FR = dict(pose=1, accept=1, physics=0, factor=1, latch=0, countdown=40, fade=fbits(0.5), time=fbits(1 / 60),
          limits=(fbits(-400.0), fbits(400.0)), bounds=(fbits(-1.0), fbits(1.0)), idle=0)


def frames(*specs):
    return [dict(FR, **s) for s in specs]


SCENARIOS = [
    dict(name='switch-frontkick-default-sign', fighter='shadow', prev='UpperCut', mode=0, physics=0, mirrored=0,
         wall='near', ticks='end', target='FrontKick', sign=0, resume=0, frame=-1, byte_9c=0, align='heel',
         anchor='NHeel_1', priority='none', player_byte=1, visual34=0x11223344, member24=0x55667788,
         frames=frames(dict(), dict(factor=2), dict(), dict(accept=0), dict(factor=3), dict(), dict(), dict()),
         run_to_end=400),
    dict(name='same-resume-physics-cleared', fighter='shadow', prev='UpperCut', mode=1, physics=0, mirrored=0,
         wall='near', ticks=6, target='same', sign=0xff, resume=1, resume_start=4, byte_9c=1, align='heel',
         anchor=None, priority='foreign', physics_byte=1, visual34=0xcafef00d, member24=7,
         frames=frames(dict(physics=1), dict(), dict(factor=2), dict(), dict(), dict())),
    dict(name='kenji-gate-closed-retry', fighter='kenji', prev='FrontKick', mode=0, physics=0, mirrored=1,
         wall='tight', ticks='end', target='LowKick', sign=0, resume=0, frame=-1, byte_9c=0, align='wall',
         anchor='NHeel_1', priority='ref', visual34=0x1234, member24=0x5678,
         frames=frames(dict(pose=0), dict(pose=0, physics=1), dict(pose=0, accept=0), dict(), dict(factor=2),
                       dict(), dict())),
    dict(name='kenji-enemy-sign-word', fighter='kenji', prev='UpperCut', mode=1, physics=0, mirrored=0,
         wall='near', ticks='end', target='LowKick', sign=0x101, resume=0, frame=2, byte_9c=0,
         align='enemy_nodes', anchor='NHeel_1', priority='same', enemy=True, word_710=0x99,
         frames=frames(dict(accept=0), dict(), dict(), dict(factor=2), dict(), dict())),
    dict(name='latch-without-physics', fighter='shadow', prev='LowKick', mode=0, physics=0, mirrored=0,
         wall='tight', ticks=3, target=None, align='heel', anchor='NHeel_1', priority='none',
         frames=frames(dict(latch=1), dict(latch=1, countdown=-1), dict(), dict(factor=2), dict()),
         direct=[dict(kind='physics'), dict(kind='gate'), dict(kind='play', sign=0, resume=0, frame=-1)]),
    dict(name='latch-physics-stop', fighter='shadow', prev='UpperCut', mode=0, physics=1, mirrored=0,
         wall='near', ticks=4, target=None, align='heel', anchor=None, priority='none',
         probe_first=dict(kind='latch', frame=dict(latch=1)),
         frames=frames(dict(), dict(physics=1), dict(physics=1, factor=2), dict())),
    dict(name='transition-stop-then-play', fighter='kenji', prev='FrontKick', mode=1, physics=0, mirrored=0,
         wall='near', ticks=5, target='same', sign=0x80, resume=0, frame=3, byte_9c=1, align='heel',
         anchor='NHeel_1', priority='none', probe_first=dict(kind='transition', frame=dict()),
         frames=frames(dict(), dict(), dict(factor=2), dict())),
    dict(name='empty-pending-retained', fighter='shadow', prev='UpperCut', mode=0, physics=0, mirrored=0,
         wall='near', ticks=0, target='empty', sign=0x80, resume=0, frame=-1, byte_9c=0, align='heel',
         anchor=None, priority='foreign',
         frames=frames(dict(mode='pending_only'), dict(mode='pending_only', physics=1), dict(pose=0))),
    dict(name='looped-sign-low-byte-zero', fighter='shadow', prev='StanceIdle', looped=1, mode=0, physics=0,
         mirrored=0, wall='near', ticks=7, target='same', sign=0x100, resume=0, frame=-1, byte_9c=0,
         align='none', anchor=None, priority='none', pivot_pre=7,
         frames=frames(dict(), dict(), dict(factor=2), dict())),
    dict(name='idle-after-play-stop', fighter='kenji', prev='UpperCut', mode=0, physics=0, mirrored=0,
         wall='tight', ticks=2, target='same', sign=1, resume=0, frame=-1, byte_9c=0, align='heel',
         anchor='NHeel_1', priority='none', frames=frames(dict(), dict(countdown=1)),
         probe_last=dict(kind='idle', frame=dict(countdown=0, rearm=0xff))),
]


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
    lib_path = temp_path('libsf2-model-update-play-native' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    arm_path = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float
                                         else 'armv6k/sf2-animation-armv6k.elf')
    machines = [NativeMachine(lib), ArmMachine(arm_path)]

    moves_path = INPUT / 'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves_path.read_bytes())
    moves_root = ET.parse(moves_path).getroot()
    move_cache = {}

    def move_xml(name):
        if name not in move_cache:
            move_cache[name] = VP.load_move_xml(moves_root, name)
        return move_cache[name]

    models_dir = INPUT / 'unpacked/files/assets/models'
    fighter_sfm = {}
    for fighter, xml_names in VP.FIGHTERS.items():
        sfm_bytes = compile_model_scene([models_dir / fn for fn in xml_names])
        nc, ec, lc, cc, tc, skel = struct.unpack_from('<6I', sfm_bytes, 8)
        fighter_sfm[fighter] = (sfm_bytes, dict(node_count=nc, edge_count=ec, capsule_count=cc, triangle_count=tc))

    oracle = OriginalModelUpdatePlay()
    digest = hashlib.sha256()
    stats = dict(update_frames=0, pending_only_frames=0, plays=0, plays_returning_1=0, pending_cleared=0, pending_retained=0,
                 physics_cleared=0, default_sign=0, gate_closed_with_pending=0, latch_checked=0,
                 pose_updates=0, controller_ticks=0, physics_frames=0, stops=dict(transition=0, latch=0, idle=0),
                 direct_virtual=0, native_refusals=0, events={str(c): 0 for c in range(5)}, working_points=0,
                 node_records=0, diagnostics={})
    coverage = set()
    velocity = struct.pack('<6f', 0.25, -0.125, 0.0625, 0.015625, -0.0078125, 0.00390625)

    for s in SCENARIOS:
        label = s['name']
        sfm_bytes, meta = fighter_sfm[s['fighter']]
        n_count, _, e_count, _ = oracle.load_fighter_scene(VP.FIGHTERS[s['fighter']])
        require(n_count == meta['node_count'] and e_count == meta['edge_count'], f'{label}: model counts')
        oracle.string_cursor = oracle.STRINGS
        prev = move_xml(s['prev'])
        looped = s.get('looped', 0)
        first = prev['first']
        last = min(first + 18, prev['last']) if looped else prev['last']
        wall = VP.WALLS[s['wall']]
        oracle.begin_pose_loop(prev['anim_bytes'], first, last, prev['mid'], looped, s['physics'], s['mode'],
                               s['mirrored'], wall, prev['iv_elems'], prev['act_elems'],
                               move_first_frame=prev['first'], move_last_frame=prev['move_last'],
                               velocity_accel=velocity)
        oracle.register_ch0()
        oracle.suppressed = []
        oracle.move_ids = {0: 0, oracle.OBJECT: 1, oracle.NEW_MOVE: 2, FOREIGN_PRIORITY: 3}
        if s['ticks'] == 'end':
            seen_end = False
            for _ in range(600):
                snap = oracle.step_pose_loop(1, wall, ())
                playing, pending_end, _, ended = struct.unpack_from('<4I', snap['loop_bytes'], 104)
                seen_end = seen_end or bool(ended)
                if seen_end and not playing and not pending_end:
                    break
            else:
                raise RuntimeError(f'{label}: previous Move did not end')
        else:
            for t in range(s['ticks']):
                oracle.step_pose_loop((1, 2, 1)[t % 3], wall, ())
        oracle.prepare_model()
        oracle.prepare_prelude()
        oracle.prepare_update()
        oracle.set_player_byte(s.get('player_byte', 0))
        names = oracle.node_names()
        pairs = oracle.scene_pairs()
        spec = VP.align_preset(s['align'], names)

        # Pending Move (typed fixtures, as the play oracle).
        target = s['target']
        prev_info = oracle.MOVE_INFO_ADDR
        prev_fields = dict(mid=prev['mid'], priority=0, first=prev['first'], end=prev['move_last'],
                           no_wall=1 - (s['fighter'] == 'kenji'), physics=s['physics'], inherit=0, priority_ref=0,
                           velocity=(0.75, -0.5, 0.125), acceleration=(-0.03125, 0.0625, -0.015625),
                           keep_velocity=0, looped=looped, anchor=s.get('anchor'))
        if target in ('same', None):
            tmv, move_addr, info = prev, oracle.OBJECT, prev_info
        elif target == 'empty':
            tmv = None
            move_addr = oracle.load_new_move(struct.pack('<I', 0), [], [])
            info = oracle.NEW_INFO
        else:
            tmv = move_xml(target)
            move_addr = oracle.load_new_move(tmv['anim_bytes'], tmv['iv_elems'], tmv['act_elems'])
            info = oracle.NEW_INFO
        t_first = tmv['first'] if tmv else 0
        t_end = tmv['move_last'] if tmv else 0
        prio_ref = FOREIGN_PRIORITY if s['priority'] == 'ref' else 0
        fields = dict(prev_fields, mid=tmv['mid'] if tmv else 2, first=t_first, end=t_end,
                      physics=s['physics'] if target in ('same', None) else 0, priority_ref=prio_ref,
                      looped=looped if target in ('same', None) else 0)
        oracle.write_move(move_addr, info, fields, spec, names)
        if target == 'empty':
            oracle.uc.mem_write(move_addr + 0xc4, bytes(4))
        byte_9c = s.get('byte_9c', 0)
        oracle.uc.mem_write(move_addr + 0x9c, bytes([byte_9c]))
        pb = oracle.PB_ADDR
        prio = {'none': 0, 'foreign': FOREIGN_PRIORITY, 'ref': FOREIGN_PRIORITY, 'same': move_addr}[s['priority']]
        oracle.uc.mem_write(pb + 0x40, struct.pack('<I', prio))
        oracle.uc.mem_write(pb + 0x80, struct.pack('<f', 3.5 + len(label)))
        if 'pivot_pre' in s:
            oracle.uc.mem_write(pb + 0x58, struct.pack('<2I', s['pivot_pre'], oracle.model_node_addrs[s['pivot_pre']]))
        if s.get('enemy'):
            skeleton = [(bytes(oracle.uc.mem_read(oracle.model_node_addrs[i] + 0xc, 12)),
                         bytes(oracle.uc.mem_read(oracle.model_node_addrs[i] + 0x18, 12))) for i in range(67)]
            cur = [tuple(a + d for a, d in zip(struct.unpack('<3f', c), (150.5, -3.25, 0.5))) for c, _ in skeleton]
            prv = [tuple(a + d for a, d in zip(struct.unpack('<3f', q), (150.5, -3.25, 0.5))) for _, q in skeleton]
            oracle.install_actor('enemy', cur, prv, 5, 1, (4.5, -2.25, 1.0), (-200.0, 220.0))

        node_count_of = lambda addr: struct.unpack('<I', oracle.uc.mem_read(addr + 0xc4, 4))[0]
        anchor_c = NONE if s.get('anchor') is None else (
            names.index(s['anchor']) if s['anchor'] in names else ANCHOR_MISSING)

        def move_c(addr, f):
            return dict(id=oracle.move_ids[addr], priority_ref=oracle.move_ids[f['priority_ref']],
                        first_frame=f['first'], end_frame=f['end'], mid_frames=f['mid'], node_count=node_count_of(addr),
                        physics=f['physics'], looped=f['looped'], keep_velocity=f['keep_velocity'],
                        no_wall_repulsion=f['no_wall'], inherit_parent=f['inherit'], anchor=anchor_c,
                        velocity=f['velocity'], acceleration=f['acceleration'])

        empty_rows = {'attacks': [], 'iv_rows': [], 'iv_to_attack': [], 'act_rows': []}
        prev_rows = VP.pose_rows(prev, prev['first'], prev['move_last'])
        target_rows = VP.pose_rows(tmv if tmv else empty_rows, t_first, t_end)
        target_anim = tmv['anim_bytes'] if tmv else struct.pack('<I', 0)
        target_c = move_c(move_addr, fields)
        diag_case = DiagCase(spec, target_c, pairs)

        # ModelObject fixtures.
        st0 = dict(transition=0, pending=[0, 0, 0, 0, -1], members=[s.get('visual34', 0), s.get('member24', 0)])
        oracle.set_members(*st0['members'])
        if target is not None:
            pre_anim = oracle.state(oracle.interval_addr_to_idx)
            if s.get('resume'):
                wi = struct.unpack_from('<I', pre_anim['loop'], 64)[0]
                ff = struct.unpack_from('<I', pre_anim['loop'], 52)[0]
                phys = struct.unpack_from('<I', pre_anim['loop'], 96)[0]
                base = wi if phys else (wi - 2 if wi > 2 else 0) + ff
                frame = s['resume_start'] - 1 - base
            else:
                frame = s['frame'] if s['frame'] < 0 else t_first + s['frame']
            oracle.set_pending(move_addr, s['sign'], s.get('word_710', 0), s['resume'], frame)
        cur_physics = s.get('physics_byte', 0)

        worlds = [World(m, sfm_bytes, meta) for m in machines]
        for w in worlds:
            w.add_move('prev', prev_rows, prev['anim_bytes'],
                       target_c if target in ('same', None) else move_c(oracle.OBJECT, prev_fields), spec, byte_9c)
            if target not in ('same', None):
                w.add_move('target', target_rows, target_anim, target_c, spec, byte_9c)
        pending_key = None if target is None else ('prev' if target == 'same' else 'target')
        current_key = 'prev'

        def configure(fr):
            oracle.set_gates(fr['pose'], fr['accept'], fr['physics'])
            oracle.set_prelude(fr['idle'], fr['latch'], fr['countdown'], fr['fade'], *fr['limits'], *fr['bounds'],
                               fr['time'])

        def copy_to_worlds():
            pre = oracle.state(oracle.interval_addr_to_idx)
            curves = guest_curves(oracle, pre['loop'])
            st = dict(transition=struct.unpack('<I', oracle.uc.mem_read(oracle.MODEL + 0x218, 4))[0],
                      pending=oracle.pending_state(), members=oracle.members_state(),
                      prelude=oracle.prelude_state(), gates=oracle.gates(),
                      controller_struct=controller_struct(oracle.snapshot()))
            records = VP.node_records(pre['nodes'], n_count)
            actors = {'enemy': VP.guest_actor(oracle, 'enemy'), 'parent': VP.guest_actor(oracle, 'parent')}
            for w in worlds:
                w.load_state(pre, curves, records, pairs, actors, st)
            return pre, st

        def probe(kind, fr):
            configure(dict(FR, **fr))
            if fr.get('rearm'):
                oracle.set_pending(move_addr, fr['rearm'], 0, 0, -1)
            pre, st = copy_to_worlds()
            if kind == 'idle':
                path = oracle.probe_idle_after_play()
                require(path[:1] == ['pending'] and 'play' in path, f'{label}: idle probe path {path}')
            else:
                if kind == 'transition':
                    oracle.set_transition(oracle.OBJECT)
                    for w in worlds:
                        w.m.write(w.state, struct.pack('<I', 1))
                path = oracle.probe_stop(kind)
                require(path == ([] if kind == 'transition' else ['pending', 'current_move']),
                        f'{label}: {kind} probe path {path}')
            for w in worlds:
                before = (w.m.read(w.state, 64), w.m.read(w.animation, 264), w.m.read(w.controller, CONTROLLER_SIZE),
                          w.m.read(w.nodes, w.node_count * NODE_STRIDE))
                rc, got = w.update(current_key, pending_key if st['pending'][0] else None, fr.get('time', FR['time']), 1)
                after = (w.m.read(w.state, 64), w.m.read(w.animation, 264), w.m.read(w.controller, CONTROLLER_SIZE),
                         w.m.read(w.nodes, w.node_count * NODE_STRIDE))
                require(rc == UNSUPPORTED and before == after and not got['events'],
                        f'{label}/{w.m.name}: {kind} refusal rc={rc}')
            if kind == 'transition':
                oracle.set_transition(0)
            stats['stops'][kind] += 1
            digest.update(json.dumps([label, kind, path]).encode())

        if s.get('probe_first'):
            probe(s['probe_first']['kind'], s['probe_first']['frame'])

        def pending_only_frame(flabel, pre_pending, fr):
            """Pose gate open on a Move without frames: update refuses, 0x4a494c18 alone matches."""
            nonlocal prev_ended, current_key
            for w in worlds:
                before = (w.m.read(w.state, 64), w.m.read(w.animation, 264), w.m.read(w.controller, CONTROLLER_SIZE))
                rc, got = w.update(current_key, pending_key, fr['time'], fr['factor'])
                require(rc == UNSUPPORTED and not got['events'] and before == (
                    w.m.read(w.state, 64), w.m.read(w.animation, 264), w.m.read(w.controller, CONTROLLER_SIZE)),
                    f'{flabel}/{w.m.name}: empty-Move update refusal rc={rc}')
            stats['native_refusals'] += 1
            orig = oracle.run_pending_only(oracle.interval_addr_to_idx)
            want = dict(orig)
            want['animation'] = orig['animation'][:ENDED] + prev_ended + orig['animation'][ENDED + 4:]
            for w in worlds:
                rc, got = w.pending_only(pending_key)
                require(rc == 0, f'{flabel}/{w.m.name}: pending-only rc {rc}')
                res = unpack_result(got['result'][:28] + bytes(20))
                require(got['state']['pending'] == orig['pending'] and got['state']['members'] == orig['members'] and
                        got['state']['gates'] == orig['gates'], f'{flabel}/{w.m.name}: pending-only fields')
                compare(f'{flabel}/{w.m.name}', got, want,
                        ['animation', 'active', 'ending', 'attacking', 'events', 'frames', 'per', 'points', 'nodes'])
                require(res['returned'] == orig['pending_return'], f'{flabel}/{w.m.name}: pending-only return')
                require(expected_path({'pending': pre_pending}, res) == orig['path_trace'],
                        f"{flabel}/{w.m.name}: pending-only path {orig['path_trace']}")
                play_res = (res['flushed'], res['played'], res['empty'], res['priority'], res['sign_diag'])
                want_diag = ['play_log'] + VP.expected_diagnostics(diag_case, play_res) if res['play_called'] else []
                require(want_diag == orig['diagnostics'], f'{flabel}/{w.m.name}: pending-only diagnostics')
            res = unpack_result(worlds[0].observed()['result'][:28] + bytes(20))
            if res['play_called']:
                current_key = pending_key
                stats['plays'] += 1
                stats['plays_returning_1'] += res['played']
                coverage.add(('played', res['played']))
                coverage.add(('seed', res['seed']))
            stats['pending_only_frames'] += 1
            stats['pending_retained'] += int(not res['pending_cleared'])
            coverage.add(('pending_only', 1))
            digest.update(want['animation'] + json.dumps([orig['events'], orig['path_trace'], orig['pending'],
                                                          orig['members'], orig['gates'], orig['diagnostics'],
                                                          orig['pending_return']]).encode())
            print(f"  {flabel}: pending-only ret={orig['pending_return']} path={orig['path_trace']}", flush=True)

        # One copy of the genuine state; afterwards C and original run in lockstep.
        configure(s['frames'][0])
        pre, st = copy_to_worlds()
        prev_ended = pre['animation'][ENDED:ENDED + 4]
        ended_seen = [False]

        def frame_iter():
            yield from s['frames']
            for _ in range(s.get('run_to_end', 0)):
                if ended_seen[0]:
                    return
                yield dict(FR)

        for i, fr in enumerate(frame_iter()):
            flabel = f'{label}/f{i}'
            if i:
                configure(fr)
                for w in worlds:
                    raw = bytearray(w.m.read(w.state, 64))
                    raw[32:60] = struct.pack('<i5I2B2x', fr['countdown'], fr['fade'], *fr['limits'],
                                             *fr['bounds'], fr['idle'], fr['latch'])
                    raw[60:63] = bytes([fr['pose'], fr['accept'], fr['physics']])
                    w.m.write(w.state, bytes(raw))
            pre_pending = oracle.pending_state()
            if fr.get('mode') == 'pending_only':
                pending_only_frame(flabel, pre_pending, fr)
                continue
            orig = oracle.run_update(fr['factor'], oracle.interval_addr_to_idx)
            want = dict(orig)
            if not {'pose', 'physics_frame'} & set(orig['trace']):
                want['animation'] = orig['animation'][:ENDED] + prev_ended + orig['animation'][ENDED + 4:]
            want_state = dict(transition=0, pending=orig['pending'], members=orig['members'],
                              prelude=orig['prelude'], gates=orig['gates'])
            for w in worlds:
                pend = pending_key if pre_pending[0] else None
                rc, got = w.update(current_key, pend, fr['time'], fr['factor'])
                require(rc == 0, f'{flabel}/{w.m.name}: rc {rc}')
                res = unpack_result(got['result'])
                require(got['state'] == want_state, f"{flabel}/{w.m.name}: state {got['state']} != {want_state}")
                keys = ['animation', 'active', 'ending', 'attacking', 'events', 'frames', 'per', 'points', 'nodes']
                compare(f'{flabel}/{w.m.name}', got, want, keys)
                require(got['controller'] == orig['controller'], f'{flabel}/{w.m.name}: controller')
                require(res['returned'] == orig['pending_return'],
                        f"{flabel}/{w.m.name}: 0x4a494c18 returned {res['returned']} != {orig['pending_return']}")
                require(expected_path({'pending': pre_pending}, res) == orig['path_trace'],
                        f"{flabel}/{w.m.name}: path {expected_path({'pending': pre_pending}, res)} != {orig['path_trace']}")
                require(expected_prelude_trace(res) == orig['prelude_trace'], f'{flabel}/{w.m.name}: prelude trace')
                pose_trace = [n for n, v in zip(POSE_NAMES, res['pose']) if v]
                require(pose_trace == orig['trace'], f"{flabel}/{w.m.name}: pose {pose_trace} != {orig['trace']}")
                if res['play_called']:
                    pa = orig['play_args']
                    require(pa is not None and oracle.move_ids[pa[0]] == pre_pending[0] and pa[1] == res['sign'] and
                            pa[2] == res['seed'] and pa[3] == pre_pending[3] and pa[4] == pre_pending[4] & 0xffffffff,
                            f'{flabel}/{w.m.name}: play args {pa} vs {res}')
                    play_res = (res['flushed'], res['played'], res['empty'], res['priority'], res['sign_diag'])
                    want_diag = ['play_log'] + VP.expected_diagnostics(diag_case, play_res)
                else:
                    want_diag = []
                require(want_diag == orig['diagnostics'], f"{flabel}/{w.m.name}: diagnostics {want_diag} != "
                                                          f"{orig['diagnostics']}")
            res = unpack_result(worlds[0].observed()['result'])
            prev_ended = want['animation'][ENDED:ENDED + 4]
            if res['play_called']:
                current_key = pending_key
                stats['plays'] += 1
                stats['plays_returning_1'] += res['played']
                coverage.add(('sign_default', res['default_sign']))
                coverage.add(('seed', res['seed']))
                coverage.add(('played', res['played']))
                coverage.add(('switch', pending_key != 'prev'))
            stats['update_frames'] += 1
            stats['pending_cleared'] += res['pending_cleared']
            stats['pending_retained'] += int(bool(pre_pending[0]) and not res['pending_cleared'])
            stats['physics_cleared'] += res['physics_cleared']
            stats['default_sign'] += res['default_sign']
            stats['gate_closed_with_pending'] += int(bool(pre_pending[0]) and not fr['pose'])
            stats['latch_checked'] += res['latch_checked']
            stats['pose_updates'] += res['pose'][0]
            stats['controller_ticks'] += res['pose'][1]
            stats['physics_frames'] += res['pose'][4]
            stats['working_points'] += orig['frames'] * orig['per']
            stats['node_records'] += n_count
            for ev in orig['events']:
                stats['events'][str(ev[0])] += 1
            ended_seen[0] = ended_seen[0] or any(ev[0] == 1 for ev in orig['events'])
            for d in orig['diagnostics']:
                stats['diagnostics'][d] = stats['diagnostics'].get(d, 0) + 1
            coverage.add(('physics_cleared', res['physics_cleared']))
            coverage.add(('move_end', any(ev[0] == 1 for ev in orig['events'])))
            coverage.add(('pending_cleared', res['pending_cleared']))
            coverage.add(('latch_checked', res['latch_checked']))
            coverage.add(('gate_closed_pending', int(bool(pre_pending[0]) and not fr['pose'])))
            digest.update(want['animation'] + orig['points'] + orig['nodes'])
            digest.update(json.dumps([orig['events'], orig['active'], orig['ending'], orig['attacking'],
                                      orig['path_trace'], orig['trace'], orig['prelude_trace'], orig['pending'],
                                      orig['members'], orig['prelude'], orig['gates'], orig['controller'],
                                      orig['diagnostics'], orig['pending_return']]).encode())
            print(f"  {flabel}: ret={orig['pending_return']} path={orig['path_trace']} pose={orig['trace']} "
                  f"events={len(orig['events'])}", flush=True)

        for d in s.get('direct', ()):
            kind = d['kind']
            gates = {'physics': (1, 1, 1), 'gate': (0, 1, 0), 'play': (1, 0, 0)}[kind]
            configure(dict(FR, pose=gates[0], accept=gates[1], physics=gates[2]))
            pre, st = copy_to_worlds()
            sign, resume, frame = d.get('sign', 0x80), d.get('resume', 0), d.get('frame', -1)
            orig = oracle.run_virtual(oracle.OBJECT, sign, resume, frame, oracle.interval_addr_to_idx)
            want = dict(orig)
            want['animation'] = orig['animation'][:ENDED] + pre['animation'][ENDED:ENDED + 4] + \
                orig['animation'][ENDED + 4:]
            for w in worlds:
                rc, got = w.virtual('prev', sign, resume, frame)
                require(rc == 0, f'{label}/direct-{kind}/{w.m.name}: rc {rc}')
                r = struct.unpack('<I4B3I5B', got['result'][:25])
                require(r[5] == orig['returned'], f'{label}/direct-{kind}/{w.m.name}: return {r[5]} != {orig["returned"]}')
                require(got['state']['members'] == orig['members'] and got['state']['gates'] == orig['gates'],
                        f'{label}/direct-{kind}/{w.m.name}: members/gates')
                compare(f'{label}/direct-{kind}/{w.m.name}', got, want,
                        ['animation', 'active', 'ending', 'attacking', 'events', 'frames', 'per', 'points', 'nodes'])
                path = ['default_sign'] * r[9] + ['member_clear'] * r[10] + ['play_log', 'play'] * r[11]
                require(path == orig['path_trace'], f'{label}/direct-{kind}/{w.m.name}: path {path} / {orig["path_trace"]}')
            stats['direct_virtual'] += 1
            coverage.add(('direct', kind))
            digest.update(want['animation'] + json.dumps([orig['events'], orig['path_trace'], orig['returned'],
                                                          orig['members']]).encode())
            print(f"  {label}/direct-{kind}: ret={orig['returned']} path={orig['path_trace']}", flush=True)

        if s.get('probe_last'):
            probe(s['probe_last']['kind'], s['probe_last']['frame'])

        # Native-only refusal on the final state: deferred Move id differs from the Move given.
        w = worlds[0]
        raw = bytearray(w.m.read(w.state, 64))
        if not struct.unpack_from('<I', raw, 4)[0]:
            raw[4:8] = struct.pack('<I', 9)
            raw[60] = 1
            w.m.write(w.state, bytes(raw))
            before = (w.m.read(w.state, 64), w.m.read(w.animation, 264), w.m.read(w.controller, CONTROLLER_SIZE))
            rc, got = w.update(current_key, 'prev', FR['time'], 1)
            require(rc == ARGUMENT and not got['events'] and
                    before == (w.m.read(w.state, 64), w.m.read(w.animation, 264),
                               w.m.read(w.controller, CONTROLLER_SIZE)),
                    f'{label}: pending id mismatch refusal rc={rc}')
            stats['native_refusals'] += 1

    missing = [k for k, v in oracle.update_hits.items() if v == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')
    for item in (('sign_default', 0), ('sign_default', 1), ('seed', 0), ('seed', 1), ('played', 0), ('played', 1),
                 ('switch', True), ('switch', False), ('physics_cleared', 1), ('pending_cleared', 1),
                 ('latch_checked', 1), ('gate_closed_pending', 1), ('direct', 'physics'), ('direct', 'gate'),
                 ('direct', 'play'), ('pending_only', 1), ('move_end', True)):
        require(item in coverage, f'coverage missing {item}')

    test_bin = temp_path('test-model-play')
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_model_play.c'), '-lm',
                                               '-o', str(test_bin)], check=True)
    subprocess.run([str(test_bin)], check=True)

    arm_hash = sha256(arm_path.read_bytes())
    report = {
        'status': 'pass',
        'hard_float': bool(args.hard_float),
        'arm_float_abi': 'hardfp' if args.hard_float else 'softfp',
        'arm_elf_sha256': arm_hash,
        'armv6k_elf_sha256': arm_hash,
        'scenarios_compared': len(SCENARIOS),
        'scenario_names': [s['name'] for s in SCENARIOS],
        'statistics': stats,
        'coverage': sorted(f'{k}={v}' for k, v in coverage),
        'arm_boundaries_verified': len(UPDATE_BOUNDARIES),
        'original_arm_boundaries': {k: hex(v) for k, v in UPDATE_BOUNDARIES.items()},
        'original_arm_hit_counts': oracle.update_hits,
        'portable_layouts': {'pending_move': 20, 'members': 8, 'play_result': 28, 'update_state': 64,
                             'update_result': 48, 'target_arm32': 20, 'play_move_arm32': 8,
                             'update_inputs_arm32': 36},
        'original_functions_stubbed': False,
        'result_sha256': digest.hexdigest(),
        'native_sanitizers': 'ASan + UBSan passed',
        'source_files_unchanged': True,
        'implementation_sha256': {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [ROOT / 'engine/include/sf2/model_play.h', ROOT / 'engine/src/model_play.c',
                      ROOT / 'engine/src/model_animation.c', ROOT / 'engine/src/model_frame.c',
                      ROOT / 'engine/tests/test_model_play.c', ROOT / 'tools/sf2_model_update_play_oracle.py',
                      ROOT / 'tools/verify-model-update-play.py']
        },
        'limitations': [
            'Move objects: genuine 0x4a46ab60 animation; other Move/MoveInfo fields (incl. +0x9c) are typed fixtures',
            'Settings (+0x1f4), visual (+0x628) and member (+0x62c) objects are fixtures owning only the bytes read',
            'Log 0x4a1d54f4 "Play: %s (%s)" (return 0x4a494150) is recorded and skipped; it has no game state',
            'Unported 0x4a4950d4 (+0x218), 0x4a4a0bd0 (+0x6f8 physics arm) and 0x4a49aff0 (idle) are probed as '
            'stops on the original and refused by C before any write',
            'Only the ModelObject vtable 0x4a8d1680 (+0xc = 0x4a4940bc) is modelled',
            'Interval indices are Move-local (as sf2_model_animation_play)',
        ],
    }
    report_path = output / (args.report_name or f'model-update-play{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {len(SCENARIOS)} scenarios, {stats['update_frames']} update frames, {stats['plays']} plays, "
          f"{stats['direct_virtual']} direct virtual calls, stops={stats['stops']}, events={stats['events']}, "
          f"digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
