#!/usr/bin/env python3
"""Differential genuine ARM verifier for two fighters that see each other.

The fight of verify-fight-pack.py with the relation +0x1e4 on both sides: the
original links the models by 0x4a49a1c4, the port by
sf2_fight_session_build_enemies. Every frame is one genuine 0x4a4165f4 against
one sf2_fight_session_frame on native C and ARM11; the search for hits runs on
both sides and stops at the call of 0x4a499d68, see sf2_fight_enemy_oracle.py.

Compared after every frame, beyond what the pack verifier compares: the Enemy
fields of both contexts, every touch (who, which Attack, which edges, where),
the spent Attack and the tracker list about the enemy.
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
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

from sf2_fight_cycle_oracle import FIGHT_GLOBAL
from sf2_fight_enemy_oracle import OriginalFightEnemy, ENEMY_BOUNDARIES
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_pack', ROOT / 'tools/verify-fight-pack.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
spec = importlib.util.spec_from_file_location('context_fight', ROOT / 'tools/verify-move-context-fight.py')
X = importlib.util.module_from_spec(spec)
spec.loader.exec_module(X)
PK, K, U, T, V, S = F.PK, F.K, F.U, F.T, F.V, F.S
require, alloc, LIVE, NONE = F.require, F.alloc, F.LIVE, K.NONE
OK, ARGUMENT, TRUNCATED, FORMAT, RANGE, UNSUPPORTED = 0, 2, 3, 4, 5, 6
HIT_CALLBACK = U.CALLBACK + 0x20
HIT_NOTIFY = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p)
ENEMY_LAYOUTS = dict(HitCapsule=40, FightContact=48, FightEnemies=28, SessionEnemies=20, ActorView=40)
TOUCH_CASES = 24000
CONTEXT_CASES = 72


def layouts(ptr):
    ty = F.layouts(ptr)
    W, P = C.c_uint32, ty['P']
    Z = C.c_uint64 if ptr == 8 else W

    def struct_of(name, fields):
        ty[name] = type(name, (C.Structure,), {'_fields_': fields})
    struct_of('ActorView', [('nodes', P), ('count', W), ('pivot', W), ('mirrored', W), ('alignment', W * 3), ('walls', W * 2),
                            ('present', W)])
    struct_of('HitCapsule', [('words', W * 10)])
    struct_of('FightContact', [('attacker', W), ('target', W), ('interval', W), ('ignored', W), ('target_edge', W),
                               ('attacking_edge', W), ('place', W * 6)])
    struct_of('FightEnemies', [('directions', P), ('direction_count', W), ('trackers', P), ('views', P), ('frame', W), ('hit', P),
                               ('context', P)])
    struct_of('SessionEnemies', [('image', P), ('directions', P), ('size', Z), ('hit', P), ('context', P)])
    if ptr == 4:
        sizes = dict(ENEMY_LAYOUTS, ActorView=40)
        got = {k: C.sizeof(ty[k]) for k in sizes}
        require(got == sizes, f'enemy ARM32 layouts {got}')
    return ty


class EnemyMachine(F.PackMachine):
    def __init__(self, machine, ty, pack, assets, turns):
        self.turns = turns
        super().__init__(machine, ty, pack, assets)
        v = self.vault
        self.turn_file = alloc(v, turns)
        self.touches = []
        if machine.name == 'native':
            self.hit_callback = HIT_NOTIFY(self._native_hit)
            self.hit_address = C.cast(self.hit_callback, C.c_void_p).value
        else:
            self.hit_address = HIT_CALLBACK
            machine.arm.uc.hook_add(UC_HOOK_CODE, self._arm_hit, begin=HIT_CALLBACK, end=HIT_CALLBACK)
        self.link = v.alloc(C.sizeof(ty['SessionEnemies']))
        self.strict = False

    # -------------------------------------------------------- callback
    def _hit(self, context, contact):
        require(context == self.session, 'hit context')
        x = self.get('FightContact', contact)
        self.touches.append((x.attacker, x.target, x.interval, x.ignored, (x.target_edge, x.attacking_edge), bytes(x.place)))

    def _native_hit(self, context, contact):
        try:
            self._hit(context, contact)
        except Exception as error:      # ctypes would swallow it
            self.failure = error

    def _arm_hit(self, uc, address, size, _):
        self._hit(uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    # -------------------------------------------------------- build
    def session_size(self, config):
        return self.m.call('sf2_fight_session_size_enemies', 'ppp', self.root_address(), config, self.block_size)

    def session_build(self, config, size, turns=None, length=None):
        self.put(self.link, self.ty['SessionEnemies'](self.file, turns or self.turn_file, len(self.turns) if length is None else length,
                                                      0 if self.strict else self.hit_address, self.session))
        return self.m.call('sf2_fight_session_build_enemies', 'pppppp', self.session, self.root_address(), config, self.link,
                           self.block, size)

    def build_session(self, *config):
        super().build_session(*config)
        # Sf2FightSession.enemies is found by its own pointers.
        head = self.session + C.sizeof(self.ty['SessionHead'])
        raw, ptr = self.m.read(head, 4096), self.m.ptr
        want = (0 if self.strict else self.hit_address).to_bytes(ptr, 'little') + self.session.to_bytes(ptr, 'little')
        size, at = C.sizeof(self.ty['FightEnemies']), None
        for k in range(0, len(raw) - size, ptr):
            x = self.ty['FightEnemies'].from_buffer_copy(raw, k)
            if raw[k + size - 2 * ptr:k + size] == want and x.direction_count == self.move_count and x.trackers:
                at = k
                break
        require(at is not None, 'Sf2FightEnemies in the session')
        self.enemies = head + at

    def fight_frame(self):
        self.touches = []
        return super().fight_frame()

    # -------------------------------------------------------- state
    def enemy_tracker(self, i):
        x = self.get('FightEnemies', self.enemies)
        t = self.get('TrackerList', x.trackers + i * C.sizeof(self.ty['TrackerList']))
        rows = []
        for k in range(t.count):
            r = U.P_at(self, 'TrackerRec', t.records, k)
            rows.append((self.umoves.index(r.move), bytes(r)[self.m.ptr:self.m.ptr + 24].hex()))
        return rows, t.capacity

    def enemy_context(self, i):
        c = self.get('Prepared', self.prepared(i))
        names = lambda v: [self.text_at(v.items + k * C.sizeof(self.ty['Text'])) for k in range(v.count)]
        return dict(has=c.enemy, names=names(c.ctx.animations[1]),
                    intervals=[(self.text_at(p), self.get('Live', p).type) for p in
                               (c.related[0] + k * C.sizeof(self.ty['Live']) for k in range(c.counts[0]))],
                    variables=(c.variables[0], c.variables[1]) == tuple(self.st['objects'][j] for j in (i, i ^ 1)), moves=names(c.ctx.moves))


class EnemyWorld(F.PackWorld):
    def __init__(self, source, machines, types, packs, turns):
        self.turn_files = turns
        self.touch_order = []
        super().__init__(source, machines, types, packs)

    def make_machine(self, m, ty, pack):
        return EnemyMachine(m, ty, pack, self.assets[:2], self.turn_files[m.ptr])

    def before_start(self):
        """The relation, after the constructors and before the first frame."""
        o = self.o
        for i in LIVE:
            o.link(i, i ^ 1)
        o.put32(o.fight + 0x224, 0)
        self.fight_frames = 0

    def frame(self, label, inputs=(), expect=None):
        o = self.o
        o.put32(o.fight + 0x224, self.fight_frames)
        reason = super().frame(label, inputs, expect)
        self.fight_frames += 1
        if reason:
            return reason
        touches = [self.touch(t) for t in o.touches]
        lists, contexts = [self.original_enemy_tracker(i) for i in LIVE], [self.original_enemy_context(i) for i in LIVE]
        for p in self.portables:
            where = f'w{self.w["index"]}/{label}/{p.m.name}'
            require(p.touches == touches, f'{where}: touches {p.touches} != {touches}')
            for i in LIVE:
                require(p.enemy_tracker(i) == lists[i], f'{where}: tracker of the enemy {i} {U.difference(p.enemy_tracker(i), lists[i])}')
                got = p.enemy_context(i)
                require(got == contexts[i], f'{where}: enemy context {i} {U.difference(got, contexts[i])}')
        self.digest.update(json.dumps([label, touches, lists, contexts], default=lambda b: b.hex()).encode())
        st = self.stats
        for t in touches:
            st['touches'] += 1
            st['touches_ignored'] += t[3]
            attacker = self.moves[self.index_of[o.read32(o.obj(t[0]) + 0x2020)]]['name'].decode()
            edge = self.edge_name(t[1], t[4][0])
            self.touched[(attacker, edge)] += 1
            self.touch_order.append((self.w['index'], label, t[0], int(not t[3])))
        st['directions'] += sum(len(b) for b in o.read_candidates_table())
        self.facings.update(struct.unpack('<b', o.uc.mem_read(o.obj(i) + 0x2054, 1))[0] for i in LIVE)
        if touches:
            self.coverage.add('odd_frame_touch' if self.fight_frames % 2 == 0 else 'even_frame_touch')
        return None

    def edge_name(self, i, edge):
        if not edge:
            return 'anywhere'
        begin, _ = struct.unpack_from('<2I', self.o.scene_bytes[i], 0x58)
        return self.o.text(self.o.read32(begin + 4 * (edge - 1)) + 0x1c).decode()

    def attack_rows(self, i):
        o = self.o
        move = o.read32(o.obj(i) + 0x2020)
        return {p: k for k, p in enumerate(self.moves[self.index_of[move]]['interval_pointers'])} if move else {}

    def touch(self, t):
        o = self.o
        i = next(k for k in LIVE if o.obj(k) == t['attacker'])
        require(t['target'] == o.obj(i ^ 1) and t['spent'] == t['attack'], 'touch of the original')
        require(t['hit'] != bool(t['ignored']), 'only the first touch is a hit')
        edge = lambda k, p: self.edges[k][p] + 1 if p else 0
        return (i, i ^ 1, self.attack_rows(i)[t['attack']], int(bool(t['ignored'])), (edge(i ^ 1, t['edges'][0]), edge(i, t['edges'][1])),
                t['place'])

    def expected(self, i, ended):
        out = super().expected(i, ended)
        spent, other = out['member']
        out['member'] = (self.attack_rows(i)[spent] + 1 if spent else 0, other)
        return out

    def original_enemy_tracker(self, i):
        rows, capacity = self.o.enemy_tracker(i)
        return [(self.w['arm_move'][struct.unpack_from('<I', r)[0]], r[4:].hex()) for r in rows], capacity

    def original_enemy_context(self, i):
        o = self.o
        ctx = o.obj(i) + 0x2a4
        return dict(has=o.uc.mem_read(ctx + 0xaa, 1)[0], names=o.texts(ctx + 0x2c),
                    intervals=[(o.text(p + 0xc), o.read32(p + 0x18)) for p in o.words(o.read32(ctx + 0xc))],
                    variables=(o.read32(ctx + 0xc0), o.read32(ctx + 0xc4)) == tuple(o.read32(o.obj(j) + 0x1f4) + 0x160 for j in (i, i ^ 1)),
                    moves=o.texts(ctx + 0x14))

    # ------------------------------------------------------------ scenarios
    def run(self, long=True):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.team, self.timeline, self.touched, self.facings = [PK.FISTS] * 4, {}, Counter(), Counter()
        self.fight_frames = 0
        self.o.input = self.key
        # Each strike from both sides and at two distances: near and out of reach.
        for name in K.ATTACKS:
            for side in LIVE:
                for gap in {b'Sweep': (260.0, 170.0), b'FrontKick': (190.0, 330.0)}.get(name, (70.0, 400.0)):
                    played = self.strike(name, gap, side)
                    if gap < 300.0:
                        require(name.decode() in played, f'{name}/{gap}/{side}: {played}')
        print('Strikes:', json.dumps(self.timeline), flush=True)
        self.clash()
        self.throw()
        self.turn()
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        for n, (frames, gap, ring) in enumerate(((500, 130.0, (-400.0, 400.0)), (250, 60.0, (-170.0, 170.0)), (250, 240.0, (-900.0, 900.0)),
                                                 (250, 90.0, (-400.0, 400.0)), (250, 130.0, (-250.0, 250.0))) if long else ()):
            finished = self.mash(frames, gap, ring, self.key_codes, (S.VOICES[n % 3], S.VOICES[(n + 1) % 3]), True)
            require(finished, f'mash {n}: the original left the ported part')
            print(f'Mash {n}: {self.stats["frames"]} frames, {len(self.selected)} Moves, {self.stats["touches"]} touches', flush=True)

    def mirrored(self, side, codes):
        """Keys as the player of that side presses them: 3 and 7 trade places."""
        swap = {2: 8, 3: 7, 4: 6, 6: 4, 7: 3, 8: 2}
        return [swap.get(c, c) for c in codes] if side else list(codes)

    def strike(self, name, gap, side):
        self.live(self.team, gap, (-900.0, 900.0))
        self.history = []
        tap, hold = (self.mirrored(side, codes) for codes in self.keys(name)[:2])
        label = f'{name.decode()}/{gap:g}/{side}'
        before = self.stats['touches']
        for f in range(6):
            self.frame(f'{label}/{f}')
        self.frame(f'{label}/hold', [(side, c, 1) for c in hold])
        for f in range(3 if hold else 0):
            self.frame(f'{label}/held{f}')
        self.frame(f'{label}/tap', [(side, c, 1) for c in tap])
        for f in range(90):
            self.frame(f'{label}/{f + 1}', [(side, c, 0) for c in (*tap, *hold)] if f == 16 else ())
            if f > 20 and self.history[-1][side][0] == 'StanceIdle':
                break
        names = [r[side][0] for r in self.history]
        self.timeline[label] = [n for k, n in enumerate(names) if not k or names[k - 1] != n] + [self.stats['touches'] - before]
        return names

    def clash(self):
        """Both strike in the same frame: the first one searched is the hit, the
        other touch is spent for nothing. The order alternates with +0x224."""
        self.clashes = {}
        tap, hold = self.keys(b'LowKick')[:2]
        both = lambda codes, pressed: [(i, c, pressed) for i in LIVE for c in self.mirrored(i, codes)]
        for late in (0, 1):
            self.live(self.team, 70.0, (-900.0, 900.0))
            first = len(self.touch_order)
            script = {6 + late: both(hold, 1), 10 + late: both(tap, 1), 26: both((*tap, *hold), 0)}
            for f in range(40):
                self.frame(f'clash{late}/{f}', script.get(f, ()))
            self.clashes[late] = [(label.split('/')[1], i, hit) for _, label, i, hit in self.touch_order[first:]]
        require([[row[1:] for row in self.clashes[k]] for k in (0, 1)] in ([[(0, 1), (1, 0)], [(1, 1), (0, 0)]], [[(1, 1), (0, 0)], [(0, 1), (1, 0)]]),
                f'both orders of two touches: {self.clashes}')
        print('Clash:', json.dumps(self.clashes), flush=True)

    def throw(self):
        """The throws start on distance and facing alone and drag the enemy along."""
        self.throws = {}
        for name in (b'ThrowForward', b'ThrowThroughTheBack'):
            tap, hold = self.keys(name)[:2]
            for gap in (60.0, 90.0):
                self.live(self.team, gap, (-900.0, 900.0))
                self.history = []
                label = f'{name.decode()}/{gap:g}'
                for f in range(8):
                    self.frame(f'{label}/{f}')
                reason = None
                for f in range(230 if gap < 80.0 and name == b'ThrowForward' else 110):
                    inputs = [(0, c, 1) for c in (*hold, *tap)] if f == 0 else [(0, c, 0) for c in (*tap, *hold)] if f == 30 else ()
                    reason = self.frame(f'{label}/t{f}', inputs)
                    if reason:
                        break
                pairs = [(a[0], b[0]) for a, b in self.history]
                self.throws[label] = ([p for k, p in enumerate(pairs) if not k or pairs[k - 1] != p], reason)
        print('Throws:', json.dumps(self.throws), flush=True)

    def turn(self):
        """One fighter flips over the other. A stance keeps its facing (StanceIdle
        has no SetDirection); the next step of each turns it to the enemy."""
        self.live(self.team, 130.0, (-900.0, 900.0))
        self.history = []
        script = {4: [(0, 2, 1)], 20: [(0, 2, 0)], 60: [(0, 2, 1)], 80: [(0, 2, 0)], 190: [(0, 7, 1), (1, 3, 1)], 200: [(0, 7, 0), (1, 3, 0)]}
        for f in range(240):
            self.frame(f'turn{f}', script.get(f, ()))
        side = [struct.unpack('<f', self.o.live_state(i)['mass_center'][:4])[0] for i in LIVE]
        facing = [struct.unpack('<b', self.o.uc.mem_read(self.o.obj(i) + 0x2054, 1))[0] for i in LIVE]
        self.turned = dict(moves=sorted({n for r in self.history for n in (r[0][0], r[1][0])}), facing=facing,
                           x=[round(x, 1) for x in side])
        require(side[0] > side[1] and facing == [-1, 1], f'the fighters do not face each other: {self.turned}')
        print('Turn:', json.dumps(self.turned), flush=True)

    def refusals(self):
        """A damaged or foreign turn file, a hit without a listener, bad calls."""
        for p in self.portables:
            m, v, tag, turns = p.m, p.vault, p.m.name, p.turns
            config = p.configure(1, 70.0, (-400.0, 400.0), (b'Male', b'Male'), (1, -1))
            for label, edit, length, want in (
                    ('magic', (0, b'X'), None, FORMAT), ('version', (4, b'\x02'), None, FORMAT), ('count', (8, b'\x01'), None, FORMAT),
                    ('foreign pack', (12, bytes([turns[12] ^ 1])), None, FORMAT), ('kind', (16 + 5, b'\x04'), None, FORMAT),
                    ('short', None, len(turns) - 1, FORMAT), ('header', None, 8, TRUNCATED)):
                raw = bytearray(turns)
                if edit:
                    raw[edit[0]:edit[0] + len(edit[1])] = edit[1]
                rc = p.session_build(config, p.room, alloc(v, raw), length)
                require(rc == want, f'{tag}: turn file {label} rc={rc}')
                require(m.call('sf2_fight_session_frame', 'p', p.session) == want, f'{tag}: frame of a failed session')
                self.coverage.add('refusal:turns ' + label)
            require(m.call('sf2_fight_session_build_enemies', 'pppppp', p.session, p.root_address(), config, 0, p.block, p.room) == ARGUMENT,
                    f'{tag}: no relation')
            require(m.call('sf2_fight_session_frame', 'p', p.session) == ARGUMENT, f'{tag}: frame without a build')
        # Without a listener the frame of the first touch is refused, not one frame earlier.
        for p in self.portables:
            p.strict = True
        try:
            self.live(self.team, 70.0, (-900.0, 900.0))
            tap, hold = self.keys(b'LowKick')[:2]
            script = {6: [(0, c, 1) for c in hold], 10: [(0, c, 1) for c in tap]}
            for f in range(80):
                for i, code, pressed in script.get(f, ()):
                    self.o.begin_frame()
                    self.key(i, code, pressed)
                    for p in self.portables:
                        require(p.input(i, code, pressed) == OK, 'input')
                self.o.put32(self.o.fight + 0x224, f)
                self.o.begin_frame()
                self.o.fight_frame()
                rcs = [p.fight_frame() for p in self.portables]
                require(rcs == [UNSUPPORTED if self.o.touches else OK] * len(rcs), f'frame {f}: rc={rcs}, {len(self.o.touches)} touches')
                if self.o.touches:
                    break
            require(self.o.touches, 'no touch')
        finally:
            for p in self.portables:
                p.strict = False
        self.coverage.add('refusal:hit without a listener')

    # ------------------------------------------------------------ capsules
    def capsules(self, machines, types):
        """0x4a48aa64 arithmetic and 0x4a21c0dc on given capsules."""
        o, rng = self.o, random.Random(0x21c0dc)
        o.arena = o.run_arena
        one, two, out = (o.fixture(bytes(0x200)) for _ in range(3))
        sides = []
        for m, ty in zip(machines, types):
            m.reset()
            nodes, edge = m.alloc(2 * V.NODE), m.alloc(64)
            sides.append((m, nodes, edge, [m.alloc(40) for _ in range(2)], m.alloc(24)))
        flat = lambda: rng.choice((0.0, 0.0, 1.0, 10.0))
        answers = Counter()
        for n in range(TOUCH_CASES):
            size = rng.choice((1.0, 30.0, 100.0, 300.0))
            made = []
            for at, slot in ((one, 0), (two, 1)):
                point = lambda: [rng.uniform(-size, size) if rng.random() < .9 else flat() for _ in range(3)]
                a, b = point(), point()
                shape = rng.random()
                if shape < .08:
                    b[0] = a[0]
                elif shape < .16:
                    b[1] = a[1]
                elif shape < .18:
                    b = list(a)
                elif shape < .24 and slot:
                    a, b = [x + d for x, d in zip(made[0][1], (flat(), flat(), 0.0))], [x + d for x, d in zip(made[0][2], (flat(), flat(), 0.0))]
                margins = rng.choice(((0.0, 0.0), (0.0, 0.5), (0.35, 0.0), (rng.random() * .5, rng.random() * .5)))
                radius = 0.0 if rng.random() < .15 else rng.choice((3.0, 6.0, 16.0, rng.uniform(0.0, 40.0)))
                a, b = [list(struct.unpack('<3f', struct.pack('<3f', *x))) for x in (a, b)]
                raw = o.capsule(at, a, b, margins, radius)
                made.append((raw, a, b, margins, radius))
                for m, nodes, edge, slots, _ in sides:
                    for k, x in enumerate((a, b)):
                        m.write(nodes + k * V.NODE + 8, struct.pack('<3f', *x))
                    m.write(edge, struct.pack('<8I4f4I', 0, 0, 0, 1, 0, 0, 1, 0, 0.0, radius, *margins, 0, 0, 0, 0))
                    m.call('sf2_hit_capsule', 'ppp', edge, nodes, slots[slot])
                    same(m.read(slots[slot], 40), raw, f'{m.name}: capsule {n}')
            answer, place = o.touch(one, two, out)
            for m, _, _, slots, result in sides:
                m.write(result, bytes(24))
                got = m.call('sf2_hit_capsules_touch', 'pppp', slots[0], slots[1], result, result + 12)
                require(got == answer, f'{m.name}: case {n} touch {got} != {answer}')
                if answer:
                    same(m.read(result, 24), place, f'{m.name}: place {n}')
            kind = 'no' if not answer else 'cross' if place[:8] == place[12:20] else 'end'
            answers[('thin ' if made[0][4] + made[1][4] == 0 else '') + kind] += 1
            self.digest.update(bytes([answer]) + (place if answer else b''))
        o.arena = None
        self.stats['capsule_pairs'] = TOUCH_CASES
        self.answers = dict(sorted(answers.items()))
        require(set(answers) == {'no', 'cross', 'end', 'thin no', 'thin cross'}, f'touch answers {answers}')
        print('Capsules:', json.dumps(self.answers), flush=True)


def contexts(machines, stats, digest):
    """0x4a4853d0 with an enemy that carries mods, after a genuine PerkManager
    constructor: the fighters of the world above have no Perks."""
    o, rng = X.OriginalMoveContextFight(), random.Random(0x4853d0)
    names = [b'UpperCut', b'LowKick', b'Stance', b'A']
    for case in range(CONTEXT_CASES):
        fight = case % 3 != 0
        initial = dict(intervals=[], moves=[b'UpperCut', b''], animations=[[b'old-me'], [b'old-enemy'], [b'old-parent'], [b'old-child']],
                       physics=[0, 0, 0])
        o.initialize_fight(initial, 0x12345678)
        rows = [dict(words=[rng.randrange(1 << 32), rng.randrange(1 << 32)], remaining_bits=0x3fc00000, stage=2, check=1, bullets=[0, 0],
                     max_bits=0x42c80000, end=0, won=0, over=0, player=int(i == 0), health_bits=0x42480000, ranged=None, latch=rng.choice((0, 1, 255)),
                     sign=rng.choice((-1, 1)), frame=rng.randrange(1, 1 << 32), active=rng.choice((0, 0, 1)), physics_frame=3,
                     physics_names=rng.sample(names, rng.randrange(3)), move_names=rng.choice((None, [], rng.sample(names, 2))),
                     intervals=[(n, rng.randrange(8)) for n in rng.sample(names, rng.randrange(3))]) for i in range(4)]
        parent, children = rng.choice((None, 2)), rng.choice(([], [3]))
        encoded = o.update_models(rows, parent, children)
        o.put32(o.obj(0) + 0x1e4, o.obj(1))
        mods = lambda actor: [[(b'PerkA', rng.choice(names), rng.choice((b'ModFlag', b'')), rng.choice((0, 1, 1, None))) for _ in range(rng.randrange(4))]
                              for _ in range(2)]
        groups = [mods(0), mods(1)]
        retired = [(b'PerkB', rng.choice(names), b'ModFlag', t) for t in (0, 1, 1)[:rng.randrange(4)]]
        o.update_manager(groups, retired)
        if not fight:
            o.put32(FIGHT_GLOBAL, 0)
            for offset in (0xd4, 0xec):             # kept without a Fight
                o.uc.mem_write(o.CTX + offset, bytes(12))
        raw, _, calls = o.prepare_fight()
        word = lambda at: struct.unpack_from('<I', raw, at)[0]
        lists = [o.descriptions(k) for k in (0xc8, 0xd4, 0xe0, 0xec)]
        if fight:
            queries = [(c[0], c[3]) for c in calls if c[0] in ('active', 'retired')]
            require(queries == [('active', o.obj(0)), ('retired', o.obj(0)), ('active', o.obj(1)), ('active', o.obj(1))], f'queries {queries}')
            require(lists[1] == lists[3], 'the enemy vectors of the original')
            stats['enemy_mods'] += len(lists[1])
        signed = lambda at: struct.unpack_from('<i', raw, at)[0]
        want = dict(has=raw[0xaa], signs=[signed(k) for k in (0x8c, 0x90, 0x94, 0x98)], frames=[word(k) for k in (0x6c, 0x74, 0x70, 0x78)],
                    physics=list(raw[0xac:0xaf]), names=[o.names(k) for k in range(4)], words=[(word(a), word(a + 8)) for a in X.META],
                    variables=(word(0xc0), word(0xc4)), enemy_intervals=rows[1]['intervals'])
        for m in machines:
            m.reset()
            ty = X.layouts(m.ptr)
            _, context = T.put_context(m, initial)
            out = alloc(m, context + bytes(C.sizeof(ty['Prepared']) - len(context)))
            ip = m.alloc(5512)
            m.call('sf2_input_history_init', 'p', ip)
            objects = [m.alloc(C.sizeof(ty['Model'])) for _ in rows]
            for i, r in enumerate(rows):
                x = ty['Model']()
                x.names.physics, x.names.active = X.names(m, ty, r['physics_names']), r['active']
                x.names.move = alloc(m, X.names(m, ty, r['move_names'])) if r['move_names'] is not None else 0
                x.names.words[:] = r['words']
                live = b''.join(bytes(X.text(m, ty['Text'], n)) + struct.pack('<I', kind) + bytes(-(C.sizeof(ty['Text']) + 4) % m.ptr)
                                for n, kind in r['intervals'])
                x.intervals, x.count = alloc(m, live) if live else 0, len(r['intervals'])
                x.input, x.variables = ip if i == 0 else 0, o.obj(i) + 0x1160
                x.enemy = objects[1] if i == 0 else 0
                x.parent = objects[parent] if i == 0 and parent else 0
                x.children = alloc(m, objects[3].to_bytes(m.ptr, 'little')) if i == 0 and children else 0
                x.child_count = len(children) if i == 0 else 0
                x.health[:] = struct.unpack('<2I', encoded[i])
                x.key, x.initialized, x.kind, x.max, x.remaining = 0x12345678, 1, 1, r['max_bits'], r['remaining_bits']
                x.sign, x.latch, x.frame, x.physics_frame, x.stage, x.player, x.check = (
                    r[k] for k in ('sign', 'latch', 'frame', 'physics_frame', 'stage', 'player', 'check'))
                m.write(objects[i], bytes(x))
            manager = X.put_manager(m, ty, groups, retired)
            room = [alloc(m, bytes(C.sizeof(ty['Desc']) * 32)) for _ in range(2)] + [m.alloc(m.ptr * 4 * 32)]
            storage = lambda n: alloc(m, ty['Storage'](room[0], n, room[1], 32, room[2], n))
            need = len(lists[0]) + len(lists[1])
            if fight:
                if need:
                    before = m.read(out, C.sizeof(ty['Prepared']))
                    rc = m.call('sf2_move_context_prepare_fight_enemy', 'pppuup', out, objects[0], manager, 0, 1, storage(need - 1))
                    require(rc == RANGE and m.read(out, len(before)) == before, f'{m.name}: room for both mod lists rc={rc}')
                rc = m.call('sf2_move_context_prepare_fight_enemy', 'pppuup', out, objects[0], manager, 0, 1, storage(need))
            else:
                rc = m.call('sf2_move_context_prepare_detached_enemy', 'pp', out, objects[0])
            require(rc == OK, f'{m.name}: context {case} rc={rc}')
            g = ty['Prepared'].from_buffer_copy(m.read(out, C.sizeof(ty['Prepared'])))
            live = [(m.read(t.data, t.length), struct.unpack('<I', m.read(at + C.sizeof(ty['Text']), 4))[0]) for at, t in (
                (p, ty['Text'].from_buffer_copy(m.read(p, C.sizeof(ty['Text'])))) for p in
                (g.related[0] + k * ((C.sizeof(ty['Text']) + 4 + m.ptr - 1) // m.ptr * m.ptr) for k in range(g.counts[0])))]
            got = dict(has=g.enemy, signs=list(g.signs), frames=list(g.frames), physics=list(g.ctx.physics),
                       names=[X.read_names(m, ty, g.ctx.animations[k]) for k in range(4)], words=[(x.a, x.c) for x in g.data],
                       variables=tuple(g.variables), enemy_intervals=live)
            for k in want:
                if k == 'words':                    # a missing relation keeps its words
                    present = [True, True, parent is not None, bool(children)]
                    require(all(a == b for a, b, there in zip(got[k], want[k], present) if there), f'{m.name}: context {case} {k}')
                    continue
                require(got[k] == want[k], f'{m.name}: context {case} {k} {got[k]} != {want[k]}')
            if fight:
                rows_of = [X.read_descriptions(m, ty, v) for v in (g.active[0], g.active[1], g.retired[0], g.retired[1])]
                require(rows_of == lists, f'{m.name}: mods {case} {rows_of} != {lists}')
                require([X.read_mods(m, ty, v) for v in g.ctx.mods] == [[x[:2] for x in v] for v in lists[:2]], f'{m.name}: mod view {case}')
        digest.update(repr((case, want, lists if fight else None)).encode())
    stats['contexts_with_mods'] = CONTEXT_CASES
    require(stats['enemy_mods'] > 20, 'mods of the enemy')


def same(got, want, label):
    """Equal bits, or NaN on both sides."""
    if got != want:
        for a, b in zip(struct.unpack(f'<{len(got) // 4}f', got), struct.unpack(f'<{len(want) // 4}f', want)):
            require(a == b and math.copysign(1, a) == math.copysign(1, b) or a != a and b != b, f'{label}: {a!r} != {b!r}')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--application', action='store_true', help='hardfp code and files of the built fighter, without the random fights')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    args.hard_float |= args.application
    suffix = '-application' if args.application else '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-fight-enemy' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    if args.application:
        arm = ROOT / 'build/fighter-preview/sf2-fighter-preview.elf'
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]

    source = PK.load_world(OriginalFightEnemy)
    o = source.o
    raw = {p: p.read_bytes() for p in (PK.SOURCE, K.TACTICS, *[F.MODELS_DIR / f for row in V.SCENE_FILES[:2] for f in row])}
    source.delays = o.load_settings()
    packs = [PK.Pack(source, ptr=m.ptr) for m in machines]
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    info = packs[1].manifest(source)
    built = ROOT / 'build/fighter-preview/assets-manifest.json'
    manifest = json.loads(built.read_text()) if built.exists() else {}
    plain = manifest.get('plain', {})                       # the same Moves; the application holds more of them
    shipped = (plain.get('pack', {}).get('sha256'), plain.get('turns', {}).get('sha256'))
    equal = shipped == (info['sha256'], sha256(turns[4]))
    require(not args.application or equal, f'the built application holds other files: {shipped}')

    types = [layouts(m.ptr) for m in machines]
    world = EnemyWorld(source, machines, types, packs, turns)
    if not args.application:            # the application needs none of these by themselves
        contexts(machines, world.stats, world.digest)
        world.capsules(machines, types)
    world.run(not args.application)
    world.refusals()
    stats, coverage, digest = world.stats, world.coverage, world.digest
    digest.update(turns[4])

    require(all(p.read_bytes() == data for p, data in raw.items()), 'original files changed')
    missing = [k for k, v in o.enemy_hits.items() if not v]
    require(not missing, f'missing ARM boundaries: {missing}')
    for name in ('touches', 'touches_ignored', 'moves_started', 'moves_ended', 'sounds', 'selections', 'keys'):
        require(stats[name] > 0, f'scenario coverage lacks {name}')
    require(set(world.facings) == {1, -1}, f'facings {world.facings}')
    require({'odd_frame_touch', 'even_frame_touch'} <= coverage or args.application, f'both frame parities: {coverage}')

    # The same files under the sanitizers, with random keys.
    binary, image, turn_file = (temp_path(n + suffix) for n in ('test-fight-enemy', 'fists-enemy.sfmv', 'fists-enemy.sfdr'))
    image.write_bytes(packs[0].data)
    turn_file.write_bytes(turns[8])
    models = []
    for k, asset in enumerate(world.assets[:2]):
        models.append(temp_path(f'enemy-fighter-{k}{suffix}.sfm'))
        models[-1].write_bytes(asset)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_fight_enemy.c'), '-lm', '-o', str(binary)], check=True)
    long_run = subprocess.run([str(binary), str(image), *map(str, models), str(turn_file)], check=True, stdout=subprocess.PIPE, text=True).stdout
    print(long_run, end='')

    paths = ['engine/include/sf2/fight_contact.h', 'engine/src/fight_contact.c', 'engine/include/sf2/fight_cycle.h',
             'engine/src/fight_cycle.c', 'engine/include/sf2/fight_pack.h', 'engine/src/fight_pack.c', 'engine/include/sf2/fight_session.h',
             'engine/src/fight_session.c', 'engine/src/move_context_prepare.c', 'engine/src/move_context_manager.c',
             'engine/src/move_candidate_producer.c', 'engine/src/move_action_producer.c', 'engine/src/move_event_dispatch.c',
             'engine/src/move_manager_update.c', 'engine/tests/test_fight_enemy.c', 'engine/Makefile', 'tools/sf2_fight_enemy_oracle.py',
             'tools/verify-fight-enemy.py', 'tools/sf2_fight_pack.py', 'tools/verify-fight-pack.py', 'tools/verify-fight-cycle.py',
             'tools/sf2_fight_cycle_oracle.py', 'docs/recovery/fight-enemy-arm-inspection.txt']
    report = dict(
        status='pass', step='fight-enemy', hard_float=args.hard_float, application_elf=args.application,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()),
        pack_sha256=info['sha256'], turns=dict(sha256=sha256(turns[4]), bytes=len(turns[4]), kinds=dict(Counter(map(str, turns[4][16:])))),
        files_equal_built_application=equal, session_block_bytes=world.machines[1].room,
        statistics={k: int(v) for k, v in sorted(stats.items())}, coverage=sorted(coverage),
        selected_moves=dict(sorted(world.selected.items())), strikes=world.timeline, clashes=world.clashes, throws=world.throws, turn=world.turned,
        touches={f'{a} -> {b}': n for (a, b), n in sorted(world.touched.items())}, capsule_answers=getattr(world, 'answers', None),
        original_arm_boundaries={k: hex(v) for k, v in ENEMY_BOUNDARIES.items()}, original_arm_hit_counts=o.enemy_hits,
        arm_boundaries_verified=len(ENEMY_BOUNDARIES), portable_arm32_layouts=ENEMY_LAYOUTS,
        original_functions_stubbed=['0x4a499d68 returns at once after its arguments are read'],
        original_arm_code_sha256=sha256(o.enemy_code), result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed', sanitizer_run=long_run.split('\n')[0], source_files_unchanged=True,
        source_sha256={p.relative_to(ROOT).as_posix(): sha256(d) for p, d in raw.items()},
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'What a hit does (0x4a499d68: damage, HP, reactions, Hit and Strike events, combo timer, hit effects) is cut out of the '
            'original run and absent from the port; the fight goes on as if the strike had passed through',
            'Two fighters with fists, no AI (attributes +0x8e = 0), no children; the gate 0x4a488984 and the inner selector of an '
            'AI press are refused',
            'Attributes, Fight and ring are fixture memory; the frame counter +0x224 starts at 0 and is advanced by the verifier',
            'No Perks in these fights; a context whose enemy carries mods is checked apart, on typed manager entries',
            'Physics Moves, round stages and recentering, camera, HUD and the rest of 0x4a4165f4 are not executed',
        ],
        enemy=True, hit_search=True, hits=False, integrated_into_fighter_preview=True)
    out = ROOT / 'build/recovery' / (args.report_name or ('fight-enemy' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], selected=report['selected_moves'], touches=report['touches'],
                          block=report['session_block_bytes'], result_sha256=report['result_sha256']), indent=2))


if __name__ == '__main__':
    main()
