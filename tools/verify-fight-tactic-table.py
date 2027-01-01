#!/usr/bin/env python3
"""Differential genuine ARM verifier for a fighter with a Tactic of Type Tabular (Standard).

The fight of verify-fight-perks.py with another brain: the opponent plays Standard, its tables are the files
assets/tactics/*.atf read by the original loaders (sf2_fight_tactic_table_oracle.py). Every frame is one whole 0x4a4165f4
with 0x4a4954dc -> 0x4a495218 -> 0x4a449898 inside, against one sf2_fight_session_frame on native C and ARM11 with the SFTT
file of sf2_fight_tactic_tables.py.

Compared after every frame, beyond what the AI and perk verifiers compare (generator, candidates, chosen Moves, damage
memory, controller, contexts, nodes, health): the frames of both animations as the brain sees them, how long it waits, what
it decided and why, every open way, its chances. Every kind of decision must happen.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import pickle
import struct
import subprocess
from collections import Counter
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

import sf2_fight_hits as FH
import sf2_fight_tactic_tables as TT
import sf2_fight_tactics as TA
from sf2_fight_rules import read_rules
from sf2_fight_tactic_table_oracle import DECISION_BOUNDARIES, TABLE_BOUNDARIES, OriginalFightTables
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_perks', ROOT / 'tools/verify-fight-perks.py')
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
AV, HV, PK, T, V, F, K, require, LIVE = P.AV, P.HV, P.PK, P.T, P.V, P.F, P.K, P.require, P.LIVE
U = AV.RV.HV.U if hasattr(AV.RV.HV, 'U') else K.U
NONE = 0xffffffff
DECISIONS = {0: 'attack table', 1: 'movement table', 2: 'dodge table', 5: 'cautious', 6: 'quick attack', 9: 'evade of a throw', 10: 'block',
             NONE - 1: 'chance', NONE: 'none'}
ROWS = 4
SECTION = {k: n for n, k in enumerate(TT.SECTIONS)}


def layouts(ptr):
    ty = AV.layouts(ptr)
    W, I, B, A, H = C.c_uint32, C.c_int32, C.c_uint8, ty['P'], C.c_uint16
    ty['TableMind'] = type('TableMind', (C.Structure,), {'_fields_': [
        ('tables', A), ('owned', A), ('seen', A), ('node', W * 4), ('twin', W * 4), ('left_to_chance', I), ('enemy_frame', I), ('own_frame', I),
        ('wait', I), ('answering', B), ('chance', B), ('off_step', B), ('evading', B), ('safe', B), ('attack', B), ('cautious', B), ('missile', B),
        ('magic', B), ('quick', B * ROWS), ('evade', B * ROWS), ('reserved', B * 3), ('decision', I), ('defense', W), ('quick_chance', W * ROWS),
        ('evade_chance', W * ROWS), ('answers', W)]})
    return ty


class TableMachine(P.PerkMachine):
    tables = None
    tables_size = 0

    def put_tables(self, data):
        self.tables = self.vault.alloc(len(data))
        self.m.write(self.tables, data)
        self.tables_size = len(data)
        self.foreign_at = self.tables + struct.unpack_from('<I', data, 40 + 4 * SECTION['moves'])[0]

    def give(self):
        P_ = self.ty['P']
        self.put(self.ai_link, self.ty['SessionAi'](self.ai_rules, (P_ * 2)(*[self.tactic if b else 0 for b, _ in self.brains]),
                                                    (C.c_uint8 * 2)(*[c for _, c in self.brains]), (C.c_uint8 * 2)(*self.loadouts),
                                                    self.tables or 0, self.tables_size))

    def session_size(self, config):
        self.give()
        return self.m.call('sf2_fight_session_size_ai', 'pppppp', self.root_address(), config, self.put_hits(), self.round_link, self.ai_link,
                           self.block_size)

    def table_mind(self, i):
        mind = self.get('Mind', self.get('Ai', self.ai).minds + i * C.sizeof(self.ty['Mind']))
        x = self.get('TableMind', mind.table)
        out = {k: getattr(x, k) & NONE for k in ('left_to_chance', 'enemy_frame', 'own_frame', 'wait', 'answering', 'chance', 'off_step', 'evading',
                                                 'safe', 'attack', 'cautious', 'missile', 'magic', 'decision', 'defense')}
        for k in ('quick', 'evade'):
            out[k] = list(zip(getattr(x, k + '_chance'), getattr(x, k)))
        return out

    def enemy_tracker(self, i):
        """Records by the guest address of their Move, as the original keeps them."""
        if self.tables is None:
            return super().enemy_tracker(i)
        x = self.get('FightEnemies', self.enemies)
        t = self.get('TrackerList', x.trackers + i * C.sizeof(self.ty['TrackerList']))
        size = C.sizeof(self.ty['FightMove'])
        mine = {self.get('FightMove', self.table + k * size).update: arm for k, arm in enumerate(self.arms)}
        rows = []
        for k in range(t.count):
            r = self.get('TrackerRec', t.records + k * C.sizeof(self.ty['TrackerRec']))
            rows.append((mine[r.move] if r.move in mine else self.foreign[(r.move - self.foreign_at) // 4], bytes(r)[self.m.ptr:self.m.ptr + 24].hex()))
        return rows, t.capacity


class TableWorld(P.PerkWorld):
    def make_machine(self, m, ty, pack):
        return TableMachine(m, ty, pack, self.assets[:2], self.turn_files[m.ptr], self.hit_files_of[m.ptr], self.hard)

    def arm_minds(self, tactics):
        super().arm_minds(tactics)
        for i, (brain, _) in enumerate(self.brains):
            if brain:
                self.o.arm_weapon(i, b'Fists')
            else:
                self.o.arm_human(i)

    def factors(self, watch=None):
        """SF2_DEBUG: what 0x4a4984f8 multiplied: registers behind its calls, the last 16 of them."""
        if watch:
            names = {0x4a498650: 'points', 0x4a498674: 'general', 0x4a498684: 'guarded', 0x4a498694: 'stronger', 0x4a4986b0: 'rating'}
            self.multiplied = []
            for at, name in names.items():
                self.o.uc.hook_add(UC_HOOK_CODE, lambda u, a, n, k: self.multiplied.append(
                    (k, *(hex(u.reg_read(r)) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)))), name, begin=at, end=at)
            # Every call of the comparison of the attributes 0x4a6b6a5c for the last damage.
            self.compared = []

            def entry(u, at, n, k):
                info = [u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
                self.compared.clear()
                self.compared.append(('entry', [hex(x) for x in info], 'sp', bytes(u.mem_read(u.reg_read(UC_ARM_REG_SP), 16)).hex()))

            def string(u, value):
                try:
                    data = bytes(u.mem_read(value, 24)).split(b'\0')[0]
                    return data.decode() if len(data) > 2 and data.isalnum() else ''
                except Exception:
                    return ''

            def call(u, at, n, k):
                word = struct.unpack('<I', u.mem_read(at, 4))[0]
                if word >> 24 & 0xf == 0xb:
                    regs = [u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
                    self.compared.append((hex(at), [hex(x) + ':' + (string(u, x) or self.pointed(u, x, string)) for x in regs]))
                elif word >> 24 & 0xf in (0xd, 0xe) and word >> 8 & 0xf == 0xa:      # VFP of single precision
                    from unicorn import arm_const as A
                    self.compared.append((hex(at), [round(struct.unpack('<f', struct.pack('<I', u.reg_read(getattr(A, f'UC_ARM_REG_S{n}'))))[0], 4) for n in range(14, 26)]))
            self.o.uc.hook_add(UC_HOOK_CODE, entry, None, begin=0x4a6b6a5c, end=0x4a6b6a5c)
            self.o.uc.hook_add(UC_HOOK_CODE, call, None, begin=0x4a6b6a60, end=0x4a6b7254)
        return self.multiplied[-16:]

    @staticmethod
    def pointed(u, at, string):
        try:
            return string(u, struct.unpack('<I', u.mem_read(at, 4))[0])
        except Exception:
            return ''

    def original_enemy_tracker(self, i):
        if not getattr(self, 'tabular', True):
            return super().original_enemy_tracker(i)
        rows, capacity = self.o.enemy_tracker(i)
        return [(struct.unpack_from('<I', r)[0], r[4:].hex()) for r in rows], capacity

    def frame(self, label, inputs=(), expect=None):
        if os.environ.get('SF2_DEBUG'):                     # what both sides know when they part
            try:
                super().frame(label, inputs, expect)
                if label in os.environ.get('SF2_FRAMES', '').split(','):
                    for i in LIVE:
                        print(label, i, self.history_name(i), 'original', self.o.hit_state(i), '\n  port', self.machines[0].hit_state(i), flush=True)
            except Exception as e:
                uc = self.o.uc
                print('original at', *[hex(uc.reg_read(r)) for r in (UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)], flush=True)
                print('factors of the last damage', self.factors(), flush=True)
                print('comparison', *self.compared, sep='\n  ', flush=True)
                print('port rules', self.teams[self.team_index], flush=True)
                for i in LIVE:
                    print(f'hit state {i} original', self.o.hit_state(i), *(f'\n  {p.m.name} {p.hit_state(i)}' for p in self.machines), flush=True)
                if not isinstance(e, RuntimeError):
                    print(label, [self.history_name(i) for i in LIVE], flush=True)
                    raise
                self.o.round_on and print(label, e, 'original', self.o.table_mind(1), 'port', self.machines[0].table_mind(1), sep='\n')
                names = [[(self.o.text(c[0] + 0x7c) if isinstance(c[0], int) else c, c[1:]) for c in row] for row in self.o.read_candidates_table()]
                print('candidates', names, 'events', self.o.picks, flush=True)
                raise
        else:
            super().frame(label, inputs, expect)
        o, rows = self.o, []
        if not o.round_on:
            return
        for i, (brain, _) in enumerate(self.brains):
            if not brain:
                continue
            want = o.table_mind(i)
            for k in ('quick', 'evade'):
                want[k] = want[k] + [(0, 0)] * (ROWS - len(want[k]))
            for p in self.portables:
                got = p.table_mind(i)
                require(got == want, f'w{self.w["index"]}/{label}/{p.m.name}: table mind {i} {self.unlike(got, want)}')
            rows.append(want)
            if self.round_now['stage'] == 2 and want['decision'] != self.decided.get(i):
                self.kinds[DECISIONS[want['decision']]] += 1
            self.decided[i] = want['decision']
            if want['chance']:
                self.kinds[f'chance {want["left_to_chance"]}'] += 1
            if want['evading']:
                self.kinds['a throw is possible'] += 1
        self.digest.update(json.dumps([label, rows]).encode())

    decided = {}

    def give_tables(self, compiled):
        """[(SFTT file, its builder)] for the machines."""
        builder = compiled[0][1]
        for p, (data, _) in zip(self.machines, compiled):
            p.put_tables(data)
            p.arms, p.foreign = builder.arms, {n: arm for arm, n in builder.number.items() if n > len(builder.arms)}

    def fight(self, name, *args, **rules):
        if name not in os.environ.get('SF2_SCENE', name).split(','):      # some scenes alone, for debugging
            self.index += 2                                               # the next fight keeps the number of its world
            self.fight_frames += args[0]                                  # and the clock of its shock tests
            return
        saved = os.environ.get('SF2_RNG')                                 # folder of the states the fights began with
        if saved:
            at = Path(saved) / (name.replace(' ', '-') + '.pickle')
            if at.exists():
                state, self.index, self.fight_frames = pickle.loads(at.read_bytes())
                self.rng.setstate(state)
            else:
                at.write_bytes(pickle.dumps((self.rng.getstate(), self.index, self.fight_frames)))
        super().fight(name, *args, **rules)
        if os.environ.get('SF2_DEBUG'):
            print(f'{name}: frames arena at {self.o.cycle_arena[0]:#x} of {self.o.cycle_arena[1]:#x}', flush=True)

    def teach(self, loadouts):
        super().teach(loadouts)
        # The places of the children, who do not fight, keep the world on every Move of the pack: one numbering.
        self.team = self.team[:2] + [PK.with_perks(PK.MOVE_PERKS)] * 2

    def run(self, long=True, quick=False):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.timeline, self.touched, self.facings, self.kinds = {}, Counter(), Counter(), Counter()
        self.fight_frames, self.fights = 0, {}
        self.o.input = self.key
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        if os.environ.get('SF2_DEBUG'):
            self.factors(watch=True)
        self.own((0, 1))
        self.teach((PK.PLAYER, PK.OPPONENT))
        self.step = 0
        self.brains = ((0, 0), (1, 0))
        n = 900 if long else 700
        self.fight('stands', n, lambda f: [], starts=AV.NEAR, health=(1.0, 1.0))
        self.fight('kicks', n, lambda f: self.kick(0, f % 34), starts=AV.NEAR, health=(1.0, 1.0))
        if quick:
            return
        self.fight('random keys', 2200 if long else 900, self.random_keys((0,)), starts=AV.NEAR, health=(1.0, 0.6))
        if long:
            self.teach((PK.TAUGHT, PK.OPPONENT))
            self.fight('corner', 900, self.random_keys((0,)), starts=((300.0, -94.0, 0.0), (380.0, -94.0, 0.0)), ring=(200.0, 500.0),
                       health=(0.8, 0.8))
            self.fight('throws', 1200, self.throws(0), starts=AV.NEAR, health=(1.0, 1.0))
            self.teach((PK.TAUGHT, PK.TAUGHT))
            self.brains = ((1, 0), (1, 0))
            self.fight('two brains', 1500, lambda f: [], starts=AV.NEAR, health=(1.0, 1.0))
            # The chance to leave a blow by the tables grows with every repetition of it.
            self.teach((PK.PLAYER, PK.OPPONENT))
            self.brains = ((0, 0), (1, 0))
            self.fight('same punch', 1500, self.same_punch(0), starts=AV.NEAR, health=(1.0, 1.0))
            print('decisions:', dict(sorted(self.kinds.items())), flush=True)
            # PERK_BEGINNER opens the guard of a fighter that plays by the tables: fight throws, frame 910.
            opened = self.o.perk_hits['set_hit']
            print(f'PERK_BEGINNER opened {opened} guards', flush=True)
            require(opened > 0, 'PERK_BEGINNER opened no guard')
            missing = [k for k in (*DECISIONS.values(), 'chance 1', 'chance 2', 'chance 3') if not self.kinds[k] and k != 'none']
            require(not missing, f'no decision of these kinds: {missing} of {dict(self.kinds)}')

    def same_punch(self, player):
        """Comes close and gives the same punch every 50 frames."""
        def keys(f):
            apart = self.middle(player ^ 1) - self.middle(player)
            k = f % 50
            if k == 0 and abs(apart) > 150.0:
                return [(player, 3 if apart > 0 else 7, 1)]
            return [(player, 3, 0), (player, 7, 0)] if k == 9 else [(player, P.PUNCH, 1)] if k == 12 else [(player, P.PUNCH, 0)] if k == 16 else []
        return keys

    def throws(self, player):
        """Comes close and throws, so that the opponent learns to leave (Evades) and to throw back."""
        def keys(f):
            apart = self.middle(player ^ 1) - self.middle(player)
            code, back = (3, 7) if apart > 0 else (7, 3)
            k = f % 40
            if abs(apart) > 70.0:
                return [(player, code, 1)] if k == 0 else [(player, code, 0)] if k == 12 else []
            return [(player, back, 1)] if k == 14 else [(player, P.PUNCH, 1)] if k == 16 else [(player, P.PUNCH, 0), (player, back, 0)] if k == 26 else \
                [(player, code, 0)] if k == 13 else []
        return keys


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--application', action='store_true', help='hardfp code and files of the built fighter, shorter fights')
    ap.add_argument('--report-name')
    ap.add_argument('--quick', action='store_true', help='two short fights, no report')
    args = ap.parse_args()
    args.hard_float |= args.application
    suffix = '-application' if args.application else '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-fno-fast-math',
             '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-fight-tactic-table' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    if args.application:
        arm = ROOT / 'build/fighter-preview/sf2-fighter-preview.elf'
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]
    AV.give_reals(machines, args.hard_float)
    if args.application:
        P.give_reent(machines[1])

    source = PK.load_world(OriginalFightTables)
    o = source.o
    settings = o.load_hit_settings()
    rules = read_rules(o)
    source.delays = o.load_settings()
    o.load_tactics()
    o.load_perks(['PERK_BEGINNER'])
    packs = [PK.Pack(source, PK.LOADOUTS[0], m.ptr, more=PK.LOADOUTS[1:]) for m in machines]
    TA.warrior = lambda: ('Standard', 0)
    tactics = [TA.read_tactics(source, p) for p in packs]
    files, builders = zip(*[TT.compile_tables(source, p, 'Standard') for p in packs])
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    teams = HV.teams()
    hits = {p.ptr: [FH.compile_hits(source, p, settings, team) for team in teams] for p in packs}
    built = ROOT / 'build/fighter-preview/assets-manifest.json'
    manifest = json.loads(built.read_text()) if built.exists() else {}
    shipped = [manifest.get(k, {}).get('sha256') for k in ('pack', 'turns', 'hits', 'tactic_tables')]
    equal = shipped == [sha256(packs[1].data), sha256(turns[4]), sha256(hits[4][0]), sha256(files[1])]
    require(not args.application or equal, 'the built application holds other files')

    world = TableWorld(source, machines, [layouts(m.ptr) for m in machines], packs, turns, hits, teams, args.hard_float, tactics=tactics[0])
    for p, data in zip(world.machines, tactics):
        p.put_brains(data)
    world.give_tables(list(zip(files, builders)))
    world.run(not args.application, args.quick)
    stats = world.stats
    print(json.dumps(dict(world.kinds)), flush=True)
    print(json.dumps(dict(sorted(world.choices.items()))), o.table_hits, dict(o.decision_logs), flush=True)
    if args.quick:
        return
    missing = [k for k in o.table_hits if not o.table_hits[k] and k != 'dodge_possible']
    require(args.application or not missing, f'missing ARM boundaries: {missing}')
    test = dict(p=packs[0].data, t=turns[8], h=hits[8][0], a=world.assets[0], b=world.assets[1], s=files[0])
    at = {k: temp_path(f'tactic-table-{k}{suffix}') for k in (*test, 'binary')}
    for k, data in test.items():
        at[k].write_bytes(data)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_fight_tactic_table.c'), '-lm', '-o', str(at['binary'])], check=True)
    sanitizer = subprocess.run([str(at['binary']), *[str(at[k]) for k in 'pabths'], str(tactics[0]['pack_checksum'])], check=True,
                               stdout=subprocess.PIPE, text=True).stdout.strip()
    print(sanitizer)
    paths = ['engine/tests/test_fight_tactic_table.c'] + [path.format(name) for name in ('fight_tactic_table', 'fight_ai', 'fight_session', 'fight_cycle', 'move_candidate_producer', 'move_manager_update')
             for path in ('engine/src/{}.c', 'engine/include/sf2/{}.h')]
    paths += ['engine/Makefile', 'tools/sf2_fight_tactic_table_oracle.py', 'tools/sf2_fight_tactic_tables.py', 'tools/sf2_fight_tactics.py',
              'tools/sf2_fight_ai_oracle.py', 'tools/sf2_fight_perks_oracle.py', 'tools/verify-fight-tactic-table.py', 'tools/verify-fight-perks.py',
              'tools/verify-fight-ai.py', 'tools/verify-fight-round.py']
    report = dict(
        status='pass', step='fight-tactic-table', hard_float=args.hard_float, application_elf=args.application,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()), pack_sha256=sha256(packs[1].data),
        tables=dict(bytes=len(files[1]), sha256=sha256(files[1]), sections=builders[1].sizes, labels=[n.decode() for n in builders[1].labels],
                    foreign=len(builders[1].foreign), files=o.table_paths),
        files_equal_built_application=equal, statistics={k: int(v) for k, v in sorted(stats.items())}, decisions=dict(sorted(world.kinds.items())),
        choices=dict(sorted(world.choices.items())), fights=world.fights,
        original_arm_boundaries={k: hex(v) for k, v in {**TABLE_BOUNDARIES, **DECISION_BOUNDARIES}.items()},
        original_arm_hit_counts={**o.loading_hits, **o.table_hits}, original_logs={hex(k): v for k, v in o.decision_logs.items()},
        original_arm_code_sha256=sha256(o.decision_code), result_sha256=world.digest.hexdigest(), sanitizer_run=sanitizer,
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'Both fighters have fists; the tables of other weapons are read by the same original code but not compiled',
            'Missiles and magic of the enemy (0x4a442960, 0x4a447ac0) are not ported: no fighter here has children',
            'The name of the weapon in the brain +0x30 is a fixture; the ModelInfo of these fights holds no weapon object',
            'The debug print 0x4a44445c returns at its switch, as in the shipped game',
            'Rows of tables about Moves outside of the pack are left out where they cannot change a decision (sf2_fight_tactic_tables.py)',
            'Everything the AI and perk verifiers leave out'])
    out = ROOT / 'build/recovery' / (args.report_name or ('fight-tactic-table' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], result_sha256=report['result_sha256'])))


if __name__ == '__main__':
    main()
