#!/usr/bin/env python3
"""The teleportation of the Widow (PERK_TELEPORTATION) against the original ARM code, as tools/verify-fight-bombs.py compares the time bomb.

Both fighters hold the fans of the Widow and own the Perk. The key Super starts WidowTeleportationStart, whose end starts WidowTeleportationEnd
at the pivot of the enemy; the flag TeleportationRecharge of the Perk keeps the next one away. Every frame is one whole
0x4a4165f4 with real Perk objects against one sf2_fight_session_frame on native C and ARM11. The scenes begin in the middle and at both walls,
because the second Move turns by the walls of the enemy; a start has its end, and at the wall itself nobody goes. Fixture: nobody has a brain, the keys are pressed by the scenes; the bodies are those of
the player and of the Widow, the attributes of ZONE_1|Tournament|1. The pictures and sounds of the Moves are not executed.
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
PERK, FANS, SUPER = 'PERK_TELEPORTATION', 'WEAPON_WIDOW_FANS', 18
# The Perk starts with a recharge of InitialFrames (300) and has one of Frames (300, 480 for the Widow of the last fight) after every start.
# Fixture: 60 for both, so that a short scene has them end. The original and the port read the same numbers.
VALUES = dict(Frames='60', InitialFrames='60')
WHERE, RULES = ('ZONE_5', 'BOSS_HUNTRESS', '6', 2), ('ZONE_1', 'Tournament', '1')
START, END = b'WidowTeleportationStart', b'WidowTeleportationEnd'


class TeleportWorld(VB.BombWorld):
    given = (((PERK, 'set'),), ((PERK, 'set'),))

    def arm_minds(self, tactics):
        super(VB.BombWorld, self).arm_minds(tactics)
        self.o.arm_triggers([[*(['PERK_BEGINNER'] if self.machines[0].owned[i] else []), *[p.decode() for p in self.rows_of[i][2] if p.decode() != PERK], *self.given[i]] for i in LIVE])
        for p in self.machines:
            p.given = self.given

    def supers(self, who):
        """These fighters press Super every 40 frames; the others stand until the first one has gone, then they strike."""
        strike = self.strikes(tuple(i for i in LIVE if i not in who), 46)
        other = lambda f: strike(f - 130) if f >= 130 else []

        def keys(f):
            out = list(other(f))
            for n, i in enumerate(who):
                k = (f - 12 - 20 * n) % 40
                if f >= 12 + 20 * n and k in (0, 6):
                    out.append((i, SUPER, int(k == 0)))
            return out
        return keys

    def scene(self, name, *args, **more):
        if self.only and not name.endswith(self.only):
            return
        count = lambda: [sum(v for k, v in self.selected.items() if k == n.decode()) for n in (START, END)]
        before, self.history = count(), []
        super().scene(name, *args, **more)
        for i in LIVE:                                          # which Move from which frame on, around the teleportations
            runs = [(f, h[i][0]) for f, h in enumerate(self.history) if not f or h[i][0] != self.history[f - 1][i][0]]
            print('   ', 'opponent' if i else 'player', *(f'{f}:{n}' for k, (f, n) in enumerate(runs) if any('Teleportation' in str(m) for _, m in runs[max(k - 1, 0):k + 2])))
        self.gone[name] = [a - b for a, b in zip(count(), before)]
        print(name, 'starts and ends of the teleportation:', self.gone[name], flush=True)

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
        self.gone = {}
        middle = (left + right) / 2
        self.brains = ((0, 0), (0, 0))
        self.scene('teleport: the opponent, far', 520, self.supers((1,)), at(middle - 200.0, middle + 200.0))
        self.scene('teleport: both, near', 520, self.supers((0, 1)), at(middle - 48.0, middle + 48.0))
        # The Move wants 300 behind the enemy up to the wall and 150 between the two: nearer nobody goes, a little farther he lands at the wall.
        self.scene('teleport: the enemy near the left wall', 520, self.supers((1,)), at(left + 340.0, left + 640.0))
        self.scene('teleport: the enemy near the right wall', 640, self.supers((0,)), at(right - 640.0, right - 340.0))
        self.scene('teleport: the enemy at the wall', 420, self.supers((1,)), at(left + 40.0, left + 300.0))
        for name, (starts, ends) in self.gone.items():
            require(0 <= starts - ends <= 1 + name.endswith('both, near'), f'{name}: {starts} starts and {ends} ends of the teleportation')      # the last one of a fighter may be cut by the end of the scene
            require((ends == 0) == name.endswith('at the wall'), f'{name}: {ends} whole teleportations')
        return {f'Trigger {k[1]}, {"opponent" if k[2] else "player"}': v for k, v in sorted(self.o.fired.items(), key=str) if k[0] in (PERK, (PERK, 'set'))}


def run(hard, lib, arm):
    started = time.time()
    own = (PERK.encode(),)
    mine, theirs = W.worn([*W.PLAYER_ITEMS, FANS]), {k: v for k, v in B.items(WHERE).items() if k not in ('Ranged', 'Magic')}
    weapons, rows = W.battle_loadouts(mine, theirs, own, (*PK.OPPONENT_PERKS, *own))
    VB.PERK = PERK
    VB.OriginalFightBombs.held = weapons
    bolt, bones = W.catalogue()[VB.LIGHTNING], W.catalogue()[VB.BONES]        # nobody makes it; the machines of the children want one
    record = lambda item, kind: (kind, item.get('SubType').encode(), item.get('Name').encode(), item.get('Model').encode())
    VB.OriginalFightBombs.missiles = ((record(bones, b'Skeleton'), record(bolt, b'Weapon')),) * 2
    kids = [W.child_loadout(bolt, VB.BONES)]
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
        o.load_perks(['PERK_BEGINNER', *[p.decode() for p in PK.OPPONENT_PERKS], PERK], {(PERK, 'set'): VALUES})
        packs = [PK.Pack(source, rows[0], m.ptr, more=(*rows[1:], *kids), unarmed=W.BARE) for m in machines]
        kept, TA.warrior = TA.warrior, lambda: ('Beginner', 0)
        try:
            tactics = [TA.read_tactics(source, p) for p in packs]
        finally:
            TA.warrior = kept
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    team = B.team(RULES, FH.starting_attributes())
    files = {p.ptr: [FH.compile_hits(source, p, settings, team, [w[1] for w in weapons])] for p in packs}
    kind = type('World', (TeleportWorld, WV.RandomWeaponWorld), {})
    every = tuple(dict.fromkeys(i for row in (*rows, *kids) for i in row[0]))
    kind.rows_of = rows
    kind.act_team = [*rows[:2], *[(every, 10, (*PK.OPPONENT_PERKS, *own), ())] * 2]
    kind.perk_file = FT.D.pack('TREE', FT.D.TREE_VERSION, FT.D.tree(FT.definitions((PERK,))))
    TR.SETS[PERK] = VALUES
    model = CH.compile_model_scene(W.child_models(bolt, VB.BONES))
    kind.specs = [(model, len(rows), i) for i in LIVE]
    world = kind(source, machines, [TR.perk_layouts(CH.layouts(m.ptr, False), m.ptr) for m in machines], packs, turns, files, [team], hard, tactics=tactics[0])
    o.add_files([p.name for p in W.child_models(bolt, VB.BONES)])
    for p, data in zip(world.machines, tactics):
        p.put_brains(data)
    o.fired.clear()
    fired = world.run(rules)
    st = world.stats
    return dict(where='/'.join(map(str, WHERE)), weapons=[w[0].decode() for w in weapons], triggers=fired, teleportations=world.gone, fights=world.fights, frames=int(st['round_frames']), hits=int(st['hits']),
                frames_with_modifiers=int(st['frames_with_modifiers']), seconds=round(time.time() - started), digest=world.digest.hexdigest())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--native', action='store_true', help='without the ARM11 build, for development; no report')
    ap.add_argument('--only', help='one scene by the end of its name; scenes may run side by side; no report')
    args = ap.parse_args()
    TeleportWorld.only, suffix = args.only, '-hardfp' if args.hard_float else ''
    lib = temp_path(f'libsf2-fight-teleport-{os.getpid()}{suffix}.so')
    TR.compile_native(ROOT / 'engine', lib)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    row = run(args.hard_float, lib, None if args.native else arm)
    lib.unlink()
    print(json.dumps({k: v for k, v in row.items() if k != 'fights'}), flush=True)
    if args.native or args.only:
        return
    out = ROOT / f'build/recovery/fight-teleport{suffix}-validation.json'
    out.write_text(json.dumps(dict(status='pass', step='fight-teleport', arm_elf_sha256=sha256(arm.read_bytes()), battle=row, frames=row['frames'], result_sha256=row['digest']), indent=2) + '\n')
    print(json.dumps(dict(report=out.name, frames=row['frames'], result_sha256=row['digest'])))


if __name__ == '__main__':
    main()
