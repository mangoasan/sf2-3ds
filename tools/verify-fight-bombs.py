#!/usr/bin/env python3
"""The time bomb (PERK_ITEM_SPECIAL_TIME_BOMB_WEAPON of Lynx 6 and of the things) against the original ARM code (docs/FIGHT_TRIGGERS.md).

Both fighters hold weapons and own the Perk. A strike puts the mark CurseBomb and its icon; 120 frames later the modifier ends, event 15 of
the Moves starts the Trigger BombStart, whose CreatePlayer 0x4a49a410 makes the model Bomb; its strike raises PostHit with the Animation
Bomb, and the second Trigger of the Perk puts the damage 0.23 * DamageConverter there. Every frame is one whole 0x4a4165f4 with real Perk
objects (sf2_fight_triggers_oracle.py) and real children (sf2_fight_children_oracle.py) against one sf2_fight_session_frame on native C and
ARM11, with everything verify-fight-children.py and verify-fight-triggers.py compare.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import subprocess
import time

import sf2_fight_triggers as FT
from sf2_fight_children_oracle import CHILD_BOUNDARIES, OriginalFightChildren
from sf2_fight_triggers_oracle import TRIGGER_BOUNDARIES, OriginalFightTriggers
from sf2_fight_weapons_oracle import OriginalFightWeapons
from sf2_recovery import ROOT, sha256, temp_path


def module(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), ROOT / f'tools/{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


CH, TR = module('verify-fight-children'), module('verify-fight-triggers')
WV, W, P, PK, AV, BA, FH, TA, TT, B, T, V, require, LIVE = (CH.WV, CH.W, CH.P, CH.PK, CH.AV, CH.BA, CH.FH, CH.TA, CH.TT, CH.B, CH.T, CH.V, CH.require, CH.LIVE)
PERK = 'PERK_ITEM_SPECIAL_TIME_BOMB_WEAPON'
# Lynx 6 has ChanceFactor 2.69. Fixture: at level 1 the strikes are weak and the mark is rare; with this factor every armed hit that is let
# through leaves it. The original and the port read the same numbers.
VALUES = dict(Aspect='100000', ChanceFactor='1000')
WHERE, MINE = ('ZONE_1', 'BOSS_LYNX', '5'), 'WEAPON_KNIVES'      # Lynx 6 has a <Perk> rule the reader of the rules refuses
BONES, LIGHTNING = 'SkeletonMagic', 'LIGHTNING'                 # the items of BombStart


class OriginalFightBombs(OriginalFightTriggers, OriginalFightChildren):
    """Nothing of its own: Perks with Triggers on top of children on top of weapons."""
    attributes = OriginalFightWeapons.attributes                # both keep a container for every fighter, under one name


class BombMachine(CH.ChildMachine):
    given, block_bytes, perk_room = ((), ()), 0, 0
    enchanted = False

    def open(self, size=None):
        """enchanted: the pack knows nothing of the player's bomb; the application gives him the perk as a thing of his does (Assets::dress)."""
        rc, root = super().open(size)
        if self.enchanted and rc == 0 and size is None:
            v, m = self.vault, self.m
            loadouts, name, number = v.alloc(1 << 13), v.alloc(64), v.alloc(8)
            v.write(name, PERK.encode())
            v.write(loadouts, bytes(1 << 13))
            require(m.call('sf2_fight_pack_choose', 'ppuu', root, loadouts, 0, 1) == 0, 'the loadouts of the fight')
            for _ in range(2):                          # the second time it is there already
                require(m.call('sf2_fight_pack_choose_perk', 'ppupu', root, loadouts, 0, name, len(PERK)) == 0, 'the perk of the thing')
            require(m.call('sf2_fight_pack_choose_child', 'ppup', root, loadouts, 2 * W.BARE, number) == 0, 'the bomb of both')
            require(int.from_bytes(m.read(number, 4), 'little') == 2 * W.BARE, 'the number of the bomb')
        return rc, root

    for _name in ('put_tree', 'cstring', 'put_values', 'put_perks', 'give_perks', 'native_give', 'pointers', 'cstr', 'perk_state', 'attribute_values',
                  'variables', 'offset_of_queries'):
        locals()[_name] = TR.TriggerMachine.__dict__[_name]

    def give_specs(self, specs):
        v, ty = self.vault, self.ty
        rows = [ty['ChildSpec'](WV.HV.alloc(v, data), len(data), 0, WV.F.F.text(v, ty['Text'], LIGHTNING.encode()), loadout, fighter) for data, loadout, fighter in specs]
        self.specs, self.spec_rows = WV.HV.alloc(v, b''.join(map(bytes, rows))), rows

    def build_rounds(self, *args):
        super().build_rounds(*args)
        self.give_perks()


class BombWorld(CH.ChildWorld):
    given = (((PERK, 'set'),), ((PERK, 'set'),))
    perks_of, compare_perks = TR.TriggerWorld.perks_of, TR.TriggerWorld.compare_perks

    def make_machine(self, m, ty, pack):
        machine = BombMachine(m, ty, pack, self.assets[:2], self.turn_files[m.ptr], self.hit_files_of[m.ptr], self.hard)
        machine.give_specs(self.specs)
        machine.put_tree(self.perk_file)
        return machine

    def arm_minds(self, tactics):
        super().arm_minds(tactics)
        self.o.arm_triggers([[*(['PERK_BEGINNER'] if self.machines[0].owned[i] else []), *[p.decode() for p in self.rows_of[i][2] if p.decode() != PERK], *self.given[i]] for i in LIVE])
        for p in self.machines:
            p.given = self.given

    def frame(self, label, inputs=(), expect=None):
        super().frame(label, inputs, expect)
        if self.o.round_on:
            self.compare_perks(label)

    def strikes(self, who, every):
        """These fighters strike with their weapon again and again; the one who is too far walks."""
        def keys(f):
            if f == 0:
                self.walking.clear()
            out = []
            for n, i in enumerate(who):
                k = (f - 4 - 17 * n) % every
                if f < 4 + 17 * n:
                    continue
                apart = self.middle(i ^ 1) - self.middle(i)
                if abs(apart) > 105.0:
                    walk = (i, 3 if apart > 0 else 7)
                    if walk not in self.walking:
                        out += [(w, c, 0) for w, c in sorted(self.walking) if w == i]
                        self.walking = {row for row in self.walking if row[0] != i}
                        out.append((*walk, 1))
                        self.walking.add(walk)
                    if k == 8:
                        out.append((i, 13, 0))
                else:
                    if any(w == i for w, _ in self.walking):
                        out += [(w, c, 0) for w, c in sorted(self.walking) if w == i]
                        self.walking = {row for row in self.walking if row[0] != i}
                    if k == 0:
                        out.append((i, 13, 1))
                    elif k == 8:
                        out.append((i, 13, 0))
            return out
        return keys

    def run(self, rules, only=None):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.timeline, self.touched, self.facings, self.kinds, self.flown = {}, AV.Counter(), AV.Counter(), AV.Counter(), AV.Counter()
        self.fight_frames, self.fights, self.watch_births, self.step, self.team_index, self.walking = 0, {}, {}, 0, 0, set()
        self.o.input = self.key
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        self.own((0, 0))
        self.teach((0, 1))
        self.location = dict(ring=rules['ring'], starts=rules['starts'], rounds=rules['rounds'], seconds=rules['seconds'], recovery=rules['recovery'])
        middle = sum(rules['ring']) / 2
        near = ((middle - 48.0, -94.0, 0.0), (middle + 48.0, -94.0, 0.0))
        self.brains = ((0, 0), (0, 0))
        self.scene('bomb: the opponent strikes', 760, self.strikes((1,), 48), near)
        self.scene('bomb: both strike', 820, self.strikes((0, 1), 46), near)
        self.scene('bomb: the last one', 900, self.strikes((0,), 48), near, health=(1.0, 0.2))     # the bomb takes what is left, the next round begins
        fired = {k: v for k, v in self.o.fired.items() if k[0] == (PERK, 'set')}
        triggers = FT.definitions((PERK,)).find('Perk').findall('Trigger')
        if self.only:                       # one scene of several processes: what fired is printed, all of them together must have every Trigger
            return {f'Trigger {n}, {"opponent" if side else "player"}': v for (_, n, side), v in sorted(fired.items())}
        for n in (n for n, t in enumerate(triggers) if t.find('Events/PostHit') is not None):       # the mark and the damage; the third one clears at the end of a round
            for side in LIVE:
                require(fired.get(((PERK, 'set'), n, side)), f'Trigger {n} of {side} was never executed: {fired}')
        require(self.stats['child_touches'] > 3 and self.flown['Bomb'] > 3, f'{self.stats["child_touches"]} hits of a bomb: {dict(self.flown)}')
        return {f'Trigger {n}, {"opponent" if side else "player"}': v for (_, n, side), v in sorted(fired.items())}


def run(hard, lib, arm, enchanted=False):
    started = time.time()
    mine, theirs = W.worn([*W.PLAYER_ITEMS, MINE]), {k: v for k, v in B.items(WHERE).items() if k != 'Ranged'}
    own = (PERK.encode(),)
    weapons, rows = W.battle_loadouts(mine, theirs, own, (*PK.OPPONENT_PERKS, *own))
    OriginalFightBombs.held = weapons
    bolt, bones = W.catalogue()[LIGHTNING], W.catalogue()[BONES]
    record = lambda item, kind: (kind, item.get('SubType').encode(), item.get('Name').encode(), item.get('Model').encode())
    OriginalFightBombs.missiles = ((record(bones, b'Skeleton'), record(bolt, b'Weapon')),) * 2
    kids = [W.child_loadout(bolt, BONES)]
    V.SCENE_FILES = (tuple(map(str, W.models(mine))), tuple(map(str, W.models(theirs))), *V.SCENE_FILES[2:])
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20)] + ([T.ArmMachine(arm)] if arm else [])
    if arm:
        AV.give_reals(machines, hard)
        WV.patient(machines[1])
    with BA.fighting(WHERE[:3]):
        source = PK.load_world(OriginalFightBombs)
        o = source.o
        settings = o.load_hit_settings()
        rules = P.read_rules(o)
        source.delays = o.load_settings()
        o.load_tactics()
        o.load_perks(['PERK_BEGINNER', *[p.decode() for p in PK.OPPONENT_PERKS], PERK], {(PERK, 'set'): VALUES})
        BombMachine.enchanted = enchanted
        given = [(r[0], r[1], *[tuple(p for p in names if k ^ n % 2 or p != own[0]) for k, names in enumerate(r[2:])]) for n, r in enumerate(rows)] if enchanted else rows
        packs = [PK.Pack(source, given[0], m.ptr, more=(*given[1:], *kids), unarmed=W.BARE) for m in machines]
        kept = TA.warrior                   # nobody has a brain in these scenes: a Tactic without tables stands in the files
        TA.warrior = lambda: ('Beginner', 0)
        try:
            tactics = [TA.read_tactics(source, p) for p in packs]
        finally:
            TA.warrior = kept
        tabular = o.read_tactic(tactics[0]['name'])['type'] == CH.TABULAR_TYPE
        names, numbers = W.tables_of(weapons, rows)
        compiled = [TT.compile_tables(source, p, tactics[0]['name'], names, numbers) for p in packs] if tabular else []
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    team = B.team(WHERE, FH.starting_attributes())
    # Fixture: level-match the player to the Lynx bodyguard so strikes deal normal damage (neither instant-killing before the 120-frame bomb nor ~1e-7 blocked).
    team = [(1, team[1][1], []), team[1]]
    files = {p.ptr: [FH.compile_hits(source, p, settings, team, [w[1] for w in weapons])] for p in packs}
    kind = type('World', (BombWorld, WV.WeaponWorld if tabular else WV.RandomWeaponWorld), {})
    every = tuple(dict.fromkeys(i for row in (*rows, *kids) for i in row[0]))
    kind.rows_of = rows
    kind.act_team = [*rows[:2], *[(every, 10, (*PK.OPPONENT_PERKS, *own), ())] * 2]
    kind.perk_file = FT.D.pack('TREE', FT.D.TREE_VERSION, FT.D.tree(FT.definitions((PERK,))))
    TR.SETS[PERK] = VALUES
    model = CH.compile_model_scene(W.child_models(bolt, BONES))
    kind.specs = [(model, len(rows), i) for i in LIVE]
    world = kind(source, machines, [TR.perk_layouts(CH.layouts(m.ptr, tabular), m.ptr) for m in machines], packs, turns, files, [team], hard, tactics=tactics[0])
    o.add_files([p.name for p in W.child_models(bolt, BONES)])
    if tabular:
        world.give_tables(compiled)
    for p, data in zip(world.machines, tactics):
        p.put_brains(data)
    o.fired.clear()
    prepared = time.time() - started
    fired = world.run(rules)
    st = world.stats
    return dict(where='/'.join(map(str, WHERE)), weapons=[w[0].decode() for w in weapons], perk={PERK: VALUES}, triggers=fired, fights=world.fights, flown=dict(sorted(world.flown.items())),
                frames=int(st['round_frames']), hits=int(st['hits']), **{k: int(st[k]) for k in ('children', 'children_gone', 'child_frames', 'most_children', 'child_touches', 'icons', 'frames_with_modifiers')},
                bytes=dict(pack=len(packs[-1].data), perks=world.machines[-1].block_bytes, children=world.machines[-1].child_bytes), moves=len(packs[-1].chosen[0]),
                original_arm_hit_counts=dict(o.child_hits, **{f'perk_{k}': v for k, v in o.trigger_hits.items()}), seconds=[round(prepared), round(time.time() - started)], digest=world.digest.hexdigest())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--native', action='store_true', help='without the ARM11 build, for development; no report')
    ap.add_argument('--enchanted', action='store_true', help='the player has the perk from a thing: sf2_fight_pack_choose_perk instead of a loadout of the file')
    ap.add_argument('--only', help='one scene by the end of its name, for a search; no report')
    args = ap.parse_args()
    BombWorld.only, suffix = args.only, '-hardfp' if args.hard_float else ''
    suffix += '-enchanted' if args.enchanted else ''
    lib = temp_path(f'libsf2-fight-bombs-{os.getpid()}{suffix}.so')
    TR.compile_native(ROOT / 'engine', lib)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    row = run(args.hard_float, lib, None if args.native else arm, args.enchanted)
    lib.unlink()
    print(json.dumps({k: v for k, v in row.items() if k not in ('fights', 'original_arm_hit_counts')}), flush=True)
    if args.native or args.only:                                # scenes may run side by side, each in its own process
        return
    paths = ['engine/src/fight_child.c', 'engine/src/fight_triggers.c', 'engine/src/move_manager_update.c', 'engine/src/fight_cycle.c', 'engine/src/fight_hit.c', 'engine/include/sf2/move_sound.h',
             'tools/sf2_fight_children_oracle.py', 'tools/sf2_fight_triggers_oracle.py', 'tools/verify-fight-children.py', 'tools/verify-fight-triggers.py', 'tools/verify-fight-bombs.py']
    report = dict(status='pass', step='fight-bombs', hard_float=args.hard_float, arm_elf_sha256=sha256(arm.read_bytes()), battle=row, frames=row['frames'], result_sha256=row['digest'],
                  original_arm_boundaries={k: hex(v) for k, v in {**CHILD_BOUNDARIES, **TRIGGER_BOUNDARIES}.items()}, implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
                  limitations=['What verify-fight-children.py and verify-fight-triggers.py leave out', 'The picture effect_time_bomb and the sound magic_bomb_end are not executed'])
    out = ROOT / f'build/recovery/fight-bombs{suffix}-validation.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, frames=report['frames'], result_sha256=report['result_sha256'])))


if __name__ == '__main__':
    main()
