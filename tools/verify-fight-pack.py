#!/usr/bin/env python3
"""Differential genuine ARM verifier for the fight prepared for the 3DS.

The SFMV pack of the bare-fists fighter is opened by sf2_fight_pack_open and
two fighters are built from it by sf2_fight_session_build: the code and the
bytes the application uses. The original side is the live fight of the cycle
oracle with the same two fighters. Keys enter both sides at the Fight
dispatcher 0x4a408088 / 0x4a416d8c.

Compared: the selected sets and buckets, every point cache, the first pose,
then after every frame everything verify-fight-cycle.py compares.
"""
import argparse
import ctypes as C
import json
import os
import struct
import subprocess
from collections import Counter

from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0

from sf2_model_assets import compile_model_scene
from sf2_move_context_manager_oracle import MANAGER
from sf2_move_points_oracle import MODELS_DIR
from sf2_recovery import ROOT, sha256, temp_path
import sf2_fight_pack as PK

K = PK.K
S, V, R, U, F, T, H, require, alloc = K.S, K.V, K.R, K.U, K.F, K.T, K.H, K.require, K.alloc
P = U.P
OK, ARGUMENT, TRUNCATED, FORMAT, RANGE, UNSUPPORTED = 0, 2, 3, 4, 5, 6
LIVE = (0, 1)
BIG_BUTTONS, MAGIC_GLOBAL = 0x4a8f4072, 0x4a90ca34
KEY_DOWN, KEY_UP, ENABLE = 0x4a408088, 0x4a416d8c, 0x4a495138
KEY_BOUNDARIES = dict(fight_key_down=KEY_DOWN, fight_key_up=KEY_UP, object_accepts=0x4a495ab0, object_press=0x4a495860,
                      object_release=0x4a495994, object_enable=ENABLE, controller_reset=0x4a48c91c)
PACK_LAYOUTS = dict(Pack=80, FightMove=48, AttackSet=48, FighterSpec=40, SessionConfig=116)
# The fight of two fighters: no children, no flags of a hit.
V.PARENTS[:], V.CHILDREN[:] = [None] * 4, [[] for _ in range(4)]
U.FLAGS[:] = [(0, 0, 0)] * 4


def layouts(ptr):
    ty = PK.layouts(ptr)
    W, V_, B, E, I = C.c_uint32, ty['P'], C.c_uint8, C.c_float, C.c_int32
    Z = C.c_uint64 if ptr == 8 else W

    def struct_of(name, fields):
        ty[name] = type(name, (C.Structure,), {'_fields_': fields})
    text = ty['Text']
    struct_of('FighterSpec', [('model', V_), ('size', Z), ('sprites', V_), ('name', text), ('voice', text), ('x', E),
                              ('facing', I), ('side', B), ('reserved', B * 3)])
    struct_of('SessionConfig', [('fighters', ty['FighterSpec'] * 2), ('ring', ty['FightRing']), ('audio', V_), ('notify', V_),
                                ('context', V_), ('seed', W), ('key', W)])
    struct_of('Asset', [('data', V_), ('size', Z), ('words', W * 16)])
    struct_of('Fighter', [('asset', ty['Asset']), ('runtime', ty['Runtime']), ('names', ty['NodeScene']), ('points', ty['PScene']),
                          ('set', ty['MoveSet']), ('point_model', ty['PModel']), ('owned', ty['Owned']), ('model', ty['FightModel']),
                          ('sprites', V_)])
    struct_of('SessionHead', [('fighters', ty['Fighter'] * 2), ('input', B * 5564 * 2), ('keys', W * 5), ('manager', ty['UManager']),
                              ('contexts', ty['Manager'])])
    if ptr == 4:
        got = {k: C.sizeof(ty[k]) for k in PACK_LAYOUTS}
        require(got == PACK_LAYOUTS, f'pack ARM32 layouts {got}')
    return ty


class PackMachine(K.CycleMachine):
    """The session of one machine behind the interface of the cycle world."""

    def __init__(self, machine, ty, pack, assets):
        super().__init__(machine, ty)
        m, v = machine, self.vault
        self.pack, self.file = pack, v.alloc(len(pack.data))
        self.slot = m.alloc(m.ptr)
        self.read_file()
        self.opened = self.open()
        require(self.opened[0] == OK, f'{m.name}: pack open rc={self.opened[0]}')
        self.root = self.get('Pack', self.opened[1])
        self.assets = [alloc(v, a) for a in assets]
        self.asset_sizes = [len(a) for a in assets]
        self.session = v.alloc(0x10000)
        self.block_size = v.alloc(8)
        self.block = None
        size, w = C.sizeof(ty['FightMove']), pack.writer
        self.table, self.move_count = self.root.moves, self.root.move_count
        at = lambda address: address - PK.BASES[0] + self.file
        self.umoves = [self.get('FightMove', self.table + k * size).update for k in range(self.move_count)]
        require(self.umoves == [at(p) for p in w.updates], f'{m.name}: Moves of the opened pack')
        self.actions = [self.root.actions + k * C.sizeof(ty['SoundAction']) for k in range(self.root.action_count)]
        self.registry_moves = self.address_list(self.root.registry, self.move_count)
        self.registry_triggers = self.address_list(self.root.triggers, self.root.trigger_count)
        self.utriggers = [at(p) for p in w.trigger_pointers]
        m.points = {a: at(p) for a, p in w.m.points.items()}
        self.dummies = [v.alloc(8192) for _ in range(2)]
        for p in self.dummies:
            v.write(p, bytes(8192))
        self.audio = v.alloc(2 * m.ptr)
        self.frame_result = v.alloc(64)

    def read_file(self):
        self.vault.write(self.file, self.pack.data)

    def open(self, size=None):
        rc = self.long_call('sf2_fight_pack_open', 'ppp', self.slot, self.file, len(self.pack.data) if size is None else size)
        return rc, int.from_bytes(self.m.read(self.slot, self.m.ptr), 'little')

    def long_call(self, name, signature, *args):
        """The checksum of the whole file is longer than one budget of the ARM reader."""
        try:
            return self.m.call(name, signature, *args)
        except RuntimeError as error:
            if 'budget' not in str(error):
                raise
        arm = self.m.arm
        for _ in range(20):
            arm.uc.emu_start(arm.reg32_read(UC_ARM_REG_PC), arm.STOP, count=20_000_000)
            if arm.reg32_read(UC_ARM_REG_PC) == arm.STOP:
                return arm.reg32_read(UC_ARM_REG_R0)
        raise RuntimeError(f'{name} does not return')

    def address_list(self, address, count):
        raw, n = self.m.read(address, count * self.m.ptr), self.m.ptr
        return [int.from_bytes(raw[k:k + n], 'little') for k in range(0, len(raw), n)]

    # -------------------------------------------------------- build
    def field(self, name, i=None, inner=None):
        head = self.ty['SessionHead']
        if i is None:
            return self.session + getattr(head, name).offset
        if name == 'input':
            return self.session + head.input.offset + 5564 * i
        at = self.session + head.fighters.offset + i * C.sizeof(self.ty['Fighter']) + getattr(self.ty['Fighter'], name).offset
        return at

    def configure(self, seed, gap, ring, voices, facing):
        m, ty = self.m, self.ty
        m.reset()
        manager = self.field('manager')
        self.put(self.audio, ty['Audio'](self.audio_address, manager))
        text = lambda t: F.text(m, ty['Text'], t) if t else ty['Text'](0, 0)
        specs = [ty['FighterSpec'](self.assets[i], self.asset_sizes[i], 0, text((b'Player', b'Enemy')[i]), text(voices[i]),
                                   gap * (0.5 if i else -0.5), facing[i], V.SIDES[i]) for i in LIVE]
        bits = K.fbits
        return alloc(m, bytes(ty['SessionConfig']((ty['FighterSpec'] * 2)(*specs), ty['FightRing'](bits(ring[0]), bits(ring[1]), 100, 30),
                                                  self.audio, self.callback_address, manager, seed, 0x12345678)))

    def build_session(self, *config):
        m, ty = self.m, self.ty
        self.failure, self.notes, self.reentrant = None, [], {}
        config = self.configure(*config)
        require(self.session_size(config) == OK, f'{m.name}: session size')
        size = int.from_bytes(m.read(self.block_size, m.ptr), 'little')
        if self.block is None:
            self.block, self.room = self.vault.alloc(size), size
        require(size == self.room, 'the block size changed')
        m.write(self.block, b'\xcd' * size)
        if self.session_build(config, size - 1) != RANGE:
            require(False, f'{m.name}: a short block was accepted')
        rc = self.session_build(config, size)
        require(rc == OK, f'{m.name}: session build rc={rc}')
        self.models = [self.field('model', i) for i in LIVE] + self.dummies
        self.sets = [self.field('set', i) for i in LIVE]
        self.manager = self.field('manager')
        self.pool = self.get('UManager', self.manager).pool
        self.st = dict(m=m, ty=ty, objects=[self.field('owned', i) for i in LIVE] + self.dummies,
                       inputs=[self.field('input', i) for i in LIVE])
        self.views = [self.field('points', i) for i in LIVE]
        self.runtimes = []
        for i in LIVE:
            at = self.field('runtime', i)
            self.runtimes.append(self.get('Runtime', at))
            self.runtimes[-1].address = at
        offsets = ty['UModel'].live.offset + 4, ty['UModel'].transition.offset
        self.shells = [dict(pending=p + offsets[0], state=p + offsets[1], node_mem=0, count=0) for p in self.models]

    def session_size(self, config):
        return self.m.call('sf2_fight_session_size', 'ppp', self.root_address(), config, self.block_size)

    def session_build(self, config, size):
        return self.m.call('sf2_fight_session_build', 'ppppp', self.session, self.root_address(), config, self.block, size)

    def root_address(self):
        return self.opened[1]

    def snapshot(self, order):
        out = super().snapshot(order)
        out['models'] = out['models'][:2]               # the rest are placeholders of the reader
        return out

    def sets_of(self, i):
        s, ty = self.get('MoveSet', self.sets[i]), self.ty
        size = C.sizeof(ty['ProdMove'])
        bucket = lambda v: [self.umoves.index(int.from_bytes(self.m.read(v.items + k * size, self.m.ptr), 'little')) for k in range(v.count)]
        listed = lambda v, known: [known.index(p) for p in self.address_list(v.items, v.count)]
        return dict(moves=listed(s.moves, self.registry_moves), triggers=listed(s.triggers, self.registry_triggers),
                    move_buckets=[bucket(v) for v in s.move_buckets],
                    trigger_buckets=[listed(v, self.utriggers) for v in s.trigger_buckets], flags=(s.moves_changed, s.info_changed))

    # -------------------------------------------------------- calls
    def input(self, i, code, pressed):
        return self.m.call('sf2_fight_session_key', 'puiu', self.session, i, code, pressed)

    def fight_frame(self):
        self.notes = []
        return self.checked(self.m.call('sf2_fight_session_frame', 'p', self.session))


class PackWorld(K.CycleWorld):
    """The original fight of two fighters against prepared sessions."""

    def __init__(self, source, machines, types, packs):
        o = source.o
        super().__init__(o, [], [], source.moves, source.triggers, source.document)
        self.actions, self.action_index = source.actions, source.action_index
        self.assets = [compile_model_scene([MODELS_DIR / f for f in row]) for row in V.SCENE_FILES]
        self.machines = [self.make_machine(m, ty, pack) for m, ty, pack in zip(machines, types, packs)]
        self.pack = packs[0]
        self.trigger_ids = self.pack.chosen[1]
        self.hits = Counter()
        for name, address in KEY_BOUNDARIES.items():
            o.uc.hook_add(K.UC_HOOK_CODE, lambda uc, a, s, n: self.hits.update([n]), user_data=name, begin=address, end=address)

    def make_machine(self, m, ty, pack):
        return PackMachine(m, ty, pack, self.assets[:2])

    def before_start(self):
        """For a world that adds to the original models after their constructors."""

    def notes(self):
        place = self.pack.writer.action_place
        return [row if row[0] in ('play', 'stop') or row[0] in (5, 14) else (row[0], row[1], place[row[2]]) for row in super().notes()]

    def rows(self, stage, currents, live=True):
        rows = []
        for i in range(4):
            row = P.encode_row(i, stage=stage, check=1, player=V.SIDES[i], sign=1, bullets=(0, 0), anim_names=[])
            row.update(ranged=None, words=[0, 0], remaining_bits=0, latch=0, frame=0)
            rows.append(row)
        return rows, [0] * 4

    def register(self, w, steps):
        for i in LIVE:
            self.o.register(i)
        w['order'] = list(LIVE)

    def place(self, w, gap=None):
        pass

    def live(self, team, gap=70.0, ring=(-900.0, 900.0), voices=(b'Male', b'Female'), active=True, start=None, facing=(1, -1)):
        """The original fight and the sessions, both with StanceIdle pending."""
        o = self.o
        names = [d['name'] for d in self.moves]
        stand = names.index(b'StanceIdle')
        self.index += 2
        self.portables = []
        w = self.build(self.index + 1, team, 2, [stand] * 4, [b'Player', b'Enemy', b'ChildA', b'ChildB'], voices=tuple(voices[:2]) + (b'', b''))
        require([d['name'] for d in w['moves']] == [names[k] for k in self.pack.chosen[0]], 'the world holds other Moves than the pack')
        self.w, self.arm_move, self.active = w, w['arm_move'], True
        self.index_of_pack = {self.moves[k]['arm']: n for n, k in enumerate(self.pack.chosen[0])}
        o.put32(MANAGER + 0x20, 0)
        for i in LIVE:
            o.attach_live(i)
            self.stand_at(i, gap * (0.5 if i else -0.5), float(facing[i]))
            o.set_ring(i, *map(K.fbits, ring), 100, 30)
            o.node_table[i] = []
            obj = o.obj(i)
            o.put32(obj + 0x2a4 + 0x88, 0)
            o.put32(obj + 0x224, 0)
            o.uc.mem_write(obj + 0x228, bytes(8))
            o.put32(obj + 0x25c, -1)
            o.put32(obj + 0x6f0, 0)                     # no magic charge
            for frame in (0x24, 0x68):                  # the constructor 0x4a48dcc0 leaves zeros
                o.uc.mem_write(obj + 0x4fc + frame + 0x24, bytes(0x1d))
            o.set_voice(i, voices[i])
        o.setup_fight(list(LIVE))
        o.uc.mem_write(o.fight + 0x80e, b'\0')
        o.uc.mem_write(o.fight + 0x838, b'\1')
        o.uc.mem_write(o.fight + 0x6f8, struct.pack('<2I', *[o.obj(i) for i in LIVE]))
        o.uc.mem_write(BIG_BUTTONS, b'\1')
        o.uc.mem_write(MAGIC_GLOBAL, b'\0')
        self.before_start()
        for i in LIVE:
            o.in_cycle_arena(ENABLE, o.obj(i), 1)
            o.set_pending(i, self.moves[stand]['arm'], 1 if facing[i] > 0 else K.NONE)
        self.portables = self.machines
        for p in self.portables:
            p.build_session(w['seed'], gap, ring, voices, facing)
        self.compare_start()
        self.stats['sessions'] += 1
        return w

    def compare_start(self):
        """Sets, point caches and the first pose, before any frame."""
        o, w = self.o, self.w
        arms = [d['arm'] for d in self.triggers]
        for i in LIVE:
            s = o.read_set(i)
            want = dict(moves=[w['arm_move'][a] for a in s['moves']], triggers=[self.trigger_ids.index(arms.index(a)) for a in s['triggers']],
                        move_buckets=[[w['arm_move'][a] for a in b] for b in s['move_buckets']],
                        trigger_buckets=[[self.trigger_ids.index(arms.index(a)) for a in b] for b in s['trigger_buckets']], flags=s['flags'])
            nodes = o.live_state(i)
            for p in self.portables:
                got = p.sets_of(i)
                require(got == want, f'{p.m.name}: fighter {i} set {U.difference(got, want)}')
                state = p.live_state(i)
                self.compare_nodes(p, i, state['nodes'], nodes['nodes'], 'start')
                require(state['mass_center'] == nodes['mass_center'], f'{p.m.name}: fighter {i} mass center')
            self.stats['set_entries'] += sum(map(len, want['move_buckets'] + want['trigger_buckets']))
        points = [q['address'] for n in self.pack.chosen[0] for q in self.owned_points(self.moves[n])] + \
            [q['address'] for n in self.trigger_ids for q in self.owned_points(self.triggers[n])]
        require(set(points) == set(self.pack.writer.m.points), 'points of the pack')
        self.compare_points(points)

    def compare_points(self, points):
        for address in points:
            want = self.o.read_cache(address)
            for p in self.portables:
                got = p.read_cache(p.m.points[address])
                require(got == want, f'{p.m.name}: point {address:#x} {U.difference(got, want)}')
        self.stats['point_caches'] += len(points)

    def stand_at(self, i, x, turn):
        portables, self.portables = self.portables, []
        try:
            super().stand_at(i, x, turn)
        finally:
            self.portables = portables

    def identity(self, arm):
        return self.index_of_pack[arm] + 1 if arm in self.index_of_pack else arm

    def full_snapshot(self):
        out = super().full_snapshot()
        out['models'] = out['models'][:2]
        return out

    # ------------------------------------------------------------ scenarios
    def run(self, long=True):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.team, self.timeline = [PK.FISTS] * 4, {}
        self.o.input = self.key
        for n, name in enumerate(K.ATTACKS):
            for side in LIVE:
                names = self.attack(name, {b'Sweep': 260.0, b'FrontKick': 190.0}.get(name, 70.0), side)
                require((side or name.decode() in names) and names[-1] == 'StanceIdle', f'{name}: {names}')
        print('Attacks:', json.dumps(self.timeline), flush=True)
        self.walk()
        self.lost_press()
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        for n, (frames, gap, ring) in enumerate(((700, 130.0, (-400.0, 400.0)), (260, 60.0, (-170.0, 170.0)), (260, 240.0, (-900.0, 900.0)),
                                                 (260, 130.0, (-400.0, 400.0))) if long else ()):
            finished = self.mash(frames, gap, ring, self.key_codes, (S.VOICES[n % 3], S.VOICES[(n + 1) % 3]), True)
            require(finished, f'mash {n}: the original left the ported part')
            print(f'Mash {n}: {self.stats["frames"]} frames, {len(self.selected)} Moves', flush=True)

    def key(self, i, code, pressed):
        """0x4a408088 / 0x4a416d8c(fight, {key, player slot})."""
        o = self.o
        o.in_cycle_arena(KEY_DOWN if pressed else KEY_UP, o.fight, o.fixture(struct.pack('<iI', code, i)))
        self.stats['keys'] += 1

    def walk(self):
        """A held direction, then both fighters at once, then the wrong keys."""
        self.live(self.team, 260.0, (-400.0, 400.0))
        self.history = []
        script = {4: [(0, 3, 1)], 60: [(0, 3, 0)], 70: [(0, 7, 1), (1, 1, 1)], 74: [(1, 13, 1)], 90: [(0, 7, 0), (1, 1, 0), (1, 13, 0)],
                  100: [(0, 16, 1), (0, 15, 1)], 110: [(0, 16, 0), (0, 15, 0)], 120: [(0, 0, 1), (0, 99, 1), (0, 12, 1)],
                  125: [(0, 12, 0)]}
        for f in range(150):
            self.frame(f'walk{f}', script.get(f, ()))
        names = [r[0][0] for r in self.history]
        require('StepForward' in names and 'StepBack' in names, f'walk: {sorted(set(names))}')

    def lost_press(self):
        """0x4a48d124 clears the taps on every 30th tick, before the selection of
        the same frame: a press that arrives for that frame chooses nothing."""
        for late in (0, 1):
            self.live(self.team, 130.0, (-400.0, 400.0))
            self.history = []
            for f in range(40):
                clock = self.o.controller(0)['clocks'][0]
                require(all(p.live_state(0)['controller']['clocks'][0] == clock for p in self.portables), 'controller clock')
                if clock == 30:
                    break
                self.frame(f'lost{late}/{f}')
            require(clock == 30, f'controller clock {clock}')
            if late:
                self.frame(f'lost{late}/wait')
            self.frame(f'lost{late}/press', [(0, 4, 1)])
            for f in range(12):
                self.frame(f'lost{late}/held{f}')
            rolled = 'ForwardRoll' in [r[0][0] for r in self.history]
            require(rolled == bool(late), f'press on tick {"1" if late else "30"}: {"a" if rolled else "no"} roll')
        self.coverage.add('press_on_tick_30_is_lost')

    def refusals(self, pack):
        """A damaged or foreign file, a second open, bad calls."""
        for p in self.portables:
            m, v, data = p.m, p.vault, pack.data
            tag = m.name
            require(p.open() == (FORMAT, 0), f'{tag}: second open')
            for label, edit, size, want in (
                    ('short', None, len(data) - 4, TRUNCATED), ('header', None, 40, TRUNCATED),
                    ('pointer size', (8, b'\x05\0\0\0'), None, UNSUPPORTED), ('layout', (36, b'\0\0'), None, UNSUPPORTED),
                    ('version', (4, b'\x02'), None, FORMAT), ('byte', (len(data) // 2, bytes([data[len(data) // 2] ^ 1])), None, FORMAT),
                    ('table', (len(data) - 1, bytes([data[-1] ^ 0x40])), None, FORMAT)):
                v.write(p.file, data[:512] if label not in ('byte', 'table') else data)
                if edit:
                    v.write(p.file + edit[0], edit[1])
                rc, root = p.open(size)
                require((rc, root) == (want, 0), f'{tag}: {label} rc={rc}')
                self.coverage.add('refusal:' + label)
            # A pointer outside the file behind a correct checksum.
            at = struct.unpack_from('<I', data, struct.unpack_from('<I', data, 16)[0])[0]
            forged = bytearray(data)
            forged[at:at + 4] = struct.pack('<I', len(data))
            forged[28:32] = struct.pack('<I', PK.zlib.crc32(bytes(forged[64:])))
            v.write(p.file, forged)
            require(p.open() == (FORMAT, 0), f'{tag}: pointer outside the file')
            p.read_file()
            require(p.open() == p.opened, f'{tag}: reopened pack')
            require(m.call('sf2_fight_session_key', 'puiu', p.session, 2, 13, 1) == ARGUMENT, f'{tag}: third fighter')
            require(m.call('sf2_fight_session_build', 'ppppp', p.session, p.root_address(), 0, p.block, p.room) == ARGUMENT, f'{tag}: no config')
            require(m.call('sf2_fight_session_frame', 'p', p.session) == ARGUMENT, f'{tag}: frame of a failed session')
        self.coverage.update(('refusal:second open', 'refusal:pointer', 'refusal:failed session'))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--application', action='store_true', help='hardfp code inside the built fighter ELF, without the random fights')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    args.hard_float |= args.application
    suffix = '-application' if args.application else '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-fight-pack' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    if args.application:
        arm = ROOT / 'build/fighter-preview/sf2-fighter-preview.elf'
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]

    source = PK.load_world()
    o = source.o
    raw = {p: p.read_bytes() for p in (PK.SOURCE, K.TACTICS, *[MODELS_DIR / f for row in V.SCENE_FILES[:2] for f in row])}
    source.delays = o.load_settings()
    packs = [PK.Pack(source, ptr=m.ptr) for m in machines]
    device = packs[1]
    info = device.manifest(source)
    built = ROOT / 'build/fighter-preview/assets-manifest.json'
    shipped = json.loads(built.read_text()).get('plain', {}).get('pack', {}).get('sha256') if built.exists() else None
    require(not args.application or shipped == info['sha256'], f'the built application holds another pack: {shipped}')
    print(f'Pack: {len(info["moves"])} Moves, {info["bytes"]} bytes, {info["relocations"]} pointers', flush=True)

    world = PackWorld(source, machines, [layouts(m.ptr) for m in machines], packs)
    world.run(not args.application)
    for p, pack in zip(world.machines, packs):
        world.portables = [p]
        world.refusals(pack)
    stats, coverage, digest = world.stats, world.coverage, world.digest
    digest.update(device.data)

    require(all(p.read_bytes() == data for p, data in raw.items()), 'original files changed')
    missing = [k for k in KEY_BOUNDARIES if not world.hits[k]]
    require(not missing, f'missing ARM boundaries: {missing}')
    for name in ('frames_with_fight', 'moves_started', 'moves_ended', 'sounds', 'selections', 'keys', 'point_caches'):
        require(stats[name] > 0, f'scenario coverage lacks {name}')
    require(not stats['refused_frames'], 'a frame was refused')

    # The same pack and models under the sanitizers, with random keys.
    binary, image = temp_path('test-fight-pack' + suffix), temp_path('fists-native' + suffix + '.sfmv')
    image.write_bytes(packs[0].data)
    models = []
    for k, asset in enumerate(world.assets[:2]):
        models.append(temp_path(f'fighter-{k}{suffix}.sfm'))
        models[-1].write_bytes(asset)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_fight_pack.c'), '-lm', '-o', str(binary)], check=True)
    long_run = subprocess.run([str(binary), str(image), *map(str, models)], check=True, stdout=subprocess.PIPE, text=True).stdout
    print(long_run, end='')

    paths = ['engine/include/sf2/fight_pack.h', 'engine/src/fight_pack.c', 'engine/include/sf2/fight_session.h',
             'engine/src/fight_session.c', 'engine/tests/test_fight_pack.c', 'engine/src/fight_cycle.c', 'engine/src/input_dispatch.c',
             'engine/Makefile', 'tools/sf2_fight_pack.py', 'tools/verify-fight-pack.py', 'tools/verify-fight-cycle.py',
             'tools/sf2_fight_cycle_oracle.py']
    report = dict(
        status='pass', step='fight-pack', hard_float=args.hard_float, application_elf=args.application,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()),
        pack=info, pack_equals_built_application=shipped == info['sha256'], session_block_bytes=world.machines[1].room,
        statistics={k: int(v) for k, v in sorted(stats.items())}, coverage=sorted(coverage),
        selected_moves=dict(sorted(world.selected.items())), attack_timeline=world.timeline, key_codes=world.key_codes,
        original_arm_boundaries={k: hex(v) for k, v in KEY_BOUNDARIES.items()}, original_arm_hit_counts=dict(sorted(world.hits.items())),
        arm_boundaries_verified=len(KEY_BOUNDARIES), portable_arm32_layouts=PACK_LAYOUTS, original_functions_stubbed=False,
        result_sha256=digest.hexdigest(), native_sanitizers='ASan + UBSan passed', sanitizer_run=long_run.split('\n')[0],
        source_files_unchanged=True, source_sha256={p.relative_to(ROOT).as_posix(): sha256(d) for p, d in raw.items()},
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'Two fighters with fists and without an enemy relation (+0x1e4 = 0): no hits, damage, AI, reactions or round stages; '
            'Moves started by a Hit are in the pack but cannot be reached',
            'The pack is written from objects of the original loader; its file services are adapters. Counts and enums inside a '
            'pack with a correct checksum are trusted by the reader',
            'Ring, start positions (the rest pose of the model files), names, voices, health 100 and empty bullets are the values of '
            'the application, not of an original profile or arena',
            'Stick directions are a project layout rule; the original on-screen joystick was not read or executed',
            'Sound calls end at the arguments of 0x4a2302e8 / 0x4a22e110; camera, HUD and the rest of 0x4a4165f4 are not executed',
        ],
        enemy=False, hits=False, integrated_into_fighter_preview=True)
    out = ROOT / 'build/recovery' / (args.report_name or ('fight-pack' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], selected=report['selected_moves'],
                          block=report['session_block_bytes'], result_sha256=report['result_sha256']), indent=2))


if __name__ == '__main__':
    main()
