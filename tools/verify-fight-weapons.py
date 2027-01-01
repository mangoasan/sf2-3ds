#!/usr/bin/env python3
"""Fights of two fighters with weapons against the original ARM code.

A battle is a Warrior of stages.xml and a player with a weapon of list.xml. Everything comes from the generators of the
application (sf2_weapons.py): the models with the weapon between the skeleton and the armour, the pack with the Moves of exactly
these two fighters, the hits, the tables of the Tactic Standard for their weapons. Every frame is one whole 0x4a4165f4 against one
sf2_fight_session_frame on native C and ARM11, with everything verify-fight-battles.py compares, and also: which fighter has
lost its weapon, what it holds, its attribute WeaponDamage, the weapon of the tables of its brain, and after a loss or a return
the whole sets and every point cache.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import sf2_battles as B
import sf2_fight_battles_assets as BA
import sf2_fight_tactic_tables as TT
import sf2_weapons as W
from sf2_fight_ai_oracle import TABULAR_TYPE
from sf2_fight_hit_oracle import bits
from sf2_fight_weapons_oracle import WEAPON_BOUNDARIES, OriginalFightWeapons
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_battles', ROOT / 'tools/verify-fight-battles.py')
BV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(BV)
TV, P = BV.TV, BV.P
AV, HV, PK, FH, TA, T, V, F, require, LIVE = BV.AV, BV.HV, BV.PK, BV.FH, BV.TA, BV.T, BV.V, BV.F, BV.require, BV.LIVE
E, K = HV.E, HV.K
# id -> (the Warrior, the weapon of the player); in the order of the battles of act 1, then the holidays.
CASES = {
    'knives': (('ZONE_1', 'Tournament', '2'), 'Fists'),
    'knives-both': (('ZONE_1', 'Tournament', '3'), 'WEAPON_KNIVES'),
    'kunai': (('ZONE_1', 'BOSS_LYNX', '1'), 'WEAPON_KNIVES'),
    'knuckles': (('ZONE_1', 'Tournament', '6'), 'WEAPON_KNIVES'),
    'sai': (('ZONE_1', 'Tournament', '7'), 'WEAPON_KNUCKLES'),
    'batons': (('ZONE_1', 'BOSS_LYNX', '2'), 'WEAPON_SAI'),
    'machete': (('ZONE_1', 'Tournament', '19'), 'WEAPON_STEEL_BATONS'),
    'ninja-sword': (('ZONE_1', 'BOSS_LYNX', '4'), 'WEAPON_MACHETE'),
    'swords': (('ZONE_1', 'BOSS_LYNX', '5'), 'WEAPON_NINJA_SWORD'),
    'claws-player': (('ZONE_1', 'Tournament', '3'), 'WEAPON_LYNX_CLAWS'),
    'nunchaku': (('ZONE_3', 'Tournament', '1'), 'WEAPON_SWORDS'),
    'katars': (('ZONE_1', 'Ambush19110', '1'), 'WEAPON_NUNCHAKU'),
    'shuanggou-player': (('ZONE_1', 'Tournament', '7'), 'WEAPON_SHUANG_GOU'),
    'staff': (('ZONE_2', 'Tournament', '7'), 'WEAPON_XMAS14_CANES'),
    'staff-player': (('ZONE_1', 'Tournament', '4'), 'WEAPON_HW15_BROOM'),
}
# Of act 7, the weapons that make no player of their own; they run only when they are named.
CASES_7 = {
    'composite-staff': (('ZONE_7', 'Tournament', '6'), 'WEAPON_COMPOSITE_SPEAR'),
    'double-scythe': (('ZONE_7', 'Tournament', '4'), 'WEAPON_COMPOSITE_SCYTHE'),
    'sectional-scythe': (('ZONE_7', 'Tournament', '4'), 'WEAPON_SECTIONAL_SCYTHE'),
    'long-staff': (('ZONE_7', 'Tournament', '6'), 'WEAPON_COMPOSITE_STAFF'),
    'composite-sword': (('ZONE_7', 'Tournament', '2'), 'WEAPON_SUPER_COMPOSITE_SWORD'),
    'knobsticks': (('ZONE_7', 'Tournament', '3'), 'WEAPON_KNOBSTICKS'),
    'sawblade': (('ZONE_7', 'Tournament', '5'), 'WEAPON_SAWBLADE'),
    'shocker-claws': (('ZONE_7', 'Tournament', '10'), 'WEAPON_SHOCKER_CLAWS'),
    'electro-hammers': (('ZONE_7', 'Tournament', '14'), 'WEAPON_ELECTRO_HAMMERS'),
}


class WeaponMachine(TV.TableMachine):
    weapons_at = None

    def lost(self, i):
        return self.get('Runtime', self.field('runtime', i)).flags[0]

    def weapon_state(self, i):
        """lost, the weapon in the tables; the attribute from the model of the rating."""
        hurt = self.get('HitModel', self.hit_model(i))
        rating = self.get('Rating', hurt.info)
        size, damage = C.sizeof(self.ty['Attribute']), None
        for k in range(rating.attribute_count):
            a = self.get('Attribute', rating.attributes + k * size)
            if self.item_text(a.name) == b'WeaponDamage':
                damage = a.value
        return dict(lost=self.lost(i), damage=damage, bare=hurt.wears)


class WeaponWorld(BV.Battle, TV.TableWorld):
    tabular = True
    act_team, act_loadouts, act_frames = None, (0, 1), None         # on the pack of the act: run_act()

    def make_machine(self, m, ty, pack):
        return WeaponMachine(m, ty, pack, self.assets[:2], self.turn_files[m.ptr], self.hit_files_of[m.ptr], self.hard)

    def battle(self, name, rules, cheat, long):
        """Two short scenes: the attributes of the battle with steps and strikes; sharp hits that shock with random keys, until
        a round is over, so that a weapon that has fallen comes back."""
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.timeline, self.touched, self.facings, self.kinds = {}, AV.Counter(), AV.Counter(), AV.Counter()
        self.fight_frames, self.fights = 0, {}
        self.o.input = self.key
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        self.own((0, self.owned))
        self.teach(self.act_loadouts)
        self.step = 0
        self.brains = ((0, 0), (1, cheat))
        self.location = dict(ring=rules['ring'], starts=rules['starts'], rounds=rules['rounds'], seconds=rules['seconds'], recovery=rules['recovery'])
        middle = sum(rules['ring']) / 2
        near = lambda gap: ((middle - gap / 2, -94.0, 0.0), (middle + gap / 2, -94.0, 0.0))
        steps, brawl = self.act_frames or ((900, 2400) if long else (480, 2400))
        if steps:
            self.fight(f'{name}: steps and strikes', steps, self.advance(0), starts=near(220.0), health=(1.0, 1.0))
        self.team_index, self.fallen = 1, 0
        self.fight(f'{name}: weapons fall', brawl, self.until_they_fall(self.random_keys(LIVE)), starts=near(100.0), health=(1.0, 1.0))
        armed = sum(row[0][1][1] != b'Fists' for row in self.rows_of[:2])
        require(self.act_frames or not armed or (self.stats['losses'] and (self.stats['returns'] or rules['rounds'] == 1)), f'{name}: {self.stats["losses"]} weapons fell, {self.stats["returns"]} came back')
        decisions = sum(f['decisions'] for f in self.fights.values())
        # Of an opponent far above the beginner the player falls soon: two or three decisions (machete, nunchaku, the staff and the knobsticks of act 7).
        # Their brains are the Tactic the other cases compare at length.
        require(decisions > (1 if name in CASES_7 or name in ('machete', 'nunchaku', 'staff') else 3), f'{name}: {decisions} decisions in the whole battle')
        return dict(fights=self.fights, played=dict(sorted(self.selected.items())), decisions=dict(sorted(self.kinds.items())))

    def until_they_fall(self, keys):
        """Keys of both, the brain plays on: it guards less and is hit. When every weapon has lain for a while, or after 800 frames
        with one of them, little health ends the round; the fight stops soon after the next one began."""
        armed = [i for i in LIVE if self.rows_of[i][0][1][1] != b'Fists']
        since = []

        def play(f):
            lost = [i for i in armed if self.seen_weapons[i]['lost']]
            if self.round_now['number'] == 1 and self.round_now['stage'] == 2 and (len(lost) == len(armed) or (lost and f > 800)):
                since.append(f)
                if len(since) == 90:
                    for i in LIVE:
                        self.set_health(i, 0.01)
            if self.round_now['number'] > 1:
                self.fallen += 1
            return keys(f)
        return play

    def fight(self, name, frames, keys, health=(1.0, 1.0), **rules):
        """As verify-fight-ai.py; the number of decisions is asked for once per battle: a fighter with a weapon waits longer."""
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
            if after > 20 or getattr(self, 'fallen', 0) > 60:
                break
        self.finish(name)
        self.fights[name]['decisions'] = self.stats['decisions'] - before

    def teach(self, loadouts):
        self.team = list(self.act_team or self.rows_of)
        self.played = getattr(self, 'played', {})
        for p in self.machines:
            p.loadouts = loadouts

    def arm_minds(self, tactics):
        if self.tabular:
            super().arm_minds(tactics)
        else:
            P.PerkWorld.arm_minds(self, tactics)
        self.o.arm_perks([[*(['PERK_BEGINNER'] if bits else []), *[p.decode() for p in self.rows_of[i][2]]]
                          for i, bits in enumerate(self.machines[0].owned)])
        self.o.arm_weapons()

    def give_tables(self, compiled):
        if self.tabular:
            super().give_tables(compiled)

    def frame(self, label, inputs=(), expect=None):
        before = [s['lost'] for s in self.seen_weapons]
        (TV.TableWorld if self.tabular else P.PerkWorld).frame(self, label, inputs, expect)
        o = self.o
        want = [o.weapon_state(i) for i in LIVE]
        for p in self.portables:
            for i in LIVE:
                got = p.weapon_state(i)
                require((got['lost'], got['damage'], bool(got['bare'])) == (want[i]['lost'], want[i]['damage'], want[i]['worn'] == b'Fists'),
                        f'{label}/{p.m.name}: weapon of {i}: {got} != {want[i]}')
        if [s['lost'] for s in want] != before:
            self.sets_alike(label)
            self.stats['losses'] += sum(s['lost'] > b for s, b in zip(want, before))
            self.stats['returns'] += sum(s['lost'] < b for s, b in zip(want, before))
        self.seen_weapons = want
        self.digest.update(json.dumps([label, want], default=lambda b: b.hex()).encode())

    def sets_alike(self, label):
        """The sets, buckets and point caches behind a change of the weapon, as compare_start does it."""
        o, w = self.o, self.w
        arms = [d['arm'] for d in self.triggers]
        for i in LIVE:
            s = o.read_set(i)
            want = dict(moves=[w['arm_move'][a] for a in s['moves']], move_buckets=[[w['arm_move'][a] for a in b] for b in s['move_buckets']],
                        triggers=[self.trigger_ids.index(arms.index(a)) for a in s['triggers']])
            for p in self.portables:
                got = {k: v for k, v in p.sets_of(i).items() if k in want}
                require(got == want, f'{label}/{p.m.name}: set of {i} {HV.U.difference(got, want)}')
        self.compare_points([q['address'] for n in self.pack.chosen[0] for q in self.owned_points(self.moves[n])])

    seen_weapons = [dict(lost=0)] * 2

    def live_round(self, **rules):
        self.seen_weapons = [dict(lost=0)] * 2
        return super().live_round(**rules)


def patient(machine):
    """The session of a larger pack is longer than one budget of the ARM reader: go on from where it stopped."""
    from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0
    plain, arm = machine.call, machine.arm

    def call(name, signature, *args):
        try:
            return plain(name, signature, *args)
        except RuntimeError as error:
            if 'budget' not in str(error):
                raise
        for _ in range(40):
            arm.uc.emu_start(arm.reg32_read(UC_ARM_REG_PC), arm.STOP, count=20_000_000)
            if arm.reg32_read(UC_ARM_REG_PC) == arm.STOP:
                return arm.reg32_read(UC_ARM_REG_R0)
        raise RuntimeError(f'{name} does not return')
    machine.call = call


class RandomWeaponWorld(WeaponWorld):
    """The Tactic Beginner (type Random) reads no tables."""
    tabular = False


def run_case(name, where, weapon, hard, long, lib, arm):
    started = time.time()
    mine = W.worn([*W.PLAYER_ITEMS, weapon])
    theirs = B.items(where)
    weapons, rows = W.battle_loadouts(mine, theirs)
    OriginalFightWeapons.held = weapons
    V.SCENE_FILES = (tuple(map(str, W.models(mine))), tuple(map(str, W.models(theirs))), *V.SCENE_FILES[2:])
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]
    AV.give_reals(machines, hard)
    patient(machines[1])
    with BA.fighting(where[:3]):
        source = PK.load_world(OriginalFightWeapons)
        o = source.o
        settings = o.load_hit_settings()
        rules = P.read_rules(o)
        source.delays = o.load_settings()
        o.load_tactics()
        o.load_perks(['PERK_BEGINNER', *[p.decode() for p in PK.OPPONENT_PERKS]])
        packs = [PK.Pack(source, rows[0], m.ptr, more=rows[1:], unarmed=W.BARE) for m in machines]
        tactics = [TA.read_tactics(source, p) for p in packs]
        tabular = o.read_tactic(tactics[0]['name'])['type'] == TABULAR_TYPE
        names, numbers = W.tables_of(weapons, rows)
        compiled = [TT.compile_tables(source, p, tactics[0]['name'], names, numbers) for p in packs] if tabular else []
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    start = FH.starting_attributes()
    team = B.team(where, start)
    # A second team whose critical hits shock: the weapons fall.
    sharp = lambda row: [(k, {b'CriticalChance': 10000, b'ShockCriticalHitChance': 900000, b'ShockHeadHitChance': 900000}.get(k, v)) for k, v in row]
    teams = [team, [(p, sharp(a), r) for p, a, r in team]]
    files = {p.ptr: [FH.compile_hits(source, p, settings, t, [w[1] for w in weapons]) for t in teams] for p in packs}
    kind, layouts = (WeaponWorld, TV.layouts) if tabular else (RandomWeaponWorld, AV.layouts)
    kind.rows_of = rows
    world = kind(source, machines, [layouts(m.ptr) for m in machines], packs, turns, files, teams, hard, tactics=tactics[0])
    world.owned = int(bool(B.perks(where))) if len(where) == 3 else 0
    if tabular:
        world.give_tables(compiled)
    for p, data in zip(world.machines, tactics):
        p.put_brains(data)
    prepared = time.time() - started
    out = world.battle(name, rules, tactics[0]['cheat'], long)
    row = dict(out, where='/'.join(map(str, where)), player=weapon, weapons=[[x.decode() if isinstance(x, bytes) else x for x in w] for w in weapons],
               models=[[p.split('/')[-1] for p in r] for r in V.SCENE_FILES[:2]], tactic=tactics[0]['name'], perks=B.perks(where) if len(where) == 3 else [],
               bytes=dict(pack=len(packs[1].data), hits=len(files[4][0]), tables=len(compiled[1][0]) if tabular else 0, turns=len(turns[4]),
                          models=[len(a) for a in world.assets[:2]], block=max(size for _, size in world.machines[1].round_blocks.values())),
               sha256=dict(pack=sha256(packs[1].data), hits=sha256(files[4][0]), tables=sha256(compiled[1][0]) if tabular else None),
               moves=len(packs[1].chosen[0]), tables=list(n.decode() for n in names), atf=[p for p in o.table_paths if p.endswith('.atf')],
               losses=int(world.stats['losses']), returns=int(world.stats['returns']), hits=int(world.stats['hits']), frames=int(world.stats['round_frames']),
               original_arm_hit_counts=o.weapon_hits, seconds=[round(prepared), round(time.time() - started)], digest=world.digest.hexdigest())
    print(name, json.dumps({k: row[k] for k in ('frames', 'hits', 'losses', 'returns', 'moves', 'bytes', 'seconds', 'digest')}), flush=True)
    return row


def run_act(name, where, player, hard, lib, arm, level=3, scenes=(480, 1300)):
    """A fight as the game runs it: the one pack of the act, loadouts by number, the merged tables of sf2_act_files.tables_file, the
    opponent and its hits from the original loader of stages.xml, the totals of a player of that level with that weapon."""
    from types import SimpleNamespace
    import sf2_act_files as F
    from sf2_fight_attributes_oracle import player_totals
    started = time.time()
    mine = W.worn([*W.PLAYER_ITEMS, player])
    stages = W.Battles(SimpleNamespace(), None, {}, [where[:3]]).stages
    number = where[3] if len(where) > 3 else 0
    got = stages.read(stages.opponents((*where[:3], number))[0])
    theirs = {slot: W.catalogue()[n] for slot, n in got['items'].items()}
    weapons = W.held(mine), W.held(theirs)
    OriginalFightWeapons.held = weapons
    V.SCENE_FILES = (tuple(map(str, W.models(mine))), tuple(map(str, W.models(theirs))), *V.SCENE_FILES[2:])
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]
    AV.give_reals(machines, hard)
    patient(machines[1])
    source = PK.load_world(OriginalFightWeapons)
    o = source.o
    settings = o.load_hit_settings()
    with BA.fighting(where[:3]):
        rules = P.read_rules(o)
    source.delays = o.load_settings()
    o.load_tactics()
    o.load_perks(['PERK_BEGINNER', *[p.decode() for p in PK.MOVE_PERKS]])
    rows = [row for row in W.act_loadouts() if not row[0].split('bare/')[-1].startswith('shop/')]        # no fight plays those of the shop
    made = [W.prepare_act(source, m.ptr, rows) for m in machines]
    packs, manifest = [x[0] for x in made], made[1][2]
    key = f'opponent/{weapons[1][0].decode()}'
    numbers = manifest['loadouts'][f'player/{weapons[0][0].decode()}/0'], manifest['loadouts'].get(key, manifest['loadouts'].get(f'{key}/{weapons[1][1].decode()}'))
    element = stages.elements[stages.warriors[(*where[:3], number)]]
    kept, TA.warrior = TA.warrior, lambda: (element.get('Tactic'), got['cheat'])
    try:
        tactics = [TA.read_tactics(source, p) for p in packs]
    finally:
        TA.warrior = kept
    tabular = o.read_tactic(tactics[0]['name'])['type'] == TABULAR_TYPE
    compiled, merged = [], None
    if tabular:
        merged = F.tables_file(source, packs[1], manifest, tactics[0]['name'], weapons[1][0].decode())
        o.retable(weapons)                                  # the original holds the files of this pair, as in a fight
        names = tuple(dict.fromkeys((weapons[1][0], b'Fists')))
        for p in packs:                                     # its builder knows the numbers of the Moves; the file is the one of the game
            _, builder = TT.compile_tables(source, p, tactics[0]['name'], names, bare_from=manifest['unarmed'])
            at = 16                                         # pack_checksum: the native pack differs only in the size of its pointers
            data = merged[:at] + p.data[28:32] + merged[at + 4:]
            require(data[20:24] == bytes([len(builder.arms) & 255, len(builder.arms) >> 8, len(builder.foreign) & 255, len(builder.foreign) >> 8]), 'numbers of the Moves')
            compiled.append((data, builder))
        require(compiled[1][0] == merged, 'the file of the game')
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    factors, _, left_out = W.battle_rules(where[:3])
    add = lambda row, who: [(k, int(v + sum(f for n, f in factors[who] if n == k))) for k, v in row]
    team = [(1, add(player_totals(mine, level), 'Player'), []), (0, add(got['attributes'], 'Bot'), got['align'])]
    sharp = lambda row: [(k, {b'CriticalChance': 10000, b'ShockCriticalHitChance': 900000, b'ShockHeadHitChance': 900000}.get(k, v)) for k, v in row]
    teams = [team, [(p, sharp(a), r) for p, a, r in team]]
    files = {p.ptr: [FH.compile_hits(source, p, settings, t, [w[1] for w in weapons]) for t in teams] for p in packs}
    kind, layouts = (WeaponWorld, TV.layouts) if tabular else (RandomWeaponWorld, AV.layouts)
    rows = [packs[0].loadouts[n] for n in numbers]
    kind.rows_of = [*rows, W.loadout(W.FISTS, rows[0][2]), W.loadout(W.FISTS, rows[1][2])]
    # The two places of the children, who do not fight, stand for every loadout: the world then numbers the Moves as the pack does.
    items = tuple(dict.fromkeys(i for row in packs[0].loadouts for i in row[0]))
    perks = tuple(dict.fromkeys(p for row in packs[0].loadouts for p in row[2]))
    kind.act_team = [*rows, *[(items, 10, perks, ())] * 2]
    require(list(PK.select(source, kind.act_team[2])[0]) == list(packs[0].chosen[0]), 'all loadouts together give other Moves than the pack')
    kind.act_loadouts, kind.act_frames = numbers, scenes
    world = kind(source, machines, [layouts(m.ptr) for m in machines], packs, turns, files, teams, hard, tactics=tactics[0])
    world.owned = int('PERK_BEGINNER' in W.warrior_perks(stages, (*where[:3], number), None))
    if tabular:
        world.give_tables(compiled)
    for p, data in zip(world.machines, tactics):
        p.put_brains(data)
    prepared = time.time() - started
    out = world.battle(name, rules, tactics[0]['cheat'], False)
    own = {n.decode() for n, d in ((d['name'], d) for d in source.moves) if n.decode() in world.selected}
    bare = {source.moves[k]['name'].decode() for k in PK.select(source, kind.rows_of[2])[0]} | {source.moves[k]['name'].decode() for k in PK.select(source, kind.rows_of[3])[0]}
    row = dict(out, where='/'.join(map(str, where)), player=player, level=level, weapons=[[x.decode() if isinstance(x, bytes) else x for x in w] for w in weapons],
               loadouts=list(numbers), tactic=tactics[0]['name'], armed_moves_played=sorted(own - bare), not_ported=left_out,
               bytes=dict(pack=len(packs[1].data), hits=len(files[4][0]), tables=len(merged) if merged else 0, models=[len(a) for a in world.assets[:2]],
                          block=max(size for _, size in world.machines[1].round_blocks.values())),
               sha256=dict(pack=sha256(packs[1].data), tables=sha256(merged) if merged else None), moves=len(packs[1].chosen[0]),
               losses=int(world.stats['losses']), returns=int(world.stats['returns']), hits=int(world.stats['hits']), frames=int(world.stats['round_frames']),
               original_arm_hit_counts=o.weapon_hits, seconds=[round(prepared), round(time.time() - started)], digest=world.digest.hexdigest())
    print(name, json.dumps({k: row[k] for k in ('frames', 'hits', 'losses', 'returns', 'armed_moves_played', 'bytes', 'seconds', 'digest')}), flush=True)
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('cases', nargs='*', default=list(CASES))
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--long', action='store_true')
    ap.add_argument('--act', action='store_true', help='cases like ZONE_1/BOSS_LYNX/2=WEAPON_SAI on the pack of the act')
    ap.add_argument('--scenes', default='480,1300', help='frames of both scenes of --act')
    ap.add_argument('--engine', help='folder of an engine with out/*.elf, for development')
    ap.add_argument('--report-name')
    ap.add_argument('--jobs', type=int, default=4, help='battles at the same time')
    args = ap.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    root = ROOT / (args.engine or 'engine')
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-fno-fast-math',
             '-I', str(root / 'include')]
    lib = temp_path(f'libsf2-fight-weapons-{os.getpid()}{suffix}.so')
    subprocess.run(flags + ['-shared', '-fPIC', *map(str, sorted((root / 'src').glob('*.c'))), '-lm', '-o', str(lib)], check=True)
    arm = (root / 'out' if args.engine else ROOT / os.environ.get('SF2_ARMV6K', 'build/recovery/armv6k')) / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    out = ROOT / 'build/recovery' / (args.report_name or f'fight-weapons{suffix}-validation.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.act:
        place, weapon = args.cases[0].split('=')
        where = place.split('/')
        where = (*where[:3], *map(int, where[3:]))
        rows = {args.cases[0]: run_act(args.cases[0], where, weapon, args.hard_float, lib, arm, scenes=tuple(map(int, args.scenes.split(','))))}
    elif len(args.cases) > 1:         # every battle has its own machine of the original: a process of its own, some of them at the same time
        def alone(name):
            part = ROOT / 'build/recovery/weapons' / f'{name}{suffix}.json'
            part.parent.mkdir(parents=True, exist_ok=True)
            command = [sys.executable, __file__, name, '--report-name', str(part)] + ['--hard-float'] * args.hard_float + ['--long'] * args.long + \
                (['--engine', args.engine] if args.engine else [])
            done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            print(done.stdout, end='', flush=True)
            require(done.returncode == 0, f'{name} failed')
            return json.loads(part.read_text())['battles']

        rows = {}
        with ThreadPoolExecutor(max(1, args.jobs)) as pool:
            for part in pool.map(alone, args.cases):
                rows.update(part)
    else:
        where, weapon = {**CASES, **CASES_7}[args.cases[0]]
        rows = {args.cases[0]: run_case(args.cases[0], where, weapon, args.hard_float, args.long, lib, arm)}
    lib.unlink()
    paths = ['engine/src/fight_session.c', 'engine/include/sf2/fight_weapon.h', 'engine/src/fight_cycle.c', 'engine/src/fight_round.c', 'engine/src/fight_hit_data.c',
             'engine/src/fight_tactic_table.c', 'tools/sf2_weapons.py', 'tools/sf2_fight_weapons_oracle.py', 'tools/sf2_battles.py', 'tools/sf2_fight_pack.py',
             'tools/sf2_fight_hits.py', 'tools/sf2_fight_tactic_tables.py', 'tools/verify-fight-weapons.py']
    report = dict(status='pass', step='fight-weapons', hard_float=args.hard_float, arm_elf_sha256=sha256(arm.read_bytes()), battles=rows,
                  frames=sum(r['frames'] for r in rows.values()), losses=sum(r['losses'] for r in rows.values()), returns=sum(r['returns'] for r in rows.values()),
                  result_sha256=sha256(''.join(r['digest'] for r in rows.values()).encode()), original_arm_boundaries={k: hex(v) for k, v in WEAPON_BOUNDARIES.items()},
                  implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths if (ROOT / p).is_file()},
                  limitations=['The byte Shock of a MacroNode is never written by the original but read once a weapon has fallen; both sides take 0',
                               'The records of the items in the ModelInfo are fixtures; their perks and enchantments are not given',
                               '0x4a414e54 (the equipment of the next round) is its result: the attributes the fight began with',
                               'Every pack of the game counts as downloaded: models and tables of tactics are taken from the packs of the zones too',
                               'Ranged weapons and magic are not ported', 'Everything verify-fight-battles.py leaves out'])
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, frames=report['frames'], losses=report['losses'], result_sha256=report['result_sha256'])))


if __name__ == '__main__':
    main()
