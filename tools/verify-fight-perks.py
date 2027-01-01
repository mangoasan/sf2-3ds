#!/usr/bin/env python3
"""Differential genuine ARM verifier for a fighter with the Moves of perks.

The fight of verify-fight-ai.py on the file of the application, which holds three loadouts
(tools/sf2_fight_pack.py, LOADOUTS): the player of level 1 without perks, an opponent with the five perks every
Warrior of stages.xml has from its base Template, and a player with all six perks of CharacterProgress.xml that
open Moves (DoubleSweep, DoubleJumpKick, ElbowStrike, TwoFootJumpKick, BackFlipKick, ThrowSuplex). The original selects
the Moves of each ModelObject itself (0x4a49ac08 with the perk list of its ModelInfo, 0x4a44acec);
the port takes the loadout by its number from Sf2FightSessionAi. Every frame is one whole
0x4a4165f4 against one sf2_fight_session_frame on native C and ARM11, with everything the AI verifier
compares. Every one of the six Moves must be played by its keys.

The opponent of the first battles also owns PERK_BEGINNER: a real Perk object of the original loader,
registered in the PerkManager; its Trigger opens the guard while the player has 40% of health or less.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import random
import struct
import subprocess

import sf2_fight_hits as FH
import sf2_fight_tactics as TA
from sf2_fight_perks_oracle import PERK_BOUNDARIES, OriginalFightPerks
from sf2_fight_rules import read_rules
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_ai', ROOT / 'tools/verify-fight-ai.py')
AV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(AV)
HV, F, PK, K, T, V, require, LIVE = AV.HV, AV.F, AV.PK, AV.K, AV.T, AV.V, AV.require, AV.LIVE
PERKS = ((), PK.OPPONENT_PERKS, PK.MOVE_PERKS)
KICK, PUNCH = 14, 13
# Move -> (direction for a fighter that looks to the right, button, taps)
COMBOS = {'DoubleSweep': (5, KICK, 2), 'DoubleJumpKick': (1, KICK, 2), 'ElbowStrike': (6, PUNCH, 1), 'TwoFootJumpKick': (4, KICK, 2),
          'BackFlipKick': (8, KICK, 2), 'ThrowSuplex': (7, PUNCH, 1)}
MIRROR = {1: 1, 5: 5, 2: 8, 8: 2, 3: 7, 7: 3, 4: 6, 6: 4}


class PerkMachine(AV.AiMachine):
    loadouts = (PK.PLAYER, PK.OPPONENT)

    def give(self):
        self.put(self.ai_link, self.ty['SessionAi'](self.ai_rules, (self.ty['P'] * 2)(*[self.tactic if b else 0 for b, _ in self.brains]),
                                                    (C.c_uint8 * 2)(*[c for _, c in self.brains]), (C.c_uint8 * 2)(*self.loadouts)))

    owned = (0, 0)

    def build_rounds(self, *args):
        super().build_rounds(*args)
        for i, bits in enumerate(self.owned):
            require(self.m.call('sf2_fight_session_set_perks', 'puu', self.session, i, bits) == AV.OK, 'perks refused')

    def session_build(self, config, size, address=None, length=None):
        self.give()
        return super().session_build(config, size, address, length)


class PerkWorld(AV.AiWorld):
    def make_machine(self, m, ty, pack):
        return PerkMachine(m, ty, pack, self.assets[:2], self.turn_files[m.ptr], self.hit_files_of[m.ptr], self.hard)

    def arm_minds(self, tactics):
        super().arm_minds(tactics)
        self.o.arm_perks([['PERK_BEGINNER'] if bits else [] for bits in self.machines[0].owned])

    def combos(self, player):
        """Walk near, then one of the six combinations, each in its turn and with changing pauses."""
        rng, names = random.Random(0x5e11 + player), list(COMBOS)
        plan, turn = {}, [0]

        def keys(f):
            if f in plan:
                return plan.pop(f)
            if plan and f < max(plan):
                return []
            apart = self.middle(player ^ 1) - self.middle(player)
            name = names[turn[0] % len(names)]
            near = 60.0 if name == 'ThrowSuplex' else 130.0
            if abs(apart) > near + 30.0:
                code = 3 if apart > 0 else 7
                plan.update({f + 9: [(player, code, 0)]})
                return [(player, code, 1)]
            direction, button, taps = COMBOS[name]
            code = direction if apart > 0 else MIRROR[direction]
            at = f + rng.randrange(2, 5)
            for _ in range(taps):
                plan[at] = [(player, button, 1)]
                plan[at + 3] = [(player, button, 0)]
                at += rng.randrange(6, 12)
            plan[at + 4] = [(player, code, 0)]
            plan[at + rng.randrange(45, 80)] = []
            turn[0] += 1
            return [(player, code, 1)]
        return keys

    def run(self, long=True):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.timeline, self.touched, self.facings = {}, AV.Counter(), AV.Counter()
        self.fight_frames, self.fights = 0, {}
        self.o.input = self.key
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        # The first battle of the game: the opponent of stages.xml owns PERK_BEGINNER.
        self.own((0, 1))
        self.teach((PK.PLAYER, PK.OPPONENT))
        self.step = 0
        self.fight('beginner', 1000 if long else 800, lambda f: self.kick(0, f % 34), starts=AV.NEAR, health=(0.4, 1.0))
        opened = self.o.perk_hits['set_hit']
        require(opened > 0, f'PERK_BEGINNER opened {opened} guards: {self.o.perk_hits}')
        self.thresholds()
        if long:
            self.fight('healthy', 700, lambda f: self.kick(0, f % 34), starts=AV.NEAR, health=(0.9, 1.0))
        self.own((0, 0))
        self.teach((PK.TAUGHT, PK.OPPONENT))
        self.fight('combos', 1300, self.combos(0), starts=AV.NEAR, health=(1.0, 1.0))
        self.suplex()
        self.backflip()
        self.sweep()
        if long:
            self.fight('random', 800, self.random_keys((0,)), starts=AV.NEAR, health=(0.6, 0.4))
            self.teach((PK.PLAYER, PK.OPPONENT))
            self.fight('first battle', 900, self.random_keys((0,)), starts=AV.NEAR, health=(0.8, 0.5))
            self.teach((PK.TAUGHT, PK.TAUGHT))
            self.brains = ((1, 0), (1, 0))
            self.fight('two brains', 700, lambda f: [], starts=AV.NEAR, health=(0.6, 0.6))
        missing = [n for n in COMBOS if not self.played.get(n)]
        require(not missing, f'perk Moves nobody played: {missing} of {dict(self.played)}')

    def suplex(self):
        """ThrowSuplex takes the opponent from behind (Direction From Me To Enemy): the opponent steps forward and
        stands, the player flips over it (FrontFlip, up), its stance keeps the facing, then back and punch close to it,
        far from the wall in front. The opponent has no brain: a throw needs its interval Throwable, and the Tactic
        Beginner hardly ever stands. The scene goes on until the victim has stood up."""
        brains, self.brains = self.brains, ((0, 0), (0, 0))
        self.begun = self.stats['round_frames']
        self.live_round(starts=((900.0, -94.0, 0.0), (1120.0, -94.0, 0.0)))
        step = sum(self.label_frames[k] for k in (2, 5)) + 200
        flip = step + 45
        at = flip + 90
        script = {step: [(1, 7, 1)], step + 4: [(1, 7, 0)], flip: [(0, 2, 1)], flip + 16: [(0, 2, 0)],
                  at: [(0, 3, 1)], at + 2: [(0, PUNCH, 1)], at + 12: [(0, PUNCH, 0), (0, 3, 0)]}
        story = []
        for f in range(at + 220):
            self.frame(f'suplex{f}', script.get(f, []))
            row = tuple(map(self.history_name, LIVE))
            if f >= flip and (not story or story[-1][1:3] != row):
                story.append((f - at, *row, round(self.middle(1) - self.middle(0))))
        require(any(r[1] == 'ThrowSuplex' and r[2] == 'ThrowSuplexV' for r in story), f'suplex: {story}')
        self.fights['suplex'] = dict(frames=self.stats['round_frames'] - self.begun, pressed=at, story=story)
        print('suplex:', json.dumps(self.fights['suplex']), flush=True)
        self.brains = brains

    def backflip(self):
        """BackFlipKick ends a chain of three keys: up-back held and a kick give AxeKick, a second kick in its
        interval SemiUninterrupt goes over to BackFlipKick. The opponent stands without a brain."""
        self.chain('backflip', 'BackFlipKick', COMBOS['BackFlipKick'][0])

    def sweep(self):
        """DoubleSweep the same way: down held and two kicks. In the long fights only the opponent's brain played it;
        the shorter fights of the application need their own scene."""
        self.chain('sweep', 'DoubleSweep', COMBOS['DoubleSweep'][0])

    def chain(self, name, move, direction):
        brains, self.brains = self.brains, ((0, 0), (0, 0))
        self.begun = self.stats['round_frames']
        first, second = 3, 12
        self.live_round(starts=((900.0, -94.0, 0.0), (1050.0, -94.0, 0.0)))
        at = sum(self.label_frames[k] for k in (2, 5)) + 200
        script = {at: [(0, direction, 1)], at + first: [(0, KICK, 1)], at + first + 3: [(0, KICK, 0)], at + second: [(0, KICK, 1)],
                  at + second + 3: [(0, KICK, 0)], at + 40: [(0, direction, 0)]}
        story = []
        for f in range(at + 160):
            self.frame(f'{name}{f}', script.get(f, []))
            row = tuple(map(self.history_name, LIVE))
            if f >= at and (not story or story[-1][1:] != row):
                story.append((f - at, *row))
        require(any(r[1] == move for r in story), f'{move}: {story}')
        self.fights[name] = dict(frames=self.stats['round_frames'] - self.begun, pressed=at, story=story)
        print(f'{name}:', json.dumps(self.fights[name]), flush=True)
        self.brains = brains

    def thresholds(self):
        """The event of a hit itself (0x4a40efd8, code 5) on the record of the last hit, for many healths of the player
        and for both states of the guard. The fight that has just ended is left behind."""
        o, rng = self.o, random.Random(0x7e57)
        record, hurt = o.obj(1) + 0x14c, o.obj(0)
        near = [AV.f32(AV.bits(0.4) + k) for k in range(-40, 41, 4)] + [AV.f32(AV.bits(0.4000005) + k) for k in range(-3, 4)]
        places = [p.vault.alloc(16) for p in self.machines]
        for value in (*near, 0.0, -0.01, 1.0, 0.39, 0.41, 1e-5, 0.0301649, *[rng.uniform(0.0, 1.0) for _ in range(40)]):
            for block in (1, 0):
                self.set_health(0, value)
                o.uc.mem_write(o.obj(1) + 0x1c2, bytes([block]))
                o.in_cycle_arena(0x4a40efd8, o.fight, record)
                want = o.uc.mem_read(o.obj(1) + 0x1c2, 1)[0]
                for p, at in zip(self.machines, places):
                    p.m.write(at, struct.pack('<fI', value, block))
                    require(p.m.call('sf2_fight_perks_before_critical', 'upp', 1, at, at + 4) == AV.OK, f'{p.m.name}: the perk was refused at {value!r}')
                    got = p.m.read(at + 4, 1)[0]
                    require(got == want, f'{p.m.name}: guard {got} != {want} at health {value!r}')
                self.digest.update(struct.pack('<fI', value, want))
                self.stats['thresholds'] += 1
                self.stats['thresholds_opened'] += block and not want

    def own(self, perks):
        for p in self.machines:
            p.owned = perks

    def teach(self, loadouts):
        self.team = [PK.with_perks(PERKS[l], PERKS[loadouts[i ^ 1]]) for i, l in enumerate(loadouts)] * 2
        self.played = getattr(self, 'played', {})
        for p in self.machines:
            p.loadouts = loadouts

    def frame(self, label, inputs=(), expect=None):
        super().frame(label, inputs, expect)
        for i in LIVE:
            name = self.history_name(i)
            if name in COMBOS and self.last.get(i) != name:
                self.played[name] = self.played.get(name, 0) + 1
            self.last[i] = name

    last = {}


HEAP, HEAP_SIZE = 0x08000000, 0x10000


def give_reent(machine):
    """newlib of the built application asks __getreent for its reentrancy block (errno, strtod,
    snprintf); on the console libctru keeps that pointer in the thread's TLS, which the harness does
    not have (it read address 0). Typed adapter: __getreent returns the static block _impure_ptr
    points at. The heap that _sbrk_r gives malloc (snprintf of a number takes a block of it) is the
    area fake_heap_start..fake_heap_end, set by libctru at the start; without it malloc grew from __end__ and
    had only what the last page of .bss leaves (232 bytes in one build: an unmapped write). It gets 64 KiB
    at 0x08000000, the place of the heap on the console. No engine code is replaced; only these libc
    services of the console are given."""
    arm = machine.arm
    s = arm.symbols
    require('__getreent' in s and '_impure_ptr' in s, 'the application ELF lacks __getreent or _impure_ptr')
    block = arm.read32(s['_impure_ptr'])
    require(block, '_impure_ptr is empty')
    # ldr r0, [pc]; bx lr; .word block
    arm.uc.mem_write(s['__getreent'] & ~1, struct.pack('<3I', 0xe59f0000, 0xe12fff1e, block))
    require('fake_heap_start' in s and 'fake_heap_end' in s, 'the application ELF lacks the heap of libctru')
    arm.uc.mem_map(HEAP, HEAP_SIZE)
    for name, value in (('fake_heap_start', HEAP), ('fake_heap_end', HEAP + HEAP_SIZE)):
        arm.uc.mem_write(s[name], struct.pack('<I', value))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--application', action='store_true', help='hardfp code and files of the built fighter, shorter fights')
    ap.add_argument('--report-name')
    ap.add_argument('--quick', action='store_true')
    args = ap.parse_args()
    args.hard_float |= args.application
    suffix = '-application' if args.application else '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-fight-perks' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / os.environ.get('SF2_ARMV6K', 'build/recovery/armv6k') / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    if args.application:
        arm = ROOT / 'build/fighter-preview/sf2-fighter-preview.elf'
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]
    AV.give_reals(machines, args.hard_float)
    if args.application:
        give_reent(machines[1])

    source = PK.load_world(OriginalFightPerks)
    o = source.o
    settings = o.load_hit_settings()
    rules = read_rules(o)
    source.delays = o.load_settings()
    o.load_tactics()
    o.load_perks(['PERK_BEGINNER'])
    packs = [PK.Pack(source, PK.LOADOUTS[0], m.ptr, more=PK.LOADOUTS[1:]) for m in machines]
    plain = len(PK.select(source, PK.FISTS)[0])
    tactics = [TA.read_tactics(source, p) for p in packs]
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    teams = HV.teams()
    files = {p.ptr: [FH.compile_hits(source, p, settings, team) for team in teams] for p in packs}
    built = ROOT / 'build/fighter-preview/assets-manifest.json'
    manifest = json.loads(built.read_text()) if built.exists() else {}
    shipped = [manifest.get(k, {}).get('sha256') for k in ('pack', 'turns', 'hits')] + [manifest.get('tactic')]
    equal = shipped == [sha256(packs[1].data), sha256(turns[4]), sha256(files[4][0]), json.loads(json.dumps(tactics[1]))]
    require(not args.application or equal, 'the built application holds other files')

    world = PerkWorld(source, machines, [AV.layouts(m.ptr) for m in machines], packs, turns, files, teams, args.hard_float, tactics=tactics[0])
    for p, data in zip(world.machines, tactics):
        p.put_brains(data)
    world.run(not args.application)
    stats = world.stats
    print(dict(world.played), world.fights.keys(), flush=True)
    if args.quick:
        return
    paths = [path.format(name) for name in ('fight_perks', 'fight_session', 'fight_pack', 'move_registration', 'fight_ai', 'fight_round', 'fight_cycle', 'fight_hit')
             for path in ('engine/src/{}.c', 'engine/include/sf2/{}.h')]
    paths += ['engine/Makefile', 'tools/sf2_fight_pack.py', 'tools/sf2_fight_tactics.py', 'tools/sf2_fight_ai_oracle.py', 'tools/sf2_fight_perks_oracle.py', 'tools/verify-fight-perks.py',
              'tools/verify-fight-ai.py', 'tools/verify-fight-round.py', 'tools/verify-fight-hit.py', 'tools/verify-fight-cycle.py']
    binary = temp_path('test-fight-perks' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_fight_perks.c'), '-lm', '-o', str(binary)], check=True)
    sanitizer = subprocess.run([str(binary)], check=True, stdout=subprocess.PIPE, text=True).stdout.strip()
    moves = [source.moves[k]['name'].decode() for k in packs[1].chosen[0]]
    report = dict(
        status='pass', step='fight-perks', hard_float=args.hard_float, application_elf=args.application, arm_elf_sha256=sha256(arm.read_bytes()),
        pack_sha256=sha256(packs[1].data), pack_bytes=len(packs[1].data), files_equal_built_application=equal, moves=len(moves), plain_moves=plain,
        perks=[p.decode() for p in PK.MOVE_PERKS], perk_moves_played=dict(sorted(world.played.items())),
        session_block_bytes=max(size for _, size in world.machines[1].round_blocks.values()),
        statistics={k: int(v) for k, v in sorted(stats.items())}, selected_moves=dict(sorted(world.selected.items())), fights=world.fights,
        original_arm_boundaries={k: hex(v) for k, v in PERK_BOUNDARIES.items()}, original_arm_hit_counts=o.perk_hits,
        native_sanitizers='ASan + UBSan passed', sanitizer_run=sanitizer,
        guards_opened_by_the_perk=o.perk_hits['set_hit'],
        original_arm_code_sha256=sha256(o.ai_code), result_sha256=world.digest.hexdigest(),
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=['The perks only open Moves: PERK_DOUBLE_SWEEP and the other five have no Trigger in perks.xml',
                     'PERK_BEGINNER is the only Perk with Triggers that the port runs; another one in the PerkManager is refused by the hit',
                     'perks.xml of the original holds only the definitions used here, complete and prepared by the original',
                     'The perk list of the ModelInfo is a fixture; choosing a perk at a new level belongs to the progress of the player',
                     'Everything the AI verifier leaves out'])
    out = ROOT / 'build/recovery' / (args.report_name or ('fight-perks' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, played=report['perk_moves_played'], frames=stats['round_frames'], result_sha256=report['result_sha256'])))


if __name__ == '__main__':
    main()
