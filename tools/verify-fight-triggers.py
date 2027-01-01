#!/usr/bin/env python3
"""Fights of fighters whose Perks have Triggers, against the original ARM code.

The fight of verify-fight-perks.py (player and Warrior of the application, Tactic Beginner). Both fighters own real Perk objects:
the definitions of perks.xml through the original loader, the steps of CharacterProgress.xml through 0x4a6e1a84. The port reads
the same Perks from the file of tools/sf2_fight_triggers.py and is told their names and steps. Every frame is one whole 0x4a4165f4
against one sf2_fight_session_frame on native C and ARM11, with everything the AI verifier compares, and also: the modifiers of
every Perk in their order (kind, Name, source, target, frames, age), those that ended in this frame, the icons of both fighters, the
attributes ModAttributes writes.

Every Trigger of every checked Perk must be executed, as the definition and as a step of it.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import random
import struct
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import sf2_fight_hits as FH
import sf2_fight_tactics as TA
import sf2_fight_triggers as FT
from sf2_fight_rules import read_rules
from sf2_fight_triggers_oracle import TRIGGER_BOUNDARIES, OriginalFightTriggers
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_perks', ROOT / 'tools/verify-fight-perks.py')
PV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PV)
AV, HV, PK, T, require, LIVE = PV.AV, PV.HV, PV.PK, PV.T, PV.require, PV.LIVE
STEPS = {name: 5 for name in FT.ACT_1 if name != 'PERK_ANTI_SHOCK'}        # the middle of the nine steps
CHANGED = (b'DamageFactor', b'Lifesteal', b'RegenerationRate', b'CriticalDamage')
# Enchantments have no steps: a Warrior of stages.xml gives them values, 'set' stands for the step. Fixture: the fighters of this verifier
# have fists, so the Animation of the strikes is Unarmed in place of Weapon; Aspect and ChanceFactor are those of ZONE_1|BOSS_LYNX|6.
UNARMED = dict(Aspect='100000', Animation='Unarmed')
SETS = {'PERK_ITEM_SPECIAL_INTOXICATION_WEAPON': dict(UNARMED, ChanceFactor='2.75')}
# The others stand in list.xml with their own Aspect. Fixture: more of Aspect, Chance and ChanceFactor, and icons that stay longer, so that in a
# short fight an enchantment begins again while its icon still stands (the Triggers with Pulse). Both sides read the same numbers.
OFTEN = dict(Aspect='100000', Chance='1', Frames='240')
SETS.update((f'PERK_ITEM_SPECIAL_{name}', dict(OFTEN, Animation='Unarmed')) for name in ('PRECISION_WEAPON', 'LIFESTEAL_WEAPON', 'BLOODRAGE_WEAPON'))
SETS.update((f'PERK_ITEM_SPECIAL_{name}', dict(UNARMED, ChanceFactor='30')) for name in ('BLEEDING_WEAPON', 'OVERHEAT_WEAPON', 'STUN_WEAPON'))
SETS.update((f'PERK_ITEM_SPECIAL_{name}', dict(UNARMED, Frames='120')) for name in ('WEAKNESS_WEAPON', 'ENFEEBLE_WEAPON'))
SETS.update((f'PERK_ITEM_SPECIAL_{name}', OFTEN) for name in ('DAMAGE_RETURN_ARMOR',))
SETS.update((f'PERK_ITEM_SPECIAL_{name}', dict(OFTEN, Chance='0.5')) for name in ('DAMAGE_ABSORPTION_HEAD_HELM', 'DAMAGE_ABSORPTION_BODY_ARMOR'))
SETS.update((f'PERK_ITEM_SPECIAL_{name}', dict(Aspect='100000', ChanceFactor='30')) for name in ('REGENERATION_HELM', 'REJUVENATION_ARMOR', 'OVERHEAT_DEFENSE_HELM'))
SETS.update((f'PERK_ITEM_SPECIAL_{name}', dict(Aspect='100000', Frames='240')) for name in ('FRENZY_DEFENSE_ARMOR', 'SHIELDING_ARMOR'))
SETS.update((f'PERK_ITEM_SPECIAL_{name}', dict(OFTEN, Animation='Unarmed')) for name in ('MAGIC_DAMAGE_RECHARGE_WEAPON', 'MAGIC_PAIN_RECHARGE_ARMOR'))        # only the forge gives them
STEPS.update((name, 'set') for name in SETS)
ICONS = 24
# Perks checked together, with the attributes (HV.teams) and healths that let their Triggers happen.
# A round must end: Triggers on RoundStageStart EndStance. From this frame of a round one hit is enough.
LAST = {230: (0.02, 0.02)}
GROUPS = {
    'hits': (('PERK_FURIOUS', 'PERK_PAIN_RAGE'), dict(recover=LAST)),
    'health': (('PERK_DESPERATE', 'PERK_COBRA'), dict(health=(0.5, 0.5), recover={60: (0.08, 0.08), 150: (0.6, 0.6), 200: (0.05, 0.05)})),
    'critical': (('PERK_AVENGER', 'PERK_HELM_BREAKER'), dict(team=1, recover={100: (0.9, 0.9), 310: (0.02, 0.02)})),
    'poison': (('PERK_ITEM_SPECIAL_INTOXICATION_WEAPON',), dict(recover={100: (0.6, 0.6), 230: (0.02, 0.02)})),
    # Enchantments: what they do to a strike; to the health; what they count in variables; what they take from a strike; the stun.
    'strikes': (('PERK_ITEM_SPECIAL_PRECISION_WEAPON', 'PERK_ITEM_SPECIAL_OVERHEAT_WEAPON', 'PERK_ITEM_SPECIAL_BLOODRAGE_WEAPON', 'PERK_ITEM_SPECIAL_LIFESTEAL_WEAPON'),
                dict(recover={100: (0.6, 0.6), 230: (0.02, 0.02)})),
    'wounds': (('PERK_ITEM_SPECIAL_BLEEDING_WEAPON', 'PERK_ITEM_SPECIAL_DAMAGE_RETURN_ARMOR', 'PERK_ITEM_SPECIAL_REGENERATION_HELM', 'PERK_ITEM_SPECIAL_REJUVENATION_ARMOR'),
               dict(recover={100: (0.6, 0.6), 230: (0.02, 0.02)})),
    'curses': (('PERK_ITEM_SPECIAL_WEAKNESS_WEAPON', 'PERK_ITEM_SPECIAL_ENFEEBLE_WEAPON', 'PERK_ITEM_SPECIAL_FRENZY_DEFENSE_ARMOR', 'PERK_ITEM_SPECIAL_SHIELDING_ARMOR'),
               dict(frames=800, recover={100: (0.9, 0.9), 380: (0.02, 0.02)})),
    'guards': (('PERK_ITEM_SPECIAL_DAMAGE_ABSORPTION_HEAD_HELM', 'PERK_ITEM_SPECIAL_DAMAGE_ABSORPTION_BODY_ARMOR', 'PERK_ITEM_SPECIAL_OVERHEAT_DEFENSE_HELM'),
               dict(recover={100: (0.6, 0.6), 230: (0.02, 0.02)})),
    'charges': (('PERK_ITEM_SPECIAL_MAGIC_DAMAGE_RECHARGE_WEAPON', 'PERK_ITEM_SPECIAL_MAGIC_PAIN_RECHARGE_ARMOR'), dict(recover={100: (0.6, 0.6), 230: (0.02, 0.02)})),
    'stun': (('PERK_ITEM_SPECIAL_STUN_WEAPON',), dict(recover={100: (0.9, 0.9), 260: (0.02, 0.02)})),
    'falls': (('PERK_ROCK', 'PERK_CONCUSSION', 'PERK_ANTI_SHOCK'), dict(team=1, recover={100: (0.9, 0.9), 310: (0.02, 0.02)})),
}
# Played only when asked for by name: `verify-fight-triggers.py whirl`; the report of the others stays as it was. The perk of the Monk's set, with
# limits a short fight reaches: HitPreCrit, ChangeImpulse, ChangeAdditionalDamageValue, SetHit, a number that goes up and down.
WHIRL = 'PERK_MONK_SET_WHIRL'
WHIRL_SET = {WHIRL: dict(Limit1='0.03', Limit2='0.06', Limit3='0.09')}
ASKED = {'whirl': ((WHIRL,), dict(frames=900, tries=12, scouted=int(os.environ.get('SCOUTED', '160')), recover={100: (0.9, 0.9), 200: (0.9, 0.9), 300: (0.9, 0.9), 520: (0.02, 0.02)}))}
# Perks of act 7, asked by name as well. Fixture: they happen always, so that a short fight shows the first time and the Pulse of the icon.
STEEL_SET = {'PERK_STEEL_FOOT': dict(Chance='1', Chance2='1', Frames='240'), 'PERK_BLOCK_BREAKER': dict(Chance='1', Frames='240')}
# Its two Triggers of a kick in a jump: here the second animation is the Kick itself.
LEAP_SET = {'PERK_STEEL_FOOT': dict(STEEL_SET['PERK_STEEL_FOOT'], Animation2='Kick')}
SAVING_SET = {'PERK_ENLIGHTENMENT': dict(Chance='1'), 'PERK_MIRROR': dict(Chance='1', Frames='240')}
# PERK_FULL_POWER and PERK_MARTIAL_SPIRIT need a magic to charge: `verify-fight-assistants.py --only blade-power`.
TITAN_SET = {'PERK_TITANS_SHIELD': dict(Cooldown='60'), 'PERK_TRANSIENT_REGENERATION': dict(AttributeRegeneration='2000')}
AREA_SET = {'PERK_RULE_THORNS': dict(Distance='300', Step='5', Base='-300'), 'PERK_RULE_EARTHQUAKE': dict(Frames_quake='90', Frames_prequake='20'),
            'PERK_RULE_ENERGY_PILLAR': dict(FramesBase='20', FramesRange='60')}
# The mine of the player. Fixture: a strike everybody has instead of MinePlayer, a shorter time, and the Kick, whose key the fights press.
MINE_SET = {'PERK_MINE_PLAYER': dict(Frames='90', Button='Kick', AnimationName='HighPunch')}
ASKED.update({'mine': (tuple(MINE_SET), dict(recover={100: (0.9, 0.9), 260: (0.02, 0.02)})),
              'steel': (tuple(STEEL_SET), dict(recover={100: (0.9, 0.9), 310: (0.02, 0.02)})),
              'leap': (tuple(LEAP_SET), dict(recover={100: (0.9, 0.9), 310: (0.02, 0.02)})),
              'saving': (tuple(SAVING_SET), dict(recover={100: (0.6, 0.6), 230: (0.02, 0.02)})),
              # Who carries MOD_TITAN has only the strikes of the Titan, so with both of them nobody is hit: PERK_TITAN goes alone.
              'titan': (('PERK_TITAN',), dict(frames=600)),
              'shield': ((*TITAN_SET, 'PERK_NO_THROWS'), dict(recover={100: (0.9, 0.9), 310: (0.02, 0.02)})),
              'area': (tuple(AREA_SET), dict(recover={100: (0.9, 0.9), 310: (0.02, 0.02)})),
              })
# Triggers mathematically unreachable in original perks.xml 1.9.38 + ARM binary:
# - STUN Trigger 2 (HitPostCrit, CurrentAnimation=Stun, ModExists=Icon): Trigger 1 (HitPreCrit, CurrentAnimation=Stun)
#   unconditionally runs <ClearMods /> inside 0x4a40ed54 right before HitPostCrit on the same hit, removing Icon first.
# - WEAKNESS/ENFEEBLE Triggers 6 & 7 (<ModExpires Name="IconWeakness"/"IconEnfeeble" /> without Player="Enemy"):
#   ModIcon targets Player="Enemy", so 0x4a700c34 emits ModExpires on Enemy while default Player="Me" requires emitter==owner,
#   and ParentPerk rejects the opponent's separate private 0x4a6e1a84 Perk object (0x4a256af0).
UNREACHABLE = {
    (('PERK_ITEM_SPECIAL_STUN_WEAPON', 'set'), 2),
    # Moves only a boss or a rule makes (HermitStormPlayer, RuleEarthquakeHit): not in the pack of this verifier.
    (('PERK_TRANSIENT_REGENERATION', 'set'), 2), (('PERK_RULE_EARTHQUAKE', 'set'), 3),
    (('PERK_ITEM_SPECIAL_WEAKNESS_WEAPON', 'set'), 6), (('PERK_ITEM_SPECIAL_WEAKNESS_WEAPON', 'set'), 7),
    (('PERK_ITEM_SPECIAL_ENFEEBLE_WEAPON', 'set'), 6), (('PERK_ITEM_SPECIAL_ENFEEBLE_WEAPON', 'set'), 7),
}


def layouts(ptr):
    return perk_layouts(AV.layouts(ptr), ptr)


def perk_layouts(ty, ptr):
    """Also used by verify-fight-bombs.py, whose fighters have other layouts beside these."""
    W, P, text = C.c_uint32, ty['P'], ty['ItemText']
    Z = C.c_uint64 if ptr == 8 else W

    def struct_of(name, fields):
        ty[name] = type(name, (C.Structure,), {'_fields_': fields})
    struct_of('Records', [('records', P), ('count', Z), ('capacity', Z)])
    struct_of('PerkManager', [('actors', P), ('actor_count', Z), ('rest', Z * 10), ('fight', P)])
    struct_of('PerkEntry', [('actor', W), ('assocs', P), ('assoc_count', Z), ('assoc_capacity', Z), ('states', P), ('state_count', Z)])
    struct_of('PerkState', [('owner', W), ('identity', W), ('enabled', W), ('active', ty['Records']), ('pending', ty['Records']), ('pool', P), ('used', Z)])
    struct_of('PerkFight', [('names', P), ('actors', P), ('actor_count', Z), ('states', P), ('state_count', Z), ('triggers', P), ('trigger_count', Z),
                            ('retired', ty['Records'])])
    struct_of('PerkRecord', [('data', P), ('expired', W), ('source', W), ('target', W), ('elapsed', W), ('frames', W)])
    struct_of('PerkPayload', [('kind', W), ('player', W), ('retained', W), ('tag', text), ('name', text), ('space', text), ('frames', text), ('attribute_count', Z),
                              ('flags', W * 2), ('button', text), ('numbers', W * 5), ('intervals', text * 2), ('hit', W * 4), ('bullet', text), ('provoke', text),
                              ('parts', W * 3), ('image', text), ('stack', text), ('show', W), ('version', W)])
    struct_of('Program', [('root', P), ('capacity', Z), ('depth', W)])
    struct_of('PerkData', [('payload', ty['PerkPayload']), ('owner', W), ('id', W), ('frames', ty['Program']), ('attributes', P), ('identity', W),
                           ('set_frames', ty['Program']), ('perk', text), ('directory', text), ('icon', text)])
    struct_of('Parameter', [('name', text), ('value', text)])
    struct_of('FightPerk', [('name', P), ('upgrade', W), ('set', P), ('set_count', W)])
    struct_of('FightPerks', [('definitions', P), ('perks', P * 2), ('counts', W * 2), ('tactics', P), ('tactic_count', W)])
    struct_of('Icon', [('image', P), ('perk', P), ('stack', P), ('frames', C.c_int32), ('elapsed', W), ('show', W), ('pulses', W), ('gone', W)])
    struct_of('NamedNumber', [('name', text), ('bits', W)])
    struct_of('VariableView', [('attributes', P), ('attribute_count', W), ('info_present', W), ('variables', P), ('variable_count', W)])
    if ptr == 4:
        got = C.sizeof(ty['PerkPayload']), C.sizeof(ty['PerkData']), C.sizeof(ty['PerkRecord'])
        require(got == (168, 232, 24), f'perk ARM32 layouts {got}')
    return ty


class TriggerMachine(PV.PerkMachine):
    given, block_bytes, perk_room = ((), ()), 0, 0

    def put_tree(self, data):
        self.payload = self.vault.alloc(len(data) - 32)
        self.m.write(self.payload, data[32:])
        self.tree = self.vault.alloc(64)
        require(self.m.call('sf2_tree_open', 'ppu', self.tree, self.payload, len(data) - 32) == 0, f'{self.m.name}: the file of the Perks')
        self.perk_place, self.texts_of = self.vault.alloc(C.sizeof(self.ty['FightPerks'])), {}
        self.perk_size, self.icons_at = self.vault.alloc(8), self.vault.alloc(ICONS * C.sizeof(self.ty['Icon']))

    def cstring(self, name):
        if name not in self.texts_of:
            raw = name.encode() + b'\0'
            self.texts_of[name] = self.vault.alloc(len(raw))
            self.m.write(self.texts_of[name], raw)
        return self.texts_of[name]

    def put_values(self, name, values):
        if not values:
            return 0
        if ('set', name) not in self.texts_of:
            size = C.sizeof(self.ty['Parameter'])
            at = self.texts_of[('set', name)] = self.vault.alloc(size * len(values))
            text = lambda s: self.ty['ItemText'](self.cstring(s), len(s))
            for k, (key, value) in enumerate(values.items()):
                self.put(at + k * size, self.ty['Parameter'](text(key), text(value)))
        return self.texts_of[('set', name)]

    def put_perks(self, owned):
        row, size = self.ty['FightPerk'], C.sizeof(self.ty['FightPerk'])
        tables = []
        for mine in owned:
            at = self.texts_of.setdefault(('table', len(tables)), None) or self.vault.alloc(size * 64)
            self.texts_of[('table', len(tables))] = at
            for k, (name, step) in enumerate(mine):
                values = SETS[name] if step == 'set' else {}
                self.put(at + k * size, row(self.cstring(name), 0 if values else step, self.put_values(name, values), len(values)))
            tables.append(at)
        self.put(self.perk_place, self.ty['FightPerks'](self.tree, (self.ty['P'] * 2)(*tables), (C.c_uint32 * 2)(*map(len, owned)), 0, 0))
        return self.perk_place

    def build_rounds(self, seed, *rules):
        super().build_rounds(seed, *rules)
        self.round_args = rules
        self.give_perks()

    def give_perks(self):
        perks = self.put_perks(self.given)
        rc = self.long_call('sf2_fight_perks_size', 'ppp', self.session, perks, self.perk_size)
        require(rc == AV.OK, f'{self.m.name}: size of the Perks: {rc}')
        need = int.from_bytes(self.m.read(self.perk_size, self.m.ptr), 'little')
        if need > self.perk_room:
            self.perk_memory, self.perk_room = self.vault.alloc(need + 4096), need + 4096
        self.m.write(self.perk_memory, b'\xcd' * self.perk_room) if need else None
        args = (self.session, perks, self.perk_memory if need else 0, need)
        rc = self.long_call('sf2_fight_session_give_perks', 'pppu', *args) if self.m.ptr == 4 else self.native_give(*args)
        require(rc == AV.OK, f'{self.m.name}: the Perks are refused: {rc}')
        self.block_bytes = max(self.block_bytes, need)

    def native_give(self, *args):
        f = self.m.lib.sf2_fight_session_give_perks
        f.restype, f.argtypes = C.c_int, [C.c_void_p, C.c_void_p, C.c_void_p, C.c_size_t]
        return f(*args)

    # -------------------------------------------------------- state
    def pointers(self, at, count):
        raw = self.m.read(at, count * self.m.ptr) if count else b''
        return [int.from_bytes(raw[k:k + self.m.ptr], 'little') for k in range(0, len(raw), self.m.ptr)]

    def cstr(self, at):
        out = b''
        while at and not out.endswith(b'\0'):
            out += self.m.read(at + len(out), 1)
        return out[:-1]

    def perk_state(self):
        manager = self.get('PerkManager', self.get('Fight', self.get('Round', self.round).fight).perks)
        signed = lambda w: -1 if w == 0xffffffff else w

        def record(at):
            r = self.get('PerkRecord', at)
            d = self.get('PerkData', r.data)
            return d.payload.kind, self.item_text(d.payload.name), r.expired & 255, signed(r.source), signed(r.target), r.elapsed, r.frames
        fighters = []
        for at in self.pointers(manager.actors, manager.actor_count):
            entry = self.get('PerkEntry', at)
            states = []
            for q in self.pointers(entry.states, entry.state_count):
                state = self.get('PerkState', q)
                states.append((state.identity, [record(r) for r in self.pointers(state.active.records, state.active.count)]))
            fighters.append(states)
        fight = self.get('PerkFight', manager.fight)
        icons = []
        for i in LIVE:
            n = self.m.call('sf2_fight_session_icons', 'pupu', self.session, i, self.icons_at, ICONS)
            rows = [self.get('Icon', self.icons_at + k * C.sizeof(self.ty['Icon'])) for k in range(n)]
            icons.append([(self.cstr(r.image), self.cstr(r.stack), r.show, r.pulses, r.frames, r.elapsed) for r in rows if not r.gone])
        return dict(fighters=fighters, retired=[record(r) for r in self.pointers(fight.retired.records, fight.retired.count)], icons=icons)

    def attribute_values(self, i):
        rating = self.get('Rating', self.get('HitModel', self.hit_model(i)).info)
        size, out = C.sizeof(self.ty['Attribute']), dict.fromkeys(CHANGED, 0)
        for k in range(rating.attribute_count):
            a = self.get('Attribute', rating.attributes + k * size)
            name = self.item_text(a.name)
            if name in out:
                out[name] = a.value
        return out

    def variables(self, i):
        """The map of ModVariable and SetVariable, as the queries read it."""
        manager = self.get('Fight', self.get('Round', self.round).fight).perks
        at = self.get('VariableView', manager + self.offset_of_queries() + i * C.sizeof(self.ty['VariableView']))
        rows = [self.get('NamedNumber', at.variables + k * C.sizeof(self.ty['NamedNumber'])) for k in range(at.variable_count)]
        return {self.item_text(r.name): r.bits for r in rows}

    def cooled(self, i):
        on = self.m.call('sf2_fight_session_cooldown', 'puup', self.session, i, 14, self.perk_size)
        return on, int.from_bytes(self.m.read(self.perk_size, 4), 'little')

    def offset_of_queries(self):
        if not hasattr(self, 'queries_at'):
            self.queries_at = self.m.call('sf2_fight_triggers_queries_offset', '')
        return self.queries_at


class TriggerWorld(PV.PerkWorld):
    given = ((), ())

    def make_machine(self, m, ty, pack):
        machine = TriggerMachine(m, ty, pack, self.assets[:2], self.turn_files[m.ptr], self.hit_files_of[m.ptr], self.hard)
        machine.put_tree(self.perk_file)
        return machine

    def live_round(self, **rules):
        w = super().live_round(**rules)
        self.arm_move = w['arm_move'] = self.index_of_pack
        return w

    def arm_minds(self, tactics):
        AV.AiWorld.arm_minds(self, tactics)
        beginner = self.machines[0].owned
        self.o.arm_triggers([['PERK_BEGINNER'] * bool(beginner[i]) + [(n, s) if s else n for n, s in self.given[i]] for i in LIVE])
        for p in self.machines:
            p.given = self.given
        for i in LIVE:                                          # the buttons as the constructor 0x4a49b8d8 leaves them; it is not run here
            self.o.uc.mem_write(self.o.obj(i) + 0x721, bytes(4))
            self.o.uc.mem_write(self.o.obj(i) + 0x728, struct.pack('<15I', *(0, 0x3f800000, 0) * 5))

    def perks_of(self, state):
        """The state of the original as the port shows it: the Perks it was given (not those that only open Moves), icons that stand."""
        own = [{name for name, _ in mine} for mine in self.given]
        require(all(not rows for _, states in state['fighters'][len(LIVE):] for _, rows in states), 'child has perk modifiers')
        fighters = [[(name, rows) for name, rows in states if name in own[i]] for i, (_, states) in enumerate(state['fighters'][:len(LIVE)])]
        icons = []
        for side, rows in enumerate(state['icons']):
            live = {}
            for _, states in state['fighters']:
                for _, records in states:
                    for r in records:
                        if r[0] == 1 and r[4] == side:
                            live.setdefault(r[1], []).append((r[6], r[5]))
            mine = [(path.removeprefix(b'image/skills/').removesuffix(b'.png'), stack, show, pulses) for _, path, stack, show, _, pulses, active, _ in rows if active]
            icons.append((mine, sorted(x for v in live.values() for x in v)))
        return fighters, state['retired'], icons

    def frame(self, label, inputs=(), expect=None):
        if self.scouting:
            return self.scout_frame(inputs)
        super().frame(label, inputs, expect)
        if self.o.round_on:
            self.compare_perks(label)

    def compare_perks(self, label):
        """Modifiers, icons, attributes and variables behind this frame."""
        o = self.o
        fighters, retired, icons = self.perks_of(o.perk_state())
        busy = bool(retired or any(rows for states in fighters for _, rows in states))
        values = [o.attribute_values(i, CHANGED) for i in LIVE]
        variables = [o.variables(i) for i in LIVE] if any(self.given) else [{}, {}]
        for p in self.portables:
            where = f'w{self.w["index"]}/{label}/{p.m.name}'
            got = p.perk_state()
            mine = [[rows for _, rows in states] for states in got['fighters']] or [[], []]
            want = [[rows for _, rows in states] for states in fighters]
            require(mine == want, f'{where}: modifiers {mine} != {want}')
            require(got['retired'] == retired, f'{where}: ended {got["retired"]} != {retired}')
            for i, (rows, clocks) in enumerate(icons):
                require([r[:4] for r in got['icons'][i]] == rows, f'{where}: icons of {i} {got["icons"][i]} != {rows}')
                require(sorted(r[4:] for r in got['icons'][i]) == clocks, f'{where}: clocks of {i} {got["icons"][i]} != {clocks}')
            for i in LIVE:
                require(p.attribute_values(i) == values[i], f'{where}: attributes of {i} {p.attribute_values(i)} != {values[i]}')
                got_variables = p.variables(i) if any(self.given) else {}
                require(got_variables == variables[i], f'{where}: variables of {i} {got_variables} != {variables[i]}')
        if any(name == 'PERK_MINE_PLAYER' for mine in self.given for name, _ in mine):
            on = [o.uc.mem_read(o.obj(i) + 0x723, 1)[0] for i in LIVE]
            cooled = [(on[i], o.read32(o.obj(i) + 0x74c)) for i in LIVE]
            for p in self.portables:
                got = [p.cooled(i) for i in LIVE]
                require(got == cooled, f'w{self.w["index"]}/{label}/{p.m.name}: time of the button {got} != {cooled}')
            self.digest.update(repr(cooled).encode())
            self.stats['frames_of_a_cooling_button'] += any(on and part != 0x3f800000 for on, part in cooled)
        self.digest.update(repr([label, fighters, retired, icons, values, *([sorted(v.items()) for v in variables] if any(variables) else [])]).encode())
        self.stats['frames_with_modifiers'] += busy
        self.stats['variables'] += sum(map(len, variables))
        self.stats['icons'] += sum(len(rows) for rows, _ in icons)

    # ------------------------------------------------------------ scenes
    def begin(self):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.timeline, self.touched, self.facings = {}, AV.Counter(), AV.Counter()
        self.fight_frames, self.fights = 0, {}
        self.o.input = self.key
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {15, 16})
        self.own((0, 1))
        self.teach((PK.PLAYER, PK.OPPONENT))
        self.step = 0
        self.fired_before = Counter(self.o.fired)

    def missing(self, names):
        """Triggers no fight has executed: (key, number in the XML)."""
        rows = []
        for name in names:
            for key in ((name, 'set'),) if name in SETS else (name, (name, STEPS[name])) if name in STEPS else (name,):      # an enchantment without values does nothing
                count = len({n for k, n in self.o.trigger_places.values() if k == key})
                rows += [(key, n) for n in range(count) if (key, n) not in UNREACHABLE and not sum(self.o.fired[(key, n, side)] for side in LIVE)]
        return rows

    def close_keys(self):
        """Both fighters walk to each other and strike together, one a little later: the first one hits somebody who does not guard."""
        rng, plan = self.rng, {}
        strikes = [self.keys(n)[:2] for n in (b'HighPunch', b'HighPunch', b'UpperCut', b'LowKick', b'HighKick') if n in self.by_name and self.keys(n)]

        def keys(f):
            if self.round_now['stage'] != 2:
                held = [(i, c, 0) for at in list(plan) for i, c, on in plan.pop(at) if not on]
                return held
            if not plan:
                apart = self.middle(1) - self.middle(0)
                at = f + 1
                if abs(apart) > 100.0:
                    walk = min(20, int((abs(apart) - 80.0) / 4.0) + 4)
                    for i in LIVE:
                        code = 3 if (apart > 0) == (i == 0) else 7
                        plan.setdefault(at, []).append((i, code, 1))
                        plan.setdefault(at + walk, []).append((i, code, 0))
                    at += walk + 4
                first = rng.randrange(2)
                for i in LIVE:
                    tap, hold = rng.choice(strikes)
                    turned = (apart > 0) != (i == 0)
                    tap, hold = self.mirrored(turned, tap), self.mirrored(turned, hold)
                    start = at + (rng.randrange(3, 14) if i == first else 0)
                    plan.setdefault(start, []).extend((i, c, 1) for c in hold)
                    plan.setdefault(start + 3 * bool(hold), []).extend((i, c, 1) for c in tap)
                    plan.setdefault(start + 12, []).extend((i, c, 0) for c in (*tap, *hold))
                plan.setdefault(at + rng.randrange(34, 50), [])
            return plan.pop(f, [])
        return keys

    def middle(self, i):
        if not self.scouting:
            return super().middle(i)
        p = self.machines[0]
        return struct.unpack('<f', p.m.read(p.runtimes[i].address + p.ty['Runtime'].com.offset, 4))[0]

    def scout(self, seeds, *args, **rules):
        """The port alone, which equals the original: what happens in a fight with other numbers. Nothing is compared or counted."""
        kept, self.scouting, rows = (self.stats, self.digest, self.fights, self.selected), True, []
        self.fights = {}
        try:
            for seed in seeds:
                self.seen_now = Counter()
                self.duel(f'scout {seed}', *args, seed=seed, **rules)
                rows.append((seed, self.round_now['number'], self.round_now['over'], dict(self.seen_now)))
        finally:
            self.scouting = False
            self.stats, self.digest, self.fights, self.selected = kept
        return rows

    def scout_round(self):
        """The session of live_round() again with the numbers of another fight; the places, rounds and Tactics are those of the last real one."""
        self.rows(0, [self.by_name[b'StanceIdle']] * 4)         # the draws of the builder before its seed
        self.w = dict(self.w, index=self.index + 3, seed=self.rng.getrandbits(31))
        p = self.machines[0]
        p.given, p.file_index = self.given, self.team_index
        p.build_rounds(self.w['seed'], *p.round_args)
        p.edit('Hits', p.hits, drop_weak=1)
        self.round_now = p.round_state()

    def scout_frame(self, inputs):
        p = self.machines[0]
        p.clock = self.clock_of(self.fight_frames)
        for i, code, pressed in inputs:
            require(p.input(i, code, pressed) == AV.OK, 'scout: input')
        rc = p.fight_frame()
        require(rc == AV.OK, f'scout: frame {rc}')
        self.fight_frames += 1
        self.round_now = p.round_state()
        for target, raw in p.struck:
            flags = p.ty['HitRecord'].from_buffer_copy(raw).flags
            self.seen_now.update(['hit', *(n for n, on in zip(('', 'head', 'blocked', 'critical', 'shock'), flags) if on and n), f'open on {target}'][:None if not flags[2] else -1])
        st = p.perk_state()
        now = {(owner, identity, r[0], r[1], r[6]): r[5] for owner, states in enumerate(st['fighters']) for identity, rows in states for r in rows}
        for key in set(now) - set(self.alive):
            self.seen_now[f'{key[0]}: {key[1]} {key[2]} {key[3].decode()}'] += 1
        for key, age in now.items():
            if key in self.alive and struct.unpack('<f', struct.pack('<I', age))[0] < struct.unpack('<f', struct.pack('<I', self.alive[key]))[0]:
                self.seen_now[f'{key[0]}: {key[1]} {key[2]} {key[3].decode()} refreshed'] += 1
        for side, rows in enumerate(st['icons']):
            for img, stack, show, pulses, frames, elapsed in rows:
                if pulses > 1:
                    self.seen_now[f'icon {side}: {img.decode()} pulse'] += 1
        for side in LIVE:
            ecf_bits = p.variables(side).get(b'EffectChanceFactor', 0)
            if ecf_bits:
                ecf = struct.unpack('<f', struct.pack('<I', ecf_bits))[0]
                if 0.0 < ecf < 4.999:
                    self.seen_now[f'var {side}: ecf<5'] += 1
                elif ecf == 5.0:
                    self.seen_now[f'var {side}: ecf==5'] += 1
        for key, age in self.alive.items():
            if key not in now and (not key[4] or struct.unpack('<f', struct.pack('<I', age))[0] < key[4] - 1):
                self.seen_now[f'{key[0]}: {key[1]} {key[2]} {key[3].decode()} taken away'] += 1
                open_on = {target for target, raw in p.struck if not p.ty['HitRecord'].from_buffer_copy(raw).flags[2]}
                for side in open_on:                            # an own hit and a hit taken end it by different Triggers
                    self.seen_now[f'{key[0]}: {key[1]} {key[2]} {key[3].decode()} ended by a hit on {side}'] += 1
        self.alive = now

    scouting, alive = False, {}

    def duel(self, name, mine, theirs, frames, health=(0.5, 0.5), recover=None, team=0, thinking=False, seed=1, **rules):
        """mine, theirs: [(Perk, step)]. Keys of both fighters, or of the player against the brain. recover: {frame of a round: healths}."""
        self.given, self.team_index = (tuple(mine), tuple(theirs)), team
        brains, self.brains = self.brains, self.brains if thinking else ((0, 0), (0, 0))
        self.begun, before = self.stats['round_frames'], self.stats['decisions']
        self.rng, self.index, self.fight_frames, self.alive = random.Random(seed), 2 * seed, 0, {}       # one fight does not depend on those before
        if self.scouting:
            self.scout_round()
        else:
            self.live_round(**dict(dict(starts=AV.NEAR), **rules))
        self.rng = random.Random(seed)
        fought = after = fighting = 0
        keys = self.random_keys((0,)) if thinking else self.close_keys()
        for f in range(frames):
            if self.round_now['stage'] == 2:
                fighting += 1
                if fought != self.round_now['number']:
                    fought, fighting = self.round_now['number'], 0
                for i, value in enumerate(health if not fighting else (recover or {}).get(fighting, ())):
                    self.set_health(i, value)
            self.frame(f'{name}{f}', keys(f))
            after += self.round_now['over']
            if after > 5:
                break
        if self.scouting:
            self.given, self.team_index, self.brains = ((), ()), 0, brains
            return
        self.finish(name)
        self.fights[name].update(decisions=self.stats['decisions'] - before, mine=mine, theirs=theirs)
        self.given, self.team_index, self.brains = ((), ()), 0, brains

    def group(self, names, frames=700, tries=8, scouted=80, **rules):
        """Perks of one group on both sides, one fighter with a step of each. The port alone (it equals the original) looks at many fights
        first; then those are played against the original that show most of what no played fight has shown yet, until every Trigger has been executed."""
        plain, better = [(n, 'set' if n in SETS else 0) for n in names], [(n, STEPS.get(n, 0)) for n in names]
        title = '+'.join(n.removeprefix('PERK_') for n in names)
        if not hasattr(self, 'w'):          # the places and rules of a fight come from one real world
            self.duel('first world ', plain, plain, 2, **rules)
        found = []
        for k, sides in enumerate(((better, plain), (plain, better))):
            found += [({(k, e) for e in seen}, seen.get('hit', 0), k, seed) for seed, _, _, seen in
                      self.scout(range(1 + 1000 * k, 1 + 1000 * k + scouted), *sides, frames, **rules)]
        shown, freq = set(), Counter(e for events, _, _, _ in found for e in events)   # with the side of the step: the definition is another Perk object
        for _ in range(tries):
            best = max(found, key=lambda row: (sum(1.0 / freq[e] for e in row[0] - shown), row[1], -row[3]))
            found.remove(best)
            events, _, k, seed = best
            shown |= events
            sides = (better, plain) if k == 0 else (plain, better)
            self.duel(f'{title} {seed} ', *sides, frames, seed=seed, **rules)
            if not self.missing(names):
                return
        require(False, f'{title}: Triggers nobody executed: {self.missing(names)}; {dict(self.o.fired)}')


ALL = (*FT.ACT_1, *SETS)


class Setup:
    """What takes long and does not depend on the port: the original with its corpus, the files of the application."""
    def __init__(self, names=ALL):
        self.source = source = PK.load_world(OriginalFightTriggers)
        self.o = o = source.o
        self.settings = o.load_hit_settings()
        read_rules(o)
        source.delays = o.load_settings()
        o.load_tactics()
        o.load_perks(['PERK_BEGINNER', *names], {(n, STEPS[n]): SETS.get(n) or FT.step_values(n, STEPS[n]) for n in names if n in STEPS})
        self.packs = [PK.Pack(source, PK.LOADOUTS[0], ptr, more=PK.LOADOUTS[1:]) for ptr in (8, 4)]
        self.tactics = [TA.read_tactics(source, p) for p in self.packs]
        self.turns = {p.ptr: PK.directions(source, p) for p in self.packs}
        self.teams = HV.teams()
        self.files = {p.ptr: [FH.compile_hits(source, p, self.settings, team) for team in self.teams] for p in self.packs}
        self.tree = FT.D.pack('TREE', FT.D.TREE_VERSION, FT.D.tree(FT.definitions(names)))

    def world(self, lib, arm, hard):
        machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)] if arm else [T.NativeMachine(C.CDLL(str(lib)), 8 << 20)]
        if arm:
            AV.give_reals(machines, hard)
        TriggerWorld.perk_file = self.tree
        self.source.o.stop_round()
        world = TriggerWorld(self.source, machines, [layouts(m.ptr) for m in machines], self.packs[:len(machines)], self.turns, self.files, self.teams, hard,
                             tactics=self.tactics[0])
        for p, data in zip(world.machines, self.tactics):
            p.put_brains(data)
        self.o.fired.clear()
        world.begin()
        return world


def compile_native(root, lib, *more):
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-fno-fast-math',
             '-I', str(root / 'include')]
    subprocess.run([*flags, *more, '-shared', '-fPIC', *map(str, sorted((root / 'src').glob('*.c'))), '-lm', '-o', str(lib)], check=True)


def sanitize(setup, world, root, suffix=''):
    """engine/tests/test_fight_triggers.c under ASan and UBSan on the files of this verifier: every Perk on both sides."""
    files = [temp_path(f'triggers-{os.getpid()}{suffix}-{k}') for k in ('pack', 'player', 'enemy', 'turns', 'hits', 'perks')]
    for path, data in zip(files, (setup.packs[0].data, *world.assets[:2], setup.turns[8], setup.files[8][2], setup.tree)):
        path.write_bytes(data)
    binary = temp_path(f'test-fight-triggers-{os.getpid()}{suffix}')
    test = root / 'tests/test_fight_triggers.c'
    subprocess.run([os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-fno-fast-math',
                    '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-fno-omit-frame-pointer', '-g', '-I', str(root / 'include'),
                    *map(str, sorted((root / 'src').glob('*.c'))), str(test if test.exists() else ROOT / 'engine/tests/test_fight_triggers.c'), '-lm', '-o', str(binary)], check=True)
    run = subprocess.run([str(binary), *map(str, files)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for path in (*files, binary):
        path.unlink()
    require(run.returncode == 0, f'sanitizers: {run.stdout[-3000:]}')
    return run.stdout.strip()


def in_parts(args):
    """Every group and the fight with all of them in a process of its own, some at the same time: one fight does not depend on those before."""
    started, suffix = time.time(), '-hardfp' if args.hard_float else ''
    folder = ROOT / 'build/recovery' / f'fight-triggers{suffix}'
    folder.mkdir(parents=True, exist_ok=True)

    def alone(name):
        command = [sys.executable, __file__, *([name, '--no-sanitizer'] if name != 'together' else ['--together']), '--report-name', f'{folder.name}/{name}.json',
                   *['--hard-float'] * args.hard_float, *(['--engine', args.engine] if args.engine else [])]
        done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        print(f'--- {name}\n{done.stdout}', end='', flush=True)
        require(done.returncode == 0, f'{name} failed')
        return json.loads((folder / f'{name}.json').read_text())

    with ThreadPoolExecutor(max(1, args.jobs)) as pool:
        parts = dict(zip((*GROUPS, 'together'), pool.map(alone, (*GROUPS, 'together'))))
    first, added, rows = parts['together'], lambda key: dict(sorted(sum((Counter(p[key]) for p in parts.values()), Counter()).items())), {}
    for part in parts.values():
        require(all(part[k] == first[k] for k in ('arm_elf_sha256', 'perk_file', 'implementation_sha256')), 'parts of different builds')
        for name, triggers in part['triggers_executed'].items():
            rows[name] = dict(Counter(rows.get(name, {})) + Counter(triggers))
    report = dict(first, triggers_executed=rows, fights={k: v for p in parts.values() for k, v in p['fights'].items()}, statistics=added('statistics'),
                  original_arm_hit_counts=added('original_arm_hit_counts'), sanitizer_run=first['sanitizer_run'],
                  parts={k: p['result_sha256'] for k, p in parts.items()}, seconds=round(time.time() - started),
                  result_sha256=sha256(''.join(p['result_sha256'] for p in parts.values()).encode()))
    out = ROOT / 'build/recovery' / (args.report_name or f'fight-triggers{suffix}-validation.json')
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, frames=report['statistics']['round_frames'], hits=report['statistics']['hits'], result_sha256=report['result_sha256'], seconds=report['seconds'])))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('groups', nargs='*', help='none: all but those that are played only when asked for')
    ap.add_argument('--together', action='store_true', help='only the fight with the Perks of all these groups')
    ap.add_argument('--no-sanitizer', action='store_true', help='it runs all the Perks whatever the groups: once is enough for the parts')
    ap.add_argument('--jobs', type=int, default=4, help='groups at the same time, when none is named')
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--native', action='store_true', help='without the ARM11 build, for development')
    ap.add_argument('--engine', help='folder of an engine with out/*.elf, for development')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    if not args.groups and not args.together and not args.native:
        in_parts(args)
        return
    args.groups = args.groups or list(GROUPS)
    if set(args.groups) & set(ASKED):
        more = {**WHIRL_SET, **(STEEL_SET if 'steel' in args.groups else {}), **(LEAP_SET if 'leap' in args.groups else {}), **(SAVING_SET if 'saving' in args.groups else {}),
                **(TITAN_SET if 'shield' in args.groups else {}), **(AREA_SET if 'area' in args.groups else {}), **(MINE_SET if 'mine' in args.groups else {})}
        require(not {'steel', 'leap'} <= set(args.groups), 'steel and leap give one perk different values')
        UNREACHABLE.update((('PERK_STEEL_FOOT', 'set'), n) for n in ((2, 3) if 'steel' in args.groups else (0, 1)))
        SETS.update(more)
        STEPS.update((name, 'set') for name in more)
    started, suffix = time.time(), '-hardfp' if args.hard_float else ''
    root = ROOT / (args.engine or 'engine')
    lib = temp_path(f'libsf2-fight-triggers-{os.getpid()}{suffix}.so')
    compile_native(root, lib)
    arm = (root / 'out' if args.engine else ROOT / os.environ.get('SF2_ARMV6K', 'build/recovery/armv6k')) / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    setup = Setup(tuple(dict.fromkeys((*ALL, *more, *(n for g in args.groups if g in ASKED for n in ASKED[g][0])))) if set(args.groups) & set(ASKED) else ALL)
    world = setup.world(lib, None if args.native else arm, args.hard_float)
    o = setup.o
    checked = [n for g in args.groups for n in {**GROUPS, **ASKED}[g][0]]
    if args.together:                   # the places and rules of a fight come from one real world
        world.duel('first world ', *[[(n, 'set' if n in SETS else 0) for n in checked]] * 2, 2)
    for g in args.groups if not args.together else ():
        names, rules = {**GROUPS, **ASKED}[g]
        world.group(names, **rules)
        print(g, {k: v for k, v in o.fired.items() if (k[0][0] if isinstance(k[0], tuple) else k[0]) in names}, flush=True)
    if len(args.groups) > 1:            # everything at once, against the brain of the application
        world.duel('together', [(n, STEPS.get(n, 0)) for n in checked], [(n, 0) for n in checked], 700, team=2, thinking=True)
    rows = {}
    for (k, n, side), v in sorted(o.fired.items(), key=str):
        name, step = k if isinstance(k, tuple) else (k, 0)
        rows.setdefault(name, {})[f'{"step " + str(step) if step else "definition"}, Trigger {n}, {"opponent" if side else "player"}'] = v
    lib.unlink()
    # that test wants a fight with an end, and with PERK_TITAN alone nobody is hit
    sanitizer = 'not run' if args.groups == ['titan'] or args.no_sanitizer else sanitize(setup, world, root, suffix)
    print(sanitizer, flush=True)
    stats = world.stats
    paths = ['engine/src/fight_triggers.c', 'engine/include/sf2/fight_triggers.h', 'engine/src/fight_hit.c', 'engine/src/fight_round.c', 'engine/src/fight_cycle.c',
             'engine/src/perk_manager.c', 'engine/src/perk_modifier.c', 'engine/src/perk_trigger.c', 'engine/src/perk_interpreter.c', 'engine/src/data_tree.c',
             'tools/sf2_fight_triggers.py', 'tools/sf2_fight_triggers_oracle.py', 'tools/verify-fight-triggers.py', 'tools/verify-fight-perks.py']
    where = lambda p: root / p.removeprefix('engine/') if p.startswith('engine/') else ROOT / p
    if args.native:
        print(json.dumps({k: int(v) for k, v in sorted(stats.items())}))
        return
    report = dict(
        status='pass', step='fight-triggers', hard_float=args.hard_float, engine=str(root.relative_to(ROOT)), arm_elf_sha256=sha256(arm.read_bytes()),
        perks=checked, steps={k: v for k, v in STEPS.items() if k in checked}, triggers_executed=rows, fights=world.fights,
        statistics={k: int(v) for k, v in sorted(stats.items())}, perk_file=dict(bytes=len(setup.tree), sha256=sha256(setup.tree)),
        sanitizer_run=sanitizer, perk_block_bytes={p.m.name: p.block_bytes for p in world.machines}, original_arm_boundaries={k: hex(v) for k, v in TRIGGER_BOUNDARIES.items()},
        original_arm_hit_counts=o.trigger_hits, seconds=round(time.time() - started), result_sha256=world.digest.hexdigest(),
        implementation_sha256={p: sha256(where(p).read_bytes()) for p in paths})
    out = ROOT / 'build/recovery' / (args.report_name or f'fight-triggers{suffix}-validation.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, frames=stats['round_frames'], hits=stats['hits'], result_sha256=report['result_sha256'], seconds=report['seconds'])))


if __name__ == '__main__':
    main()
