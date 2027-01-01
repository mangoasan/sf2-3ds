#!/usr/bin/env python3
"""Differential genuine ARM verifier for the fighter that decides by itself.

The fight of verify-fight-round.py with a brain: the opponent of the
application plays the Tactic Beginner of stages.xml, loaded by the original
loaders, and nobody presses its keys. Every frame is one whole 0x4a4165f4, with
0x4a4954dc and the inner selector 0x4a4872c0 inside, against one
sf2_fight_session_frame of a session built by sf2_fight_session_build_ai on
native C and ARM11.

Compared after every frame, beyond what the round verifier compares: what the
brain remembers (the Moves of both sides, its six chances, errors and response)
and the state its last numbers were weighed with. The generator, candidates,
chosen Moves and the damage memory are part of the inherited comparison.

Before the fights, by direct calls: every number of every Tactic of the file
(0x4a4399d8) and the weighted draw 0x4a435a14 over random lists of Moves.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import random
import struct
import subprocess
from collections import Counter

import sf2_fight_hits as FH
import sf2_fight_tactics as TA
from sf2_fight_ai_oracle import AI_BOUNDARIES, AI_STATE_SIZE, RANDOM_TYPE, OriginalFightAi, bits, f32
from sf2_fight_rules import read_rules
from sf2_move_manager_update_oracle import RNG_STATE
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_round', ROOT / 'tools/verify-fight-round.py')
RV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RV)
HV, F, PK, K, T, V, S = RV.HV, RV.F, RV.PK, RV.K, RV.T, RV.V, RV.S
require, alloc, LIVE, NONE, OK, NEAR, ARENA = RV.require, RV.alloc, RV.LIVE, RV.NONE, RV.OK, RV.NEAR, RV.ARENA
NO_STATE = (0,) * 13


def layouts(ptr):
    return TA.layouts(RV.layouts(ptr), ptr)


class AiMachine(RV.RoundMachine):
    def __init__(self, *args):
        self.brains = None
        super().__init__(*args)

    def put_brains(self, data):
        self.ai_rules, self.tactic = TA.put_tactics(self.vault, self.ty, lambda s: F.F.text(self.vault, self.ty['Text'], s) if s else
                                                    self.ty['Text'](0, 0), data)
        self.ai_link = self.vault.alloc(C.sizeof(self.ty['SessionAi']))

    def session_size(self, config):
        if not (self.rounds_on and self.brains):
            return super().session_size(config)
        self.put(self.ai_link, self.ty['SessionAi'](self.ai_rules, (self.ty['P'] * 2)(*[self.tactic if b else 0 for b, _ in self.brains]),
                                                    (C.c_uint8 * 2)(*[c for _, c in self.brains])))
        return self.m.call('sf2_fight_session_size_ai', 'pppppp', self.root_address(), config, self.put_hits(), self.round_link,
                           self.ai_link, self.block_size)

    def session_build(self, config, size, address=None, length=None):
        if not (self.rounds_on and self.brains):
            return super().session_build(config, size, address, length)
        self.put(self.link, self.ty['SessionEnemies'](self.file, self.turn_file, len(self.turns), self.hit_address, self.session))
        return self.m.call('sf2_fight_session_build_ai', 'ppppppppp', self.session, self.root_address(), config, self.link,
                           self.put_hits(address, length), self.round_link, self.ai_link, self.block, size)

    def build_rounds(self, *args):
        super().build_rounds(*args)
        ptr = self.m.ptr
        self.ai = self.round + C.sizeof(self.ty['Round']) + 4
        self.ai += -self.ai % ptr

    def mind(self, i):
        x = self.get('Mind', self.get('Ai', self.ai).minds + i * C.sizeof(self.ty['Mind']))
        return dict(enemy_move=x.enemy_move, own_move=x.own_move, chances=bytes(x.chances), distance_error=x.distance_error,
                    frame_error=x.frame_error, response=x.response), tuple(x.seen)


class AiWorld(RV.RoundWorld):
    def __init__(self, *args, tactics):
        self.data, self.brains, self.asked = tactics, ((0, 0), (1, tactics['cheat'])), Counter()
        self.choices, self.spared, self.states = Counter(), 0, {}
        super().__init__(*args)
        for p in self.machines:
            p.put_brains(tactics)

    def make_machine(self, m, ty, pack):
        return AiMachine(m, ty, pack, self.assets[:2], self.turn_files[m.ptr], self.hit_files_of[m.ptr], self.hard)

    def arm_minds(self, tactics):
        o, self.states = self.o, {}
        for i, (brain, cheat) in enumerate(self.brains):
            if brain:
                o.arm_ai(i, self.data['name'], cheat)
        for p in self.machines:
            p.brains = self.brains

    def live_round(self, **rules):
        return super().live_round(**dict(rules, tactics=[(self.data['half_life'], self.data['memory']) if b else (0.0, 0.0)
                                                         for b, _ in self.brains]))

    def clock_of(self, frame):
        """verify-fight-hit.py: frame()."""
        return (0x5f3a1b27 + 16 * frame + 0x1234567 * self.w['index']) & NONE

    def original_enemy_tracker(self, i):
        rows, capacity = self.o.enemy_tracker(i)
        return [(self.w['arm_move'].get(struct.unpack_from('<I', r)[0]), r[4:].hex()) for r in rows], capacity

    def state_of(self, raw):
        words = list(struct.unpack('<14I', raw))[:13]
        words[7] = 0                                        # never written: the stack of the caller
        words[11:] = [self.identity(w) if w else 0 for w in words[11:]]
        return tuple(words)

    def frame(self, label, inputs=(), expect=None):
        super().frame(label, inputs, expect)
        o, rows = self.o, []
        if not o.round_on:
            return
        for owner, raw in o.seen_states:
            self.states[owner] = self.state_of(raw)
        for i, (brain, _) in enumerate(self.brains):
            if not brain:
                continue
            want = o.mind(i)
            require(want.pop('wait') == 1, 'brain +0x48 moved')
            for k in ('enemy_move', 'own_move'):
                want[k] = self.identity(want[k]) if want[k] else 0
            want['chances'] = bytes(want['chances'])
            seen = self.states.get(o.bots[i], NO_STATE)
            for p in self.portables:
                got = p.mind(i)
                where = f'w{self.w["index"]}/{label}/{p.m.name}: mind {i}'
                got[0]['frame_error'], got[0]['response'] = got[0]['frame_error'] & NONE, got[0]['response'] & NONE
                require(got[0] == want, f'{where} {self.unlike(got[0], want)}')
                require(got[1] == seen, f'{where} state {got[1]} != {seen}')
            rows.append([want, seen])
        self.digest.update(json.dumps([label, rows, [len(m) for m, _ in o.states], o.cheats], default=lambda b: b.hex()).encode())
        self.stats['decisions'] += len(o.states)
        self.stats['offered_moves'] += sum(len(m) for m, _ in o.states)
        self.stats['spared_strikes'] += o.cheats
        for pick in o.picks:
            if o.states and pick.get('applied') == 'transition' and pick['move'] in self.index_of:
                self.choices[self.moves[self.index_of[pick['move']]]['name'].decode()] += 1

    # ------------------------------------------------------------ direct calls
    def numbers(self, count=40):
        """0x4a4399d8 and 0x4a435a14 on every Tactic the port can hold."""
        o, rng = self.o, random.Random(0x41694169)
        scratch, vector = o.fixture(bytes(0x400)), o.fixture(bytes(0x800))
        places = [[p.vault.alloc(512) for _ in range(6)] for p in self.machines]
        arms = [self.moves[k]['arm'] for k in self.pack.chosen[0]]
        number = lambda: rng.choice((0.0, 1.0, rng.uniform(-3.0, 3.0), rng.uniform(0.0, 1.0), rng.uniform(-400.0, 900.0)))
        for name in sorted(o.tactics):
            t = o.read_tactic(name)
            base = o.tactics[name]
            rows = [(o.read32(base + 0x630) + n * 0x6c + 0xc, words, lists) for n, (_, words, lists) in enumerate(t['weights'])] + \
                [(base + at, *o.value(base + at)) for at in range(0x18, 0x1f8, 0x60)] + \
                [(base + at, *o.value(base + at)) for at in range(0x210, 0x630, 0x60)]
            whole = all(not any(lists) for _, _, lists in t['weights'])
            weights = [(text, words) for text, words, _ in t['weights']]
            named = [next((w + 1 for w, (text, _) in enumerate(weights) if not text or o.call(0x4a46bc84, arm, o.read32(
                o.read32(base + 0x630) + w * 0x6c))), 0) for arm in arms]
            if name == self.data['name']:
                self.weight_rows = named
            blobs = []
            for p, at in zip(self.machines, places):
                blobs.append(TA.put_tactics(p.vault, p.ty, lambda s, p=p: F.F.text(p.vault, p.ty['Text'], s) if s else p.ty['Text'](0, 0),
                                            dict(self.data, half_life=t['half_life'], memory=t['memory'],
                                                 weights=[(text.decode(), words) for text, words in weights]))[1])
            for n in range(count):
                state = [bits(number()) for _ in range(4)] + [rng.randrange(0, 90) if rng.random() < .8 else 0, rng.choice((1, NONE)),
                                                              rng.randrange(3), 0, bits(number()), rng.randrange(30), bits(number()), 0, 0]
                o.uc.mem_write(scratch, struct.pack('<14I', *state, 0))
                for (address, words, lists) in rows:
                    if any(lists):
                        self.stats['numbers_with_lists'] += n == 0
                        continue
                    want = o.in_cycle_arena(0x4a4399d8, address, scratch)
                    for p, at in zip(self.machines, places):
                        p.m.write(at[0], struct.pack('<15I', *words))
                        p.m.write(at[1], struct.pack('<13I', *state))
                        got = p.m.real('sf2_tactic_value', at[0], at[1])
                        require(got == want, f'{p.m.name}: {name} {f32(got)} != {f32(want)} for {[f32(w) for w in words]} {state}')
                    self.digest.update(struct.pack('<I', want))
                    self.stats['numbers'] += 1
                if not whole:
                    continue
                picks = [rng.randrange(len(arms)) for _ in range(rng.choice((1, 2, 7, 25, 60)))]
                o.uc.mem_write(vector + 16, struct.pack(f'<{len(picks)}I', *[arms[k] for k in picks]))
                o.uc.mem_write(vector, struct.pack('<3I', vector + 16, *[vector + 16 + 4 * len(picks)] * 2))
                seed = rng.randrange(1 << 31)
                o.put32(RNG_STATE, seed)
                want = o.in_cycle_arena(0x4a435a14, base, vector, 0, scratch), o.read32(RNG_STATE)
                for p, at, tactic in zip(self.machines, places, blobs):
                    p.m.write(at[1], struct.pack('<13I', *state))
                    p.m.write(at[2], bytes(named[k] for k in picks))
                    p.m.write(at[3], struct.pack('<2I', seed, 77))
                    p.m.call('sf2_tactic_pick', 'pppupp', tactic, at[1], at[2], len(picks), at[3], at[3] + 4)
                    got = struct.unpack('<2I', p.m.read(at[3], 8))[::-1]
                    require(got == want, f'{p.m.name}: {name} picks {got} != {want} of {picks}')
                self.digest.update(struct.pack('<2I', *want))
                self.stats['draws'] += 1
                self.stats['draws_without_a_move'] += want[0] == NONE
            if name == self.data['name']:
                self.fractions(o, rng, base, blobs, places, weights, named, arms, scratch, vector)
        o.states, o.seen_states = [], []
        print(f'Numbers: {self.stats["numbers"]}, draws: {self.stats["draws"]}', flush=True)

    def fractions(self, o, rng, base, blobs, places, weights, named, arms, scratch, vector, count=400):
        """0x4a435a14 with small weights that are no whole numbers, written over
        those of the Tactic for these calls: the first pass cuts them, the second does not."""
        first = o.read32(base + 0x630) + 0xc
        kept = bytes(o.uc.mem_read(first - 0xc, 0x6c * len(weights)))
        o.uc.mem_write(scratch, struct.pack('<14I', 0, 0, bits(1.0), bits(1.0), *[0] * 10))
        for n in range(count):
            values = [rng.choice((rng.uniform(0.0, 4.0), rng.uniform(0.0, 1.0), rng.uniform(-2.0, 3.0))) for _ in weights]
            picks = [rng.randrange(len(arms)) for _ in range(rng.choice((1, 3, 12, 40)))]
            seed = rng.randrange(1 << 31)
            for w, value in enumerate(values):
                o.put32(first + 0x6c * w, bits(value))
            o.uc.mem_write(vector + 16, struct.pack(f'<{len(picks)}I', *[arms[k] for k in picks]))
            o.uc.mem_write(vector, struct.pack('<3I', vector + 16, *[vector + 16 + 4 * len(picks)] * 2))
            o.put32(RNG_STATE, seed)
            want = o.in_cycle_arena(0x4a435a14, base, vector, 0, scratch), o.read32(RNG_STATE)
            for p, at, tactic in zip(self.machines, places, blobs):
                row = p.ty['TacticWeight']
                for w, value in enumerate(values):
                    p.m.write(p.get('Tactic', tactic).weights + w * C.sizeof(row) + row.value.offset, struct.pack('<I', bits(value)))
                p.m.write(at[1], struct.pack('<13I', 0, 0, bits(1.0), bits(1.0), *[0] * 9))
                p.m.write(at[2], bytes(named[k] for k in picks))
                p.m.write(at[3], struct.pack('<2I', seed, 77))
                p.m.call('sf2_tactic_pick', 'pppupp', tactic, at[1], at[2], len(picks), at[3], at[3] + 4)
                got = struct.unpack('<2I', p.m.read(at[3], 8))[::-1]
                require(got == want, f'{p.m.name}: fractions pick {got} != {want} of {values} {picks}')
            self.digest.update(struct.pack('<2I', *want))
            self.stats['draws_of_fractions'] += 1
            self.stats['draws_without_a_move'] += want[0] == NONE
        o.uc.mem_write(first - 0xc, kept)

    # ------------------------------------------------------------ scenarios
    def run(self, long=True):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.team, self.timeline, self.touched, self.facings = [PK.FISTS] * 4, {}, Counter(), Counter()
        self.fight_frames, self.fights = 0, {}
        self.o.input = self.key
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        self.numbers()
        if long:
            self.thrown()
        self.fight('watched', 900 if long else 700, lambda f: [], starts=NEAR, seconds=14, health=(0.39, 1.0))
        require(self.stats['spared_strikes'], 'the beginner spared nobody')
        got = self.machines[0].m.read(self.machines[0].get('Mind', self.machines[0].get('Ai', self.machines[0].ai).minds +
                                                           C.sizeof(self.machines[0].ty['Mind'])).rows, len(self.weight_rows))
        require(list(got) == self.weight_rows, f'rows of the weights {list(got)} != {self.weight_rows}')
        self.fight('played', 2400 if long else 900, self.random_keys((0,)), starts=NEAR, health=(0.6, 0.15))
        require(not long or self.round_now['number'] > 1, 'the brain has seen one round only')
        if long:
            self.brains = ((1, 0), (1, 0))
            self.fight('two-brains', 1100, lambda f: [], starts=NEAR, health=(0.5, 0.5))
            self.fight('corner', 700, lambda f: [], starts=((300.0, -94.0, 0.0), (380.0, -94.0, 0.0)), ring=(200.0, 500.0),
                       health=(0.4, 0.4))
            self.brains = ((0, 0), (1, self.data['cheat']))

    def fight(self, name, frames, keys, health=(1.0, 1.0), **rules):
        self.begun, before = self.stats['round_frames'], self.stats['decisions']
        self.live_round(**rules)
        fought = after = 0
        for f in range(frames):
            if self.round_now['stage'] == 2 and fought != self.round_now['number']:
                fought = self.round_now['number']
                for i in LIVE:
                    self.set_health(i, health[i])
            self.frame(f'{name}{f}', keys(f))
            after += self.round_now['over']
            if after > 20:
                break
        self.finish(name)
        self.fights[name]['decisions'] = self.stats['decisions'] - before
        require(self.fights[name]['decisions'] > 3, f'{name}: {self.fights[name]["decisions"]} decisions')

    def random_keys(self, players):
        """Random keys of the given fighters, each held for a while."""
        rng, until = self.rng, [{}, {}]

        def keys(f):
            inputs, apart = [], self.middle(1) - self.middle(0)
            for i in players:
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
            return inputs
        return keys

    def thrown(self):
        """The scene the user asked about: after ThrowThroughTheBack the opponent
        stood with its back to the player until it was struck. With a brain its next
        own Move turns it. The moment of the throw is looked for on the native
        session alone, then the scene is played on every machine."""
        starts = ((1580.0, -94.0, 0.0), (1640.0, -94.0, 0.0))
        self.begun = self.stats['round_frames']
        self.live_round(starts=starts)
        p = self.portables[0]
        number = lambda name: self.index_of_pack[self.moves[self.by_name[name]]['arm']] + 1
        victim, up, first = number(b'ThrowThroughTheBackV'), number(b'StandupAfterThrowFall'), self.fight_frames
        seconds = [self.data['memory'] if b else 0.0 for b, _ in self.brains]

        def again():
            p.build_rounds(self.w['seed'], ARENA['ring'], (b'Male', b'Male'), 2, 99, 1.0, starts, self.slow, self.great,
                           self.label_frames, seconds)
            p.edit('Hits', p.hits, drop_weak=1)

        def keys(at, f):
            """Back and punch together, as a player throws."""
            return {at: [(0, 7, 1)], at + 2: [(0, 13, 1)], at + 12: [(0, 13, 0), (0, 7, 0)]}.get(f, [])

        def rehearse(at):
            thrown = False
            again()
            for f in range(at + 260):
                p.clock = self.clock_of(first + f)
                for row in keys(at, f):
                    p.input(*row)
                require(p.fight_frame() == OK, f'rehearsal {at}/{f}')
                now = p.mind(1)[0]['own_move'] if f > at else 0
                if now == up:
                    return thrown
                thrown |= now == victim
            return False
        begun = sum(self.label_frames[k] for k in (2, 5)) + 140
        at = next((k for k in range(begun, begun + 900, 7) if rehearse(k)), None)
        require(at is not None, 'no moment for a throw')
        again()
        facing = lambda i: struct.unpack('<b', self.o.uc.mem_read(self.o.obj(i) + 0x2054, 1))[0]
        story, stood, turned, back = [], None, None, 0
        for f in range(at + 600):
            self.frame(f'thrown{f}', keys(at, f))
            side = 1 if self.middle(0) > self.middle(1) else -1         # where the player is, seen by the opponent
            row = (*map(self.history_name, LIVE), facing(0), facing(1), side)
            if f >= at and (not story or story[-1][1:] != row):
                story.append((f - at, *row))
            if row[1] == 'StandupAfterThrowFall' and stood is None:
                stood = f
            if stood is not None:
                back += row[3] != side
                if not row[1].startswith('Standup') and row[3] == side:
                    turned = f
                    break
        require(stood is not None and turned is not None, f'thrown: {story}')
        self.fights['thrown'] = dict(frames=self.stats['round_frames'] - self.begun, rounds=1, wins=[0, 0], over=0, pressed=at,
                                     stood_up=stood, faces_the_player=turned, frames_with_its_back=back, story=story)
        print('thrown:', json.dumps(self.fights['thrown']), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--application', action='store_true', help='hardfp code, files and Tactic of the built fighter, shorter fights')
    ap.add_argument('--report-name')
    ap.add_argument('--quick', action='store_true', help='fights only, no report')
    args = ap.parse_args()
    args.hard_float |= args.application
    suffix = '-application' if args.application else '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-fight-ai' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    if args.application:
        arm = ROOT / 'build/fighter-preview/sf2-fighter-preview.elf'
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]
    give_reals(machines, args.hard_float)

    source = PK.load_world(OriginalFightAi)
    o = source.o
    settings = o.load_hit_settings()
    rules = read_rules(o)
    source.delays = o.load_settings()
    o.load_tactics()
    packs = [PK.Pack(source, ptr=m.ptr) for m in machines]
    tactics = [TA.read_tactics(source, p) for p in packs]
    originals = (PK.SOURCE, K.TACTICS, FH.PROGRESS, *[ROOT / row['path'] for row in rules['sources'] + tactics[0]['sources']],
                 *[F.MODELS_DIR / f for row in V.SCENE_FILES[:2] for f in row])
    raw = {p: p.read_bytes() for p in originals}
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    loadouts = HV.teams()
    files = {p.ptr: [FH.compile_hits(source, p, settings, team) for team in loadouts] for p in packs}
    built = ROOT / 'build/fighter-preview/assets-manifest.json'
    manifest = json.loads(built.read_text()) if built.exists() else {}
    plain = manifest.get('plain', {})                       # the same Moves; the application holds more of them
    shipped = [plain.get(k, {}).get('sha256') for k in ('pack', 'turns', 'hits')] + [manifest.get('rules'), plain.get('tactic')]
    equal = shipped == [sha256(packs[1].data), sha256(turns[4]), sha256(files[4][0]), *json.loads(json.dumps([rules, tactics[1]]))]
    require(not args.application or equal, f'the built application holds other files: {shipped}')

    world = AiWorld(source, machines, [layouts(m.ptr) for m in machines], packs, turns, files, loadouts, args.hard_float,
                    tactics=tactics[0])
    for p, data in zip(world.machines, tactics):
        p.put_brains(data)                                  # the checksum of its own pack
    world.run(not args.application)
    stats, digest = world.stats, world.digest
    if args.quick:
        print(json.dumps(dict(statistics=stats, choices=world.choices, fights=world.fights), indent=1))
        return

    require(all(p.read_bytes() == data for p, data in raw.items()), 'original files changed')
    missing = [k for k, v in o.ai_hits.items() if not v]
    require(not missing, f'missing ARM boundaries: {missing}')
    require(len(world.choices) >= (12 if not args.application else 6), f'choices: {dict(world.choices)}')

    binary, image, turn_file, hit_file = (temp_path(n + suffix) for n in ('test-fight-ai', 'fists-ai.sfmv', 'fists-ai.sfdr', 'fists-ai.sfht'))
    image.write_bytes(packs[0].data)
    turn_file.write_bytes(turns[8])
    hit_file.write_bytes(files[8][0])
    models = []
    for k, asset in enumerate(world.assets[:2]):
        models.append(temp_path(f'ai-fighter-{k}{suffix}.sfm'))
        models[-1].write_bytes(asset)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_fight_ai.c'), '-lm', '-o', str(binary)], check=True)
    long_run = subprocess.run([str(binary), str(image), *map(str, models), str(turn_file), str(hit_file),
                               str(tactics[0]['pack_checksum']), *[str(n) for row in tactics[0]['equivalents'] for n in row]], check=True,
                              stdout=subprocess.PIPE, text=True).stdout
    print(long_run, end='')

    paths = [path.format(name) for name in ('fight_ai', 'fight_round', 'fight_cycle', 'fight_hit', 'fight_session', 'move_inner', 'move_select',
                                            'move_candidate_producer', 'move_manager_update', 'random', 'pow2')
             for path in ('engine/src/{}.c', 'engine/include/sf2/{}.h')]
    paths += ['engine/tests/test_fight_ai.c', 'engine/Makefile', 'tools/sf2_fight_ai_oracle.py', 'tools/sf2_fight_tactics.py',
              'tools/verify-fight-ai.py', 'tools/verify-fight-round.py', 'tools/verify-fight-hit.py', 'tools/verify-fight-enemy.py',
              'tools/verify-fight-pack.py', 'tools/verify-fight-cycle.py', 'docs/recovery/fight-ai-arm-inspection.txt']
    report = dict(
        status='pass', step='fight-ai', hard_float=args.hard_float, application_elf=args.application,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()),
        pack_sha256=sha256(packs[1].data), files_equal_built_application=equal, tactic=tactics[1],
        session_block_bytes=max(size for _, size in world.machines[1].round_blocks.values()),
        statistics={k: int(v) for k, v in sorted(stats.items())}, choices=dict(sorted(world.choices.items())),
        selected_moves=dict(sorted(world.selected.items())), falls=dict(sorted(world.falls.items())), fights=world.fights,
        original_arm_boundaries={k: hex(v) for k, v in AI_BOUNDARIES.items()}, original_arm_hit_counts=o.ai_hits,
        arm_boundaries_verified=len(AI_BOUNDARIES), portable_arm32_layouts=TA.AI_LAYOUTS,
        original_arm_code_sha256=sha256(o.ai_code), result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed', sanitizer_run=long_run.split('\n')[0], source_files_unchanged=True,
        source_sha256={p.relative_to(ROOT).as_posix(): sha256(d) for p, d in raw.items()},
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'Tactics of Type Random only; the shipped file has one, Beginner. Tabular Tactics and their tables are not ported',
            'Numbers with AnimationFactors or with the lists +0x48 / +0x54 are refused by the compiler; their original is not compared',
            'The bytes +0x8e (AI) and +0x109 (BeginnerCheat) of the attributes are fixtures set from the Warrior of stages.xml; two '
            'brains at once are set the same way, not through <BothBot>',
            'Direct calls of 0x4a435a14 use Moves without the replacement for NULL, which no caller here passes',
            'The byte +0x674 that asks for a decision without a delay is never set by the original and has no field',
            'Everything the round verifier leaves out',
        ],
        ai=True, beginner_cheat=True, rounds=True, integrated_into_fighter_preview=True)
    out = ROOT / 'build/recovery' / (args.report_name or ('fight-ai' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], block=report['session_block_bytes'],
                          result_sha256=report['result_sha256']), indent=2))


def give_reals(machines, hard):
    """m.real(name, two pointers) -> the bits of the returned float."""
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_S0
    native, arm = machines

    def native_real(name, a, b):
        f = getattr(native.lib, name)
        f.restype, f.argtypes = C.c_float, [C.c_void_p, C.c_void_p]
        return bits(f(a, b))

    def arm_real(name, a, b):
        arm.call(name, 'pp', a, b)
        return arm.arm.uc.reg_read(UC_ARM_REG_S0 if hard else UC_ARM_REG_R0)
    native.real, arm.real = native_real, arm_real


if __name__ == '__main__':
    main()
