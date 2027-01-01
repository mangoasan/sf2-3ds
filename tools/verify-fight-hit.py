#!/usr/bin/env python3
"""Differential genuine ARM verifier for the consequences of a hit.

The fight of verify-fight-enemy.py with nothing cut out: every frame is one
genuine 0x4a4165f4, hits, damage, reactions and falls included, against one
sf2_fight_session_frame of a session built by sf2_fight_session_build_hits on
native C and ARM11.

Compared after every frame, beyond what the enemy verifier compares: the whole
record of the last hit, HP (value and stored words), combo, magic charge,
shock, the request of a HitEffect and every shown effect, the damage memory of
both trackers, the order of the hits. The generator, Moves, nodes and physics
of the falling bodies are part of the inherited comparison.
"""
import argparse
import ctypes as C
import importlib.util
import json
import math
import os
import random
import struct
import subprocess
from collections import Counter

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_S0, UC_ARM_REG_SP)

import sf2_fight_hits as FH
from sf2_fight_hit_oracle import HIT_BOUNDARIES, ITEM, OriginalFightHit, bits, f32
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_enemy', ROOT / 'tools/verify-fight-enemy.py')
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)
F, PK, K, U, T, V, S = E.F, E.PK, E.K, E.U, E.T, E.V, E.S
require, alloc, LIVE, NONE, OK, ARGUMENT, TRUNCATED, FORMAT, RANGE, UNSUPPORTED = (
    E.require, E.alloc, E.LIVE, E.NONE, E.OK, E.ARGUMENT, E.TRUNCATED, E.FORMAT, E.RANGE, E.UNSUPPORTED)
CLOCK_CALLBACK, NOTIFY_CALLBACK, EFFECT_CALLBACK = (U.CALLBACK + k for k in (0x40, 0x60, 0x80))
CLOCK_NOTIFY = C.CFUNCTYPE(C.c_uint32, C.c_void_p)
HIT_NOTIFY = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_void_p)
EFFECT_NOTIFY = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_void_p, C.c_float, C.c_void_p)
HIT_LAYOUTS = dict(HitRecord=92, HitModel=292, Hits=52, SessionHits=24, HitEvent=24, CurrentEvent=16, HitsHeader=64)
DAMAGE_CASES, POWER_CASES = 1200, 30000

# The stops of the earlier verifiers at what is ported now.
K.CycleWorld._stop = lambda *_: None            # Event conditions
K.CycleWorld._transition = lambda *_: None      # 0x4a4950d4
_unsupported = K.R.unsupported


def unsupported(conditions):
    return any((c.get('unsupported') and c['kind'] != 0x15) or unsupported(c['children']) for c in conditions)


K.R.unsupported = unsupported


def layouts(ptr):
    ty = E.layouts(ptr)
    W, P, I, B = C.c_uint32, ty['P'], C.c_int32, C.c_uint8
    Z = C.c_uint64 if ptr == 8 else W
    text = ty['Text']

    def struct_of(name, fields):
        ty[name] = type(name, (C.Structure,), {'_fields_': fields})
    struct_of('ItemText', [('data', P), ('length', Z)])
    struct_of('HitRecord', [('point', W * 3), ('nearest', W * 3), ('impulse', W * 3), ('target_edge', W), ('attacking_edge', W),
                            ('move', W), ('base', W), ('damage', W), ('total', W), ('defense', ty['ItemText']), ('name', text),
                            ('from_player', W), ('combo', W), ('flags', B * 8)])
    struct_of('HitPart', [('name', text), ('first', I), ('last', I)])
    struct_of('HitInterval', [('parts', P), ('count', W), ('kind', W)])
    struct_of('HitContext', [('interval', P), ('words', W * 4), ('bytes', B * 4)])
    struct_of('HitModel', [('info', P), ('half_life', W), ('health', W), ('record', ty['HitRecord']), ('effect', W * 8), ('combo', W * 5),
                           ('received', W), ('combo_received', W), ('landed', W), ('criticals', W), ('magic', W), ('scales', W * 2),
                           ('impulse_scale', W * 3), ('effect_scale', W), ('extra', W), ('combo_time', W), ('wears', B),
                           ('invulnerable', B), ('loosening', B), ('shocked', B), ('dead', B), ('untouched', B), ('unhurt', B),
                           ('reserved', B), ('part', ty['HitPart']), ('interval', ty['HitInterval']), ('hit', ty['HitContext']),
                           ('strike', ty['HitContext'])])
    struct_of('Hits', [('settings', P), ('rating', P), ('flags', P), ('models', P), ('blood', W), ('no_damage', W), ('drop_weak', W),
                       ('clock', P), ('notify', P), ('effect', P), ('context', P), ('eclipse', W), ('raid', W)])
    struct_of('SessionHits', [('data', P), ('size', Z), ('clock', P), ('notify', P), ('effect', P), ('context', P)])
    struct_of('HitEvent', [('name', text), ('type_name', text), ('type', W), ('negate', W)])
    struct_of('CurrentEvent', [('type', W), ('type_name', text), ('hit_name', P)])
    struct_of('HitsHeader', [('words', W * 16)])
    struct_of('Rating', [('player', W), ('attributes', P), ('attribute_count', Z), ('rules', P), ('rule_count', Z)])
    struct_of('Attribute', [('name', ty['ItemText']), ('value', I)])
    if ptr == 4:
        got = {k: C.sizeof(ty[k]) for k in HIT_LAYOUTS}
        require(got == HIT_LAYOUTS, f'hit ARM32 layouts {got}')
    return ty


class HitMachine(E.EnemyMachine):
    def __init__(self, machine, ty, pack, assets, turns, files, hard):
        self.files, self.file_index, self.hard, self.clock = files, 0, hard, 0
        self.shown, self.struck = [], []
        super().__init__(machine, ty, pack, assets, turns)
        v = self.vault
        self.hit_files = [alloc(v, data) for data in files]
        if machine.name == 'native':
            self.callbacks = CLOCK_NOTIFY(lambda _: self.clock), HIT_NOTIFY(self._struck), EFFECT_NOTIFY(self._native_effect)
            self.hit_calls = [C.cast(f, C.c_void_p).value for f in self.callbacks]
        else:
            self.hit_calls = [CLOCK_CALLBACK, NOTIFY_CALLBACK, EFFECT_CALLBACK]
            for address, body in zip(self.hit_calls, (self._arm_clock, self._arm_struck, self._arm_effect)):
                machine.arm.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, f: f(uc), user_data=body, begin=address, end=address)
        self.hit_link = v.alloc(C.sizeof(ty['SessionHits']))

    # -------------------------------------------------------- callbacks
    def _struck(self, context, target, record):
        self.struck.append((target, bytes(self.get('HitRecord', record))))

    def _effect(self, target, effect, scale, action):
        raw = self.m.read(effect, 32)
        self.shown.append((target, raw[:24], struct.unpack_from('<I', raw, 24)[0], scale, self.action_id(action)))

    def action_id(self, address):
        return struct.unpack('<I', self.m.read(address + 16, 4))[0]

    def _native_effect(self, context, target, effect, scale, action):
        self._effect(target, effect, bits(scale), action)

    def _leave(self, uc):
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _arm_clock(self, uc):
        uc.reg_write(UC_ARM_REG_R0, self.clock)
        self._leave(uc)

    def _arm_struck(self, uc):
        self._struck(*(uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)))
        self._leave(uc)

    def _arm_effect(self, uc):
        target, effect, third = (uc.reg_read(r) for r in (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
        if self.hard:
            self._effect(target, effect, uc.reg_read(UC_ARM_REG_S0), third)
        else:
            self._effect(target, effect, third, struct.unpack('<I', uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 4))[0])
        self._leave(uc)

    # -------------------------------------------------------- build
    def put_hits(self, address=None, length=None):
        k = self.file_index
        self.put(self.hit_link, self.ty['SessionHits'](address or self.hit_files[k], len(self.files[k]) if length is None else length,
                                                       *self.hit_calls, self.session))
        return self.hit_link

    def session_size(self, config):
        return self.m.call('sf2_fight_session_size_hits', 'pppp', self.root_address(), config, self.put_hits(), self.block_size)

    def session_build(self, config, size, address=None, length=None):
        self.put(self.link, self.ty['SessionEnemies'](self.file, self.turn_file, len(self.turns), 0 if self.strict else self.hit_address,
                                                      self.session))
        return self.m.call('sf2_fight_session_build_hits', 'ppppppp', self.session, self.root_address(), config, self.link,
                           self.put_hits(address, length), self.block, size)

    def build_session(self, *config):
        # The files differ in length, so each has its own block.
        blocks = self.__dict__.setdefault('blocks', {})
        self.block, self.room = blocks.get(self.file_index, (None, 0))
        super().build_session(*config)
        blocks[self.file_index] = self.block, self.room
        head, ptr = self.session + C.sizeof(self.ty['SessionHead']), self.m.ptr
        raw = self.m.read(head, 8192)
        want = b''.join(v.to_bytes(ptr, 'little') for v in (*self.hit_calls, self.session))
        offset = self.ty['Hits'].clock.offset
        at = [k for k in range(0, len(raw) - C.sizeof(self.ty['Hits']), ptr) if raw[k + offset:k + offset + 4 * ptr] == want]
        require(len(at) == 1, f'Sf2FightHits in the session: {at}')
        self.hits = head + at[0]
        self.hurt = self.get('Hits', self.hits).models

    def edit(self, kind, address, **values):
        x = self.get(kind, address)
        for name, value in values.items():
            setattr(x, name, value)
        self.put(address, x)

    def hit_model(self, i):
        return self.hurt + i * C.sizeof(self.ty['HitModel'])

    def set_health(self, i, value, words):
        self.edit('HitModel', self.hit_model(i), health=bits(value))
        at = self.field('owned', i) + self.ty['Owned'].model.offset
        self.m.write(at + self.ty['Model'].health.offset, words)

    def fight_frame(self):
        self.shown, self.struck = [], []
        return super().fight_frame()

    # -------------------------------------------------------- state
    def item_text(self, t):
        return self.m.read(t.data, t.length) if t.length else b''

    def hit_state(self, i):
        x, model = self.get('HitModel', self.hit_model(i)), self.get('UModel', self.models[i])
        owner = self.get('Owned', self.field('owned', i)).model
        r, row = x.record, None
        if r.flags[7]:
            row = dict(point=bytes(r.point), nearest=bytes(r.nearest), impulse=bytes(r.impulse), target_edge=r.target_edge,
                       attacking_edge=r.attacking_edge, move=r.move, base=r.base, damage=r.damage, total=r.total,
                       defense=self.item_text(r.defense), name=self.m.read(r.name.data, r.name.length) if r.name.length else b'',
                       from_player=r.from_player, combo=r.combo, flags=bytes(r.flags[:7]))
        names = owner.names.physics
        size = C.sizeof(self.ty['Text'])
        producer = self.get('ProdModel', self.models[i])
        return dict(
            record=row, effect=bytes(x.effect), combo=tuple(x.combo), received=x.received, combo_received=x.combo_received,
            landed=x.landed, criticals=x.criticals, magic=x.magic, charged=self.bullets(i), health=x.health, words=bytes(owner.health),
            combo_time=x.combo_time, loosening=x.loosening, shocked=x.shocked, dead=x.dead, untouched=x.untouched, unhurt=x.unhurt,
            critical=producer.critical, shock=producer.shock,
            physics_names=[self.text_at(names.items + k * size) for k in range(names.count)])

    def bullets(self, i):
        c = self.get('Owned', self.field('owned', i)).model
        return c.bullets[0]


class HitWorld(E.EnemyWorld):
    def __init__(self, source, machines, types, packs, turns, files, teams, hard):
        self.hit_files_of, self.teams, self.team_index, self.hard = files, teams, 0, hard
        self.health = (1.0, 1.0)
        self.damage, self.reactions, self.falls = Counter(), Counter(), Counter()
        super().__init__(source, machines, types, packs, turns)
        ids = {p: n for p, n in self.action_index.items()}
        place = self.pack.writer.action_place
        self.effect_names = {place[n]: self.o.text(p + 0x1c) for p, n in ids.items() if n in place and
                             self.actions[n]['method'] == FH.HIT_EFFECT}

    def make_machine(self, m, ty, pack):
        return HitMachine(m, ty, pack, self.assets[:2], self.turn_files[m.ptr], self.hit_files_of[m.ptr], self.hard)

    def before_start(self):
        super().before_start()
        o = self.o
        o.arm_fight()
        for i, (_, attributes, rules) in enumerate(self.teams[self.team_index]):
            o.arm_fighter(i, attributes, rules)
        self.before_rows, self.member_rows = [{}, {}], [{}, {}]
        for p in self.machines:
            p.file_index = self.team_index

    def live(self, *args, **kwargs):
        w = super().live(*args, **kwargs)
        for p in self.portables:
            p.edit('Hits', p.hits, drop_weak=1)         # Account +0x220 is 0 in the oracle
        if self.health != (1.0, 1.0):
            for i, value in enumerate(self.health):
                self.set_health(i, value)
        return w

    def set_health(self, i, value):
        o = self.o
        o.set_health(i, value)
        words = bytes(o.uc.mem_read(o.obj(i) + 0x11a8, 8))
        for p in self.portables:
            p.set_health(i, value, words)

    def full_snapshot(self):
        """A chosen fall +0x218 is a Move pointer there and a number here."""
        out = super().full_snapshot()
        for row in out['models']:
            row['state'] = type(row['state'])((self.identity(row['state'][0]), *row['state'][1:]))
        return out

    def attack_rows(self, i):
        """A fall keeps the spent Attack of the Move it broke off."""
        rows = super().attack_rows(i)
        return {**self.before_rows[i], **rows}

    def frame(self, label, inputs=(), expect=None):
        o = self.o
        o.clock = (0x5f3a1b27 + 16 * self.fight_frames + 0x1234567 * self.w['index']) & NONE
        for p in self.portables:
            p.clock = o.clock
        for i in LIVE:
            rows = E.EnemyWorld.attack_rows(self, i)
            if rows:
                self.before_rows[i] = rows
        reason = super().frame(label, inputs, expect)
        require(reason is None, f'{label}: the original left the ported part: {reason}')
        states = [self.original_hit(i) for i in LIVE]
        shown = [(e[0], e[1], e[3], e[2]) for e in o.effects]
        hits = [t for t in o.touches if t['hit']]
        for p in self.portables:
            where = f'w{self.w["index"]}/{label}/{p.m.name}'
            for i in LIVE:
                got = p.hit_state(i)
                require(got == states[i], f'{where}: hit {i} {self.unlike(got, states[i])}')
            mine = [(e[1], e[2], e[3], self.effect_names[e[4]]) for e in p.shown]
            require(mine == shown, f'{where}: effects {mine} != {shown}')
            require([row[0] for row in p.struck] == [next(k for k in LIVE if o.obj(k) == t['target']) for t in hits], f'{where}: hits')
        self.digest.update(json.dumps([label, states, shown], default=lambda b: b.hex()).encode())
        for t in hits:
            self.tally(states[next(k for k in LIVE if o.obj(k) == t['target'])])
        for i in LIVE:
            name = self.history_name(i)
            if name.startswith('Physical') and self.last_names[i] != name:
                self.falls[name] += 1
            self.last_names[i] = name
        return None

    last_names = ['', '']

    def history_name(self, i):
        move = self.o.read32(self.o.obj(i) + 0x2020)
        return self.moves[self.index_of[move]]['name'].decode() if move else ''

    @staticmethod
    def unlike(got, want):
        rows = {}
        for k in want:
            if got[k] != want[k]:
                rows[k] = {n: (got[k][n], want[k][n]) for n in want[k] if got[k][n] != want[k][n]} if isinstance(want[k], dict) and got[k] \
                    else (got[k], want[k])
        return rows

    def tally(self, state):
        st, r = self.stats, state['record']
        first, head, block, critical, shock, disarm, fatal = r['flags']
        st['hits'] += 1
        for name, flag in (('first', first), ('head', head), ('blocked', block), ('critical', critical), ('shock', shock), ('fatal', fatal)):
            st['hits_' + name] += bool(flag)
        st['hits_dead'] += state['dead']
        self.reactions[r['name'].decode()] += 1
        self.coverage.add('defense:' + r['defense'].decode())

    def original_hit(self, i):
        o = self.o
        out = o.hit_state(i)
        if out['record']:
            r = out['record']
            r['target_edge'] = self.edges[i][r['target_edge']] + 1 if r['target_edge'] else 0
            r['attacking_edge'] = self.edges[i ^ 1][r['attacking_edge']] + 1 if r['attacking_edge'] else 0
            r['move'] = self.identity(r['move'])
        return out

    # ------------------------------------------------------------ scenarios
    def run(self, long=True):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.team, self.timeline, self.touched, self.facings = [PK.FISTS] * 4, {}, Counter(), Counter()
        self.fight_frames = 0
        self.o.input = self.key
        for name in K.ATTACKS:                          # a standing opponent guards
            for side in LIVE:
                gap = {b'Sweep': 170.0, b'FrontKick': 190.0}.get(name, 70.0)
                before = self.stats['hits_blocked']
                self.strike(name, gap, side)
                require(self.stats['hits_blocked'] > before, f'{name}/{side}: not guarded')
        print('Strikes:', json.dumps(self.timeline), flush=True)
        self.clash()
        self.throw()
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        self.knockout()
        self.worn_out()
        self.prepared_hits()
        fights = ((0, 500, 100.0, (-400.0, 400.0), (1.0, 1.0)), (0, 400, 90.0, (-250.0, 250.0), (0.2, 0.2)),
                  (1, 400, 90.0, (-250.0, 250.0), (1.0, 1.0)), (2, 400, 90.0, (-250.0, 250.0), (1.0, 1.0)),
                  (3, 400, 80.0, (-200.0, 200.0), (1.0, 0.5)), (1, 400, 70.0, (-170.0, 170.0), (0.4, 0.4)))
        for n, (team, frames, gap, ring, health) in enumerate(fights if long else fights[:2]):
            self.team_index, self.health = team, health
            self.brawl(frames, gap, ring, (S.VOICES[n % 3], S.VOICES[(n + 1) % 3]))
            print(f'Brawl {n}: {self.stats["frames"]} frames, {self.stats["hits"]} hits, falls {dict(self.falls)}', flush=True)
        self.team_index, self.health = 0, (1.0, 1.0)

    def brawl(self, frames, gap, ring, voices):
        """Random keys, each held for a while: both seek each other and strike."""
        rng = self.rng
        self.live(self.team, gap, ring, voices)
        until = [{}, {}]
        for f in range(frames):
            inputs = []
            apart = self.middle(1) - self.middle(0)
            for i in LIVE:
                for code in [c for c, end in until[i].items() if end <= f]:
                    del until[i][code]
                    inputs.append((i, code, 0))
                if rng.random() < .22:
                    towards = 3 if (apart > 0) == (i == 0) else 7
                    codes = [13, 14] if abs(apart) < 170.0 and rng.random() < .6 else [towards] if rng.random() < .5 else self.key_codes
                    code = rng.choice(codes)
                    if code not in until[i]:
                        until[i][code] = f + rng.randrange(2, 12 if code in (13, 14) else 20)
                        inputs.append((i, code, 1))
            self.frame(f'brawl{f}', inputs)

    def middle(self, i):
        return struct.unpack('<f', self.o.uc.mem_read(self.o.obj(i) + 0x3f8 + 0x94 + 0xc, 4))[0]

    def knockout(self):
        """Almost no health left: a guarded kick takes all of it, the body falls
        and lies; kicks go on."""
        self.health = (1.0, 0.01)
        self.live(self.team, 70.0, (-400.0, 400.0))
        tap, hold = self.keys(b'LowKick')[:2]
        for f in range(230):
            phase = f % 60
            inputs = [(0, c, 1) for c in hold] if phase == 6 else [(0, c, 1) for c in tap] if phase == 10 else \
                [(0, c, 0) for c in (*tap, *hold)] if phase == 26 else ()
            self.frame(f'knockout{f}', inputs)
        state = self.original_hit(1)
        require(state['dead'] and state['health'] == 0 and self.falls['PhysicalFall'], f'no knockout: {state["record"]}')
        self.knocked_out = dict(moves=sorted(self.falls), lies_as=self.history_name(1))
        print('Knockout:', json.dumps(self.knocked_out), flush=True)
        self.health = (1.0, 1.0)

    def worn_out(self):
        """The 50th hit lets the Weak nodes go: a few nodes are made Weak."""
        self.live(self.team, 70.0, (-400.0, 400.0))
        o, dropped = self.o, 0
        picked = [k for k, n in enumerate(o.scenes[1]['nodes']) if n['type'] != 1][-4:]
        for k in picked:
            o.uc.mem_write(o.nodes[1][k] + 0x42, b'\1')
            o.uc.mem_write(o.nodes[1][k] + 0x39, b'\1')
            for p in self.portables:
                at = p.runtimes[1].nodes + V.NODE * k + 52
                p.m.write(at + 10, b'\1')
                p.m.write(at + 1, b'\1')
        o.put32(o.obj(1) + 0x234, 49)
        for p in self.portables:
            p.edit('HitModel', p.hit_model(1), received=49)
        tap, hold = self.keys(b'LowKick')[:2]
        for f in range(45):
            self.frame(f'worn{f}', [(0, c, 1) for c in hold] if f == 6 else [(0, c, 1) for c in tap] if f == 10 else
                       [(0, c, 0) for c in (*tap, *hold)] if f == 26 else ())
        dropped = sum(o.uc.mem_read(o.nodes[1][k] + 0x39, 1)[0] == 0 for k in picked)
        require(dropped == len(picked), f'Weak nodes: {dropped} of {len(picked)}')
        self.coverage.add('fiftieth_hit')

    def prepared_hits(self):
        """Two kicks at once, the first one open, on fighters that carry values
        no short fight reaches: a running combo, then changed factors."""
        tap, hold = self.keys(b'LowKick')[:2]
        both = lambda codes, pressed: [(i, c, pressed) for i in LIVE for c in self.mirrored(i, codes)]
        script = {6: both(hold, 1), 10: both(tap, 1), 26: both((*tap, *hold), 0)}
        o = self.o
        for case in ('combo', 'factors', 'invulnerable'):
            self.live(self.team, 70.0, (-900.0, 900.0))
            for f in range(125 if case == 'combo' else 60):
                if f == 15:
                    for i in LIVE:
                        obj, places = o.obj(i), [(p, p.hit_model(i)) for p in self.portables]
                        if case == 'combo':
                            o.uc.mem_write(obj + 0x698, struct.pack('<4IB', 0, 2, 40, 0, 1))
                            change = dict(combo=(C.c_uint32 * 5)(0, 2, 40, 0, 1))
                        elif case == 'factors':
                            for offset, value in ((0x678, 1.25), (0x6ac, 0.8), (0x764, 1.5), (0x768, 0.5), (0x76c, 2.0), (0x770, 0.7),
                                                  (0x774, 0.05)):
                                o.put32(obj + offset, bits(value))
                            change = dict(scales=(C.c_uint32 * 2)(bits(1.25), bits(0.8)), effect_scale=bits(0.7), extra=bits(0.05),
                                          impulse_scale=(C.c_uint32 * 3)(bits(1.5), bits(0.5), bits(2.0)))
                        else:
                            o.uc.mem_write(obj + 0x676, b'\1')
                            change = dict(invulnerable=1)
                        for p, at in places:
                            p.edit('HitModel', at, **change)
                before = self.stats['hits'], self.stats['hits_blocked']
                self.frame(f'{case}{f}', script.get(f, ()))
                if self.stats['hits'] > before[0]:
                    state = next(s for s in map(self.original_hit, LIVE) if s['record'])
                    require(self.stats['hits_blocked'] == before[1], f'{case}: the first kick is guarded')
                    require((state['health'] == bits(1.0)) == (case == 'invulnerable'), f'{case}: health {f32(state["health"])}')
            if case == 'combo':
                counters = [self.original_hit(i)['combo'] for i in LIVE]
                require((0, 0, 0, 3, 0) in counters, f'combo after its time: {counters}')
            self.coverage.add('prepared:' + case)

    # ------------------------------------------------------------ formulas
    def formulas(self):
        """0x4a4984f8 on random attributes, guards, critical hits and places."""
        self.live(self.team, 70.0, (-400.0, 400.0))
        o, rng = self.o, random.Random(0x4984f8)
        team = self.teams[0]
        names = [name for name, _ in team[0][1]]
        attacks = []
        for n, k in enumerate(self.pack.chosen[0]):
            d = self.full_move(k)
            for row, p in enumerate(d['interval_pointers']):
                if o.read32(p + 0x18) == 4:
                    attacks.append((n, d['attack_index'][row], p))
        sets = [[[(name, rng.choice((value, rng.randrange(-30, 60), rng.randrange(-30000, 30001) if name not in (
            b'WeaponDamage', b'UnarmedDamage', b'BodyDefense', b'HeadDefense') else rng.randrange(-200, 300)))) for name, value in
                  team[side][1]] + ([(b'DamageFactor', rng.randrange(-9000, 30000))] if rng.random() < .5 else []) for side in LIVE]
                for _ in range(60)]
        seen = Counter()
        for n in range(DAMAGE_CASES):
            values = sets[n % len(sets)]
            attacker = rng.choice(LIVE)
            move, number, pointer = rng.choice(attacks)
            block, critical = rng.choice(((0, 0), (0, 1), (1, 0), (1, 1)))
            edge = rng.choice([0, *range(len(self.edges[attacker ^ 1]))])
            edge_pointer = next((p for p, k in self.edges[attacker ^ 1].items() if k == edge - 1), 0) if edge else 0
            scales = [rng.choice((1.0, 1.0, 0.5, 1.3)) for _ in range(3)]
            extra = rng.choice((0.0, 0.0, 0.05, -0.4))
            for i in LIVE:
                o.uc.mem_write(o.obj(i) + 0x11d8, o.attributes(values[i]))
            obj = o.obj(attacker)
            for offset, value in ((0x678, scales[0]), (0x6ac, scales[1]), (0x774, extra)):
                o.put32(obj + offset, bits(value))
            want = o.in_cycle_arena(0x4a4984f8, o.obj(attacker ^ 1), pointer, block, critical, edge_pointer)
            own = o.texts(pointer + 0xc8)
            defense = own[0] if own else o.text(0x4a90cd24) if block else (o.text(edge_pointer + 0x34) if edge else b'') or o.text(0x4a90ccf4)
            for p in self.portables:
                for i in LIVE:
                    self.put_values(p, i, values[i])
                p.edit('HitModel', p.hit_model(attacker), scales=(C.c_uint32 * 2)(bits(scales[0]), bits(scales[1])), extra=bits(extra))
                got = p.damage(attacker, move, number, defense, block, critical)
                require(got == want, f'{p.m.name}: damage {n} {f32(got)} != {f32(want)}')
            seen['zero' if f32(want) == 0 else 'huge' if f32(want) > 10 else 'small' if f32(want) < .001 else 'plain'] += 1
            self.digest.update(struct.pack('<I', want))
        self.damage_answers = dict(seen)
        self.stats['damage_cases'] = DAMAGE_CASES
        print('Damage:', json.dumps(self.damage_answers), flush=True)

    def put_values(self, p, i, values):
        """The attributes of fighter i, at the place the session reads them from."""
        info = p.get('Rating', p.get('HitModel', p.hit_model(i)).info)
        rows = b''.join(bytes(p.ty['Attribute'](p.ty['ItemText'](p.stored(name), len(name)), value)) for name, value in values)
        if not hasattr(p, 'value_table'):
            p.value_table = [p.vault.alloc(4096) for _ in LIVE]
        p.m.write(p.value_table[i], rows)
        info.attributes, info.attribute_count = p.value_table[i], len(values)
        p.put(p.get('HitModel', p.hit_model(i)).info, info)

    def powers(self):
        """sf2_pow2f against 0x4a7a1338(2, y) bit by bit."""
        o, rng = self.o, random.Random(0x7a1338)
        edges = [base + k for base in (0x40000000, 0x3f000000, 0x3f800000, 0xbf800000, 0x43000000, 0xc3160000, 0xc2fc0000)
                 for k in range(-4, 5)] + [0, 0x80000000, 0x7f800000, 0xff800000, 1, 0x80000001, 0x4d000000, 0x4d000001, 0xcd000001]
        words = edges + [bits(rng.uniform(-12, 12)) for _ in range(POWER_CASES // 2)] + [bits(rng.uniform(-152, 130)) for _ in range(POWER_CASES // 4)]
        words += [rng.getrandbits(32) for _ in range(POWER_CASES - len(words))]
        for y in words:
            want = o.call(0x4a7a1338, 0x40000000, y)
            for p in self.machines:
                got = p.power(y)
                require(got == want or math.isnan(f32(got)) and math.isnan(f32(want)), f'{p.m.name}: 2^{f32(y)!r} {got:#x} != {want:#x}')
            self.digest.update(struct.pack('<I', want if not math.isnan(f32(want)) else 0x7fc00000))
        self.stats['power_cases'] = len(words)

    def refusals(self):
        """Damaged, foreign and short files; a missing clock."""
        for p in self.machines:
            m, v, tag, data = p.m, p.vault, p.m.name, p.files[0]
            config = p.configure(1, 70.0, (-400.0, 400.0), (b'Male', b'Male'), (1, -1))
            p.file_index = 0
            p.block, p.room = p.blocks[0]
            seal = lambda raw: raw[:12] + struct.pack('<I', PK.zlib.crc32(bytes(raw[64:]))) + raw[16:]
            for label, edit, length, sealed, want in (
                    ('magic', (0, b'X'), None, 0, FORMAT), ('version', (4, b'\2'), None, 0, FORMAT), ('size', (8, b'\1'), None, 0, None),
                    ('checksum', (len(data) - 3, bytes([data[-3] ^ 1])), None, 0, FORMAT), ('foreign pack', (16, bytes([data[16] ^ 1])), None, 0, FORMAT),
                    ('moves', (20, b'\1'), None, 0, FORMAT), ('short', None, len(data) - 1, 0, TRUNCATED), ('header', None, 40, 0, TRUNCATED),
                    ('text', (64 + 3, b'\xff'), None, 1, FORMAT), ('event place', (self.event_at(data), b'\x40\0\0\0'), None, 1, FORMAT),
                    ('event kind', (self.event_at(data) + 4, b'\7'), None, 1, FORMAT)):
                raw = bytearray(data)
                if edit:
                    raw[edit[0]:edit[0] + len(edit[1])] = edit[1]
                if sealed:
                    raw = bytearray(seal(bytes(raw)))
                rc = p.session_build(config, p.room, alloc(v, raw), length)
                require(rc == want if want else rc in (FORMAT, TRUNCATED), f'{tag}: hit file {label} rc={rc}')
                require(m.call('sf2_fight_session_frame', 'p', p.session) == rc, f'{tag}: frame of a failed session')
                self.coverage.add('refusal:hits ' + label)
            calls, p.hit_calls = p.hit_calls, [0, *p.hit_calls[1:]]
            require(p.session_build(config, p.room) == ARGUMENT, f'{tag}: no clock')
            p.hit_calls = calls
            require(p.session_build(config, p.room) == OK, f'{tag}: build after the refusals')
            # A destroyed session takes its events out of the pack again.
            at = [struct.unpack_from('<I', data, self.event_at(data) + 28 * k)[0] for k in (0, 1)]
            offset = (m.ptr + C.sizeof(p.ty['Text']) + 20 + m.ptr - 1) // m.ptr * m.ptr + C.sizeof(p.ty['Text'])
            bound = lambda: [any(m.read(p.file + a + offset, m.ptr)) for a in at]
            require(bound() == [True, True], f'{tag}: events are not bound')
            m.call('sf2_fight_session_destroy', 'p', p.session)
            require(bound() == [False, False], f'{tag}: events left in the pack')
        self.coverage.add('refusal:no clock')

    def event_at(self, data):
        return 64 + 4 * (7 * 3 + 12) + (struct.unpack_from('<I', data, 20)[0] + 3) // 4 * 4


def add_calls():
    def stored(self, text):
        if text not in self.__dict__.setdefault('texts_stored', {}):
            self.texts_stored[text] = alloc(self.vault, text)
        return self.texts_stored[text]

    def damage(self, attacker, move, number, defense, block, critical):
        m = self.m
        pose = self.get('PoseMove', self.get('FightMove', self.table + move * C.sizeof(self.ty['FightMove'])).pose)
        attack, out = self.scratch_attack, self.frame_result
        require(m.call('sf2_attack_at', 'pup', pose.attacks, number, attack) == OK, 'attack')
        args = (self.hits, self.hit_model(attacker), self.hit_model(attacker ^ 1), pose.attacks, attack, self.stored(defense), len(defense),
                block, critical, out)
        rc = m.call('sf2_hit_damage', 'pppppppuup', *args)
        require(rc == OK, f'{m.name}: damage rc={rc}')
        return struct.unpack('<I', m.read(out, 4))[0]

    def power(self, y):
        if self.m.name == 'native':
            f = self.m.lib.sf2_pow2f
            f.restype, f.argtypes = C.c_float, [C.c_float]
            return bits(f(f32(y)))
        arm = self.m.arm
        if self.hard:
            arm.reg32_write(UC_ARM_REG_S0, y)
        value = arm.call(arm.symbols['sf2_pow2f'], y)
        return arm.reg32_read(UC_ARM_REG_S0) if self.hard else value
    HitMachine.stored, HitMachine.damage, HitMachine.power = stored, damage, power
    HitMachine.scratch_attack = property(lambda self: self.__dict__.setdefault('_attack', self.vault.alloc(512)))


add_calls()


def teams():
    """Loadout of the application, then sharper ones made from it."""
    base = FH.fighters()
    change = lambda row, **values: [(k, values.get(k.decode(), v)) for k, v in row] + [
        (k.encode(), v) for k, v in values.items() if k.encode() not in dict(row)]
    (_, mine, _), (_, theirs, rules) = base
    return [
        base,
        # Every open hit is critical and shocks.
        [(1, change(mine, CriticalChance=10000, ShockCriticalHitChance=900000), []), (0, change(theirs, CriticalChance=10000,
                                                                                              ShockCriticalHitChance=900000), rules)],
        # Lifesteal, fast magic charge, a third of critical hits.
        [(1, change(mine, Lifesteal=5000, CriticalChance=3300, MagicPainRecharge=0, MagicDamageRecharge=10000), []),
         (0, change(theirs, Lifesteal=2000, CriticalChance=3300, MagicPainRecharge=20000, ShockHeadHitChance=900000), rules)],
        # Uneven fighters, no attribute for a chance: the base alone.
        [(1, [(k, v) for k, v in change(mine, UnarmedDamage=25, HeadDefense=9, DamageFactor=3000) if k != b'CriticalChance'], []),
         (0, change(theirs, UnarmedDamage=14, BodyDefense=21), [(bits(0.35), bits(2.5), 3, 2), (bits(1.0), 0, 1, 2)])],
    ]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--application', action='store_true', help='hardfp code and files of the built fighter, with two random fights')
    ap.add_argument('--report-name')
    ap.add_argument('--quick', action='store_true', help='fights only, no report')
    args = ap.parse_args()
    args.hard_float |= args.application
    suffix = '-application' if args.application else '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-fight-hit' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    if args.application:
        arm = ROOT / 'build/fighter-preview/sf2-fighter-preview.elf'
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]

    source = PK.load_world(OriginalFightHit)
    o = source.o
    originals = (PK.SOURCE, K.TACTICS, FH.PROGRESS, FH.STAGES, FH.ASSETS / 'internalSettings.xml',
                 *[F.MODELS_DIR / f for row in V.SCENE_FILES[:2] for f in row])
    raw = {p: p.read_bytes() for p in originals}
    settings = o.load_hit_settings()
    source.delays = o.load_settings()
    packs = [PK.Pack(source, ptr=m.ptr) for m in machines]
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    loadouts = teams()
    files = {p.ptr: [FH.compile_hits(source, p, settings, team) for team in loadouts] for p in packs}
    built = ROOT / 'build/fighter-preview/assets-manifest.json'
    manifest = json.loads(built.read_text()) if built.exists() else {}
    plain = manifest.get('plain', {})                       # the same Moves; the application holds more of them
    shipped = (plain.get('pack', {}).get('sha256'), plain.get('turns', {}).get('sha256'), plain.get('hits', {}).get('sha256'))
    equal = shipped == (sha256(packs[1].data), sha256(turns[4]), sha256(files[4][0]))
    require(not args.application or equal, f'the built application holds other files: {shipped}')

    types = [layouts(m.ptr) for m in machines]
    world = HitWorld(source, machines, types, packs, turns, files, loadouts, args.hard_float)
    world.run(not args.application)
    if args.quick:
        print(json.dumps(dict(statistics=world.stats, reactions=world.reactions, falls=world.falls), indent=1))
        return
    if not args.application:
        world.formulas()
        world.powers()
    world.refusals()
    stats, coverage, digest = world.stats, world.coverage, world.digest
    for data in files[4]:
        digest.update(data)

    require(all(p.read_bytes() == data for p, data in raw.items()), 'original files changed')
    missing = [k for k, v in o.hit_hits.items() if not v]
    require(not missing, f'missing ARM boundaries: {missing}')
    for name in ('hits', 'hits_blocked', 'hits_fatal', 'hits_dead', *(() if args.application else (
            'hits_critical', 'hits_head', 'hits_shock', 'damage_cases', 'power_cases'))):
        require(stats[name] > 0, f'scenario coverage lacks {name}')
    require({'PhysicalFall', 'PhysicalGroundHit', 'PhysicalLying'} <= set(world.falls), f'falls {world.falls}')

    # The same files under the sanitizers, with random keys.
    binary, image, turn_file, hit_file = (temp_path(n + suffix) for n in ('test-fight-hit', 'fists-hit.sfmv', 'fists-hit.sfdr', 'fists-hit.sfht'))
    image.write_bytes(packs[0].data)
    turn_file.write_bytes(turns[8])
    hit_file.write_bytes(files[8][1])
    models = []
    for k, asset in enumerate(world.assets[:2]):
        models.append(temp_path(f'hit-fighter-{k}{suffix}.sfm'))
        models[-1].write_bytes(asset)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_fight_hit.c'), '-lm', '-o', str(binary)], check=True)
    long_run = subprocess.run([str(binary), str(image), *map(str, models), str(turn_file), str(hit_file)], check=True,
                              stdout=subprocess.PIPE, text=True).stdout
    print(long_run, end='')

    paths = [path.format(name) for name in ('fight_hit', 'fight_hit_data', 'pow2', 'fight_cycle', 'fight_session', 'model_scene', 'move_transition',
                          'move_model_conditions', 'move_event', 'move_manager_update') for path in ('engine/src/{}.c', 'engine/include/sf2/{}.h')]
    paths += ['engine/src/move_candidate_producer.c', 'engine/src/move_action_producer.c', 'engine/include/sf2/move_sound.h',
              'engine/tests/test_fight_hit.c', 'engine/Makefile', 'tools/sf2_fight_hit_oracle.py', 'tools/sf2_fight_hits.py',
              'tools/sf2_fight_pack.py', 'tools/verify-fight-hit.py', 'tools/verify-fight-enemy.py', 'tools/verify-fight-pack.py',
              'tools/verify-fight-cycle.py', 'docs/recovery/fight-hit-arm-inspection.txt']
    report = dict(
        status='pass', step='fight-hit', hard_float=args.hard_float, application_elf=args.application,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()),
        pack_sha256=sha256(packs[1].data), hits_file=dict(sha256=sha256(files[4][0]), bytes=len(files[4][0])),
        files_equal_built_application=equal, session_block_bytes=world.machines[1].room,
        statistics={k: int(v) for k, v in sorted(stats.items())}, coverage=sorted(coverage),
        selected_moves=dict(sorted(world.selected.items())), reactions=dict(sorted(world.reactions.items())), falls=dict(sorted(world.falls.items())),
        knockout=world.knocked_out, strikes=world.timeline, clashes=world.clashes, throws=world.throws,
        damage_answers=getattr(world, 'damage_answers', None),
        original_arm_boundaries={k: hex(v) for k, v in HIT_BOUNDARIES.items()}, original_arm_hit_counts=o.hit_hits,
        arm_boundaries_verified=len(HIT_BOUNDARIES), portable_arm32_layouts=HIT_LAYOUTS,
        original_functions_stubbed=['0x4a40a31c returns after its arguments are read', '0x4a41d4f4 / 0x4a41c034 answer 0',
                                    's3eTimerGetUTC returns the clock of the frame'],
        original_arm_code_sha256=sha256(o.hit_code), result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed', sanitizer_run=long_run.split('\n')[0], source_files_unchanged=True,
        source_sha256={p.relative_to(ROOT).as_posix(): sha256(d) for p, d in raw.items()},
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'Two fighters with fists, no AI (attributes +0x8e = 0), no children, no Perks: 0x4a700814 runs on empty lists and the port '
            'refuses a hit when a Perk is attached',
            'Attributes are a configuration from CharacterProgress.xml and stages.xml, not a loaded profile; max health is 1',
            'The clock that seeds the generator at a shock test is given by the verifier to both sides',
            'Battle type 1; type 0x15 (raid), statistics 0x4a3fe61c/0x4a3fc928, round rules and the announcement of a critical or head '
            'hit are not ported; the damage statistic +0x6fc is not compared',
            'The fight never ends: a dead fighter lies or stands up as the Moves allow; round stages and recentering are not executed',
            'IgnoresBlock with names, RaidChargeDamage and Attacks with a Player/Enemy factor are refused, none is in the pack',
            'HitEffect ends at the arguments of 0x4a40a31c; camera, HUD and the rest of 0x4a4165f4 are not executed',
        ],
        enemy=True, hit_search=True, hits=True, integrated_into_fighter_preview=True)
    out = ROOT / 'build/recovery' / (args.report_name or ('fight-hit' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], reactions=report['reactions'], falls=report['falls'],
                          block=report['session_block_bytes'], result_sha256=report['result_sha256']), indent=2))


if __name__ == '__main__':
    main()
