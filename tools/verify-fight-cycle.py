#!/usr/bin/env python3
"""Differential genuine ARM verifier for the fight cycle.

Two live fighters on complete corpus sets. Every frame is one genuine Fight
update 0x4a4165f4 (or, without a Fight, 0x4a49b21c per model and 0x4a489fa0)
against one sf2_fight_frame on native C and ARM11 (softfp or hardfp). Nothing
between the key press and the next Move is supplied by the verifier: presses go
through ModelController, the pose loop posts the events, the manager selects,
the next frame loads the Move.

After every frame all of it is compared: ModelAnimation, working frames,
interval and edge lists, every scene node, center of mass, physics, controller,
contexts, events, candidates, tracker, generator, pending Moves, and the order
of sounds and Action notifications.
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
from collections import Counter

from unicorn import UC_HOOK_CODE

from sf2_recovery import ROOT, INPUT, ANIMATIONS, sha256, temp_path
from sf2_attack_assets import attack_definition, compile_attacks
from sf2_interval_assets import definitions
from sf2_move_context_manager_oracle import MANAGER
from sf2_move_document import preprocess
from sf2_move_manager_update_oracle import RNG_STATE, RefusedBody
from sf2_move_points_oracle import MODELS_DIR
from sf2_fight_cycle_oracle import OriginalFightCycle, CYCLE_BOUNDARIES, TACTICS


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S = load('sound', 'verify-move-sound.py')
H = load('history', 'verify-input-history.py')
V, R, U, F, T, require, alloc = S.V, S.R, S.U, S.F, S.T, S.require, S.alloc
OK, ARGUMENT, RANGE, UNSUPPORTED = 0, 2, 5, 6
NONE = 0xffffffff
WORKING, CURVES, LIST = 14000, 2048, 64         # points, points, entries
TRACKED = 64                                    # 0x4a49fb14 reserves 20 and then doubles
LIVE = (0, 1)
ARM32_LAYOUTS = dict(FightDelay=16, FightDelays=16, FightMove=48, FightStorage=40, Fight=48, FightRing=16, FightModel=1004)
ATTACKS = S.ATTACKS
VAULT, VAULT_SIZE = 0x60000000, 64 << 20
fbits = V.fbits


def layouts(ptr):
    ty = S.layouts(ptr)
    W, P, B, E, I = C.c_uint32, ty['P'], C.c_uint8, C.c_float, C.c_int32
    Z = C.c_uint64 if ptr == 8 else W
    text, names = ty['Text'], ty['Names']

    def struct_of(name, fields, base=C.Structure):
        ty[name] = type(name, (base,), {'_fields_': fields})
    struct_of('Anim', [('data', P), ('size', Z), ('frames', W), ('points', W)])
    struct_of('AMove', [('animation', P), ('align', P)] + [(n, W) for n in (
        'id', 'priority_ref', 'first', 'end', 'mid', 'nodes', 'physics', 'looped', 'keep', 'no_wall', 'inherit', 'anchor')] +
        [('velocity', W * 3), ('acceleration', W * 3)])
    struct_of('PlayMove', [('fields', P), ('byte_9c', W)])
    struct_of('PoseMove', [('first', W), ('last', W), ('intervals', P), ('interval_count', W), ('attacks', P),
                           ('attack_index', P), ('actions', P), ('action_count', W)])
    struct_of('Live', [('name', text), ('type', W)])
    struct_of('FightDelay', [('animation', text), ('min', W), ('max', W)])
    struct_of('FightDelays', [('intervals', P), ('interval_count', W), ('delays', P), ('delay_count', W)])
    struct_of('FightMove', [('update', P), ('pose', P), ('intervals', P), ('nodes', P), ('names', names), ('mirror', text),
                            ('shift', text), ('stage', W), ('byte_9b', B), ('no_mirror', B), ('reserved', B * 2)])
    struct_of('FightStorage', [('working', P), ('working_capacity', Z), ('curves', P), ('curve_capacity', Z), ('active', P),
                               ('ending', P), ('edges', P), ('actions', P), ('live', P), ('list_capacity', W)])
    struct_of('FightRing', [('left', W), ('right', W), ('d0', I), ('d4', I)])
    struct_of('Physics', [('gravitation', E), ('friction', E), ('iterations', I), ('left', W), ('right', W), ('scale', W),
                          ('ragdoll', B), ('reserved', B * 3), ('frames', W)])
    struct_of('Work', [('points', P), ('frames', W), ('nodes', W), ('first', W), ('last', W)])
    struct_of('AScene', [('nodes', P), ('node_count', W), ('pairs', P), ('pair_count', W), ('storage', P), ('capacity', Z),
                         ('enemy', P), ('parent', P)])
    struct_of('FightModel', [
        ('transition', W * 5), ('live', W * 16), ('animation', W * 66), ('working', ty['Work']), ('scene', ty['AScene']),
        ('play_target', P * 5), ('view', ty['PlayMove']), ('buffers', Z * 8), ('observer', P * 2), ('fields', ty['AMove']),
        ('align', W * 14), ('play', ty['PlayMove']), ('storage', ty['FightStorage']), ('runtime', P), ('points', P),
        ('physics', ty['Physics']), ('now', P), ('delay', I), ('hits', W), ('member', W), ('ended_9b', B), ('tail', B * 3)],
        ty['VoicedModel'])
    struct_of('Fight', [('manager', P), ('perks', P), ('audio', P), ('delays', P), ('models', P), ('model_count', W),
                        ('moves', P), ('move_count', W), ('stage', W), ('frame_time', W), ('factor', W), ('children', P)])
    if ptr == 4:
        got = {k: C.sizeof(ty[k]) for k in ARM32_LAYOUTS}
        require(got == ARM32_LAYOUTS, f'fight cycle ARM32 layouts {got}')
    ty['UModel'] = ty['FightModel']         # every model of the inherited worlds is a live one
    return ty


class Vault:
    """Memory that survives the worlds: Moves with their animations."""

    def __init__(self, machine):
        self.m, self.ptr, self.name = machine, machine.ptr, machine.name
        if machine.name == 'native':
            self.buffer = C.create_string_buffer(VAULT_SIZE)
            self.base = C.addressof(self.buffer)
        else:
            machine.arm.uc.mem_map(VAULT, VAULT_SIZE)
            self.base = VAULT
        self.cursor = self.base

    def alloc(self, size):
        address = (self.cursor + 15) & ~15
        self.cursor = address + max(size, 4)
        require(self.cursor <= self.base + VAULT_SIZE, 'vault exhausted')
        return address

    def write(self, address, data):
        self.m.write(address, data)

    def read(self, address, size):
        return self.m.read(address, size)


class CycleMachine(S.SoundMachine):
    def __init__(self, machine, ty):
        super().__init__(machine, ty)
        self.vault, self.loaded = Vault(machine), {}
        v = self.vault
        self.storage = [ty['FightStorage'](v.alloc(12 * WORKING), WORKING, v.alloc(12 * CURVES), CURVES,
                                           *[v.alloc(4 * LIST) for _ in range(4)], v.alloc(LIST * C.sizeof(ty['Live'])), LIST)
                        for _ in LIVE]
        self.trackers = [v.alloc(TRACKED * C.sizeof(ty['TrackerRec'])) for _ in LIVE]

    def put_tables(self, delays, count):
        v, ty = self.vault, self.ty
        intervals, rows = delays
        text = lambda t: F.text(v, ty['Text'], t)
        raw = b''.join(bytes(ty['FightDelay'](text(name), low, high)) for name, low, high in rows)
        self.delays = alloc(v, bytes(ty['FightDelays'](alloc(v, b''.join(bytes(text(t)) for t in intervals)), len(intervals),
                                                       alloc(v, raw), len(rows))))
        self.table = v.alloc(count * C.sizeof(ty['FightMove']))
        v.write(self.table, bytes(count * C.sizeof(ty['FightMove'])))
        self.move_count = count

    def load_move(self, k, d):
        """One corpus Move in the vault; its row lacks only update and nodes."""
        if k in self.loaded:
            return self.loaded[k]
        v, ty = self.vault, self.ty
        text = lambda t: F.text(v, ty['Text'], t)
        anim = v.alloc(C.sizeof(ty['Anim']))
        data = alloc(v, d['animation'])
        require(self.m.call('sf2_anim_open', 'ppp', anim, data, len(d['animation'])) == OK, f'{d["name"]}: animation')
        fields = ty['AMove'](anim, alloc(v, struct.pack('<14I', *d['align'])), k + 1, 0, *d['play'], NONE)
        fields.velocity[:], fields.acceleration[:] = d['vectors'][:3], d['vectors'][3:]
        play = alloc(v, bytes(ty['PlayMove'](alloc(v, bytes(fields)), d['byte_9c'])))
        attacks = index = 0
        if d['attacks']:
            image = compile_attacks(d['attacks'])
            attacks = v.alloc(128)
            require(self.m.call('sf2_attacks_open', 'ppp', attacks, alloc(v, image), len(image)) == OK, 'attacks')
            index = alloc(v, struct.pack(f'<{len(d["attack_index"])}I', *d['attack_index']))
        rows = d['interval_rows']
        base = b''.join(struct.pack('<3I', a['player'], a['kind'], a['value']) for a in d['action_rows'])
        pose = alloc(v, bytes(ty['PoseMove'](
            d['play'][0], d['play'][1], alloc(v, b''.join(struct.pack('<2i2I', *r[:4]) for r in rows)) if rows else 0, len(rows),
            attacks, index, alloc(v, base) if base else 0, len(d['action_rows']))))
        live = alloc(v, b''.join(bytes(ty['Live'](text(r[4]), r[2])) for r in rows)) if rows else 0
        row = ty['FightMove'](0, pose, live, 0, F.names(v, ty, d['names']), text(d['mirror_node'] or b''),
                              text(d['shift_node']) if d['shift_node'] else ty['Text'](0, 0), d['round_stage'], d['byte_9b'],
                              int(d['mirror_node'] is None))
        self.loaded[k] = row, play
        return self.loaded[k]

    # -------------------------------------------------------- build
    def build_live(self, w):
        m, ty = self.m, self.ty
        size = C.sizeof(ty['FightMove'])
        m.write(self.table, bytes(self.move_count * size))
        for n, d in enumerate(w['moves']):
            k = d['identity'] - 1
            row, play = self.load_move(k, d)
            row.update, row.nodes = self.umoves[n], self.registry.nodes[n]
            self.put(self.table + k * size, row)
            u = self.get('UMove', self.umoves[n])
            u.select.play = play
            self.put(self.umoves[n], u)
        self.identity = {self.umoves[n]: d['identity'] for n, d in enumerate(w['moves'])}
        physics = alloc(m, bytes(ty['Physics'](0.4, 0.2, 2, 0, 0, 1, 0, (C.c_uint8 * 3)(), 0)))
        for i in LIVE:
            u = self.get('UModel', self.models[i])
            u.tracker = ty['TrackerList'](self.trackers[i], 0, 20, TRACKED)
            self.put(self.models[i], u)
            storage = alloc(m, bytes(self.storage[i]))
            rc = m.call('sf2_fight_model_init', 'ppppppu', self.models[i], storage, self.runtimes[i].address, self.views[i],
                        self.st['inputs'][i], physics, 0)
            require(rc == OK, f'{m.name}: model init rc={rc}')
            u = self.get('UModel', self.models[i])
            require((u.delay, u.runtime, u.physics.iterations, u.ended_9b) == (-1, self.runtimes[i].address, 2, 0), 'FightModel layout')
            at = self.models[i]
            self.shells[i] = dict(pending=at + ty['UModel'].live.offset + 4, state=at + ty['UModel'].transition.offset, node_mem=0, count=0)
        self.empty_perks = F.put_manager(m, ty, [], [])
        self.fight = m.alloc(C.sizeof(ty['Fight']))
        self.frame_result = m.alloc(64)
        self.setup(list(LIVE), True)

    def setup(self, models, active, stage=2):
        ty = self.ty
        self.put(self.fight, ty['Fight'](self.manager, self.empty_perks if active else 0, self.audio, self.delays,
                                         self.ptrs([self.models[i] for i in models]), len(models), self.table, self.move_count,
                                         stage, 0, 1))

    def ring(self, i, left, right):
        self.m.call('sf2_fight_model_set_ring', 'pp', self.models[i],
                    alloc(self.m, bytes(self.ty['FightRing'](fbits(left), fbits(right), 100, 30))))

    def pending(self, i, move, sign):
        return self.m.call('sf2_fight_model_set_pending', 'ppuuui', self.fight, self.models[i], move, sign, 0, -1)

    # -------------------------------------------------------- calls
    def input(self, i, code, pressed):
        return self.m.call('sf2_fight_model_input', 'ppuu', self.fight, self.models[i], code, pressed)

    def fight_frame(self):
        self.notes = []
        self.m.write(self.results, b'\xee' * (4 * 84))
        return self.checked(self.m.call('sf2_fight_frame', 'ppp', self.fight, self.results, self.stats))

    # -------------------------------------------------------- state
    def live_state(self, i):
        m = self.m
        u = self.get('UModel', self.models[i])
        st = list(u.live)
        image = bytes(u.animation)
        counts = struct.unpack_from('<3I', image, 160)
        lists = [list(struct.unpack(f'<{n}I', m.read(p, 4 * n))) if n else [] for n, p in
                 zip(counts, (u.storage.active, u.storage.ending, u.storage.edges))]
        r = self.runtimes[i]
        raw = m.read(r.nodes, V.NODE * r.node_count)
        nodes = [raw[k + 8:k + 32] + raw[k + 52:k + 64] for k in range(0, len(raw), V.NODE)]
        size = C.sizeof(self.ty['FightMove'])
        held = [k for k in range(150) if m.read(self.st['inputs'][i] + 12 * k + 8, 1)[0]]
        c = H.unpack_state(m.read(self.st['inputs'][i], 5512))
        return dict(
            move=(u.now - self.table) // size + 1 if u.now else 0, animation=image, frames=u.working.frames,
            points=m.read(u.working.points, 12 * u.working.frames * u.working.nodes) if u.working.frames else b'', lists=lists,
            nodes=nodes, mass_center=m.read(r.address + self.ty['Runtime'].com.offset, 24),
            physics=(u.physics.iterations, st[12], st[13], st[15] >> 16 & 0xff, st[6]), member=(u.member, st[7]), countdown=st[8],
            delay=u.delay & NONE, fade=st[9], latch=st[14] >> 8 & 0xff, ended_9b=u.ended_9b, hits=u.hits,
            controller=dict(held=held, current=c['current'], published=c['published'], recent=c['recent'],
                            clocks=[c['frame_ticks'], c['recent_ticks']]))

    def context(self, i):
        c = self.get('Prepared', self.prepared(i))
        return dict(signs=[x & NONE for x in c.signs[:3]], pivots=list(c.frames[:3]), physics_frame=c.ctx.phys_frame,
                    physics=list(c.ctx.physics), intervals=[(self.text_at(p), self.get('Live', p).type) for p in
                               (c.ctx.intervals + k * C.sizeof(self.ty['Live']) for k in range(c.ctx.count))],
                    data=[(x.a, x.c) for x in c.data[:3]])


class CycleWorld(S.SoundWorld):
    def __init__(self, o, machines, types, moves, triggers, document):
        super().__init__(o, [], [], moves, triggers)
        self.portables = [CycleMachine(m, ty) for m, ty in zip(machines, types)]
        self.document, self.index, self.selected = document, 0, Counter()
        self.delays = o.load_settings()
        for p in self.portables:
            p.put_tables(self.delays, len(moves))
        self.edges = []
        for i in range(4):
            vector = struct.unpack_from('<2I', o.scene_bytes[i], 0x58)
            self.edges.append({p: k for k, p in enumerate(struct.unpack(f'<{(vector[1] - vector[0]) // 4}I', o.uc.mem_read(
                vector[0], vector[1] - vector[0])))})
        self.recentered = False
        o.uc.hook_add(UC_HOOK_CODE, self._recenter, begin=0x4a40b66c, end=0x4a40b66c)
        o.uc.hook_add(UC_HOOK_CODE, self._transition, begin=0x4a4950d4, end=0x4a4950d4)

    def _recenter(self, uc, address, size, _):
        raise R.UnportedPredicate('recenter')

    def _transition(self, uc, address, size, _):
        raise R.UnportedPredicate('transition')

    # ------------------------------------------------------------ Moves
    def full_move(self, k, actions=True):
        d = super().full_move(k, actions)
        if 'animation' in d:
            return d
        o, uc, move, info = self.o, self.o.uc, d['arm'], d['info']
        byte = lambda p: uc.mem_read(p, 1)[0]
        xml = self.document[k]
        require(xml.get('Name').encode() == d['name'], 'Move order of the document')
        d['animation'] = (ANIMATIONS / xml.get('FileName')).read_bytes() if xml.get('FileName') else bytes(4)
        d['play'] = [o.read32(move + 0x74), byte(move + 0x78), struct.unpack('<H', uc.mem_read(move + 0x64, 2))[0],
                     o.read32(move + 0xc4), byte(move + 0x99), byte(move + 0xf1), byte(move + 0xf0), byte(move + 0x98),
                     byte(move + 0xa4)]
        d['vectors'] = struct.unpack('<6I', uc.mem_read(move + 0xd8, 24))
        d['byte_9b'], d['byte_9c'], d['round_stage'] = byte(move + 0x9b), byte(move + 0x9c), o.read32(move + 0x14c)
        d['mirror_node'] = None if byte(move + 0x168) else o.text(move + 0x150)
        d['shift_node'] = o.text(info + 0xa0)
        axes = sum(bit for bit, p in ((1, 0x84), (2, 0x85), (4, 0x86)) if byte(info + p))
        d['align'] = [o.read32(info + 0x68), o.read32(info + 0x6c), NONE, NONE, NONE, NONE, o.read32(info + 0xac),
                      o.read32(info + 0xb0), axes, int(d['pivot_name'] == b'Back'), int(d['position_name'] == b'Back'),
                      o.read32(info + 0xb4), o.read32(info + 0xb8), NONE]
        d['interval_pointers'] = o.words(info + 0x28)
        d['interval_rows'] = [(*struct.unpack('<2i', uc.mem_read(p + 4, 8)), o.read32(p + 0x18), o.read32(p + 0x24), o.text(p + 0xc))
                              for p in d['interval_pointers']]
        block = xml.find('Intervals')
        elements = list(block) if block is not None else []
        # An interval without End lasts two frames past the Move (0x4a47e258).
        end = lambda r: d['play'][1] + 2 if r['end'] == 2000000002 else r['end']
        want = [(r['start'], end(r), r['type'], r['id'], r['name'].encode()) for r in definitions(elements)]
        require(want == d['interval_rows'], f'{d["name"]}: intervals {want} != {d["interval_rows"]}')
        d['attacks'], d['attack_index'] = [], []
        for element, row in zip(elements, want):
            d['attack_index'].append(len(d['attacks']) if row[2] == 4 else NONE)
            if row[2] == 4:
                d['attacks'].append(attack_definition(element, d['name'].decode()))
        d['action_rows'] = [self.actions[a] for a in self.action_ids(info + 0x4c)]
        return d

    # ------------------------------------------------------------ worlds
    def live(self, team, gap=70.0, ring=(-900.0, 900.0), voices=(b'Male', b'Female', b'', b''), active=True, start=b'StanceIdle'):
        """Two fighters facing each other in their stance, nothing playing."""
        o = self.o
        by_name = {d['name']: k for k, d in enumerate(self.moves)}
        stand = by_name[b'StanceIdle']
        self.index += 2
        w = self.build(self.index, team, 2, [stand, stand, *self.child_moves(team)], [b'Player', b'Enemy', b'ChildA', b'ChildB'],
                       voices=voices)
        self.arm_move = w['arm_move']
        self.w, self.active = w, active
        for i in LIVE:
            o.attach_live(i)
            self.stand_at(i, gap * (0.5 if i else -0.5), -1.0 if i else 1.0)
            o.set_ring(i, *map(fbits, ring), 100, 30)
            o.node_table[i] = []
        o.setup_fight(list(LIVE))
        for p in self.portables:
            p.build_live(w)
            p.setup(list(LIVE), active)
            for i in LIVE:
                p.ring(i, *ring)
        for i, voice in enumerate(voices):
            self.set_voice(i, voice)
        self.frame('empty')                 # no Move at all
        if start:
            for i, sign in zip(LIVE, (1, NONE)):
                k = by_name[start]
                o.set_pending(i, self.moves[k]['arm'], sign)
                for p in self.portables:
                    require(p.pending(i, k + 1, sign) == OK, f'{p.m.name}: set pending')
        self.stats['worlds_live'] += 1
        return w

    def stand_at(self, i, x, turn):
        rows = []
        for raw in [*self.rest[i], self.o.scenes[i]['com_state']]:
            v = struct.unpack('<6f', raw)
            rows.append(struct.pack('<6f', *(x + turn * v[0], v[1], v[2]) * 2))
        for target in (self.o, *self.portables):
            target.put_positions(i, rows[:-1], rows[-1])
        for p, node in zip(self.o.nodes[i], self.o.scenes[i]['nodes']):     # the scene survives the worlds
            self.o.uc.mem_write(p + 0x38, node['flags'])

    def identity(self, arm):
        return self.index_of[arm] + 1 if arm in self.index_of else arm

    # ------------------------------------------------------------ comparison
    def expected(self, i, ended):
        o = self.o
        s = o.live_state(i)
        d = self.moves[self.index_of[s['move']]] if s['move'] else None
        where = {p: k for k, p in enumerate(d['interval_pointers'])} if d else {}
        lists = [[where[p] for p in s['active']], [where[p] for p in s['ending']], [self.edges[i][p] for p in s['edges']]]
        physics = struct.unpack('<fi2IBI', s['physics'])
        require(abs(physics[0] - 0.2) < 1e-6, 'friction')
        require(s['combo'] == bytes(0x11) and s['rage'][-8:] == bytes(8), f'a timer of the frame tail is running: {s["combo"].hex()} {s["rage"].hex()}')
        return dict(
            move=self.identity(s['move']), animation=o.animation_image(i, self.identity, lists, ended), frames=s['frames'],
            points=s['points'], lists=lists, nodes=s['nodes'], mass_center=s['mass_center'],
            physics=(physics[1], *physics[2:]), member=struct.unpack('<2I', s['member']), countdown=s['countdown'], delay=s['delay'],
            fade=s['fade'], latch=s['latch'], ended_9b=s['physical'], hits=s['hits'], controller=o.controller(i))

    def original_context(self, i):
        o = self.o
        ctx = o.obj(i) + 0x2a4
        pivot = lambda p: o.node_index[p][1] + 1 if p else 0
        return dict(signs=[o.read32(ctx + k) for k in (0x8c, 0x90, 0x94)], pivots=[pivot(o.read32(ctx + k)) for k in (0x6c, 0x74, 0x70)],
                    physics_frame=struct.unpack('<i', o.uc.mem_read(ctx + 0xb0, 4))[0],
                    physics=list(o.uc.mem_read(ctx + 0xac, 3)), intervals=[(o.text(p + 0xc), o.read32(p + 0x18)) for p in o.words(o.read32(ctx + 8))],
                    data=[(o.read32(ctx + k), o.read32(ctx + k + 8)) for k in (0x118, 0x12c, 0x104)])

    def full_snapshot(self):
        out = super().snapshot(self.w)
        for row in out['models']:
            row['pending'] = (self.identity(row['pending'][0]), *row['pending'][1:])
        return out

    def frame(self, label, inputs=(), expect=None):
        """One whole frame on every machine; the refusal reason or None."""
        o, w = self.o, self.w
        o.begin_frame()
        for i, code, pressed in inputs:
            o.input(i, code, pressed)
            for p in self.portables:
                require(p.input(i, code, pressed) == OK, f'{label}/{p.m.name}: input')
        seed, reason = o.read32(RNG_STATE), None
        moves_before = [o.read32(o.obj(i) + 0x2020) for i in LIVE]
        loading = [o.read32(o.obj(i) + 0x708) for i in LIVE]
        try:
            if self.active:
                o.fight_frame()
            else:
                for i in LIVE:
                    o.model_frame(i, False)
                o.manager_frame()
        except R.UnportedPredicate as e:
            reason = f'predicate:{e}'
        except RefusedBody as e:
            reason = f'body:{e}'
        conditions = {d['arm']: d['conditions'] for d in w['moves'] + self.triggers}
        if not reason and any(R.unsupported(conditions[x['move']]) for x in o.cond_observations):
            reason = 'predicate:short_circuit'
        self.notes_now = notes = self.notes()
        tag = f'w{w["index"]}/{label}'
        if reason:
            self.coverage.add('refused_' + reason)
            self.stats['refused_frames'] += 1
            for p in self.portables:
                rc = p.fight_frame()
                require(rc == UNSUPPORTED, f'{tag}/{p.m.name}: rc={rc}, original {reason}')
                require(p.notes == notes[:len(p.notes)], f'{tag}/{p.m.name}: notifications before the refusal')
            self.digest.update(json.dumps([tag, reason]).encode())
            return reason
        want = self.full_snapshot()
        ends = [o.ends.count(o.obj(i)) for i in LIVE]
        live = [self.expected(i, int(bool(ends[i]))) for i in LIVE]
        contexts = [self.original_context(i) for i in LIVE]
        for p in self.portables:
            rc = p.fight_frame()
            where = f'{tag}/{p.m.name}'
            require(rc == OK, f'{where}: rc={rc}')
            require(p.notes == notes, f'{where}: notifications {p.notes} != {notes}')
            for i in LIVE:
                got = p.live_state(i)
                for key, value in live[i].items():
                    if key == 'nodes':
                        continue
                    require(got[key] == value, f'{where}: model {i} {key} {self.show(key, got[key], value)}')
                self.compare_nodes(p, i, got['nodes'], live[i]['nodes'], where)
                require(p.context(i) == contexts[i], f'{where}: context {i} {U.difference(p.context(i), contexts[i])}')
            got = p.snapshot(w['order'])
            for key in want:
                require(got[key] == want[key], f'{where}: {key} {U.difference(got[key], want[key])}')
        self.count(o, moves_before, loading, notes, ends)
        self.digest.update(json.dumps([tag, want, notes, live, contexts], sort_keys=True, separators=(',', ':'),
                                      default=lambda b: b.hex()).encode())
        return None

    @staticmethod
    def show(key, got, want):
        if key == 'animation':
            return [(k * 4, a, b) for k, (a, b) in enumerate(zip(struct.unpack('<66I', got), struct.unpack('<66I', want))) if a != b]
        return U.difference(got, want) if isinstance(want, (dict, list, tuple)) else f'{got!r} != {want!r}'[:200]

    def compare_nodes(self, p, i, got, want, where):
        for k, (a, b) in enumerate(zip(got, want)):
            macro = self.o.scenes[i]['nodes'][k]['type'] == 1
            known = range(24) if macro else range(36)
            require(all(a[x] == b[x] for x in known), f'{where}: model {i} node {k} {a.hex()} != {b.hex()}')
        self.stats['nodes_compared'] += len(want)

    def count(self, o, before, loading, notes, ends):
        st = self.stats
        st['frames'] += 1
        st['frames_with_fight' if self.active else 'frames_without_fight'] += 1
        now = [o.read32(o.obj(i) + 0x2020) for i in LIVE]
        st['moves_started'] += sum(map(bool, loading))
        st['moves_ended'] += sum(map(bool, ends))
        st['sounds'] += sum(r[0] in ('play', 'stop') for r in notes)
        st['notifications'] += len(notes)
        for pick in o.picks:
            if pick.get('applied') == 'transition' and pick['move'] in self.index_of:
                self.selected[self.moves[self.index_of[pick['move']]]['name'].decode()] += 1
        st['selections'] += len(o.picks)
        self.history = getattr(self, 'history', [])
        name = lambda p: self.moves[self.index_of[p]]['name'].decode() if p else None
        self.history.append([(name(now[i]), struct.unpack('<I', o.uc.mem_read(o.obj(i) + 0x2078, 4))[0], bool(ends[i])) for i in LIVE])

    # ------------------------------------------------------------ scenarios
    def keys(self, name):
        return self.keys_of(self.full_move(self.by_name[name])['conditions'])

    def attack(self, name, gap, side, active=True, early=False):
        """Press one attack from the stance and follow it to the next stance."""
        self.live(self.team, gap, active=active)
        self.history = []
        tap, hold = self.keys(name)[:2]
        label = f'{name.decode()}/{gap:g}/{side}'
        for f in range(6):
            self.frame(f'{label}/{f}')
        self.frame(f'{label}/hold', [(side, c, 1) for c in hold])
        for f in range(3 if hold else 0):
            self.frame(f'{label}/held{f}')
        self.frame(f'{label}/tap', [(side, c, 1) for c in tap])
        self.frame(f'{label}/load')
        for f in range(90):
            inputs = []
            if f == 16:
                inputs = [(side, c, 0) for c in (*tap, *hold)]
            if early and f in (20, 24):
                inputs = [(side, c, f == 20) for c in self.keys(b'UpperCut')[0]]
            self.frame(f'{label}/{f + 1}', inputs)
            if f > 20 and self.history[-1][side][0] == 'StanceIdle' and not early:
                break
        played = [(r[side][0], r[side][1]) for r in self.history]
        names = [n for k, (n, _) in enumerate(played) if not k or played[k - 1][0] != n]
        self.timeline[label + ('' if active else '/no fight') + ('/early' if early else '')] = \
            [(n, sum(1 for x in played if x[0] == n), max((x[1] for x in played if x[0] == n and x[1] < 2 * 10 ** 9), default=0)) for n in names]
        return names

    def mash(self, frames, gap, ring, codes, voices, active):
        """Random presses and releases of both fighters."""
        rng = self.rng
        self.live(self.team, gap, ring, voices, active)
        held = [set(), set()]
        for f in range(frames):
            inputs = []
            for i in LIVE:
                for code in [c for c in held[i] if rng.random() < .07]:
                    held[i].discard(code)
                    inputs.append((i, code, 0))
                if rng.random() < .11:
                    code = rng.choice(codes)
                    if code not in held[i]:
                        held[i].add(code)
                        inputs.append((i, code, 1))
            if self.frame(f'mash{f}', inputs):
                return False
        return True

    def run(self):
        skeleton = (b'Skeleton', b'Skeleton', b'SKELETON')
        fighter = lambda weapon, *more: ((skeleton, (b'Weapon', weapon, b'WEAPON'), *more), 10, (), None)
        magic = (((b'Skeleton', b'SkeletonMagic', b'SkeletonMagic'), (b'Weapon', b'FireBall', b'MAGIC')), 10, (), None)
        missile = (((b'Skeleton', b'SkeletonMissile', b'SkeletonMissile'), (b'Weapon', b'Shuriken', b'RANGED')), 10, (), None)
        self.team = [fighter(b'Fists'), fighter(b'Fists'), magic, missile]
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.timeline = {}
        self.refusals()
        for n, name in enumerate(ATTACKS):
            for side in LIVE:
                names = self.attack(name, {b'Sweep': 260.0, b'FrontKick': 190.0}.get(name, 70.0), side, active=bool(n % 2 == side))
                # Without an enemy the direction word is 1 for both, so the right fighter measures negative distances.
                require((side or name.decode() in names) and len(names) > 2 and names[-1] == 'StanceIdle', f'{name}: {names}')
        self.attack(b'LowKick', 70.0, 0, early=True)
        print('Attacks:', json.dumps(self.timeline), flush=True)

        pool = [k for k, d in enumerate(self.moves) if d['locks'] and R.holds(d['locks'], *self.team[0][:3], ())]
        used = [self.keys_of(self.full_move(k)['conditions']) for k in pool]
        codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])})
        self.key_codes = codes
        for n in range(8):
            ring = ((-900.0, 900.0), (-170.0, 170.0))[n % 2]
            self.mash(260, (60.0, 110.0, 240.0, 30.0)[n % 4], ring, codes, (S.VOICES[n % 3], S.VOICES[(n + 1) % 3], b'', b''), n % 4 != 3)
            print(f'Mash {n}: {self.stats["frames"]} frames, {len(self.selected)} Moves', flush=True)

    def refusals(self):
        o = self.o
        # A physics Move through +0x218: 0x4a4950d4 is not ported.
        self.live(self.team)
        for f in range(3):
            self.frame(f'physics{f}')
        fall = self.by_name[b'PhysicalFall']
        arm = self.moves[fall]['arm']
        o.picks.append({})              # the inherited trace expects a selection around the setter
        o.call(0x4a494b54, o.obj(0), arm, 0)
        for p in self.portables:
            p.m.write(p.shells[0]['state'], struct.pack('<2I', fall + 1, arm + 0xa8))
            before = p.m.read(p.models[0], C.sizeof(p.ty['UModel']))
            require(p.fight_frame() == UNSUPPORTED and before == p.m.read(p.models[0], len(before)), f'{p.m.name}: physics Move')
        require(self.frame('transition') == 'predicate:transition', 'the original does not reach 0x4a4950d4')
        # Two Moves of the round stage at once: 0x4a40b66c is not ported.
        first = next(d['name'] for d in self.moves if o.read32(d['arm'] + 0x14c) == 1 and d['locks'] and
                     R.holds(d['locks'], *self.team[0][:3], ()))
        self.live(self.team, start=first)
        o.put32(o.fight + 0x134, 1)
        for p in self.portables:
            p.setup(list(LIVE), True, 1)
        require(self.frame('recenter') == 'predicate:recenter', 'the original does not recenter')
        # A frame Action that is not ported, inside the model update.
        creates = lambda d: not d['name'].startswith(b'Shop') and any(
            self.o.read32(p + 0x14) == 0 and self.o.read32(self.o.read32(p) + 8) == 0x4a45281c for p in o.words(d['info'] + 0x4c))
        throw, armed = next((d['name'], l) for d in self.moves if d['locks'] and creates(d) for l in R.loadouts_for(d['locks'])
                            if l[1] == 10 and b'Skeleton' in [i[0] for i in l[0]])
        self.thrown = throw.decode()
        team, self.team = self.team, [armed, *self.team[1:]]
        self.live(self.team, start=throw)
        reason = None
        for f in range(120):
            reason = self.frame(f'throw{f}')
            if reason:
                break
        self.team = team
        require(reason == 'body:CreatePlayer', f'thrown weapon: {reason}')
        for p in self.portables:
            bad = p.m.call('sf2_fight_model_set_pending', 'ppuuui', p.fight, p.models[0], 5000, 1, 0, -1)
            require(bad == ARGUMENT, f'{p.m.name}: unknown Move')
        self.coverage.add('refusal:unknown_move')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-fight-cycle' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / os.environ.get('SF2_ARMV6K', 'build/recovery/armv6k') / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(C.CDLL(str(lib)), 48 << 20), T.ArmMachine(arm)]
    types = [layouts(m.ptr) for m in machines]

    o = OriginalFightCycle()
    source = INPUT / 'unpacked/files/assets/animations/moves.xml'
    raw, tactics = source.read_bytes(), TACTICS.read_bytes()
    model_files = sorted({f for row in V.SCENE_FILES for f in row})
    before = {f: sha256((MODELS_DIR / f).read_bytes()) for f in model_files}
    move_pointers, trigger_pointers = o.load_corpus(raw)
    o.build_scenes(V.SCENE_FILES)
    moves = [o.read_registry_move(p) for p in move_pointers]
    triggers = [o.read_registry_trigger(p) for p in trigger_pointers]
    document = list(preprocess(ET.fromstring(raw))[0].find('Moves'))
    require(len(moves) == len(document) == 903, 'corpus size')
    o.reset_fixtures()
    world = CycleWorld(o, machines, types, moves, triggers, document)
    print('Original corpus, scenes and settings loaded', flush=True)
    world.run()
    stats, coverage, digest = world.stats, world.coverage, world.digest

    require(source.read_bytes() == raw and TACTICS.read_bytes() == tactics, 'original XML changed')
    require(before == {f: sha256((MODELS_DIR / f).read_bytes()) for f in model_files}, 'source models changed')
    missing = [k for k, v in o.cycle_hits.items() if not v]
    require(not missing, f'missing ARM boundaries: {missing}')
    for name in ('refused_predicate:transition', 'refused_predicate:recenter', 'refused_body:CreatePlayer', 'refusal:unknown_move'):
        require(name in coverage, f'scenario coverage lacks {name}')
    for name in ('frames_with_fight', 'frames_without_fight', 'moves_started', 'moves_ended', 'sounds', 'selections'):
        require(stats[name] > 0, f'scenario coverage lacks {name}')

    binary = temp_path('test-fight-cycle' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_fight_cycle.c'), '-lm', '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

    paths = ['engine/include/sf2/fight_cycle.h', 'engine/src/fight_cycle.c', 'engine/tests/test_fight_cycle.c',
             'engine/include/sf2/move_manager_update.h', 'engine/src/move_manager_update.c', 'engine/src/model_play.c',
             'engine/src/model_frame.c', 'engine/src/model_animation.c', 'engine/src/pose_loop.c', 'engine/src/model_scene.c',
             'engine/Makefile', 'tools/sf2_fight_cycle_oracle.py', 'tools/verify-fight-cycle.py', 'tools/verify-move-sound.py',
             'docs/recovery/fight-cycle-arm-inspection.txt']
    report = dict(
        status='pass', step='fight-cycle', hard_float=args.hard_float,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()),
        statistics={k: int(v) for k, v in sorted(stats.items())}, coverage=sorted(coverage),
        original_logs=dict(o.play_logs), selected_moves=dict(sorted(world.selected.items())), attack_timeline=world.timeline, key_codes=world.key_codes,
        thrown_weapon_move=world.thrown, tactics_random=[[n.decode() for n in world.delays[0]],
                                                         [(n.decode(), a, b) for n, a, b in world.delays[1]]],
        original_arm_boundaries={k: hex(v) for k, v in CYCLE_BOUNDARIES.items()}, original_arm_hit_counts=o.cycle_hits,
        arm_boundaries_verified=len(CYCLE_BOUNDARIES), portable_arm32_layouts=ARM32_LAYOUTS, original_functions_stubbed=False,
        original_arm_code_sha256=sha256(o.cycle_code), result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed', source_files_unchanged=True, source_sha256=sha256(raw),
        tactics_sha256=sha256(tactics), model_source_sha256=before,
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'Two live fighters without an enemy relation (+0x1e4 = 0): hits, damage, AI and the Enemy parts of Conditions, play and '
            'listeners are not reached; both fighters of the original fight have one',
            'ModelObject, its attributes and Fight are fixture memory around members built by their original constructors; the '
            'scene is loaded by its original loader; node positions at the start are the rest pose moved to the ring',
            'Fight 0x4a4165f4 runs from its entry to the return of 0x4a489fa0; camera, HUD and the rest after it are not executed',
            'Gravitation, FrictionForce, IterativeProcess are the internalSettings values written by the oracle; frame time is 0',
            'Physics Moves through +0x218, the recentering 0x4a40b66c, newborn models, CreatePlayer and the idle start are refused',
            'Children of the inherited world are registered but not updated; not integrated into fighter',
        ],
        model_update_4a49b21c=True, fight_update_4a4165f4='entry to the return of 0x4a489fa0', enemy=False, hits=False,
        integrated_into_fighter_preview=False)
    out = ROOT / 'build/recovery' / (args.report_name or ('fight-cycle' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], selected=report['selected_moves'],
                          result_sha256=report['result_sha256']), indent=2))


if __name__ == '__main__':
    main()
