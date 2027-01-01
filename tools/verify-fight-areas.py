#!/usr/bin/env python3
"""The strips of the arena (<RandomArea> of stages.xml) and the four Perks PERK_AREA_* against the original ARM code.

One run for a Perk (--only NAME; they may run side by side). Both fighters own it, walk through the strip and strike in it. Every frame is one whole
0x4a4165f4 with the genuine 0x4a40a814 for both (who has come in, who has left: +0x662), the codes 12 and 13 of 0x4a700814 and the Triggers behind
them, against one sf2_fight_session_frame on native C and ARM11 with the rule read by sf2_battle_rules_begin_round from a tree that holds only it.
First 0x4a4ba218, the frame of the rule, runs alone on an object with the numbers of the strip and is compared with sf2_battle_rules_frame.
Fixtures: the Fight fields +0x819..+0x820 are written as 0x4a40a768 and 0x4a40a7a4 leave them (their pictures are Cocos2d), from the place the port
has: chance (0x4a20ef08) is the one of the port. FramesOn and FramesOff are shorter, so that a short scene has several strips. The rest is that of
tools/verify-fight-assistants.py: nobody has a brain. Not reached: the Triggers on the start of HermitStormPlayer.
"""
import argparse
import importlib.util
import json
import os
import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_S0

from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('verify_fight_assistants', ROOT / 'tools/verify-fight-assistants.py')
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)
TR, AV, FT, LIVE, require = A.TR, A.AV, A.FT, A.LIVE, A.require
CASES = {'degeneration': ('PERK_AREA_HEALTH_DEGENERATION', dict(AttributeBleeding='-600')),
         'regeneration': ('PERK_AREA_HEALTH_REGENERATION', dict(AttributeRegeneration='750')),
         'fragility': ('PERK_AREA_FRAGILITY', dict(AttributeDamageFactor='15850')),
         'vulnerability': ('PERK_AREA_VULNERABILITY', dict(AttributeDamageFactor='15850'))}
STRIP = dict(Image='ra_bleed.png', Icon='ra_bleed_icon.png', Width='300', FadeIn='3', FramesOn='71', FadeOut='4', FramesOff='37')
ENDS = (3, 74, 78, 115)                                         # until[] of Sf2BattleArea: no other four words of the rules are these
RULE_FRAME, CHANCE = 0x4a4ba218, 0x4a20ef08


class AreaWorld(A.AssistantWorld):
    middle_x = 0.0

    def give_rules(self):
        root = ET.Element('Fight')
        ET.SubElement(ET.SubElement(root, 'Rules'), 'RandomArea', STRIP)
        data = FT.D.tree(root)
        for p in self.machines:
            m = p.m
            if not hasattr(p, 'area_rules'):
                payload = p.vault.alloc(len(data))
                m.write(payload, data)
                p.area_tree, p.area_rules = p.vault.alloc(64), p.vault.alloc(1 << 15)
                require(m.call('sf2_tree_open', 'ppu', p.area_tree, payload, len(data)) == 0, 'the tree of the rule')
            bits = struct.unpack('<I', struct.pack('<f', self.middle_x))[0]
            rc = begin_rules(p, bits, self.hard)
            require(rc == AV.OK, f'{m.name}: the rule is refused: {rc}')
            raw = m.read(p.area_rules, 1 << 15)
            at = raw.find(struct.pack('<4i', *ENDS))
            require(at > 0 and raw.find(struct.pack('<4i', *ENDS), at + 4) < 0, 'the place of the strip')
            p.area_at = p.area_rules + at
        self.windows = []

    def strip_of(self, p):
        """on, position, alpha, least, most, frame, inside of both."""
        raw = p.m.read(p.area_at - 20 - 2 * p.m.ptr - 4, 20 + 2 * p.m.ptr + 4 + 16 + 24)
        on, = struct.unpack_from('<I', raw)
        _, position, alpha, least, most = struct.unpack_from('<5f', raw, 4 + 2 * p.m.ptr)
        frame, _, _, _, a, b = struct.unpack_from('<iffIII', raw, 4 + 2 * p.m.ptr + 20 + 16)
        return on, position, alpha, least, most, frame, (a, b)

    def live_round(self, **rules):
        w = super().live_round(**rules)
        self.give_rules()
        return w

    def frame(self, label, inputs=(), expect=None):
        rows = [self.strip_of(p) for p in self.machines]
        require(len(set(rows)) == 1, f'{label}: the strips differ: {rows}')
        on, position, *_ = rows[0]
        half, o = float(STRIP['Width']) * 0.5, self.o
        o.uc.mem_write(o.fight + 0x819, bytes((1, on)))
        o.uc.mem_write(o.fight + 0x81c, struct.pack('<3f', position - half + self.middle_x, half + position + self.middle_x, 2 * half))
        super().frame(label, inputs, expect)
        after = [self.strip_of(p)[6] for p in self.machines]
        mine = tuple(o.uc.mem_read(o.obj(i) + 0x662, 1)[0] for i in LIVE)
        require(all(a == mine for a in after), f'{label}: inside {after}, original {mine}')
        for i in LIVE:
            self.stats[f'frames_inside_{i}'] += mine[i]
        self.windows.append((on, mine))
        self.digest.update(repr((label, on, mine)).encode())

    def rule_alone(self):
        """0x4a4ba218 against sf2_battle_rules_frame, over more than two strips."""
        self.scene_once()
        o = self.o
        width, places = float(STRIP['Width']), []
        at = o.fixture(bytes(0x100))
        on, position, alpha, least, most, frame, _ = self.strip_of(self.machines[0])
        o.uc.mem_write(at + 0x60, struct.pack('<4f', width, 0.0, least, most))
        o.uc.mem_write(at + 0x90, struct.pack('<4i', ENDS[1], ENDS[2], ENDS[3], ENDS[0]))
        o.uc.mem_write(at + 0xa0, bytes((1, 0)))
        o.uc.mem_write(at + 0xac, struct.pack('<2f', 255.0 / (ENDS[1] - ENDS[0]), 255.0 / (ENDS[3] - ENDS[2])))
        hook = o.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, _: (u.reg_write(UC_ARM_REG_R0, places[-1]), o._return(u)), begin=CHANCE, end=CHANCE)
        for n in range(300):
            for p in self.machines:
                p.m.call('sf2_battle_rules_frame', 'p', p.area_rules)
            rows = [self.strip_of(p) for p in self.machines]
            require(len(set(rows)) == 1, f'the strips differ: {rows}')
            on, position, alpha, *_, frame, _ = rows[0]
            places.append(struct.unpack('<I', struct.pack('<f', position))[0])
            o.call(RULE_FRAME, at)
            theirs = (o.uc.mem_read(at + 0xa1, 1)[0], *struct.unpack('<f', o.uc.mem_read(at + 0x64, 4)), *struct.unpack('<if', o.uc.mem_read(at + 0xa4, 8)))
            require(theirs == (on, position, frame, alpha), f'frame {n} of the strip: {theirs}, port {(on, position, frame, alpha)}')
            require(least <= position <= most, 'the place of the strip')
        o.uc.hook_del(hook)
        require(len(set(places)) == 3, f'{len(set(places))} places')
        print('0x4a4ba218: 300 frames, 3 places', flush=True)

    def scene_once(self):
        left, right = self.location['ring']
        middle = (left + right) / 2
        self.live_round(starts=((middle - 100.0, -94.0, 0.0), (middle + 100.0, -94.0, 0.0)))

    def comers(self):
        """Both strike when they are near; now and then one of them walks away for a while."""
        strike = self.strikes((0, 1), 46)

        def keys(f):
            k, i = f % 170, f // 170 % 2
            away = 7 if self.middle(i ^ 1) > self.middle(i) else 3
            if k == 100:
                out = [(w, c, 0) for w, c in sorted(self.walking)]
                self.walking.clear()
                self.away = (i, away)
                return [*out, (i, 13, 0), (*self.away, 1)]
            if k == 150:
                return [(*self.away, 0)]
            return [] if k > 100 else strike(f)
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
        left, right = rules['ring']
        middle = self.middle_x = (left + right) / 2
        self.brains = ((0, 0), (0, 0))
        at = lambda a, b: ((a, -94.0, 0.0), (b, -94.0, 0.0))
        scenes = [('area: both in it', 620, 100.0, 0.7), ('area: from outside', 620, 420.0, 0.7), ('area: the last blow', 420, 60.0, 0.08)]
        if not self.one:
            self.rule_alone()
        for name, frames, far, health in scenes if self.one is None else [scenes[self.one]]:
            self.scene(name, frames, self.comers(), at(middle - far, middle + far), health=(health, health))
        fired = {f'Trigger {k[1]}, {"opponent" if k[2] else "player"}': v for k, v in sorted(self.o.fired.items(), key=str) if k[0] in (A.PERK, (A.PERK, 'set'))}
        print(fired, flush=True)
        if self.one is not None:                                # what all three reach together is asked of a run without --scene
            require(fired and all(self.stats[f'frames_inside_{i}'] for i in LIVE), f'nothing happened in the strip: {fired}')
            return fired
        require(all(f'Trigger {n}, {who}' in fired for n in (0, 1) for who in ('player', 'opponent')) or len(fired) >= 4, f'Triggers of the strip: {fired}')
        require(all(self.stats[f'frames_inside_{i}'] > 60 for i in LIVE), 'nobody was in the strip')
        return fired


def begin_rules(p, bits, hard):
    """The float and the many arguments of sf2_battle_rules_begin_round, for both machines."""
    import ctypes as C
    m, args = p.m, (p.area_rules, p.session, p.area_tree, 0xffffffff, 0)
    if m.ptr == 8:
        f = m.lib.sf2_battle_rules_begin_round
        f.restype, f.argtypes = C.c_int, [C.c_void_p] * 3 + [C.c_uint32] * 2 + [C.c_float, C.c_void_p, C.c_uint32, C.c_uint32]
        return f(*args, struct.unpack('<f', struct.pack('<I', bits))[0], None, 0, 0)
    if hard:                                                    # the float alone in s0, the others as if it were not there
        m.arm.uc.reg_write(UC_ARM_REG_S0, bits)
        return p.long_call('sf2_battle_rules_begin_round', 'pppuupuu', *args, 0, 0, 0)
    return p.long_call('sf2_battle_rules_begin_round', 'pppuuupuu', *args, bits, 0, 0, 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--native', action='store_true', help='without the ARM11 build, for development; no report')
    ap.add_argument('--only', choices=CASES, required=True)
    ap.add_argument('--scene', type=int, choices=range(3), help='one of the three fights alone, side by side with the others; a report of its own')
    args = ap.parse_args()
    AreaWorld.one = args.scene
    suffix = '-hardfp' if args.hard_float else ''
    part = args.only if args.scene is None else f'{args.only}-{args.scene}'
    lib = temp_path(f'libsf2-fight-areas-{os.getpid()}{suffix}.so')
    TR.compile_native(ROOT / 'engine', lib)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    A.PERK, A.VALUES = CASES[args.only]
    AreaWorld.given = (((A.PERK, 'set'),), ((A.PERK, 'set'),))
    A.AssistantWorld = AreaWorld
    row = A.run('katana', args.hard_float, lib, None if args.native else arm)
    row['case'] = args.only
    lib.unlink()
    print(json.dumps({k: v for k, v in row.items() if k != 'fights'}), flush=True)
    if not args.native:
        out = ROOT / f'build/recovery/fight-areas-{part}{suffix}-validation.json'
        out.write_text(json.dumps(dict(status='pass', step=f'fight-areas-{part}', arm_elf_sha256=sha256(arm.read_bytes()), battle=row, frames=row['frames'], result_sha256=row['digest']), indent=2) + '\n')
        print(json.dumps(dict(report=out.name, frames=row['frames'], result_sha256=row['digest'])), flush=True)


if __name__ == '__main__':
    main()
