#!/usr/bin/env python3
"""Differential genuine ARM verifier for the rounds of a fight.

The fight of verify-fight-hit.py as the original plays it: label "ROUND 1",
stances at the places of the arena, "FIGHT", strikes until somebody has no
health or the time is over, win and loss, the next round with new fighters,
the end after the second won round. Every frame is one whole 0x4a4165f4 with
the label timer behind it, against one sf2_fight_session_frame of a session
built by sf2_fight_session_build_rounds on native C and ARM11.

Compared after every frame, beyond what the hit verifier compares: stage,
round number, wins, results, the round timer, the label and its timer, slow
motion and its factor, the pending key, the camera target; the labels and the
end of the fight as they are told to the application.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import struct
import subprocess
from collections import Counter

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R1, UC_ARM_REG_R2

import sf2_fight_hits as FH
from sf2_fight_round_oracle import ROUND_BOUNDARIES, SCREEN_CALLS, SLOW, OriginalFightRound, bits, f32
from sf2_fight_rules import read_rules
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_hit', ROOT / 'tools/verify-fight-hit.py')
HV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(HV)
E, F, PK, K, U, T, V, S = HV.E, HV.F, HV.PK, HV.K, HV.U, HV.T, HV.V, HV.S
require, alloc, LIVE, NONE, OK, ARGUMENT, RANGE, UNSUPPORTED = (
    HV.require, HV.alloc, HV.LIVE, HV.NONE, HV.OK, HV.ARGUMENT, HV.RANGE, HV.UNSUPPORTED)
K.CycleWorld._recenter = lambda *_: None        # ported now
ARENA = dict(ring=(200.0, 1736.0), starts=((868.0, -94.0, 0.0), (1068.0, -94.0, 0.0)))      # locations/bamboo_grove/params.xml


NEAR = ((933.0, -94.0, 0.0), (1003.0, -94.0, 0.0))
ROUND_CALLBACK = U.CALLBACK + 0xa0
ROUND_NOTIFY = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint32)
ROUND_LAYOUTS = dict(Rules=60, Round=108, SessionRounds=12)
GREAT = 0x4a90cc14                              # settings word of <Great>, after the genuine loader


def layouts(ptr):
    ty = HV.layouts(ptr)
    W, P, I, B = C.c_uint32, ty['P'], C.c_int32, C.c_uint8

    def struct_of(name, fields):
        ty[name] = type(name, (C.Structure,), {'_fields_': fields})
    struct_of('Rules', [('rounds', W), ('seconds', I), ('recovery', W), ('slow', W), ('great', W), ('start', W * 6), ('round_frames', W),
                        ('label_frames', W), ('memory', W * 2)])
    struct_of('Round', [('rules', P), ('fight', P), ('enemies', P), ('hits', P), ('keys', P), ('input', P), ('input_count', W), ('notify', P),
                        ('context', P), ('number', W), ('wins', W * 2), ('reason', W), ('winner', W), ('played', W), ('ticks', I),
                        ('seconds', I), ('label', W), ('label_frames', W), ('label_time', I), ('center', W * 3), ('running', B),
                        ('clock', B), ('ended', B), ('scored', B), ('over', B), ('announced', B), ('recovered', B), ('slow', B),
                        ('slow_next', B), ('slow_left', B * 2), ('label_shown', B), ('controls', B), ('reserved', B * 3)])
    struct_of('SessionRounds', [('rules', P), ('notify', P), ('context', P)])
    if ptr == 4:
        got = {k: C.sizeof(ty[k]) for k in ROUND_LAYOUTS}
        require(got == ROUND_LAYOUTS, f'round ARM32 layouts {got}')
    return ty


class RoundMachine(HV.HitMachine):
    def __init__(self, *args):
        self.labels, self.rounds_on, self.ends = [], False, []
        super().__init__(*args)
        if self.m.name == 'native':
            self.round_callback = ROUND_NOTIFY(self._told)
            self.round_call = C.cast(self.round_callback, C.c_void_p).value
        else:
            self.round_call = ROUND_CALLBACK
            self.m.arm.uc.hook_add(UC_HOOK_CODE, self._arm_told, begin=ROUND_CALLBACK, end=ROUND_CALLBACK)
        self.round_link = self.vault.alloc(C.sizeof(self.ty['SessionRounds']))
        self.rules_at = self.vault.alloc(C.sizeof(self.ty['Rules']))

    def _told(self, context, label, value):
        (self.labels if label else self.ends).append((label, value) if label else value)

    def _arm_told(self, uc, address, size, _):
        self._told(*(uc.reg_read(r) for r in (HV.UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    # -------------------------------------------------------- build
    def session_size(self, config):
        if not self.rounds_on:
            return super().session_size(config)
        return self.m.call('sf2_fight_session_size_rounds', 'ppppp', self.root_address(), config, self.put_hits(), self.round_link,
                           self.block_size)

    def session_build(self, config, size, address=None, length=None):
        if not self.rounds_on:
            return super().session_build(config, size, address, length)
        self.put(self.link, self.ty['SessionEnemies'](self.file, self.turn_file, len(self.turns), self.hit_address, self.session))
        return self.m.call('sf2_fight_session_build_rounds', 'pppppppp', self.session, self.root_address(), config, self.link,
                           self.put_hits(address, length), self.round_link, self.block, size)

    def put_rules(self, rounds, seconds, recovery, starts, slow, great, frames, memory):
        rules = self.ty['Rules'](rounds, seconds, bits(recovery), slow, great, (C.c_uint32 * 6)(*[bits(v) for s in starts for v in s]),
                                 frames[2], frames[5], (C.c_uint32 * 2)(*map(bits, memory)))
        self.put(self.rules_at, rules)
        self.put(self.round_link, self.ty['SessionRounds'](self.rules_at, self.round_call, self.session))

    def build_session(self, *config):
        # A block with room for slow motion is larger than one without.
        key = self.file_index, self.rounds_on
        blocks = self.__dict__.setdefault('round_blocks', {})
        self.blocks = {self.file_index: blocks.get(key, (None, 0))}
        super().build_session(*config)
        blocks[key] = self.blocks[self.file_index]

    def build_rounds(self, seed, ring, voices, *rules):
        self.put_rules(*rules)
        self.rounds_on, self.labels, self.ends = True, [], []
        try:
            self.build_session(seed, 0.0, ring, voices, (1, 1))
        finally:
            self.rounds_on = False
        head = self.session + C.sizeof(self.ty['SessionHead'])
        raw, ptr = self.m.read(head, 8192), self.m.ptr
        want = self.round_call.to_bytes(ptr, 'little') + self.session.to_bytes(ptr, 'little')
        at = [k for k in range(0, len(raw) - C.sizeof(self.ty['Round']), ptr) if raw[k:k + 2 * ptr] == want]
        require(len(at) == 1, f'Sf2FightRound in the session: {at}')
        self.round = head + at[0] - self.ty['Round'].notify.offset

    def fight_frame(self):
        self.labels, self.ends = [], []
        return super().fight_frame()

    # -------------------------------------------------------- state
    def round_state(self):
        r = self.get('Round', self.round)
        fight = self.get('Fight', r.fight)
        sides = []
        for i in LIVE:
            owner = self.get('Owned', self.field('owned', i)).model
            keys = self.m.read(self.field('input', i) + 5512, 52)
            sides.append(dict(wins=r.wins[i], won=owner.won, over=owner.over, end=owner.end & NONE, stage=owner.stage & NONE,
                              enabled=keys[-4], pending_key=struct.unpack_from('<I', keys, 40)[0], slow_left=r.slow_left[i],
                              ended=self.get('UModel', self.models[i]).ended_9b))
        return dict(stage=fight.stage, number=r.number, running=r.running, ended=r.ended, scored=r.scored, over=r.over,
                    announced=r.announced, recovered=r.recovered, slow=r.slow, slow_next=r.slow_next, reason=r.reason,
                    factor=fight.factor, played=r.played, blood=self.get('Hits', self.hits).blood, ticks=r.ticks, seconds=r.seconds,
                    clock=r.clock, label=(r.label, r.label_frames, r.label_time, r.label_shown), center=bytes(r.center), sides=sides)


class RoundWorld(HV.HitWorld):
    def __init__(self, *args):
        super().__init__(*args)
        o = self.o
        for row in V.SCENE_FILES[:2]:
            o.add_files(row)
        self.label_frames = o.measure_labels()
        self.slow, self.great = o.read32(SLOW), o.read32(GREAT)
        self.rounds = Counter()

    def make_machine(self, m, ty, pack):
        return RoundMachine(m, ty, pack, self.assets[:2], self.turn_files[m.ptr], self.hit_files_of[m.ptr], self.hard)

    def register(self, w, steps):
        for i in LIVE:
            self.o.register_fight(i)
            self.o.register(i)
        w['order'] = list(LIVE)

    def live_round(self, rounds=2, seconds=99, recovery=1.0, ring=ARENA['ring'], starts=ARENA['starts'], voices=(b'Male', b'Male'),
                   tactics=((0.0, 0.0), (0.0, 0.0))):
        """The fight before its first frame: both stand at their places."""
        o = self.o
        stand = self.by_name[b'StanceIdle']
        self.index += 2
        self.portables = []
        w = self.build(self.index + 1, self.team, 0, [stand] * 4, [b'Player', b'Enemy', b'ChildA', b'ChildB'],
                       voices=tuple(voices) + (b'', b''))
        self.w, self.arm_move, self.active = w, w['arm_move'], True
        self.index_of_pack = {self.moves[k]['arm']: n for n, k in enumerate(self.pack.chosen[0])}
        o.put32(K.MANAGER + 0x20, 0)
        for i in LIVE:
            o.attach_live(i)
            self.stand_at(i, 0.0, 1.0)
            o.set_ring(i, *map(K.fbits, ring), 100, 30)
            o.node_table[i] = []
            obj = o.obj(i)
            o.put32(obj + 0x2a4 + 0x88, 0)
            o.put32(obj + 0x224, 0)
            o.uc.mem_write(obj + 0x228, bytes(8))
            o.put32(obj + 0x25c, -1)
            for frame in (0x24, 0x68):
                o.uc.mem_write(obj + 0x4fc + frame + 0x24, bytes(0x1d))
            o.set_voice(i, voices[i])
        o.setup_fight(list(LIVE))
        o.uc.mem_write(F.BIG_BUTTONS, b'\1')
        o.uc.mem_write(F.MAGIC_GLOBAL, b'\0')
        self.before_start()
        o.arm_round(rounds, seconds, recovery, starts)
        self.arm_minds(tactics)
        o.reset_models()
        o.follow()
        o.next_round()
        self.portables = self.machines
        for p in self.portables:
            p.file_index = self.team_index
            p.build_rounds(w['seed'], ring, voices, rounds, seconds, recovery, starts, self.slow, self.great, self.label_frames,
                           [t[1] for t in tactics])
            got, want = p.round_state(), o.round_state()
            require(got == want, f'{p.m.name}: before the first frame {self.unlike(got, want)}')
            require(p.labels == [(2, 1)], f'{p.m.name}: first label {p.labels}')
            p.edit('Hits', p.hits, drop_weak=1)
            for i, values in enumerate(tactics):
                p.edit('HitModel', p.hit_model(i), half_life=bits(values[0]))
        self.round_now = o.round_state()
        self.stats['fights'] += 1
        self.seen = []
        return w

    def arm_minds(self, tactics):
        """{half-life, what stays after a round} of a Tactic, without an AI."""
        o = self.o
        for i, values in enumerate(tactics):
            if any(values):
                o.put32(o.read32(o.obj(i) + 0x634) + 0x6c, o.fixture(struct.pack('<2f', *values)))

    # ------------------------------------------------------------ scenarios
    def run(self, long=True):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.team, self.timeline, self.touched, self.facings = [PK.FISTS] * 4, {}, Counter(), Counter()
        self.fight_frames, self.fights = 0, {}
        self.o.input = self.key
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        self.knockouts()
        if long:
            self.times()
            self.missed()
            self.brawl('brawl', 900, 1, (0.35, 0.35), NEAR, ARENA['ring'], 99, ((6.0, 0.5), (4.0, 0.25)))
            self.brawl('corner', 800, 3, (0.2, 0.3), ((300.0, -94.0, 0.0), (380.0, -94.0, 0.0)), (200.0, 500.0), 4)
        else:
            self.brawl('brawl', 700, 0, (0.3, 0.3), NEAR, ARENA['ring'], 99)

    def finish(self, name):
        row = self.round_now
        self.fights[name] = dict(frames=self.stats['round_frames'] - self.begun, rounds=row['number'], wins=[s['wins'] for s in row['sides']],
                                 over=row['over'], story=[(label, *r) for label, r in self.seen])
        print(f'{name}: {self.fights[name]["frames"]} frames, wins {self.fights[name]["wins"]}, over {row["over"]}', flush=True)

    def kick(self, side, beat):
        """Every 60 frames a LowKick (Sweep from the stance of the start), or a step when the enemy is far."""
        apart = self.middle(side ^ 1) - self.middle(side)
        if beat == 0:
            self.step = (3 if apart > 0 else 7) if abs(apart) > 110.0 else 0
        if self.step:
            return [(side, self.step, 1)] if beat == 6 else [(side, self.step, 0)] if beat == 14 else []
        tap, hold = (self.mirrored(side, codes) for codes in self.keys(b'LowKick')[:2])
        return [(side, c, 1) for c in hold] if beat == 6 else [(side, c, 1) for c in tap] if beat == 10 else \
            [(side, c, 0) for c in (*tap, *hold)] if beat == 26 else []

    def play(self, name, plan, limit=2600, **rules):
        """plan: per round (health of both when the fight begins, who kicks); the
        fight ends by itself or with the first frames of a round without a plan."""
        self.begun = self.stats['round_frames']
        self.live_round(**rules)
        after = fought = beat = 0
        for f in range(limit):
            now, inputs = self.round_now, []
            if now['number'] > len(plan) and now['label'][2] > 5:
                break
            if now['stage'] == 2:
                health, side = plan[now['number'] - 1]
                if side == 'hurt first':
                    side = self.portables[0].hit_state(0)['untouched']
                if fought != now['number']:
                    fought, beat = now['number'], 0
                    for i in LIVE:
                        self.set_health(i, health[i])
                if side is not None:
                    inputs = self.kick(side, beat % 60)
                beat += 1
                if beat == 5:
                    inputs = inputs + [(0, 13, 0)]
            elif now['number'] > 1:
                pass
            elif now['stage'] == 1 and now['label'][0] == 5 and now['label'][2] == 40:
                inputs = [(0, 13, 1), (1, 14, 1)]           # kept for the beginning of the fight
            elif now['stage'] == 1 and now['label'][0] == 5 and now['label'][2] == 50:
                inputs = [(1, 14, 0)]                       # released: forgotten
            self.frame(f'{name}{f}', inputs)
            after += self.round_now['over']
            if after > 40:
                break
        require(self.round_now['over'] or self.round_now['number'] > len(plan), f'{name}: the fight does not end: {self.round_now}')
        self.finish(name)

    def knockouts(self):
        """Won, lost and won with almost no health: PERFECT, nothing, GREAT."""
        self.play('knockouts', [((1.0, 0.01), 0), ((0.01, 1.0), 1), ((0.05, 0.02), 'hurt first')], starts=NEAR)
        row = self.fights['knockouts']
        require(row['wins'] == [2, 1] and row['rounds'] == 3, f'knockouts: {row}')
        for label in (5, 6, 7):
            require(self.stats[f'labels_{label}'], f'label {label}')
        require(self.stats['slow_frames'], 'no slow motion')

    def times(self):
        """The player loses on time, with more health too."""
        self.play('times', [((0.9, 0.5), None), ((0.4, 0.7), 0)], starts=NEAR, seconds=2, recovery=0.25)
        require(self.fights['times']['wins'] == [0, 2] and self.stats['labels_9'], f'times: {self.fights["times"]}')

    def missed(self):
        """A deadly kick that touches nobody: slow motion ends with its Attack."""
        self.begun = self.stats['round_frames']
        self.live_round(rounds=1, starts=((883.0, -94.0, 0.0), (1053.0, -94.0, 0.0)))
        while self.round_now['stage'] != 2:
            self.frame(f'missed-wait{self.round_now["label"][2]}')
        self.set_health(1, 0.01)
        slow, self.step = [], 0
        for f in range(1, 200):                 # a press on a 30th tick of the controller does nothing: again
            self.frame(f'missed{f}', self.kick(0, f % 67 or 1))
            slow.append(self.round_now['slow'])
            if sum(slow) and not slow[-1] and f % 67 == 60:
                break
        require(sum(slow) > 3 and not slow[-1] and self.round_now['stage'] == 2 and not self.round_now['sides'][0]['slow_left'],
                f'missed kick: {sum(slow)} slow frames')
        self.finish('missed')

    def brawl(self, name, frames, team, health, starts, ring, seconds, tactics=((0.0, 0.0), (0.0, 0.0))):
        """Random keys in every stage, until the fight is over or the frames end."""
        rng, self.team_index = self.rng, team
        self.begun = self.stats['round_frames']
        self.live_round(rounds=2, seconds=seconds, starts=starts, ring=ring, tactics=tactics, voices=(S.VOICES[0], S.VOICES[1]))
        until, after, fought = [{}, {}], 0, 0
        for f in range(frames):
            if self.round_now['stage'] == 2 and fought != self.round_now['number']:
                fought = self.round_now['number']
                for i in LIVE:
                    self.set_health(i, health[i])
            inputs, apart = [], self.middle(1) - self.middle(0)
            for i in LIVE:
                for code in [c for c, end in until[i].items() if end <= f]:
                    del until[i][code]
                    inputs.append((i, code, 0))
                if rng.random() < .22:
                    towards = 3 if (apart > 0) == (i == 0) else 7
                    near = abs(apart) < 170.0
                    codes = [13, 14] if near and rng.random() < .7 else [towards] if rng.random() < (.4 if near else .85) else self.key_codes
                    code = rng.choice(codes)
                    if code not in until[i]:
                        until[i][code] = f + rng.randrange(2, 12 if code in (13, 14) else 20)
                        inputs.append((i, code, 1))
            self.frame(f'{name}{f}', inputs)
            after += self.round_now['over']
            if after > 20:
                break
        self.finish(name)
        self.team_index = 0

    def live(self, *args, **kwargs):
        self.o.stop_round()
        return super().live(*args, **kwargs)

    def frame(self, label, inputs=(), expect=None):
        super().frame(label, inputs, expect)
        if not self.o.round_on:
            return
        o = self.o
        want = o.round_state()
        for p in self.portables:
            got = p.round_state()
            where = f'w{self.w["index"]}/{label}/{p.m.name}'
            require(got == want, f'{where}: round {self.unlike(got, want)}')
            require(p.labels == o.shown, f'{where}: labels {p.labels} != {o.shown}')
        self.digest.update(json.dumps([label, want, o.shown], default=lambda b: b.hex()).encode())
        st = self.stats
        st['round_frames'] += 1
        st['slow_frames'] += want['slow']
        for state, _ in o.shown:
            st[f'labels_{state}'] += 1
        row = (want['stage'], want['number'], want['label'][0] if want['label'][3] else 0, want['slow'], want['over'],
               *(self.history_name(i) for i in LIVE))
        if not self.seen or self.seen[-1][1] != row:
            self.seen.append((label, row))
        self.round_now = want
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--application', action='store_true', help='hardfp code, files and rules of the built fighter, shorter fights')
    ap.add_argument('--report-name')
    ap.add_argument('--quick', action='store_true', help='fights only, no report')
    args = ap.parse_args()
    args.hard_float |= args.application
    suffix = '-application' if args.application else '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-fight-round' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    if args.application:
        arm = ROOT / 'build/fighter-preview/sf2-fighter-preview.elf'
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]

    source = PK.load_world(OriginalFightRound)
    o = source.o
    settings = o.load_hit_settings()
    rules = read_rules(o)
    originals = (PK.SOURCE, K.TACTICS, FH.PROGRESS, *[ROOT / row['path'] for row in rules['sources']],
                 *[F.MODELS_DIR / f for row in V.SCENE_FILES[:2] for f in row])
    raw = {p: p.read_bytes() for p in originals}
    require((rules['ring'], rules['starts'], rules['rounds'], rules['seconds'], rules['recovery']) == (
        ARENA['ring'], ARENA['starts'], 2, 99, 1.0), f'rules of the application: {rules}')
    source.delays = o.load_settings()
    packs = [PK.Pack(source, ptr=m.ptr) for m in machines]
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    loadouts = HV.teams()
    files = {p.ptr: [FH.compile_hits(source, p, settings, team) for team in loadouts] for p in packs}
    built = ROOT / 'build/fighter-preview/assets-manifest.json'
    manifest = json.loads(built.read_text()) if built.exists() else {}
    plain = manifest.get('plain', {})                       # the same Moves; the application holds more of them
    shipped = [plain.get(k, {}).get('sha256') for k in ('pack', 'turns', 'hits')] + [manifest.get('rules')]
    equal = shipped == [sha256(packs[1].data), sha256(turns[4]), sha256(files[4][0]), json.loads(json.dumps(rules))]
    require(not args.application or equal, f'the built application holds other files: {shipped}')

    world = RoundWorld(source, machines, [layouts(m.ptr) for m in machines], packs, turns, files, loadouts, args.hard_float)
    world.run(not args.application)
    stats, digest = world.stats, world.digest
    if args.quick:
        print(json.dumps(dict(statistics=stats, falls=world.falls, fights=world.fights), indent=1))
        return

    require(all(p.read_bytes() == data for p, data in raw.items()), 'original files changed')
    missing = [k for k, v in o.round_hits.items() if not v and not (args.application and k in ('move_curves',))]
    require(not missing, f'missing ARM boundaries: {missing}')
    selected = set(world.selected)
    require({'FistsStartStance-Left', 'FistsStartStance-Right', 'Win_Fists'} <= selected and any(n.startswith('Loss') for n in selected),
            f'stances: {sorted(selected)}')

    binary, image, turn_file, hit_file = (temp_path(n + suffix) for n in ('test-fight-round', 'fists-round.sfmv', 'fists-round.sfdr',
                                                                          'fists-round.sfht'))
    image.write_bytes(packs[0].data)
    turn_file.write_bytes(turns[8])
    hit_file.write_bytes(files[8][1])
    models = []
    for k, asset in enumerate(world.assets[:2]):
        models.append(temp_path(f'round-fighter-{k}{suffix}.sfm'))
        models[-1].write_bytes(asset)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_fight_round.c'), '-lm', '-o', str(binary)], check=True)
    long_run = subprocess.run([str(binary), str(image), *map(str, models), str(turn_file), str(hit_file)], check=True,
                              stdout=subprocess.PIPE, text=True).stdout
    print(long_run, end='')

    paths = [path.format(name) for name in ('fight_round', 'fight_cycle', 'fight_hit', 'fight_session', 'model_scene', 'input_dispatch',
                                            'move_manager_update') for path in ('engine/src/{}.c', 'engine/include/sf2/{}.h')]
    paths += ['engine/tests/test_fight_round.c', 'engine/Makefile', 'tools/sf2_fight_round_oracle.py', 'tools/sf2_fight_rules.py',
              'tools/verify-fight-round.py', 'tools/verify-fight-hit.py', 'tools/verify-fight-enemy.py', 'tools/verify-fight-pack.py',
              'tools/verify-fight-cycle.py', 'docs/recovery/fight-round-arm-inspection.txt']
    report = dict(
        status='pass', step='fight-round', hard_float=args.hard_float, application_elf=args.application,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()),
        pack_sha256=sha256(packs[1].data), files_equal_built_application=equal, rules=rules,
        session_block_bytes=max(size for _, size in world.machines[1].round_blocks.values()),
        statistics={k: int(v) for k, v in sorted(stats.items())}, selected_moves=dict(sorted(world.selected.items())),
        falls=dict(sorted(world.falls.items())), fights=world.fights,
        original_arm_boundaries={k: hex(v) for k, v in ROUND_BOUNDARIES.items()}, original_arm_hit_counts=o.round_hits,
        arm_boundaries_verified=len(ROUND_BOUNDARIES), portable_arm32_layouts=ROUND_LAYOUTS,
        original_functions_stubbed={k: hex(v) for k, v in SCREEN_CALLS.items()},
        original_labels_by_their_fields=['0x4a400268', '0x4a3fe6dc', '0x4a3feb88', '0x4a3fe704'],
        original_arm_code_sha256=sha256(o.round_code), result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed', sanitizer_run=long_run.split('\n')[0], source_files_unchanged=True,
        source_sha256={p.relative_to(ROOT).as_posix(): sha256(d) for p, d in raw.items()},
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'Two fighters with fists, no AI, no children, no Perks; battle type 1 without rules and without a gauntlet of enemies',
            'Functions that draw, play sounds or keep statistics return at once (original_functions_stubbed); the four labels write '
            'their own fields and their frames are measured in their own code',
            '0x4a414e54 returns at once: the equipment, the sets and the attributes of the next round are those of the last one',
            'The order of one picture (Fight update, camera target, label timer) is read from 0x4a416f4c and 0x4a0296dc, the scheduler '
            'of cocos2d is not executed; the label that shows the gauntlet before the first round is skipped',
            'The results screen 0x4a40cab4 is not executed: after the last round the winner stands on',
            'The places, the ring and the rules are fixtures set from the original files',
            'Forced falls 0x4a409b08 / 0x4a409a40, training (type 0) and raids (type 0x15) are not ported',
        ],
        rounds=True, recentering=True, slow_motion=True, integrated_into_fighter_preview=True)
    out = ROOT / 'build/recovery' / (args.report_name or ('fight-round' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], block=report['session_block_bytes'],
                          result_sha256=report['result_sha256']), indent=2))


if __name__ == '__main__':
    main()
