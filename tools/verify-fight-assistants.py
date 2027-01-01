#!/usr/bin/env python3
"""The players the Shogun makes against the original ARM code, as tools/verify-fight-teleport.py compares the teleportation of the Widow:
the four warriors of PERK_ASSISTANTS and the second blade of his katana (ShogunSuperSlash, ShogunDoubleSlash).

One run for each of them (--only NAME runs one, several may run side by side). Both fighters hold WEAPON_SHOGUN_KATANA and own the Perk. The
opponent calls the warrior with the keys of its Move again and again, the player strikes; then both do. Every frame is one whole 0x4a4165f4 with
CreatePlayer 0x4a49a410 against one sf2_fight_session_frame on native C and ARM11: a child of four things, its Moves, its hits and its end. Only
Moves of its own are played by a warrior (sf2_packs.clips_file loads the animations of no others). Fixtures: nobody has a brain; Frames and
InitialFrames of the Perk are 60, so that a short scene has more than one; the bodies are those of the player and of the Shogun, the attributes
those of ZONE_1|Tournament|1. The pictures and sounds of the Moves are not executed.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import time

from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('verify_fight_bombs', ROOT / 'tools/verify-fight-bombs.py')
VB = importlib.util.module_from_spec(spec)
spec.loader.exec_module(VB)
CH, TR, WV, W, P, PK, AV, BA, FH, TA, TT, B, T, V, require, LIVE, FT = (VB.CH, VB.TR, VB.WV, VB.W, VB.P, VB.PK, VB.AV, VB.BA, VB.FH, VB.TA, VB.TT, VB.B, VB.T, VB.V, VB.require, VB.LIVE, VB.FT)
PERK, KATANA, SUPER, PUNCH = 'PERK_ASSISTANTS', 'WEAPON_SHOGUN_KATANA', 18, 13
FORWARD, DOWN_BACK, BACK, UP_BACK = 3, 6, 7, 8
VALUES = dict(Frames='60', InitialFrames='60')
WHERE, RULES = ('ZONE_6', 'BOSS_SAMURAI', '6', 2), ('ZONE_1', 'Tournament', '1')
# name -> (the number of its kit in sf2_weapons, the held direction, the key, the Move that makes it, the Moves of the child, frames from one call to the next)
KITS = W.made_by([PERK])
BLADE = W.made_by((), 'ShogunKatana')[0]
CASES = {'katana': (KITS[0], DOWN_BACK, SUPER, 'AssistantLongKatanaPlayer', ('AssistantLongKatanaStart', 'AssistantLongKatanaEnd', 'AssistantLeave')),
         'naginata': (KITS[1], FORWARD, SUPER, 'AssistantBigNaginataPlayer', ('AssistantBigNaginataStart', 'AssistantLeave')),
         'yari': (KITS[2], BACK, SUPER, 'AssistantBigMagariYariPlayer', ('AssistantBigMagariYariStart', 'AssistantLeave')),
         'glaive': (KITS[3], UP_BACK, SUPER, 'AssistantUniqGlaivePlayer', ('AssistantUniqGlaiveStart', 'AssistantUniqGlaiveEnd', 'AssistantLeave')),
         'blade-super': (BLADE, FORWARD, PUNCH, 'ShogunSuperSlash', ('ShogunWakidzashi',)),
         'blade-double': (BLADE, None, PUNCH, 'ShogunDoubleSlash', ('ShogunWakidzashiDoubleSlash',))}
# Of act 7: what the weapons make by the same keys (Punch, Punch with Forward held), and the mine of a boss. They run only by their name.
def shot(sub, *mine):
    return (W.MAKING_WEAPONS[sub][0], FORWARD, PUNCH, sub + 'SuperSlash', mine)


CASES_7 = {'blade-tonfa': shot('TonfaGuns', 'TonfaShotLowStart', 'TonfaShotLowMiddle', 'TonfaShotLowWall', 'TonfaShotLowPlayerHit'),
           'blade-rifle': shot('Rifle', 'RifleShotStart', 'RifleShotMiddle', 'TonfaShotLowWall', 'TonfaShotLowPlayerHit'),
           'blade-glaivebow': shot('Glaivebow', 'GlaivebowArrowStart', 'GlaivebowArrowMiddle', 'GlaivebowArrowWall', 'GlaivebowStartStanceArrow-Left', 'GlaivebowStartStanceArrow-Right'),
           'blade-fists': shot('PowerFists', 'PowerFistsStart'), 'blade-batons': shot('FireBatons', 'FireBatonsSuperSlashFlame'),
           'blade-mine': (W.made_by(['PERK_MINE'])[0], None, SUPER, 'MinePlayerBot', ('MineStartBot', 'MineIdleBot')),
           # the magic of the Titan with the Perk it carries: the hit lifts the enemy, the end of its flag starts MindThrowPlayer2
           'blade-mind': ((CH.W.BONES['Magic'], 'MAGIC_MIND_THROW'), None, CH.MAGIC, 'MindThrowPlayer', ('MindThrowStart', 'MindThrowMiddle', 'MindThrowWall'))}
CASES_7['blade-power'] = CASES_7['blade-mind']                  # the same fights with two Perks more: a strike gives the magic back, a charge gives a stronger strike
MORE = {'PERK_FULL_POWER': dict(Chance='1', Animation='Unarmed', Frames='240'), 'PERK_MARTIAL_SPIRIT': dict(Chance='1', MagicDamageRecharge='130000', Animation='Unarmed', Frames='240')}
WEAPONS_7 = {'blade-tonfa': 'WEAPON_TONFA_GUNS', 'blade-rifle': 'WEAPON_RIFLE', 'blade-glaivebow': 'WEAPON_GLAIVEBOW', 'blade-fists': 'WEAPON_POWER_FISTS', 'blade-batons': 'WEAPON_FIRE_BATONS'}
BY_DEFAULT = tuple(CASES)
CASES.update(CASES_7)


class AssistantWorld(VB.BombWorld):
    given = (((PERK, 'set'),), ((PERK, 'set'),))
    case = one = None

    def arm_minds(self, tactics):
        super(VB.BombWorld, self).arm_minds(tactics)
        self.o.arm_triggers([[*(['PERK_BEGINNER'] if self.machines[0].owned[i] else []), *[p.decode() for p in self.rows_of[i][2] if p.decode() != PERK], *self.given[i]] for i in LIVE])
        for p in self.machines:
            p.given = self.given

    def child_frame(self, label, inputs=(), expect=None):
        """A blade that is struck out of the hand keeps the spent Attack of the Move it broke off, as a fighter in a fall; a warrior keeps the one
        of his first Move through all that follow. An interval belongs to one Move, so the rows of all of them can stand together."""
        for c in self.o.fight_children() if self.o.round_on else ():
            move = self.o.read32(self.o.obj(c) + 0x2020)
            if move:
                self.before_rows[c] = {**self.before_rows[c], **{p: k for k, p in enumerate(self.moves[self.index_of[move]]['interval_pointers'])}}
        super().child_frame(label, inputs, expect)

    def attack_rows(self, i):
        return {**self.before_rows[i], **super().attack_rows(i)}

    def calls(self, who, every):
        """These fighters press the keys of the Move, twice for a blow that follows another one; the others come and strike."""
        _, held, key, _, _ = CASES[self.case]
        strike = self.strikes(tuple(i for i in LIVE if i not in who), 46)

        def keys(f):
            out = list(strike(f))
            for n, i in enumerate(who):
                k = f - 12 - 90 * n
                if k < 0:
                    continue
                k %= every
                turned = held if held is None or self.middle(i ^ 1) > self.middle(i) else {FORWARD: BACK, BACK: FORWARD, DOWN_BACK: 4, UP_BACK: 2}[held]
                if key in (SUPER, CH.MAGIC) and held is None:
                    out += [(i, key, int(k == 0))] if k in (0, 6) else []
                elif key == SUPER:
                    out += [(i, turned, int(k == 0))] if k in (0, 12) else [(i, key, int(k == 4))] if k in (4, 10) else []
                    self.turned = turned
                else:
                    out += self.blows(i, k, turned)
            return out
        return keys

    def blows(self, i, k, turned):
        if turned is not None:          # KatanaHeavySlash wants the direction held at its blow, ShogunSuperSlash a second blow in the first frames of it
            return [(i, c, down) for c, down in {0: [(turned, 1)], 4: [(PUNCH, 1)], 9: [(PUNCH, 0)], 14: [(PUNCH, 1)], 18: [(PUNCH, 0)], 46: [(turned, 0)]}.get(k, ())]
        presses = {0: [(PUNCH, 1)], 5: [(PUNCH, 0)]}
        for at in (14, 22, 30, 38):
            presses[at], presses[at + 4] = [(PUNCH, 1)], [(PUNCH, 0)]
        return [(i, c, down) for c, down in presses.get(k, ())]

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
        left, right = rules['ring']
        at = lambda a, b: ((a, -94.0, 0.0), (b, -94.0, 0.0))
        middle = (left + right) / 2
        self.brains = ((0, 0), (0, 0))
        blade = self.case.startswith('blade')
        every = 130
        gap = float(os.environ.get('SF2_GAP', '350' if self.case == 'blade-batons' else '100'))     # half of the way between the fighters of the first scene: the flame begins 690 before the striker
        scenes = [(f'{self.case}: the opponent', 560, self.calls((1,), every), at(middle - gap, middle + gap), {}),
                  (f'{self.case}: both', 640, self.calls((0, 1), 180), at(middle - 130.0, middle + 130.0), {}),
                  (f'{self.case}: at the wall', 420, self.calls((1,), every), at(right - 400.0, right - 170.0), {}),
                  (f'{self.case}: the last one', 620, self.calls((0,), every), at(middle - 100.0, middle + 100.0), dict(health=(1.0, 0.06)))]
        if self.case == 'blade-power':                          # one after the other throws the magic, then both strike, mostly with the elbow
            throw, strike = self.calls((0, 1), 10000), self.strikes(LIVE, 46)
            scenes = [(f'{self.case}: magic, then strikes', 1800, lambda f: throw(f) if f < 230 else strike(f - 230), at(middle - 60.0, middle + 60.0), dict(health=(30.0, 30.0)))]      # one MindThrow takes a whole health
        for name, frames, keys, starts, more in scenes if self.one is None else [scenes[self.one]]:
            self.scene(name, frames, keys, starts, **more)
        _, _, _, start, mine = CASES[self.case]
        played = {n: self.selected.get(n, 0) for n in (start, *mine)}
        print(self.case, played, dict(self.flown), 'hits of children', self.stats['child_touches'], 'born', self.stats['children'], 'gone', self.stats['children_gone'], 'most', self.stats['most_children'], flush=True)
        self.seen = dict(children=int(self.stats['children']), touches=int(self.stats['child_touches']), flown=dict(self.flown))
        require((self.seen['children'] or self.one is not None) and set(self.flown) <= set(mine) | {'ShogunSuperSlashHit', 'ShogunDoubleSlashHit'}, f'a child played {dict(self.flown)}')
        if self.one is None:
            enough(self.case, [self.seen])
        side = lambda k: f'Trigger {k[1]}, {"opponent" if k[2] else "player"}'
        fired = sorted(self.o.fired.items(), key=str)
        return {**{side(k): v for k, v in fired if k[0] in (PERK, (PERK, 'set'))}, **{f'{k[0][0]}, {side(k)}': v for k, v in fired if k[0][0] in MORE}}


def enough(case, seen):
    """What the four fights of a player must have shown together: a scene alone may well end without a hit of the warrior."""
    born, hits, flown = sum(s['children'] for s in seen), sum(s['touches'] for s in seen), {n for s in seen for n in s['flown']}
    require(born > (1 if case in ('blade-batons', 'blade-power') else 2 if case in CASES_7 else 3) and hits, f'{case}: {born} children, {hits} hits')
    require(case.startswith('blade') or CASES[case][4][-1] in flown, f'{case}: the children played {sorted(flown)}')
    return born, hits


def add_up(case, suffix, arm):
    """The four reports of --scene, all of this ELF, into the report of the player."""
    parts = [json.loads((ROOT / f'build/recovery/fight-assistants-{case}-{n}{suffix}-validation.json').read_text()) for n in range(4)]
    mark = sha256(arm.read_bytes())
    require(all(p['status'] == 'pass' and p['arm_elf_sha256'] == mark for p in parts), f'{case}: a scene of another ELF')
    born, hits = enough(case, [p['battle']['seen'] for p in parts])
    digest = sha256(''.join(p['result_sha256'] for p in parts).encode())
    row = dict(status='pass', step=f'fight-assistants-{case}', arm_elf_sha256=mark, children=born, touches=hits, frames=sum(p['frames'] for p in parts), scenes=[p['result_sha256'] for p in parts], result_sha256=digest)
    out = ROOT / f'build/recovery/fight-assistants-{case}{suffix}-validation.json'
    out.write_text(json.dumps(row, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, frames=row['frames'], children=born, hits=hits, result_sha256=digest)), flush=True)


def run(case, hard, lib, arm):
    started = time.time()
    global PERK
    more = MORE if case == 'blade-power' else {}
    if case == 'blade-mine':
        PERK = 'PERK_MINE'
        VALUES.clear()
        VALUES.update(Frames='60')
        AssistantWorld.given = (((PERK, 'set'),), ((PERK, 'set'),))
    if case in ('blade-mind', 'blade-power'):
        PERK = 'MindThrow'
        VALUES.clear()
        VALUES.update(Frames='60')                             # it has no values of its own; nothing reads this one
        AssistantWorld.given = (((PERK, 'set'), *((n, 'set') for n in more)),) * 2
        if more:
            VB.OriginalFightBombs.bare_magic = b'MAGIC_MIND_THROW'
    own = (PERK.encode(),)
    mine, theirs = W.worn([*W.PLAYER_ITEMS, WEAPONS_7.get(case, KATANA)]), {k: v for k, v in B.items(WHERE).items() if k not in ('Ranged', 'Magic')}
    if case in WEAPONS_7:                                        # both hold it, as the Shogun and the player the katana
        theirs['Weapon'] = W.catalogue()[WEAPONS_7[case]]
    weapons, rows = W.battle_loadouts(mine, theirs, own, (*PK.OPPONENT_PERKS, *own))
    VB.PERK = PERK
    VB.OriginalFightBombs.held = weapons
    bones, name, *clothes = CASES[case][0]
    AssistantWorld.case, what = case, W.catalogue()[name]
    record = lambda item: ((item.get('Type') if item.get('Type') in ('Skeleton', 'Armor', 'Helm') else 'Weapon').encode(), (item.get('SubType') or '').encode(), item.get('Name').encode(), (item.get('Model') or '').encode())
    VB.OriginalFightBombs.missiles = (tuple(record(W.catalogue()[n]) for n in dict.fromkeys((bones, name, *clothes))),) * 2
    if case in ('blade-mind', 'blade-power'):                     # the child copies the magic of its parent: the item stands in both loadouts
        rows = [W.with_ranged(row, what) for row in rows]
        name = 'Magic'
    VB.LIGHTNING = name                                         # Sf2FightChildSpec.item
    kids = [W.child_loadout(what, bones)]
    V.SCENE_FILES = (tuple(map(str, W.models(mine))), tuple(map(str, W.models(theirs))), *V.SCENE_FILES[2:])
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20)] + ([T.ArmMachine(arm)] if arm else [])
    if arm:
        AV.give_reals(machines, hard)
        WV.patient(machines[1])
    with BA.fighting(RULES):
        source = PK.load_world(VB.OriginalFightBombs)
        o = source.o
        settings = o.load_hit_settings()
        rules = P.read_rules(o)
        source.delays = o.load_settings()
        o.load_tactics()
        o.load_perks(['PERK_BEGINNER', *[p.decode() for p in PK.OPPONENT_PERKS], PERK, *more], {(n, 'set'): v for n, v in ((PERK, VALUES), *more.items())})
        packs = [PK.Pack(source, rows[0], m.ptr, more=(*rows[1:], *kids), unarmed=W.BARE) for m in machines]
        kept, TA.warrior = TA.warrior, lambda: ('Beginner', 0)
        try:
            tactics = [TA.read_tactics(source, p) for p in packs]
        finally:
            TA.warrior = kept
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    team = B.team(RULES, FH.starting_attributes())
    files = {p.ptr: [FH.compile_hits(source, p, settings, team, [w[1] for w in weapons])] for p in packs}
    kind = type('World', (AssistantWorld, WV.RandomWeaponWorld), {})
    every = tuple(dict.fromkeys(i for row in (*rows, *kids) for i in row[0]))
    kind.rows_of = rows
    kind.act_team = [*rows[:2], *[(every, 10, (*PK.OPPONENT_PERKS, *own), ())] * 2]
    kind.perk_file = FT.D.pack('TREE', FT.D.TREE_VERSION, FT.D.tree(FT.definitions((PERK, *more))))
    TR.SETS.update({PERK: VALUES, **more})
    model = CH.compile_model_scene(W.child_models(what, bones, *clothes))
    kind.specs = [(model, len(rows), i) for i in LIVE]
    world = kind(source, machines, [TR.perk_layouts(CH.layouts(m.ptr, False), m.ptr) for m in machines], packs, turns, files, [team], hard, tactics=tactics[0])
    o.add_files([p.name for p in W.child_models(what, bones, *clothes)])
    for p, data in zip(world.machines, tactics):
        p.put_brains(data)
    o.fired.clear()
    fired = world.run(rules)
    st = world.stats
    return dict(where='/'.join(map(str, WHERE)), weapons=[w[0].decode() for w in weapons], triggers=fired, case=case, seen=world.seen, fights=world.fights, frames=int(st['round_frames']), hits=int(st['hits']),
                frames_with_modifiers=int(st['frames_with_modifiers']), seconds=round(time.time() - started), digest=world.digest.hexdigest())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--native', action='store_true', help='without the ARM11 build, for development; no report')
    ap.add_argument('--only', choices=CASES, help='one of the players; they may run side by side; a report of its own')
    ap.add_argument('--scene', type=int, choices=range(4), help='one of the four fights of a player alone, side by side with the others; a report of its own')
    ap.add_argument('--sum', action='store_true', help='add up the reports of the four scenes; runs nothing')
    args = ap.parse_args()
    AssistantWorld.one = args.scene
    suffix = '-hardfp' if args.hard_float else ''
    part = '' if args.scene is None else f'-{args.scene}'
    if args.sum:
        for case in [args.only] if args.only else BY_DEFAULT:
            add_up(case, suffix, (ROOT / os.environ.get('SF2_ARMV6K', 'build/recovery/armv6k')) / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf'))
        return
    lib = temp_path(f'libsf2-fight-assistants-{os.getpid()}{suffix}.so')
    TR.compile_native(ROOT / 'engine', lib)
    arm = (ROOT / os.environ.get('SF2_ARMV6K', 'build/recovery/armv6k')) / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    for case in [args.only] if args.only else BY_DEFAULT:
        row = run(case, args.hard_float, lib, None if args.native else arm)
        print(json.dumps({k: v for k, v in row.items() if k != 'fights'}), flush=True)
        if not args.native:
            out = ROOT / f'build/recovery/fight-assistants-{case}{part}{suffix}-validation.json'
            out.write_text(json.dumps(dict(status='pass', step=f'fight-assistants-{case}{part}', arm_elf_sha256=sha256(arm.read_bytes()), battle=row, frames=row['frames'], result_sha256=row['digest']), indent=2) + '\n')
            print(json.dumps(dict(report=out.name, frames=row['frames'], result_sha256=row['digest'])), flush=True)
    lib.unlink()


if __name__ == '__main__':
    main()
