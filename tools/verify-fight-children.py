#!/usr/bin/env python3
"""Fights with thrown weapons against the original ARM code (docs/FIGHT_CHILDREN.md).

Two fighters of sf2_weapons.py that hold a ranged weapon. Every frame is one whole 0x4a4165f4 with CreatePlayer 0x4a49a410, the
update of the child, its hits and its end inside (sf2_fight_children_oracle.py), against one sf2_fight_session_frame on native C and
ARM11. Compared after every frame, beyond everything verify-fight-weapons.py compares for the fighters, the candidates, the events,
the generator and the order of the models: for every child its ModelAnimation with the working frames, intervals and edges, every
node, the center of mass, physics, the controller, the contexts of the conditions, the hit fields, its relations, its sets and the
links of its points; and which children exist.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import struct
import subprocess
import sys
import time

import sf2_battles as B
import sf2_fight_battles_assets as BA
import sf2_fight_tactic_tables as TT
import sf2_weapons as W
from sf2_fight_ai_oracle import TABULAR_TYPE
from sf2_fight_children_oracle import CHILD_BOUNDARIES, COUNT, FIRST, SLOTS, OriginalFightChildren
from sf2_model_assets import compile_model_scene
from sf2_move_context_manager_oracle import MANAGER
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_weapons', ROOT / 'tools/verify-fight-weapons.py')
WV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(WV)
TV, P, AV, HV, PK, FH, TA, T, V, F, require, LIVE, K = WV.TV, WV.P, WV.AV, WV.HV, WV.PK, WV.FH, WV.TA, WV.T, WV.V, WV.F, WV.require, WV.LIVE, WV.K
NONE = 0xffffffff
RANGED, MAGIC = 15, 16                          # the keys of <Key Type="Ranged"> and "Magic"
CHILDREN = range(FIRST, FIRST + COUNT)
UNSET = ((44, 4), (56, 4), (72, 4), (240, 4), (260, 1))
# id -> (the Warrior, its ranged weapon, the ranged weapon of the player[, its Tactic: its own brain throws])
CASES = {'shuriken': (('ZONE_1', 'Tournament', '1'), 'RANGED_THROWING_DAGGERS', 'RANGED_SHURIKENS'),
         'kunai': (('ZONE_1', 'Tournament', '6'), 'RANGED_SHURIKENS', 'RANGED_THROWING_DAGGERS'),
         # the player throws, the opponent has nothing to throw and dodges by the tables of the missile
         'dodge': (('ZONE_1', 'Tournament', '6'), None, 'RANGED_SHURIKENS', 'Standard'),
         # magic: the same Action CreatePlayer behind another key, which is open while the fighter holds a charge
         'arrow': (('ZONE_1', 'Tournament', '1'), None, 'MAGIC_LIGHTNING_ARROW'),
         'ball': (('ZONE_1', 'Tournament', '6'), 'MAGIC_WATER_BALL', 'MAGIC_FIRE_BALL'),
         'chakram': (('ZONE_1', 'Tournament', '1'), None, 'RANGED_CHAKRAM'),
         'pillar': (('ZONE_1', 'Tournament', '1'), 'MAGIC_FIRE_PILLAR', 'MAGIC_ENERGY_BALL'),
         'bombs': (('ZONE_1', 'Tournament', '6'), 'MAGIC_MASS_BOMB', 'MAGIC_BOMB'),
         # act 5, the magic of the Widow (ZONE_5 BOSS_HUNTRESS)
         'ice': (('ZONE_1', 'Tournament', '1'), 'MAGIC_ICE_PINS', 'MAGIC_ICE_BALL'),
         # the interlude
         'wave': (('ZONE_1', 'Tournament', '1'), 'MAGIC_FIRE_SPLASH', 'MAGIC_WAVE'),
         'arrow-dodge': (('ZONE_1', 'Tournament', '6'), None, 'MAGIC_LIGHTNING_ARROW', 'Standard'),
         'lynx': (('ZONE_1', 'BOSS_LYNX', '6', 1), 'RANGED_SHURIKENS', None, 'Lynx_Ranged')}
# Of act 7; they run only when they are named.
CASES_7 = {'saw': (('ZONE_1', 'Tournament', '1'), None, 'RANGED_CIRCULAR_SAW'),
           'blaster': (('ZONE_1', 'Tournament', '1'), None, 'RANGED_BLASTER'),
           'mine': (('ZONE_1', 'Tournament', '1'), None, 'RANGED_SUPER_MINE'),
           'harpoon': (('ZONE_1', 'Tournament', '1'), None, 'RANGED_TITANS_HARPOON'),
           'ray': (('ZONE_1', 'Tournament', '1'), 'MAGIC_ACID_CLOUD', 'MAGIC_DEATH_RAY'),
           'aura': (('ZONE_1', 'Tournament', '1'), 'MAGIC_SAWMILL', 'MAGIC_FIRE_AURA')}


# What makes a second player beside the thrown one (sf2_weapons.MAKING_RANGED): the Names of both CreatePlayer.
SECOND = {'CircularSaw': (b'CircularSawModel', b'CircularSawEffect'), 'Blaster': (b'Blaster', b'BlasterEffect')}


def owner(c):
    return OriginalFightChildren.columns[(c - FIRST) // SLOTS][0]


def layouts(ptr, tabular):
    ty = (TV if tabular else AV).layouts(ptr)
    W32, A, B8 = C.c_uint32, ty['P'], C.c_uint8
    Z = C.c_uint64 if ptr == 8 else W32

    def struct_of(name, fields):
        ty[name] = type(name, (C.Structure,), {'_fields_': fields})
    struct_of('ChildSpec', [('model', A), ('size', Z), ('sprites', A), ('item', ty['Text']), ('loadout', W32), ('fighter', W32)])
    struct_of('ChildRoom', [('arrays', A * 6), ('storage', ty['FightStorage']), ('sets', A * 2), ('move_buckets', A * 14),
                            ('trigger_buckets', A * 13), ('mods', ty['Storage'])])
    struct_of('Child', [('body', ty['Fighter']), ('input', B8 * 5564), ('info', ty['Rating']), ('info_rest', Z * 10), ('hurt', ty['HitModel']), ('parent', ty['ActorView']),
                        ('enemy', ty['ActorView']), ('room', ty['ChildRoom']), ('spec', W32), ('fighter', W32), ('serial', W32), ('alive', B8),
                        ('started', B8), ('doomed', B8), ('reserved', B8)])
    struct_of('Children', [('session', A), ('kinds', A), ('slots', A)])
    struct_of('ChildView', [('runtime', A), ('model', A), ('fighter', W32), ('spec', W32), ('serial', W32), ('shown', W32)])
    return ty


class ChildMachine(WV.WeaponMachine):
    """The slots of the children behind the numbers 4.. of the original."""
    specs, child_slots, memory = (), None, None

    def give(self):
        (P.PerkMachine if self.tables is None else TV.TableMachine).give(self)

    def enemy_tracker(self, i):
        return (P.PerkMachine if self.tables is None else TV.TableMachine).enemy_tracker(self, i)

    def give_specs(self, specs):
        """[(SFM1, loadout, fighter, b'Ranged' or b'Magic')]."""
        v, ty = self.vault, self.ty
        rows = [ty['ChildSpec'](WV.HV.alloc(v, data), len(data), 0, F.F.text(v, ty['Text'], slot), loadout, fighter) for data, loadout, fighter, slot in specs]
        self.specs, self.spec_rows = WV.HV.alloc(v, b''.join(map(bytes, rows))), rows

    def build_rounds(self, *args):
        self.child_slots = None
        super().build_rounds(*args)
        m = self.m
        call = getattr(m, 'call')
        require(call('sf2_fight_children_size', 'ppup', self.session, self.specs, len(self.spec_rows), self.block_size) == HV.OK, f'{m.name}: size of the children')
        size = int.from_bytes(m.read(self.block_size, m.ptr), 'little')
        if self.memory is None:
            self.memory, self.child_bytes = self.vault.alloc(size), size
        require(size == self.child_bytes, 'the size of the children changed')
        m.write(self.memory, b'\xcd' * size)
        rc = call('sf2_fight_session_give_children', 'ppupp', self.session, self.specs, len(self.spec_rows), self.memory, size)
        require(rc == HV.OK, f'{m.name}: children rc={rc}')
        ty = self.ty
        self.child_slots = self.get('Children', self.memory).slots
        require(self.get('Children', self.memory).session == self.session, 'Sf2FightChildren layout')
        dummies = self.dummies
        self.models = self.models[:2] + dummies + [self.child(c) + ty['Child'].body.offset + ty['Fighter'].model.offset for c in CHILDREN]
        self.runtimes = self.runtimes[:2] + [None] * (2 + COUNT)
        self.st['inputs'] = self.st['inputs'][:2] + [0, 0] + [self.child(c) + ty['Child'].input.offset for c in CHILDREN]
        self.views = self.views[:2] + [None] * 2 + [self.field('points', c) for c in CHILDREN]
        self.st['objects'] = self.st['objects'][:4] + [self.field('owned', c) for c in CHILDREN]

    def child(self, c):
        """The port has slots for every row of its specs, the original numbers of this verifier for every fighter: those of a
        fighter who throws nothing lie behind all the slots, where no child ever is."""
        throwers = [row.fighter for row in self.spec_rows]
        rows = list(LIVE) if len(set(throwers)) < len(throwers) else throwers + [i for i in LIVE if i not in throwers]       # two things of one thrower: a pair each
        return self.child_slots + (rows.index((c - FIRST) // SLOTS) * SLOTS + (c - FIRST) % SLOTS) * C.sizeof(self.ty['Child'])

    def field(self, name, i=None, inner=None):
        if i is None or i < FIRST:
            return super().field(name, i, inner)
        at = self.child(i)
        return at + self.ty['Child'].input.offset if name == 'input' else at + self.ty['Child'].body.offset + getattr(self.ty['Fighter'], name).offset

    def hit_model(self, i):
        return super().hit_model(i) if i < FIRST else self.child(i) + self.ty['Child'].hurt.offset

    def _hit(self, context, contact):
        """The place of a model among Sf2Fight.models moves when a child is gone: numbers of this verifier instead."""
        super()._hit(context, contact)
        models = self.get('Fight', self.get('Round', self.round).fight).models
        number = lambda i: self.models.index(int.from_bytes(self.m.read(models + i * self.m.ptr, self.m.ptr), 'little'))
        self.touches[-1] = (number(self.touches[-1][0]), number(self.touches[-1][1]), *self.touches[-1][2:])

    # -------------------------------------------------------- state
    def children(self):
        """The numbers of the children in the order of Sf2Fight.models, and the public view of them."""
        m, size = self.m, C.sizeof(self.ty['ChildView'])
        if not hasattr(self, 'view_at'):
            self.view_at = self.vault.alloc(8 * size)
        count = m.call('sf2_fight_session_children', 'ppu', self.session, self.view_at, 8)
        out = []
        for k in range(count):
            v = self.get('ChildView', self.view_at + k * size)
            c = self.models.index(v.model)
            require(v.runtime == self.field('runtime', c) and v.fighter == owner(c), 'view of a child')
            self.runtimes[c] = self.get('Runtime', v.runtime)
            self.runtimes[c].address = v.runtime
            out.append(c)
        return out

    def child_state(self, c):
        ty, u = self.ty, self.get('UModel', self.models[c])
        own, row = self.get('Owned', self.field('owned', c)), self.get('Child', self.child(c))
        producer = self.get('ProdModel', self.models[c])
        pend = struct.unpack('<2I', self.m.read(self.models[c] + ty['UModel'].live.offset + 4, 8))
        index = lambda p: self.models.index(p)
        name = own.context.ctx.model_name
        return dict(parent=index(producer.parent), enemy=self.st['objects'].index(own.model.enemy), other=index(u.other), stage=own.model.stage & NONE,
                    started=row.started, kind=own.context.kind, name=self.m.read(name.data, name.length) if name.length else b'',
                    impulse=bytes(row.hurt.impulse_scale), rating=row.hurt.scales[1], pending=pend)


    def charge(self, i):
        """A full charge of magic: +0x6ec and +0x6f0."""
        self.edit('HitModel', self.hit_model(i), magic=0)
        at = self.field('owned', i) + self.ty['Owned'].model.offset + self.ty['Model'].bullets.offset
        self.m.write(at, struct.pack('<I', 1))


class ChildWorld:
    """Mixed into the worlds of verify-fight-weapons.py."""
    specs, seen_children = (), ()
    keys_of_throw = (RANGED, RANGED)            # what each fighter presses to throw

    def charge(self, i):
        self.o.put32(self.o.obj(i) + 0x6ec, 0)
        self.o.put32(self.o.obj(i) + 0x6f0, 1)
        for p in self.portables:
            p.charge(i)

    def frame(self, label, inputs=(), expect=None):
        """A fixture: whoever is about to press Magic has his charge (the charge by hits is compared by verify-fight-hit.py)."""
        for i, key, down in inputs:
            if key == MAGIC and down and self.o.round_on:
                self.charge(i)
        self.child_frame(label, inputs, expect)

    def make_machine(self, m, ty, pack):
        machine = ChildMachine(m, ty, pack, self.assets[:2], self.turn_files[m.ptr], self.hit_files_of[m.ptr], self.hard)
        machine.give_specs(self.specs)
        return machine

    def live_round(self, **rules):
        self.edges = self.edges[:4] + [{} for _ in CHILDREN]
        self.ring_now = rules.get('ring', self.location['ring'])
        w = super().live_round(**rules)
        for rows in (self.before_rows,):
            rows += [{} for _ in range(2 + COUNT)]
        return w

    def arm_minds(self, tactics):
        super().arm_minds(tactics)
        self.o.arm_children(self.ring_now)
        for d in self.moves:        # the stand reloads models without a parent: 0x4a494a7c then writes the node 0 for good. In the game only children, whose parent is there (0x4a49b628), have such Moves
            if self.o.read32(d['info'] + 0xb0) == 3 and self.o.read32(d['info'] + 0x6c) == 1:
                self.o.uc.mem_write(d['info'] + 0x78, b'\xff' * 8)

    # ------------------------------------------------------------ inherited readers
    def expected(self, i, ended):
        """Words of a new ModelAnimation the constructor leaves as the heap gave them (the fill of the oracle, 0xa5): 0 in the port."""
        out = super().expected(i, ended)
        if i in CHILDREN:
            image = bytearray(out['animation'])
            for at, size in UNSET:
                if image[at:at + size] == b'\xa5' * size:
                    image[at:at + size] = bytes(size)
                    self.stats['unset_words'] += 1
            out['animation'] = bytes(image)
        return out

    def original_enemy_tracker(self, i):
        return (TV.TableWorld if self.tabular else P.PerkWorld).original_enemy_tracker(self, i)

    def full_snapshot(self):
        """The candidate table has a row for every model of the last update."""
        self.w['order'] = [None] * len(self.o.read_candidates_table())
        return super().full_snapshot()

    def number_edges(self, c):
        begin, end = struct.unpack('<2I', self.o.uc.mem_read(self.o.obj(c) + 0x3f8 + 0x58, 8))
        self.edges[c].update({self.o.read32(p): k for k, p in enumerate(range(begin, end, 4))})

    def original_hit(self, i):
        out = self.o.hit_state(i)
        if out['record']:
            r = out['record']
            target = self.edges[i]
            r['target_edge'] = target[r['target_edge']] + 1 if r['target_edge'] else 0
            mine = next((e for e in self.edges if r['attacking_edge'] in e), None)
            r['attacking_edge'] = mine[r['attacking_edge']] + 1 if r['attacking_edge'] else 0
            r['move'] = self.identity(r['move'])
        return out

    def touch(self, t):
        o = self.o
        i = next(k for k in (*LIVE, *CHILDREN) if o.obj(k) == t['attacker'])
        if i in LIVE:
            return super().touch(t)
        target = owner(i) ^ 1
        require(t['target'] == o.obj(target) and t['spent'] == t['attack'], 'touch of a child')
        self.number_edges(i)
        edge = lambda k, p: self.edges[k][p] + 1 if p else 0
        self.stats['child_touches'] += 1
        name = self.history_name(i)
        if name and self.watch_births.get(i, ('',))[0] != name:
            self.flown[name] += 1
            self.watch_births[i] = (name, False)
        return (i, target, self.attack_rows(i)[t['attack']], int(bool(t['ignored'])), (edge(target, t['edges'][0]), edge(i, t['edges'][1])), t['place'])

    # ------------------------------------------------------------ frames
    def child_frame(self, label, inputs=(), expect=None):
        o = self.o
        watch = self.watch_births
        super().frame(label, inputs, expect)
        if not o.round_on:
            return
        here = o.fight_children()
        managed = [o.obj(c) for c in (*LIVE, *here)]
        require(o.words(MANAGER + 0x24)[:len(managed)] == managed, f'{label}: models of the MoveManager')
        rows = []
        for c in here:
            self.number_edges(c)
            ended = int(bool(o.ends.count(o.obj(c))))
            state = o.child_state(c)
            state['pending'] = (self.identity(state['pending'][0]), state['pending'][1])
            rows.append((self.expected(c, ended), self.original_context(c), self.original_hit(c), state))
        for p in self.portables:
            where = f'w{self.w["index"]}/{label}/{p.m.name}'
            require(p.children() == here, f'{where}: children {p.children()} != {here}')
            unlike = []
            for c, (live, context, hit, state) in zip(here, rows):
                got = p.live_state(c)
                image = bytearray(got['animation'])               # turn and turn_node of Sf2AnimStep: <Rotation> of the Move, which the original reads from the Move itself
                image[49:51] = bytes(2)
                got = {**got, 'animation': bytes(image)}
                unlike += [f'child {c} {key} {self.show(key, got[key], value)}' for key, value in live.items() if key != 'nodes' and got[key] != value]
                for what, mine, theirs in (('context', p.context(c), context), ('state', p.child_state(c), state)):
                    if mine != theirs:
                        unlike.append(f'{what} of child {c} {HV.U.difference(mine, theirs)}')
                if p.hit_state(c) != hit:
                    unlike.append(f'hit fields of child {c} {self.unlike(p.hit_state(c), hit)}')
                try:
                    self.compare_nodes(p, c, got['nodes'], live['nodes'], where)
                except RuntimeError as error:
                    unlike.append(str(error))
            require(not unlike, f'{where}: ' + '; '.join(unlike))
        for c in [c for c in here if c not in self.seen_children or c in o.births]:
            self.child_sets(label, c)
        self.seen_children = here
        st = self.stats
        st['children'] += len(o.births)
        st['children_gone'] += len(o.deaths)
        st['child_frames'] += len(here)
        st['most_children'] = max(st['most_children'], len(here))
        for c, row in zip(here, rows):
            name = self.history_name(c)
            if name and watch.get(c) != (name, c in o.births):
                self.flown[name] += watch.get(c, ('',))[0] != name
                watch[c] = name, False
        for c in o.deaths:
            watch.pop(c, None)
        self.digest.update(json.dumps([label, here, o.births, o.deaths, [row[1:] for row in rows], [sha256(b''.join(row[0]['nodes'])) for row in rows]],
                                      default=lambda b: b.hex()).encode())

    def child_sets(self, label, c):
        """The sets and the buckets of a child after its birth, and the caches of every point of the pack."""
        o, w = self.o, self.w
        arms = [d['arm'] for d in self.triggers]
        s = o.read_set(c)
        want = dict(moves=[w['arm_move'][a] for a in s['moves']], triggers=[self.trigger_ids.index(arms.index(a)) for a in s['triggers']],
                    move_buckets=[[w['arm_move'][a] for a in b] for b in s['move_buckets']],
                    trigger_buckets=[[self.trigger_ids.index(arms.index(a)) for a in b] for b in s['trigger_buckets']])
        for p in self.portables:
            p.sets = p.sets[:2] + [0, 0] + [p.field('set', k) for k in CHILDREN]
            got = p.sets_of(c)
            for key, value in want.items():
                require(got[key] == value, f'{label}/{p.m.name}: {key} of child {c} {HV.U.difference(got[key], value)}')
        self.compare_points([q['address'] for n in self.pack.chosen[0] for q in self.owned_points(self.moves[n])] +
                            [q['address'] for n in self.trigger_ids for q in self.owned_points(self.triggers[n])])

    # ------------------------------------------------------------ scenes
    def battle(self, name, rules, cheat, long):
        self.by_name = {d['name']: k for k, d in enumerate(self.moves)}
        self.timeline, self.touched, self.facings, self.kinds, self.flown = {}, AV.Counter(), AV.Counter(), AV.Counter(), AV.Counter()
        self.fight_frames, self.fights, self.watch_births, self.step, self.team_index = 0, {}, {}, 0, 0
        self.o.input = self.key
        used = [self.keys_of(self.full_move(k)['conditions']) for k in self.pack.chosen[0]]
        self.key_codes = sorted({c for keys in used if keys for c in (*keys[0], *keys[1])} | {RANGED, MAGIC})
        self.own((0, 0))
        self.teach((0, 1))
        self.location = dict(ring=rules['ring'], starts=rules['starts'], rounds=rules['rounds'], seconds=rules['seconds'], recovery=rules['recovery'])
        middle = sum(rules['ring']) / 2
        apart = lambda gap: ((middle - gap / 2, -94.0, 0.0), (middle + gap / 2, -94.0, 0.0))
        self.brains = ((0, 0), (0, 0))
        if self.thinks:
            return self.brain_throws(name, cheat, long, apart)
        # One throws, the other stands: far, near, then both at once; a knockout by a missile; a missile that meets nobody.
        reach = 230.0 if name == 'aura' else 560.0               # the fire stays around its owner: from further off it meets nobody
        self.scene(f'{name}: far', 420, self.throws({0: 5}), apart(760.0))
        self.scene(f'{name}: near', 420, self.throws({1 if self.o.missiles[1] else 0: 5}), apart(230.0))
        self.scene(f'{name}: both', 520, self.throws({0: 5, 1: 23}), apart(reach))
        self.scene(f'{name}: over the head', 520, self.jumps(), apart(700.0))
        self.scene(f'{name}: the last one', 900, self.throws({0: 5}), apart(reach), health=(1.0, 0.02))
        self.fight(f'{name}: random keys', 1600 if long else 900, self.random_throws(), starts=apart(min(reach, 420.0)), health=(0.6, 0.6))
        beam = name in ('ray', 'aura')                          # a beam over the whole arena and a fire around its owner: no throw of these scenes meets nobody
        require(self.stats['child_touches'] > (1 if name == 'aura' else 2 if name in CASES_7 else 3) and (self.missed or beam), f'{self.stats["child_touches"]} hits, {self.missed} misses')
        return dict(fights=self.fights, played=dict(sorted(self.selected.items())), flown=dict(sorted(self.flown.items())))

    thinks = False

    def brain_throws(self, name, cheat, long, apart):
        """The Tactic decides to throw: the weight of RangedPlayer in tacticSettings.xml has AnimationFactors."""
        self.brains = ((0, 0), (1, cheat))
        if not self.o.missiles[1]:
            return self.brain_dodges(name, long, apart)
        self.fight(f'{name}: the player stands', 1500 if long else 800, lambda f: [], starts=apart(700.0), health=(1.0, 1.0))
        self.fight(f'{name}: the player walks and strikes', 1600 if long else 900, self.random_throws(), starts=apart(600.0), health=(1.0, 1.0))
        thrown = sum(n for move, n in self.flown.items() if move.endswith('Weapon'))
        require(thrown > 1 and self.stats['child_touches'], f'the brain threw {thrown} times, {self.stats["child_touches"]} hits: {dict(self.selected)}')
        return dict(fights=self.fights, played=dict(sorted(self.selected.items())), flown=dict(sorted(self.flown.items())), thrown=thrown)

    def brain_dodges(self, name, long, apart):
        """DodgeMissilesChance: 0x4a442960 and 0x4a447ac0 before every other way to answer."""
        hits = self.o.child_hits
        self.fight(f'{name}: from afar', 2400 if long else 1300, self.throws({0: 5}), starts=apart(760.0), health=(1.0, 1.0))
        self.fight(f'{name}: near', 1600 if long else 700, self.throws({0: 5}), starts=apart(330.0), health=(1.0, 1.0))
        self.fight(f'{name}: the player walks and throws', 1600 if long else 900, self.random_throws(), starts=apart(600.0), health=(1.0, 1.0))
        require(hits['threat'] and hits['missile_dodges'], f'no dodge of a missile: {hits}')
        return dict(fights=self.fights, played=dict(sorted(self.selected.items())), flown=dict(sorted(self.flown.items())), dodges=hits['missile_dodges'])

    missed = 0

    only = None

    def scene(self, name, frames, keys, starts, health=(1.0, 1.0)):
        if self.only and not name.endswith(self.only):
            return
        self.begun = self.stats['round_frames']
        self.live_round(starts=starts)
        fought, since = 0, 0
        for f in range(frames):
            on = self.round_now['stage'] == 2 and self.round_now['number'] == 1
            if on and not fought:
                fought = 1
                for i in LIVE:
                    self.set_health(i, health[i])
            before = self.stats['child_touches']
            self.frame(f'{name}{f}', keys(since) if on else [])
            since += on
            self.missed += len(self.o.deaths) if before == self.stats['child_touches'] and on else 0
            if self.round_now['number'] > 1 and self.round_now['label'][2] > 30:
                break
        self.finish(name)

    def throws(self, at):
        """{fighter: the frame of its first throw}; another one behind every landing."""
        def keys(f):
            out = []
            for i, first in at.items():
                k = (f - first) % 130
                if f >= first:
                    out += [(i, self.keys_of_throw[i], 1)] if k == 0 else [(i, self.keys_of_throw[i], 0)] if k == 6 else []
            return out
        return keys

    def jumps(self):
        """The other one jumps (or ducks for magic) while the missile flies."""
        at, code, hold = (56, 5, 16) if self.keys_of_throw[0] == MAGIC else (44, 1, 12)
        def keys(f):
            k = (f - 5) % 130
            return [] if f < 5 else [(0, self.keys_of_throw[0], 1)] if k == 0 else [(0, self.keys_of_throw[0], 0)] if k == 6 else [(1, code, 1)] if k == at else [(1, code, 0)] if k == at + hold else []
        return keys

    def random_throws(self):
        plain, rng = self.random_keys(LIVE), self.rng
        held = {}

        def keys(f):
            out = [row for row in plain(f) if row[1] not in (RANGED, MAGIC)]
            for i in LIVE:
                if i in held and held[i] <= f:
                    del held[i]
                    out.append((i, self.keys_of_throw[i], 0))
                elif i not in held and rng.random() < .03:
                    held[i] = f + 5
                    out.append((i, self.keys_of_throw[i], 1))
            return out
        return keys


def pair_rows(mine, theirs, opponent_perks=PK.OPPONENT_PERKS):
    """Both loadouts, both after the loss of the weapon, then what each of them throws."""
    weapons, rows = W.battle_loadouts(mine, theirs, (), opponent_perks)
    items = tuple(W.ranged(row) if W.ranged(row) is not None else W.magic(row) for row in (mine, theirs))
    rows = [W.with_ranged(row, items[n % 2]) for n, row in enumerate(rows)]
    return weapons, rows, items


def team_of(where, start):
    """sf2_battles.team with the rules as run_act of verify-fight-weapons.py reads them: (fighters, the rules that are not ported)."""
    factors, _, left_out = W.battle_rules(where[:3])
    attributes, align, factor = B.opponent(where, (factors['Player'], factors['Bot']))
    mine = dict(start)
    if factors['Player']:
        mine[b'DamageFactor'] = factor
    return [(1, list(mine.items()), []), (0, attributes, align)], left_out


def run_case(name, where, theirs_ranged, mine_ranged, tactic, hard, long, lib, arm):
    started = time.time()
    mine = W.worn([*W.PLAYER_ITEMS, *([mine_ranged] if mine_ranged else [])])
    theirs = dict(B.items(where), **({W.catalogue()[theirs_ranged].get('Type'): W.catalogue()[theirs_ranged]} if theirs_ranged else {}))
    weapons, rows, items = pair_rows(mine, theirs)
    OriginalFightChildren.held = weapons
    record = lambda item, kind: (kind, item.get('SubType', '').encode(), item.get('Name').encode(), item.get('Model', '').encode())
    OriginalFightChildren.missiles = tuple((record(W.catalogue()[W.BONES[item.get('Type')]], b'Skeleton'), record(item, b'Weapon')) if item is not None else None for item in items)
    throwers = [(i, item) for i, item in enumerate(items) if item is not None]
    second = SECOND.get(items[0].get('SubType')) if items[0] is not None and items[1] is None else None
    if second:
        more = W.catalogue()[W.MAKING_RANGED[items[0].get('SubType')][0][1]]
        throwers.append((0, more))
        OriginalFightChildren.columns = tuple((0, name) for name in second)
        OriginalFightChildren.missiles = (OriginalFightChildren.missiles[0], (record(W.catalogue()[W.MISSILE], b'Skeleton'), record(more, b'Weapon')))
    kids = [W.child_loadout(item) for _, item in throwers]
    V.SCENE_FILES = (tuple(map(str, W.models(mine))), tuple(map(str, W.models(theirs))), *V.SCENE_FILES[2:])
    machines = [T.NativeMachine(C.CDLL(str(lib)), 8 << 20), T.ArmMachine(arm)]
    AV.give_reals(machines, hard)
    WV.patient(machines[1])
    with BA.fighting(where[:3]):
        source = PK.load_world(OriginalFightChildren)
        o = source.o
        settings = o.load_hit_settings()
        rules = P.read_rules(o)
        source.delays = o.load_settings()
        o.load_tactics()
        o.load_perks(['PERK_BEGINNER', *[p.decode() for p in PK.OPPONENT_PERKS]])
        packs = [PK.Pack(source, rows[0], m.ptr, more=(*rows[1:], *kids), unarmed=W.BARE) for m in machines]
        kept = TA.warrior
        if tactic:
            TA.warrior = lambda: (tactic, 0)
        try:
            tactics = [TA.read_tactics(source, p) for p in packs]
        finally:
            TA.warrior = kept
        tabular = o.read_tactic(tactics[0]['name'])['type'] == TABULAR_TYPE
        names, numbers = W.tables_of(weapons, rows)
        compiled = [TT.compile_tables(source, p, tactics[0]['name'], names, numbers) for p in packs] if tabular else []
    turns = {p.ptr: PK.directions(source, p) for p in packs}
    def with_damage(row, item):
        if item is None:
            return row
        name = f'{item.get("Type")}Damage'
        return [(k, v) for k, v in row if k != name.encode()] + [(name.encode(), int(item.get(name)))]
    fighters, left_out = team_of(where, FH.starting_attributes())
    team = [(p, with_damage(a, item), r) for (p, a, r), item in zip(fighters, items)]
    files = {p.ptr: [FH.compile_hits(source, p, settings, team, [w[1] for w in weapons])] for p in packs}
    kind = type('World', (ChildWorld, WV.WeaponWorld if tabular else WV.RandomWeaponWorld), {})
    every = tuple(dict.fromkeys(i for row in (*rows, *kids) for i in row[0]))
    kind.rows_of = rows
    kind.act_team = [*rows[:2], *[(every, 10, PK.OPPONENT_PERKS, ())] * 2]      # the places of the world without a fighter: every Move of the pack
    require(list(PK.select(source, kind.act_team[2])[0]) == list(packs[0].chosen[0]), 'all loadouts together give other Moves than the pack')
    kind.thinks = bool(tactic)
    kind.specs = [(compile_model_scene(W.child_models(item)), len(rows) + n, i, (item.get('Type') if item.get('Type') in W.BONES else item.get('Name')).encode()) for n, (i, item) in enumerate(throwers)]
    kind.keys_of_throw = tuple(MAGIC if item is not None and item.get('Type') == 'Magic' else RANGED for item in items)
    world = kind(source, machines, [layouts(m.ptr, tabular) for m in machines], packs, turns, files, [team], hard, tactics=tactics[0])
    o.add_files([p.name for _, item in throwers for p in W.child_models(item)])
    if tabular:
        world.give_tables(compiled)
    for p, data in zip(world.machines, tactics):
        p.put_brains(data)
    prepared = time.time() - started
    out = world.battle(name, rules, tactics[0]['cheat'], long)
    st = world.stats
    row = dict(out, where='/'.join(map(str, where)), ranged=[i.get('Name') if i is not None else None for i in items], weapons=[w[0].decode() for w in weapons], tactic=tactics[0]['name'], not_ported=left_out,
               frames=int(st['round_frames']), hits=int(st['hits']), **{k: int(st[k]) for k in ('children', 'children_gone', 'child_frames', 'most_children', 'child_touches')}, missed=int(world.missed),
               bytes=dict(pack=len(packs[1].data), children=world.machines[1].child_bytes, child=C.sizeof(world.machines[1].ty['Child'])),
               moves=len(packs[1].chosen[0]), original_arm_hit_counts=o.child_hits, seconds=[round(prepared), round(time.time() - started)],
               digest=world.digest.hexdigest())
    print(name, json.dumps({k: v for k, v in row.items() if k not in ('fights', 'played', 'original_arm_hit_counts')}), flush=True)
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('cases', nargs='*', default=list(CASES))
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--long', action='store_true')
    ap.add_argument('--report-name')
    ap.add_argument('--only', help='one scene by the end of its name, for a search; no report')
    args = ap.parse_args()
    ChildWorld.only = args.only
    suffix = '-hardfp' if args.hard_float else ''
    out = ROOT / 'build/recovery' / (args.report_name or f'fight-children{suffix}-validation.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    arm = (ROOT / os.environ.get('SF2_ARMV6K', 'build/recovery/armv6k')) / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    if len(args.cases) > 1:                     # every case has its own machine of the original
        rows = {}
        for name in args.cases:
            part = out.with_name(f'fight-children-{name}{suffix}.json')
            subprocess.run([sys.executable, __file__, name, '--report-name', part.name] + ['--hard-float'] * args.hard_float + ['--long'] * args.long, check=True)
            rows.update(json.loads(part.read_text())['battles'])
    else:
        lib = temp_path(f'libsf2-fight-children-{os.getpid()}{suffix}.so')
        subprocess.run([os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-fno-fast-math',
                        '-I', str(ROOT / 'engine/include'), '-shared', '-fPIC', *map(str, sorted((ROOT / 'engine/src').glob('*.c'))), '-lm', '-o', str(lib)], check=True)
        rows = {args.cases[0]: run_case(args.cases[0], *({**CASES, **CASES_7}[args.cases[0]] + (None,))[:4], args.hard_float, args.long, lib, arm)}
        lib.unlink()
    paths = ['engine/src/fight_child.c', 'engine/include/sf2/fight_child.h', 'engine/src/fight_cycle.c', 'engine/src/fight_hit.c', 'engine/src/fight_round.c',
             'engine/src/fight_ai.c', 'engine/src/fight_session.c', 'engine/src/move_points.c', 'engine/src/move_context_prepare.c', 'tools/sf2_fight_children_oracle.py',
             'tools/sf2_fight_pack.py', 'tools/sf2_weapons.py', 'tools/verify-fight-children.py']
    report = dict(status='pass', step='fight-children', hard_float=args.hard_float, arm_elf_sha256=sha256(arm.read_bytes()), battles=rows,
                  frames=sum(r['frames'] for r in rows.values()), child_frames=sum(r['child_frames'] for r in rows.values()),
                  result_sha256=sha256(''.join(r['digest'] for r in rows.values()).encode()),
                  original_arm_boundaries={k: hex(v) for k, v in CHILD_BOUNDARIES.items()},
                  implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
                  limitations=['The items of a child are fixture records in its genuine ModelInfo: the catalogue and the copy 0x4a258eac are not executed',
                               'Pictures and sounds of a new model and the destructor are not executed',
                               'The children that 0x4a40d56c makes and removes before the first frame, to load their files, are not made',
                               'Rules in not_ported of a battle, and the Perks and the magic of its Warrior (Lynx: PERK_INVISIBILITY, the time bombs), are on neither side',
                               'Everything verify-fight-weapons.py leaves out'])
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, frames=report['frames'], child_frames=report['child_frames'], result_sha256=report['result_sha256'])))


if __name__ == '__main__':
    main()
