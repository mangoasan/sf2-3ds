#!/usr/bin/env python3
"""Fights of every battle the application offers (sf2_battles.BATTLES) against the original ARM code.

Every battle has its own opponent: the models of its items, the attributes and AttributesAlign the original builds
for it (sf2_battles.py), the DamageFactor of its Rules, its Tactic with the BeginnerCheat, PERK_BEGINNER if it has it, its
ring, its places and its rounds. The fights run as in verify-fight-perks.py, frame by frame and bit by bit; an opponent with
the Tactic Standard as in verify-fight-tactic-table.py, with the tables of the original loaders.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import subprocess

import sf2_battles as B
import sf2_fight_battles_assets as BA
import sf2_fight_tactic_tables as TT
from sf2_fight_ai_oracle import TABULAR_TYPE
from sf2_model_assets import compile_model_scene
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_tactic_table', ROOT / 'tools/verify-fight-tactic-table.py')
TV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TV)
P = TV.P
AV, HV, PK, FH, TA, T, V, F, require, LIVE = P.AV, P.HV, P.PK, P.FH, P.TA, P.T, P.V, P.F, P.require, P.LIVE


class Battle:
    location, owned, short = {}, 1, 800

    def live_round(self, **rules):
        return super().live_round(**dict(self.location, **rules))

    def battle(self, name, rules, cheat, long):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.timeline, self.touched, self.facings = {}, AV.Counter(), AV.Counter()
        self.fight_frames, self.fights = 0, {}
        self.o.input = self.key
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        self.own((0, self.owned))
        self.teach((PK.PLAYER, PK.OPPONENT))
        self.step = 0
        self.brains = ((0, 0), (1, cheat))
        self.location = dict(ring=rules['ring'], starts=rules['starts'], rounds=rules['rounds'], seconds=rules['seconds'], recovery=rules['recovery'])
        # From the places of the location, then close together with little health until a round is won.
        self.fight(f'{name}: steps and kicks', 900 if long else 700, self.advance(0))
        middle = (rules['ring'][0] + rules['ring'][1]) / 2
        near = ((middle - 65.0, -94.0, 0.0), (middle + 65.0, -94.0, 0.0))
        self.fight(f'{name}: random keys', 1100 if long else self.short, self.random_keys((0,)), starts=near, health=(0.5, 0.35))
        hits = sum(v for k, v in self.stats.items() if k == 'hits') if 'hits' in self.stats else None
        return dict(fights=self.fights, played=dict(sorted(self.selected.items())), hits=hits)

    def advance(self, player):
        """Towards the opponent, then kicks and punches in turn."""
        def keys(f):
            apart = self.middle(player ^ 1) - self.middle(player)
            code, back = (3, 7) if apart > 0 else (7, 3)
            k = f % 34
            if abs(apart) > 150.0:
                return [(player, code, 1)] if k == 0 else [(player, code, 0)] if k == 9 else []
            button = P.KICK if (f // 34) % 2 else P.PUNCH
            return [(player, button, 1)] if k == 12 else [(player, button, 0)] if k == 16 else [(player, code, 0)] if k == 10 else []
        return keys


class RandomBattle(Battle, P.PerkWorld):
    pass


class TabularBattle(Battle, TV.TableWorld):
    short = 1600                            # the Standard waits longer between its decisions

    def battle(self, *args):
        self.kinds = AV.Counter()
        return dict(super().battle(*args), decisions=dict(sorted(self.kinds.items())))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--application', action='store_true', help='hardfp code and files of the built fighter, shorter fights')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    args.hard_float |= args.application
    suffix = '-application' if args.application else '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-fno-fast-math',
             '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-fight-battles' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    if args.application:
        arm = ROOT / 'build/fighter-preview/sf2-fighter-preview.elf'
    built = ROOT / 'build/fighter-preview/assets-manifest.json'
    manifest = json.loads(built.read_text()) if built.exists() else {}
    rows, equal, digest, frames, stats = {}, True, [], 0, AV.Counter()
    for name, where in B.BATTLES.items():
        machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]
        AV.give_reals(machines, args.hard_float)
        if args.application:
            P.give_reent(machines[1])
        V.SCENE_FILES = (V.SCENE_FILES[0], tuple(B.models(where)), *V.SCENE_FILES[2:])
        with BA.fighting(where):
            tabular = TA.warrior()[0] != 'Beginner'
            source = PK.load_world(TV.OriginalFightTables if tabular else P.OriginalFightPerks)
            o = source.o
            settings = o.load_hit_settings()
            rules = P.read_rules(o)
            source.delays = o.load_settings()
            o.load_tactics()
            o.load_perks(['PERK_BEGINNER'])
            packs = [PK.Pack(source, PK.LOADOUTS[0], m.ptr, more=PK.LOADOUTS[1:]) for m in machines]
            tactics = [TA.read_tactics(source, p) for p in packs]
            require((o.read_tactic(tactics[0]['name'])['type'] == TABULAR_TYPE) == tabular, f'{name}: the Type of its Tactic')
            compiled = [TT.compile_tables(source, p, tactics[0]['name']) for p in packs] if tabular else []
        turns = {p.ptr: PK.directions(source, p) for p in packs}
        teams = [B.team(where, FH.starting_attributes())]
        files = {p.ptr: [FH.compile_hits(source, p, settings, team) for team in teams] for p in packs}
        mine = manifest.get('battles', {}).get(name, {})
        same = [mine.get(k, {}).get('sha256') for k in ('hits', 'model')] + [manifest.get(k, {}).get('sha256') for k in ('pack', 'turns')] == [
            sha256(files[4][0]), sha256(compile_model_scene([BA.MODELS / f for f in V.SCENE_FILES[1]])),
            sha256(packs[1].data), sha256(turns[4])] and mine.get('rules') == json.loads(json.dumps(rules)) and \
            mine.get('tables', {}).get('sha256') == (sha256(compiled[1][0]) if tabular else None) and mine.get('tactic') == json.loads(json.dumps(tactics[1]))
        equal &= same
        require(not args.application or same, f'{name}: the built application holds other files')
        kind, layouts = (TabularBattle, TV.layouts) if tabular else (RandomBattle, AV.layouts)
        world = kind(source, machines, [layouts(m.ptr) for m in machines], packs, turns, files, teams, args.hard_float, tactics=tactics[0])
        world.owned = int(bool(B.perks(where)))
        if tabular:
            world.give_tables(compiled)
        for p, data in zip(world.machines, tactics):
            p.put_brains(data)
        rows[name] = dict(world.battle(name, rules, tactics[0]['cheat'], not args.application), where='/'.join(where), models=V.SCENE_FILES[1],
                          tactic=tactics[0]['name'], perks=B.perks(where),
                          attributes=[[[k.decode(), v] for k, v in a] for _, a, _ in teams[0]], align=teams[0][1][2], hits_sha256=sha256(files[4][0]),
                          ring=rules['ring'], starts=rules['starts'], location=rules['location'], statistics={k: int(v) for k, v in sorted(world.stats.items())})
        digest.append(world.digest.hexdigest())
        frames += world.stats['round_frames']
        print(name, {k: v['frames'] if 'frames' in v else v for k, v in rows[name]['fights'].items()}, digest[-1], flush=True)
    paths = [path.format(name) for name in ('fight_session', 'fight_perks', 'fight_hit', 'fight_hit_data', 'fight_ai', 'fight_round', 'fight_cycle')
             for path in ('engine/src/{}.c', 'engine/include/sf2/{}.h')]
    paths += ['tools/sf2_battles.py', 'tools/sf2_fight_battles_assets.py', 'tools/verify-fight-battles.py', 'tools/verify-fight-perks.py', 'tools/sf2_fight_hits.py', 'tools/sf2_fight_rules.py',
              'tools/verify-fight-tactic-table.py', 'tools/sf2_fight_tactic_table_oracle.py', 'tools/sf2_fight_tactic_tables.py', 'engine/src/fight_tactic_table.c']
    report = dict(status='pass', step='fight-battles', hard_float=args.hard_float, application_elf=args.application, arm_elf_sha256=sha256(arm.read_bytes()),
                  files_equal_built_application=equal, battles=rows, frames=int(frames), result_sha256=sha256(''.join(digest).encode()),
                  implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
                  original_arm_boundaries=dict(warrior='0x4a267410', totals='0x4a6d559c', items='0x4a258770', rule='0x4a4ad378'),
                  limitations=['The chain of Templates is walked here as 0x4a5977a4 does it; its other work (Random, Group, ReplaceTemplate) is not needed by these Warriors',
                               'AlignTargetAttributes is a fixture in the vector 0x4a90cee4, filled from internalSettings.xml',
                               'The DamageFactor of the Rules is added as 0x4a4ad378 does it, read from its code',
                               'The player has the attributes of level 1 without items', 'Everything the AI and perk verifiers leave out'])
    out = ROOT / 'build/recovery' / (args.report_name or ('fight-battles' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, frames=report['frames'], equal=equal, result_sha256=report['result_sha256'])))


if __name__ == '__main__':
    main()
