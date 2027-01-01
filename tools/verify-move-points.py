#!/usr/bin/env python3
"""Differential genuine ARM verifier for DistancePoint caches, Distance and Direction.

Caches: every point of all 903 Moves and 22 Triggers bound to four genuine
ModelScenes by the original registration, link by link.

Predicates: every corpus Distance and Direction on every model, then random
fields of the same points and contexts, against 0x4a45a83c / 0x4a459cdc and
the resolver 0x4a482df8 bit for bit; a NULL access of the original must be a
refusal in C.

Fight: whole updates 0x4a489fa0 on complete fighter sets with real key
presses and moving nodes; Distance and Direction are no longer refused.
"""
import argparse
import ctypes as C
import functools
import hashlib
import importlib.util
import json
import os
import random
import struct
import subprocess
from collections import Counter

from unicorn import UC_HOOK_CODE

from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_model_assets import compile_model_scene
from sf2_move_context_manager_oracle import MANAGER
from sf2_move_manager_update_oracle import RNG_STATE
from sf2_move_registration_oracle import FIGHT
from sf2_move_points_oracle import (OriginalMovePoints, NullDereference, POINT_BOUNDARIES, POINT_LOGS, MODELS_DIR)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R = load('registration', 'verify-move-registration.py')
U, P, A, F, T, require, alloc = R.U, R.P, R.A, R.F, R.T, R.require, R.alloc
OK, ARGUMENT, RANGE, UNSUPPORTED = 0, 2, 5, 6
DISTANCE, DIRECTION = 2, 0x16
CHILD_LINKS = 4
ARM32_LAYOUTS = dict(PLink=12, PLinks=12, Point=80, Pair=164, PScene=16, PCtx=8, PMove=36, PTrigger=20, PModel=12,
                     PStats=8, Runtime=88)
SCENE_FILES = (('skeleton.xml', 'body.xml', 'head.xml'), ('skeleton.xml', 'body_kenji.xml', 'head_kenji.xml'),
               ('skeleton_magic.xml', 'magic_fireball.xml'), ('skeleton_missile.xml', 'ranged_shurikens.xml'))
SIDES = (1, 0, 1, 0)
PARENTS, CHILDREN = [None, None, 0, 1], [[2], [3], [], []]
NODE = 64
fbits = T.fbits


def floats(words):
    return struct.unpack(f'<{len(words)}f', struct.pack(f'<{len(words)}I', *words))


def plain_bits(words):
    """NaN payloads are not compared."""
    return tuple('nan' if f != f else w for w, f in zip(words, floats(words)))


def layouts(ptr):
    ty = R.layouts(ptr)
    W, V, B, E = C.c_uint32, ty['P'], C.c_uint8, C.c_float

    def struct_of(name, fields):
        ty[name] = type(name, (C.Structure,), {'_fields_': fields})
    struct_of('PLink', [('scene', V), ('node', W), ('pivot', W)])
    struct_of('PLinks', [('items', V), ('count', W), ('capacity', W)])
    struct_of('Point', [('player', W), ('object', W), ('frame', W), ('part', ty['Text']), ('shift', W * 2), ('back', B),
                        ('reserved', B * 3), ('base', ty['PLink'] * 2), ('children', ty['PLinks'] * 2)])
    struct_of('Pair', [('a', ty['Point']), ('b', ty['Point']), ('mode', W)])
    struct_of('PScene', [('names', V), ('nodes', V), ('com', V), ('com_previous', V)])
    struct_of('PCtx', [('prepared', V), ('side', W)])
    struct_of('PMove', [('registry', ty['RegMove']), ('tactics', V), ('tactic_count', W), ('points', V), ('point_count', W)])
    struct_of('PTrigger', [('registry', ty['RegTrigger']), ('points', V), ('point_count', W)])
    struct_of('PModel', [('set', V), ('scene', V), ('side', B), ('child', B), ('reserved', B * 2)])
    struct_of('PStats', [('bound', W), ('appended', W)])
    struct_of('Runtime', [(n, V) for n in ('asset', 'nodes', 'edges', 'capsules', 'triangles', 'pairs')] +
              [(n, W) for n in ('node_count', 'edge_count', 'capsule_count', 'triangle_count', 'pair_count', 'skeleton',
                                'primary')] + [('com', E * 3), ('com_previous', E * 3), ('mass', E), ('scale', E),
                                               ('flags', B * 4)])
    if ptr == 4:
        got = {k: C.sizeof(ty[k]) for k in ARM32_LAYOUTS}
        require(got == ARM32_LAYOUTS, f'point ARM32 layouts {got}')
    return ty


# ---------------------------------------------------------------- portable points

def put_condition(plain, m, c):
    """The shared writer, with the point pair in the keys/points union."""
    address = plain(m, c)
    if 'points' in c:
        offset = (m.ptr + C.sizeof(m.ty['Text']) + 20 + m.ptr - 1) // m.ptr * m.ptr + C.sizeof(m.ty['Text'])
        pair = m.ty['Pair'](put_point(m, c['points']['a']), put_point(m, c['points']['b']), c['points']['mode'])
        p = alloc(m, bytes(pair))
        for k, name in (('a', 'a'), ('b', 'b')):
            m.points[c['points'][k]['address']] = p + getattr(m.ty['Pair'], name).offset
        m.write(address + offset, p.to_bytes(m.ptr, 'little'))
        m.conditions[c['address']] = address, p
    m.plain[c['address']] = address
    return address


def put_point(m, d):
    ty = m.ty
    lists = (ty['PLinks'] * 2)(*[ty['PLinks'](m.alloc(CHILD_LINKS * C.sizeof(ty['PLink'])), 0, CHILD_LINKS) for _ in range(2)])
    return ty['Point'](d['player'], d['object'], d['frame'], F.text(m, ty['Text'], d['part']), (C.c_uint32 * 2)(*d['shift_bits']),
                       d['back'], (C.c_uint8 * 3)(), (ty['PLink'] * 2)(), lists)


def put_extra(m, d):
    p = alloc(m, bytes(put_point(m, d)))
    m.points[d['address']] = p
    return p


# The inherited verifiers hold two copies of the module; Triggers use A.P.T.
for module in (T, A.P.T):
    module.put_condition = functools.partial(put_condition, module.put_condition)


class PointRegistry(R.Registry):
    """Registry whose entries are Sf2MovePointMove / Sf2MovePointTrigger."""

    def __init__(self, machine, ty, moves, triggers, move_array, trigger_pointers):
        super().__init__(machine, ty, moves, triggers, move_array, trigger_pointers)
        m = machine
        wrap = lambda kind, old, *rest: alloc(m, bytes(ty[kind](self.get('RegMove' if kind == 'PMove' else 'RegTrigger', old),
                                                                *rest)))
        self.moves = [wrap('PMove', p, self.pointers([T.put_condition(m, c) for c in d['tactic_conditions']]),
                           len(d['tactic_conditions']), self.pointers([put_extra(m, x) for x in d['extra']]), len(d['extra']))
                      for p, d in zip(self.moves, moves)]
        self.triggers = [wrap('PTrigger', p, self.pointers([put_extra(m, x) for x in d['extra']]), len(d['extra']))
                         for p, d in zip(self.triggers, triggers)]
        self.all_moves, self.all_triggers = self.pointers(self.moves), self.pointers(self.triggers)
        self.mark = machine.cursor


R.Registry = PointRegistry


class PointMachine(R.FightMachine):
    """The registered world with live scenes and bound points."""

    def build_registered(self, w):
        self.m.ty, self.m.points, self.m.conditions, self.m.plain = self.ty, {}, {}, {}
        if w['forced']:
            self.build_forced(w)
        else:
            super().build_registered(w)
        m, ty = self.m, self.ty
        self.runtimes, self.views = [], []
        for i, raw in enumerate(w['assets']):
            asset, runtime = m.alloc(256), m.alloc(C.sizeof(ty['Runtime']))
            data = alloc(m, raw)
            require(m.call('sf2_model_scene_open', 'ppp', asset, data, len(raw)) == OK, 'scene open')
            n = len(w['scenes'][i][0])
            room = lambda count, size: m.alloc(max(count, 1) * size)
            args = []
            for size, count in ((64, n), (80, 600), (40, 200), (40, 600), (8, n)):
                args += [room(count, size), count]
            require(m.call('sf2_model_scene_build', 'pp' + 'pp' * 5 + 'p', asset, runtime, *args, 0) == OK, 'scene build')
            names_view, view = m.alloc(C.sizeof(ty['NodeScene'])), m.alloc(C.sizeof(ty['PScene']))
            names = m.alloc(n * C.sizeof(ty['Text']))
            require(m.call('sf2_move_point_scene_view', 'ppppu', view, names_view, runtime, names, n - 1) == RANGE, 'small names')
            require(m.call('sf2_move_point_scene_view', 'ppppu', view, names_view, runtime, names, n) == OK, 'scene view')
            v = self.get('NodeScene', names_view)
            got = [self.text_at(v.names + k * C.sizeof(ty['Text'])) for k in range(v.node_count)]
            pairs = [struct.unpack('<2I', m.read(v.pairs + 8 * k, 8)) for k in range(v.pair_count)]
            require((got, pairs) == (w['scenes'][i][0], [tuple(p) for p in w['scenes'][i][1]]), 'scene names and pairs')
            self.runtimes.append(self.get('Runtime', runtime))
            self.runtimes[-1].address = runtime
            self.views.append(view)
            own = self.get('Owned', self.st['objects'][i])
            own.model.names.reference = view
            own.model.frame = w['live_pivots'][i]
            self.put(self.st['objects'][i], own)
        self.point_models = [alloc(m, bytes(ty['PModel'](self.sets[i], self.views[i], SIDES[i], int(PARENTS[i] is not None))))
                             for i in range(4)]
        self.point_stats = m.alloc(8)

    def build_forced(self, w):
        """Every corpus Move in every set: lists only, no buckets."""
        self.build(w)
        m, ty = self.m, self.ty
        first = self.get('UModel', self.models[0])
        self.registry = PointRegistry(m, ty, w['moves'], w['triggers'], first.dispatch.move_buckets[0].moves, self.utriggers)
        self.sets = []
        for i in range(4):
            s = ty['MoveSet']()
            s.moves = ty['Vec'](self.registry.all_moves, len(w['moves']), len(w['moves']))
            s.triggers = ty['Vec'](self.registry.all_triggers, len(w['triggers']), len(w['triggers']))
            s.points_unbound = 1
            self.sets.append(alloc(m, bytes(s)))
        # An empty manager over growable arrays, as in the inherited world.
        g = self.get('UManager', self.manager)
        contexts = self.get('Manager', g.contexts)
        models, owners = m.alloc(4 * m.ptr), m.alloc(4 * m.ptr)
        g.models, g.model_count, contexts.models, contexts.model_count = models, 0, owners, 0
        self.put(g.contexts, contexts)
        self.put(self.manager, g)
        self.growing = alloc(m, bytes(ty['MgrModels'](self.manager, models, owners, 4)))
        self.flag = m.alloc(4)

    def text_at(self, address):
        t = self.get('Text', address)
        return self.m.read(t.data, t.length) if t.length else b''

    def bind(self, i, models):
        rows = self.ptrs([self.point_models[k] for k in models])
        rc = self.m.call('sf2_move_points_bind_models', 'ppup', self.point_models[i], rows, len(models), self.point_stats)
        s = self.get('MoveSet', self.sets[i])
        require(rc != OK or s.points_unbound == 0, 'points_unbound')
        return rc, struct.unpack('<2I', self.m.read(self.point_stats, 8))

    def put_positions(self, i, rows, com):
        r = self.runtimes[i]
        for k, raw in enumerate(rows):
            self.m.write(r.nodes + k * NODE + 8, raw)
        self.m.write(r.address + self.ty['Runtime'].com.offset, com)

    def read_cache(self, address):
        p = self.get('Point', address)

        def link(x):
            scene = self.views.index(x.scene) if x.scene else None
            return [(scene, v - 1) if v else None for v in (x.node, x.pivot)] + [scene]
        lists = []
        for q in p.children:
            row = [link(self.get('PLink', q.items + k * C.sizeof(self.ty['PLink']))) for k in range(q.count)]
            lists.append([tuple(x) for x in row])
        return [tuple(link(x)[:2]) for x in p.base], lists

    # -------------------------------------------------------- predicates
    def prepared(self, i):
        return self.st['objects'][i] + self.ty['Owned'].context.offset

    def point_context(self, i, side):
        self.put(self.ctx, self.ty['PCtx'](self.prepared(i), side))
        return self.ctx

    def prepare(self):
        self.ctx, self.out = self.m.alloc(16), self.m.alloc(16)
        self.scratch = self.m.cursor
        rc = self.m.call('sf2_move_context_manager_prepare', 'pp', self.get('UManager', self.manager).contexts, self.perks)
        require(rc == OK, f'prepare rc={rc}')

    def condition(self, address, i, side):
        self.m.write(self.out, b'\xee' * 12)
        rc = self.m.call('sf2_move_condition_eval_points', 'ppp', self.m.conditions[address][0], self.point_context(i, side),
                         self.out)
        raw = self.m.read(self.out, 12)
        require(rc == OK or raw == b'\xee' * 12, 'refusal wrote a result')
        return rc, struct.unpack('<3I', raw) if rc == OK else None

    def resolve(self, address, i, side):
        self.m.write(self.out + 12, bytes(4))
        rc = self.m.call('sf2_move_point_resolve', 'pppp', self.point_context(i, side), self.m.points[address], self.out,
                         self.out + 12)
        x = struct.unpack('<4I', self.m.read(self.out, 16))
        return rc, (plain_bits(x[:3]), x[3]) if rc == OK else None


# ---------------------------------------------------------------- verification

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-move-points' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(C.CDLL(str(lib)), 32 << 20), T.ArmMachine(arm)]
    types = [layouts(m.ptr) for m in machines]

    o = OriginalMovePoints()
    source = INPUT / 'unpacked/files/assets/animations/moves.xml'
    raw = source.read_bytes()
    model_files = sorted({f for row in SCENE_FILES for f in row})
    before = {f: sha256((MODELS_DIR / f).read_bytes()) for f in model_files}
    move_pointers, trigger_pointers = o.load_corpus(raw)
    o.build_scenes(SCENE_FILES)
    moves = [o.read_registry_move(p) for p in move_pointers]
    triggers = [o.read_registry_trigger(p) for p in trigger_pointers]
    require((len(moves), len(triggers)) == (903, 22), 'corpus size')
    o.reset_fixtures()
    world = World(o, machines, types, moves, triggers)
    print(f'Original corpus and scenes: {[len(s["nodes"]) for s in o.scenes]} nodes', flush=True)

    world.caches()
    world.predicates()
    world.fuzz()
    selected = world.fight()
    stats, coverage, digest = world.stats, world.coverage, world.digest

    require(sha256(source.read_bytes()) == sha256(raw), 'source moves.xml changed')
    require(before == {f: sha256((MODELS_DIR / f).read_bytes()) for f in model_files}, 'source models changed')
    missing = [k for k, v in o.point_hits.items() if not v]
    require(not missing, f'missing ARM boundaries: {missing}')
    for name in (*(f'object:{k}' for k in (1, 2, 3, 4, 5, 0, 6)), *(f'mode:{k}' for k in (0, 1, 2, 3)), 'mirror_pivot',
                 *(f'log:{v}' for v in set(POINT_LOGS.values())), 'fault:scene', 'fault:parent_of_base', 'fault:base_player',
                 'fault:child_player', 'fault:unbound_child', 'child_context:1', 'event:2:ok', 'event:10:ok', 'event:12:ok',
                 'event:13:ok', 'fight_rebind', 'unbind'):
        require(name in coverage, f'scenario coverage lacks {name}')
    for name in ('distance_true', 'distance_false', 'direction_true', 'direction_false', 'fighter_key_updates', 'tactic_lists_true', 'fists_updates', 'pivot_edits',
                 'fighter_end_updates', 'updates_with_distance', 'near_far_changes'):
        require(stats[name] > 0, f'scenario coverage lacks {name}')

    binary = temp_path('test-move-points' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_move_points.c'), '-lm', '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

    paths = ['engine/include/sf2/move_points.h', 'engine/src/move_points.c', 'engine/tests/test_move_points.c',
             'engine/include/sf2/move_transition.h', 'engine/src/move_transition.c',
             'engine/include/sf2/move_model_conditions.h', 'engine/src/move_model_conditions.c',
             'engine/src/move_candidate_producer.c', 'engine/src/move_action_producer.c', 'engine/Makefile',
             'tools/sf2_move_points_oracle.py', 'tools/verify-move-points.py', 'tools/sf2_move_registration_oracle.py',
             'tools/verify-move-registration.py', 'docs/recovery/move-points-arm-inspection.txt']
    report = dict(
        status='pass', step='move-points', hard_float=args.hard_float,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()),
        statistics={k: int(v) for k, v in sorted(stats.items())}, coverage=sorted(coverage),
        corpus_moves=len(moves), corpus_triggers=len(triggers), scene_files=SCENE_FILES,
        scene_nodes=[len(s['nodes']) for s in o.scenes], selected_moves=selected,
        original_arm_boundaries={k: hex(v) for k, v in POINT_BOUNDARIES.items()}, original_arm_hit_counts=o.point_hits,
        arm_boundaries_verified=len(POINT_BOUNDARIES), portable_arm32_layouts=ARM32_LAYOUTS,
        original_functions_stubbed=False, original_arm_code_sha256=sha256(o.point_code), result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed', source_files_unchanged=True, source_sha256=sha256(raw),
        model_source_sha256=before, implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'Moves, Triggers, Conditions and points are the real objects of the original loader; every ModelScene is built by the '
            'original 0x4a49ecd0/0x4a493134 from original XML. Node positions, wall words, impulse, live pivot and the '
            'ModelObjects around the scenes are typed fixtures',
            'Models of whole updates keep the base ModelObject vtable: the child byte ModelConditions +0xab is 1 only in the '
            'direct predicate checks (child class 0x4a8d16d0 has no context preparer yet)',
            'Pivot indices above the first MacroNode are fixture edits of MoveInfo +0x70: the corpus uses nodes 1 and 18',
            'Every corpus Distance has Axis X or Y; the plane distance and unknown objects, frames and Players are fixture '
            'edits of real points',
            'Event Conditions (kind 0x15), sound Actions, Enemy updates and Follow points 0x4a4832f4 stay refused or open; '
            'not integrated into fighter',
        ],
        point_caches_4a49505c=True, distance_4a45a83c=True, direction_4a459cdc=True, event_condition=False, enemy=False,
        integrated_into_fighter_preview=False)
    out = ROOT / 'build/recovery' / (args.report_name or ('move-points' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], selected=selected,
                          result_sha256=report['result_sha256']), indent=2))


class World:
    def __init__(self, o, machines, types, moves, triggers):
        self.o, self.moves, self.triggers = o, moves, triggers
        self.portables = [PointMachine(m, ty) for m, ty in zip(machines, types)]
        self.stats, self.coverage, self.digest = Counter(), set(), hashlib.sha256()
        self.rng = random.Random(0x48281c)
        self.assets = [compile_model_scene([MODELS_DIR / f for f in row]) for row in SCENE_FILES]
        self.scenes = [([n['name'].encode() for n in s['nodes']], s['mirror_pairs']) for s in o.scenes]
        self.rest = [[n['state'] for n in s['nodes']] for s in o.scenes]
        self.actions, self.action_index = [], {}
        o.node_table = {}
        self.index_of = {d['arm']: k for k, d in enumerate(moves)}
        for k, d in enumerate(triggers):
            data = o.read32(d['arm'] + 4)
            d.update(specs=[o.read_spec(p) for p in o.words(data + 4)],
                     conditions=[o.read_condition(p) for p in o.words(data + 0x10)], action_ids=self.action_ids(data + 0x28),
                     names=[], word_5c=0, word_80=0, identity=k + 1, actions_at=data + 0x28, tactic_conditions=[],
                     extra=[o.read_point(p, True) for p in o.effect_points(data + 0x28)])
        o.uc.hook_add(UC_HOOK_CODE, self._stop, begin=0x4a45aeb8, end=0x4a45aeb8)

    def _stop(self, uc, address, size, _):
        if self.o.updating:
            raise R.UnportedPredicate('Event')

    # ------------------------------------------------------------ full views
    def action_ids(self, vector):
        out = []
        for p in self.o.words(vector):
            if p not in self.action_index:
                a = self.o.read_action(p)
                require(a['execute'] in R.METHODS, f'Action vtable+8 {a["execute"]:#x}')
                self.action_index[p] = len(self.actions)
                self.actions.append(dict(a, method=R.METHODS[a['execute']], id=len(self.actions)))
            out.append(self.action_index[p])
        return out

    def full_move(self, k, actions=True):
        o, d = self.o, self.moves[k]
        if 'specs' not in d:
            move, info = d['arm'], d['info']
            d.update(
                specs=[o.read_spec(p) for p in o.words(info + 4)],
                conditions=[o.read_condition(p) for p in o.words(info + 0x10)],
                tactic_conditions=[o.read_condition(p) for p in o.words(info + 0x1c)],
                tactics=len(o.words(info + 0x1c)), records=[o.read_record(p) for p in o.words(info + 0x40)],
                action_ids=[], priority=struct.unpack('<i', o.uc.mem_read(move + 0x68, 4))[0],
                word_5c=o.read32(move + 0x5c), word_80=o.read32(info + 0x80), physical=o.uc.mem_read(move + 0x99, 1)[0],
                velocity_bits=struct.unpack('<3I', o.uc.mem_read(move + 0xd8, 12)), others=o.words(move + 4), identity=k + 1,
                extra=[o.read_point(p) for p in o.align_points(move)] +
                      [o.read_point(p, True) for p in o.effect_points(info + 0x4c)])
        if actions and 'actions_read' not in d:
            d['action_ids'], d['actions_read'] = self.action_ids(d['info'] + 0x4c), True
        return d

    @staticmethod
    def pairs(conditions):
        for c in conditions:
            if 'points' in c:
                yield c
            yield from World.pairs(c['children'])

    def owned_points(self, d):
        for c in self.pairs(d['conditions'] + d['tactic_conditions']):
            yield c['points']['a']
            yield c['points']['b']
        yield from d['extra']

    # ------------------------------------------------------------ worlds
    def rows(self, stage, currents, live=True):
        """Context sources; the live pivot is a Node pointer / index + 1."""
        rng, o = self.rng, self.o
        rows, pivots = [], []
        for i in range(4):
            row = P.encode_row(i, stage=stage, check=1, player=SIDES[i], sign=rng.choice((1, 1, -1)),
                               anim_names=self.moves[currents[i]]['names'])
            row['ranged'] = None
            walls = sorted((rng.uniform(-900.0, -200.0), rng.uniform(200.0, 900.0)))
            row['words'] = [fbits(round(walls[0], 2)), fbits(round(walls[1], 2))]
            row['remaining_bits'] = fbits(rng.choice((0.0, 12.75, -3.5, -120.0, 1e12)))
            index = rng.choice((None, rng.randrange(len(o.nodes[i])), self.scenes[i][0].index(b'NPivot')
                                if b'NPivot' in self.scenes[i][0] else 0)) if live else None
            row['latch'] = int(index is not None)
            row['frame'] = o.nodes[i][index] if index is not None else 0
            pivots.append(index + 1 if index is not None else 0)
            rows.append(row)
        return rows, pivots

    def build(self, index, team, stage, currents, model_names, forced=None):
        o, rng = self.o, self.rng
        o.reset_fixtures()
        for d in self.moves:
            o.uc.mem_write(d['info'] + 0x70, struct.pack('<4i', -1, -1, -1, -1))
        rows, live = self.rows(stage, currents)
        w = dict(index=index, order=[0, 1, 2, 3], rows=rows, parents=PARENTS, children=CHILDREN, active=bool(index & 1),
                 groups=[[[(b'PerkA', b'Buff', b'ModFlag', 0)]]], loadouts=team, seed=rng.getrandbits(31),
                 counter=0x2234 + index, chain=False, forced=forced is not None, live_pivots=live, assets=self.assets,
                 scenes=self.scenes, fists=forced is None and all((b'Weapon', b'Fists', b'WEAPON') in team[i][0] for i in (0, 1)))
        initial = dict(intervals=[], moves=[b'InitMove'],
                       animations=[[b'old-me'], [b'old-enemy'], [b'old-parent'], [b'old-child']], physics=[0, 0, 0])
        o.initialize(initial, 0x12345678, 4)
        w['encoded'] = o.update_sources(rows, PARENTS, CHILDREN)
        if w['active']:
            o.update_manager(w['groups'], [])
        for i in range(4):
            ctx = o.obj(i) + 0x2a4
            o.uc.mem_write(ctx + 0x104, bytes(0x50))
            for offset, value in ((0x7c, 0), (0x84, 0xffffffff), (0x88, 0x1234)):
                o.put32(ctx + offset, value)
            o.uc.mem_write(ctx + 0xa8, b'\0')
            o.uc.mem_write(ctx + 0x5c, o.fixture_string(model_names[i]))
        o.run_manager(w['order'], w['active'])
        o.reset_producer_arena(4)
        w['models'] = [dict(nodes=[((fbits(1.5 + k), fbits(-2.25), fbits(0.5 * k)), (fbits(9.0), fbits(-9.0), 0))
                                   for k in range(i)], pending=(0x70 + i, i, 0x71, i & 1, -1 + i),
                            state=struct.pack('<6I', 0x2180 + i, 0x21c0 + i, i, 0x22402240, 0xdead0000 + i, 0xfeed0000 + i))
                       for i in range(4)]
        for i in range(4):
            o.setup_model(i, w['models'][i], U.OTHER[i], dict(capacity=0, rows=[]))
            o.put_set_model(i, team[i][1], [], None)
            o.set_model_hit_flags(i, *U.FLAGS[i])
            o.set_model_hit_target_anim(i, 0, 0, self.moves[currents[i]]['arm'], 0, 0)
        o.put32(0x4a902364, 0)
        sets = []
        for i in range(4):
            if forced is not None:
                o.uc.mem_write(o.obj(i) + 0x6d4, o.pointer_vector([self.moves[k]['arm'] for k in forced]) +
                               o.pointer_vector([d['arm'] for d in self.triggers]))
                o.in_run_arena(0x4a4948f8, o.obj(i))
                continue
            items, screen, mine, theirs = team[i]
            vectors = [o.put_items(items), o.put_perks(mine), o.put_perks(theirs)]
            o.reload(i, *vectors)
            o.load_triggers(i, *vectors)
            sets.append(o.read_set(i))
        if forced is not None:      # MoveInfo +0x70 beyond the first MacroNode: list +0x4, not +0x1c
            for n, k in enumerate(k for k in forced if o.words(self.moves[k]['info'] + 0x1c)):
                if n % 5 == 0:
                    o.put32(self.moves[k]['info'] + 0x70, (54, 55, 60, 71, 72, 77, 78, 3, 2, 4000)[n // 5 % 10])
                    self.stats['pivot_edits'] += 1
        for a in self.actions:
            o.put32(a['address'] + 0x10, 0)
        o.setup_manager([], w['seed'], w['counter'])

        union = list(forced) if forced is not None else \
            sorted({self.index_of[p] for s in sets for p in s['moves']} | set(currents))
        place = {k: n for n, k in enumerate(union)}
        w['moves'] = []
        for k in union:
            d = self.full_move(k, forced is None)
            w['moves'].append(dict(d, excludes=[place[self.index_of[p]] for p in d['others'] if self.index_of[p] in place],
                                   nodes=o.node_words(d['info']) if forced is not None else (-1,) * 4))
        for d in w['moves'] + self.triggers:
            for sp in d['specs']:
                o.put32(sp['address'] + 4, 0)
        w['arm_move'] = {d['arm']: n for n, d in enumerate(w['moves'])}
        w['arm_move'][0] = None
        w['triggers'], w['actions'] = self.triggers, self.actions
        w['current'] = [place[k] for k in currents]
        w['trackers'] = [dict(capacity=0, rows=[]) for _ in range(4)]
        w['move_buckets'] = {b: list(range(len(union))) if b == 0 else [] for b in range(13)}
        w['trigger_buckets'] = {b: list(range(len(self.triggers))) if b == 0 else [] for b in range(13)}
        w['points'] = [p['address'] for d in w['moves'] + self.triggers for p in self.owned_points(d)]
        for p in w['points']:
            o.clear_cache(p)
        for p in self.portables:
            p.build_registered(w)
            for i in range(4):
                own = p.get('Owned', p.st['objects'][i])
                own.context.ctx.model_name = F.text(p.m, p.ty['Text'], model_names[i])
                p.put(p.st['objects'][i], own)
            if forced is None:
                for i in range(4):
                    arms = [d['arm'] for d in self.triggers]
                    want = dict(moves=[w['arm_move'][a] for a in sets[i]['moves']],
                                triggers=[arms.index(a) for a in sets[i]['triggers']],
                                move_buckets=[[w['arm_move'][a] for a in b] for b in sets[i]['move_buckets']],
                                trigger_buckets=[[arms.index(a) for a in b] for b in sets[i]['trigger_buckets']],
                                flags=sets[i]['flags'])
                    got = p.registry.read_set(p.sets[i])
                    require(got == want, f'world {index}/{p.m.name}: model {i} set {U.difference(got, want)}')
        self.register(w, [0, 1, 0, 2, 3, 2][index % 2:] + [0, 3])
        self.place(w)
        self.stats['worlds'] += 1
        return w

    def register(self, w, steps):
        """0x4a485848; each new model is bound against all registered ones."""
        o = self.o
        for i in steps:
            before = o.words(MANAGER + 0x24)
            fresh = o.obj(i) not in before
            calls = o.point_hits['point_bind']
            o.register(i)
            calls = o.point_hits['point_bind'] - calls
            require((calls > 0) == fresh, 'only a new model binds points')
            models = [next(k for k in range(4) if o.obj(k) == a) for a in o.words(MANAGER + 0x24)]
            for p in self.portables:
                require(p.register(i) == (OK, int(fresh)), f'{p.m.name}: register')
                if fresh:
                    rc, (bound, appended) = p.bind(i, models)
                    require((rc, bound) == (OK, calls), f'{p.m.name}: bind rc={rc} {bound} != {calls}')
            if fresh:
                self.stats['bind_calls'] += calls
                self.stats['child_links'] += appended
            self.stats['registrations'] += fresh
        w['order'] = models
        self.compare_caches(w, f'w{w["index"]}/register')

    def compare_caches(self, w, label):
        o = self.o
        want = [o.read_cache(p) for p in w['points']]
        for p in self.portables:
            for address, x in zip(w['points'], want):
                got = p.read_cache(p.m.points[address])
                require(got == x, f'{label}/{p.m.name}: point {address:#x} {U.difference(got, x)}')
        self.stats['caches_compared'] += len(want)
        self.digest.update(json.dumps([label, want]).encode())

    def place(self, w, gap=None):
        """Move every scene; the fighters stand gap apart along X."""
        rng, o = self.rng, self.o
        gap = rng.choice((rng.uniform(20, 130), rng.uniform(130, 420), rng.uniform(-400, 0), rng.uniform(400, 900))) \
            if gap is None else gap
        start = rng.uniform(-300, 300)
        w['gap'] = gap
        for i in range(4):
            x = start + (gap if i & 1 else 0.0) + (rng.uniform(-150, 350) if i > 1 else 0.0)
            turn = rng.choice((1.0, -1.0))

            def moved(raw):
                v = struct.unpack('<6f', raw)
                return struct.pack('<6f', *[c for k in (0, 3) for c in
                                            (x + turn * v[k] + rng.uniform(-6, 6), v[k + 1] + rng.uniform(-9, 9), v[k + 2])])
            rows = [moved(raw) for raw in self.rest[i]]
            com = moved(o.scenes[i]['com_state'])
            for target in (o, *self.portables):
                target.put_positions(i, rows, com)

    # ------------------------------------------------------------ caches
    def caches(self):
        """Every point of the corpus, and the Fight rebind of 0x4a408db0."""
        o = self.o
        team = [((), 10, (), None)] * 4
        stand = next(k for k, d in enumerate(self.moves) if d['name'] == b'StanceIdle')
        self.corpus = w = self.build(1, team, 2, [stand] * 4, [b'Player', b'Enemy', b'C', b'D'], forced=range(len(self.moves)))
        self.stats['corpus_points'] = len(w['points'])
        pairs = [c for d in w['moves'] + self.triggers for c in self.pairs(d['conditions'] + d['tactic_conditions'])]
        self.corpus_pairs = pairs
        for c in pairs:
            self.stats['corpus_distance' if c['kind'] == DISTANCE else 'corpus_direction'] += 1
            for k in 'ab':
                self.coverage.add(f'corpus_object:{c["points"][k]["object"]}')
        for sides in ([0, 2], [3]):
            o.uc.mem_write(FIGHT + 0x234, o.pointer_vector([o.obj(i) for i in sides]) + o.pointer_vector([o.obj(1)]))
            calls = o.point_hits['point_bind']
            o.in_run_arena(0x4a408db0, FIGHT, o.obj(sides[-1]))
            calls = o.point_hits['point_bind'] - calls
            for p in self.portables:
                total = 0
                for models in (sides, [1]):
                    rc, (bound, _) = p.bind(sides[-1], models)
                    require(rc == OK, f'{p.m.name}: rebind rc={rc}')
                    total += bound
                require(total == calls, f'{p.m.name}: rebind {total} != {calls}')
            self.compare_caches(w, f'rebind{sides}')
            self.coverage.add('fight_rebind')
        print(f'Corpus caches: {self.stats["corpus_points"]} points / {self.stats["bind_calls"]} bindings', flush=True)

    # ------------------------------------------------------------ predicates
    SIGNS = dict(zip((0, 1, 2), (0x8c, 0x90, 0x94)))

    def put_words(self, i, x):
        """The same ModelConditions words on both sides.
        x: direction, side, player, child, signs[3], impulse, frames[3], data[3]."""
        o = self.o
        ctx = o.obj(i) + 0x2a4
        for off, value in ((0x84, x['direction']), (0x88, x['side']), (0xb4, x['impulse']), *zip((0x8c, 0x90, 0x94), x['signs'])):
            o.put32(ctx + off, value & 0xffffffff)
        o.uc.mem_write(ctx + 0xa9, bytes([x['player']]))
        o.uc.mem_write(ctx + 0xab, bytes([x['child']]))
        for off, (scene, index) in zip((0x6c, 0x74, 0x70), x['frames']):
            o.put32(ctx + off, o.nodes[scene][index] if scene is not None else 0)
        for off, (words, scene) in zip((0x118, 0x12c, 0x104), x['data']):
            o.uc.mem_write(ctx + off, struct.pack('<5I', *words, o.obj(scene) + 0x3f8 if scene is not None else 0))
        for p in self.portables:
            address = p.prepared(i)
            c = p.get('Prepared', address)
            c.ctx.direction, c.ctx.player, c.kind, c.remaining = x['direction'], x['player'], x['child'], x['impulse']
            for k in range(3):
                c.signs[k] = x['signs'][k]
                c.frames[k] = x['frames'][k][1] + 1 if x['frames'][k][0] is not None else 0
                words, scene = x['data'][k]
                c.data[k].a, c.data[k].b, c.data[k].c, c.data[k].d = words
                c.data[k].ref = p.views[scene] if scene is not None else 0
            p.put(address, c)

    def condition(self, c, i, side, label):
        o = self.o
        pointer, ctx = c['address'], o.obj(i) + 0x2a4
        try:
            value = o.faulting(o.read32(o.read32(pointer) + 8), pointer, ctx)
            want = OK, (value, 1, len(o.point_logs))
            self.coverage.update('log:' + x for x in o.point_logs)
            self.stats[('distance_' if c['kind'] == DISTANCE else 'direction_') + ('true' if value else 'false')] += 1
        except NullDereference as fault:
            want = UNSUPPORTED, None
            self.coverage.add(f'fault:{fault}')
            self.stats['null_dereferences'] += 1
        for p in self.portables:
            got = p.condition(pointer, i, side)
            require(got == want, f'{label}/{p.m.name}: {got} != {want}')
        self.stats['predicate_checks'] += 1
        return want

    def point(self, d, i, side, label):
        o = self.o
        out = 0x10004000
        try:
            o.faulting(0x4a482df8, out, d['address'], o.obj(i) + 0x2a4)
            want = OK, (plain_bits(struct.unpack('<3I', o.uc.mem_read(out, 12))), len(o.point_logs))
        except NullDereference:
            want = UNSUPPORTED, None
        for p in self.portables:
            got = p.resolve(d['address'], i, side)
            require(got == want, f'{label}/{p.m.name}: {got} != {want}')
        self.stats['resolved_points'] += 1
        return want

    def predicates(self):
        """Every corpus Distance/Direction on the contexts of 0x4a486d88."""
        o, w = self.o, self.corpus
        for variant in range(6):
            self.place(w, (60.0, 95.0, 180.0, 330.0, -80.0, 640.0)[variant])
            o.run_manager(w['order'], w['active'])
            for p in self.portables:
                p.prepare()
            for i in range(4):
                side, direction = (variant + i) % 3, (1, -1)[variant & 1]
                o.put32(o.obj(i) + 0x2a4 + 0x88, side)
                o.put32(o.obj(i) + 0x2a4 + 0x84, direction & 0xffffffff)
                for p in self.portables:
                    c = p.get('Prepared', p.prepared(i))
                    c.ctx.direction = direction
                    p.put(p.prepared(i), c)
                results = []
                for n, c in enumerate(self.corpus_pairs):
                    results.append(self.condition(c, i, side, f'corpus {variant}/{i}/{n}'))
                    if variant < 2:
                        for k in 'ab':
                            results.append(self.point(c['points'][k], i, side, f'point {variant}/{i}/{n}{k}'))
                # Whole Tactics lists through 0x4a46a5c4, as the inner selector runs them.
                for d in w['moves'] if variant < 4 and i < 2 else ():
                    if not d['tactic_conditions'] or R.unsupported(d['tactic_conditions']):
                        continue
                    value = o.faulting(0x4a46a5c4, d['arm'], o.obj(i) + 0x2a4, d['info'] + 0x1c, 0)
                    for p in self.portables:
                        rows = p.ptrs([p.m.conditions[c['address']][0] if 'points' in c else p.m.plain[c['address']]
                                       for c in d['tactic_conditions']])
                        rc = p.m.call('sf2_move_conditions_eval_points', 'pupp', rows, len(d['tactic_conditions']),
                                      p.point_context(i, side), p.out)
                        got = struct.unpack('<I', p.m.read(p.out, 4))[0]
                        require((rc, got) == (OK, value), f'tactics {d["name"]}/{p.m.name}: rc={rc} {got} != {value}')
                    results.append(value)
                    self.stats['tactic_lists'] += 1
                    self.stats['tactic_lists_true'] += value
                for p in self.portables:
                    p.m.cursor = p.scratch
                self.digest.update(json.dumps(results).encode())
        print(f'Corpus predicates: {self.stats["predicate_checks"]} checks', flush=True)

    def fuzz(self):
        """Random fields of real points and contexts."""
        o, rng, w = self.o, self.rng, self.corpus
        special = [fbits(v) for v in (0.0, -0.0, float('inf'), float('-inf'), float('nan'), 1e30)]
        for p in self.portables:
            p.prepare()
        for n in range(6000):
            c = rng.choice(self.corpus_pairs if n % 3 else [x for x in self.corpus_pairs if x['kind'] == DIRECTION])
            i = rng.randrange(4)
            if n % 50 == 0:
                self.place(w)
            if n % 50 == 25:        # special values in some nodes
                for _ in range(40):
                    s, k = rng.randrange(4), rng.randrange(40)
                    raw = struct.pack('<6I', *[rng.choice(special) if rng.random() < .5 else fbits(rng.uniform(-50, 50)) for _ in range(6)])
                    k %= len(o.nodes[s])
                    o.uc.mem_write(o.nodes[s][k] + 0xc, raw)
                    for p in self.portables:
                        p.m.write(p.runtimes[s].nodes + k * NODE + 8, raw)
            number = lambda: rng.choice(special) if rng.random() < .04 else fbits(round(rng.uniform(-500, 500), 3))
            scene = lambda: rng.choice((0, 1, 2, 3, 0, 1, i, i, None if rng.random() < .3 else i))

            def live():
                s = rng.choice((0, 1, 2, 3, None))
                return (s, rng.randrange(len(o.nodes[s]))) if s is not None else (None, None)
            x = dict(direction=rng.choice((1, -1, 1, -1, 0, 3)), side=rng.randrange(4), player=rng.choice((0, 1, 1, 7)),
                     child=rng.choice((0, 0, 1)), signs=[rng.choice((1, -1, 0)) for _ in range(3)],
                     impulse=rng.choice((0, 5, -5, 2 ** 31 - 1, -2 ** 31)), frames=[live() for _ in range(3)], data=[])
            for k in range(3):      # the live pivot belongs to the scene of its slot
                s = x['frames'][k][0]
                x['data'].append(([number() for _ in range(4)], s if s is not None else scene()))
            self.put_words(i, x)
            mode = rng.choice((0, 0, 1, 2, 3)) if c['kind'] == DISTANCE else rng.choice((0, 0, 1, 2, 5))
            negate = rng.choice((0, 0, 1))
            limits = [number(), number()]
            edits = {}
            for k in 'ab':
                edits[k] = dict(player=rng.choice((0, 1, 1, 2, 2, 3, 4, 5)), object=rng.choice((1, 1, 2, 2, 3, 3, 4, 5, 5, 0, 6)),
                                frame=rng.choice((1, 1, 2, 2, 0, 3)), back=rng.randrange(2), shift_bits=(number(), number()))
                if rng.random() < .5:       # keep the object the caches were built for
                    edits[k]['object'] = c['points'][k]['object']
            restore = self.edit(c, edits, mode, negate, limits, rng.choice((1, 2, 2, 3, 0, 4, 5)))
            label = f'fuzz {n}'
            rows = [self.condition(c, i, x['side'], label)]
            for k in 'ab':
                rows.append(self.point(c['points'][k], i, x['side'], label + k))
                if rows[-1][0] == OK:
                    self.coverage.add(f'object:{edits[k]["object"]}')
            if rows[0][0] == OK:
                self.coverage.update((f'mode:{mode}' if c['kind'] == DISTANCE else f'direction_mode:{mode}',
                                      f'child_context:{x["child"]}'))
                if x['side'] in (1, 2):
                    self.coverage.add('mirror_pivot')
            self.digest.update(json.dumps(rows).encode())
            restore()
        self.stats['fuzz_cases'] = 6000

        # 0x4a45acd8 -> 0x4a48312c forgets the child links of one Distance.
        for c in [x for x in self.corpus_pairs if x['kind'] == DISTANCE][:40]:
            o.in_run_arena(0x4a45acd8, c['address'])
            for p in self.portables:
                for k in 'ab':
                    p.m.call('sf2_move_point_unbind', 'p', p.m.points[c['points'][k]['address']])
            self.coverage.add('unbind')
        self.compare_caches(w, 'unbind')
        self.refusals()
        print(f'Random points and contexts: {self.stats["fuzz_cases"]} cases, {self.stats["null_dereferences"]} NULL accesses', flush=True)

    def edit(self, c, edits, mode, negate, limits, player):
        o = self.o
        distance = c['kind'] == DISTANCE
        offsets = (0x20, 0x70, 0x1c) if distance else (0x18, 0x68, 0xb8)
        pointer = c['address']
        saved = [(pointer + 0xc, bytes(o.uc.mem_read(pointer + 0xc, 1))), (pointer + offsets[2], bytes(o.uc.mem_read(pointer + offsets[2], 4)))]
        if distance:
            saved.append((pointer + 0x14, bytes(o.uc.mem_read(pointer + 0x14, 8))))
            o.uc.mem_write(pointer + 0x14, struct.pack('<2I', *limits))
        saved.append((pointer + 0x10, bytes(o.uc.mem_read(pointer + 0x10, 4))))
        o.put32(pointer + 0x10, player)
        o.uc.mem_write(pointer + 0xc, bytes([negate]))
        o.put32(pointer + offsets[2], mode)
        for k in 'ab':
            q, e = c['points'][k]['address'], edits[k]
            saved += [(q + 4, bytes(o.uc.mem_read(q + 4, 12))), (q + 0x1c, bytes(o.uc.mem_read(q + 0x1c, 12)))]
            o.uc.mem_write(q + 4, struct.pack('<3I', e['player'], e['object'], e['frame']))
            o.uc.mem_write(q + 0x1c, bytes([e['back']]))
            o.uc.mem_write(q + 0x20, struct.pack('<2I', *e['shift_bits']))
        portable = []
        for p in self.portables:
            condition, pair = p.m.conditions[pointer]
            value = p.get('Pair', pair)
            size = C.sizeof(p.ty['Text'])
            at = condition + p.m.ptr + size + 16                        # negate
            tail = (p.m.ptr + size + 20 + p.m.ptr - 1) // p.m.ptr * p.m.ptr + size + p.m.ptr + 12
            portable += [(p, pair, bytes(value)), (p, at, p.m.read(at, 1)), (p, condition + tail, p.m.read(condition + tail, 8))]
            value.mode = mode
            for k in 'ab':
                point = getattr(value, k)
                point.player, point.object, point.frame, point.back = (edits[k][n] for n in ('player', 'object', 'frame', 'back'))
                point.shift[:] = edits[k]['shift_bits']
            p.put(pair, value)
            p.m.write(at, bytes([negate]))
            portable.append((p, at - 12, p.m.read(at - 12, 4)))            # player
            p.m.write(at - 12, struct.pack('<I', player))
            if distance:
                p.m.write(condition + tail, struct.pack('<2I', *limits))

        def restore():
            for address, raw in saved:
                o.uc.mem_write(address, raw)
            for p, address, raw in portable:
                p.m.write(address, raw)
        return restore

    def refusals(self):
        """Bindings refused before any write."""
        for p in self.portables:
            m, ty = p.m, p.ty
            address = next(a for a in self.corpus['points'])
            point = p.get('Point', m.points[address])
            q = alloc(m, bytes(point))
            bind = lambda scene, side, pivot, child: m.call('sf2_move_point_bind', 'ppuuu', q, scene, side, pivot, child)
            for label, change, call, rc in (
                    ('full_child_list', lambda x: setattr(x.children[1], 'capacity', x.children[1].count), lambda: bind(p.views[0], 1, 0, 1), RANGE),
                    ('null_scene', None, lambda: bind(0, 0, 0, 0), ARGUMENT),
                    ('foreign_pivot', None, lambda: bind(p.views[2], 0, 4000, 0), ARGUMENT)):
                x = ty['Point'].from_buffer_copy(bytes(point))
                x.children[1].count = 0
                if change:
                    change(x)
                p.put(q, x)
                require(call() == rc and m.read(q, C.sizeof(x)) == bytes(x), f'{m.name}: {label}')
                self.stats['refusals'] += 1
                self.coverage.add('refusal:' + label)
            # A whole call is checked before its first link.
            entry = p.get('PModel', p.point_models[2])
            victim = m.points[self.corpus['points'][-1]]
            x = p.get('Point', victim)
            kept = bytes(x)
            x.children[0].count = x.children[0].capacity = x.children[1].count = x.children[1].capacity = 0
            p.put(victim, x)
            before = [m.read(a, C.sizeof(ty['Point'])) for a in m.points.values()]
            rc, _ = p.bind(2, [0, 1, 2, 3])
            require(rc == RANGE and before == [m.read(a, C.sizeof(ty['Point'])) for a in m.points.values()],
                    f'{m.name}: full list of a whole call')
            m.write(victim, kept)
            entry.scene = 0
            p.put(p.point_models[2], entry)
            require(p.bind(0, [0, 2])[0] == ARGUMENT, f'{m.name}: model without a scene')
            entry.scene = p.views[2]
            p.put(p.point_models[2], entry)
            self.stats['refusals'] += 2
            self.coverage.update(('refusal:call_child_list', 'refusal:model_scene'))

    # ------------------------------------------------------------ fight
    def keys_of(self, conditions):
        for c in conditions:
            if c['kind'] == 4:
                return c['keys'][0]
            found = self.keys_of(c['children'])
            if found:
                return found
        return None

    def press(self, i, keys):
        """Reset, hold, tick, then tap, through the original ModelController."""
        o = self.o
        history = o.obj(i) + 0x4fc
        tap, hold = keys[0], keys[1]
        o.call(0x4a48c91c, history)
        for p in self.portables:
            require(p.m.call('sf2_input_history_reset', 'p', p.st['inputs'][i]) == OK, 'input reset')
        for group in (hold, None, tap):
            if group is None:
                o.call(0x4a48d124, history)
                for p in self.portables:
                    require(p.m.call('sf2_input_history_tick', 'p', p.st['inputs'][i]) == OK, 'input tick')
                continue
            for code in group:
                o.call(0x4a48d354, history, code)
                for p in self.portables:
                    require(p.m.call('sf2_input_history_press', 'pup', p.st['inputs'][i], code, p.m.alloc(8)) == OK, 'input press')

    def fight(self):
        o, rng, moves = self.o, self.rng, self.moves
        skeleton = (b'Skeleton', b'Skeleton', b'SKELETON')
        fighter = lambda weapon, *more: ((skeleton, (b'Weapon', weapon, b'WEAPON'), *more), 10, (), None)
        magic = lambda kind: (((b'Skeleton', b'SkeletonMagic', b'SkeletonMagic'), (b'Weapon', kind, b'MAGIC')), 10, (), None)
        missile = (((b'Skeleton', b'SkeletonMissile', b'SkeletonMissile'), (b'Weapon', b'Shuriken', b'RANGED')), 10, (), None)
        teams = [[fighter(b'Fists'), fighter(b'Fists'), magic(b'FireBall'), missile],
                 [fighter(b'Fists'), fighter(b'Knives'), magic(b'EnergyBall'), missile],
                 [fighter(b'Katana'), fighter(b'Staff'), magic(b'WaterBall'), missile]]
        selected = Counter()
        by_name = {d['name']: k for k, d in enumerate(moves)}
        stand = by_name[b'StanceIdle']
        index = 2
        for number, team in enumerate(teams):
            for variant in range(10 if number == 0 else 4):
                pools = [[k for k, d in enumerate(moves) if d['locks'] and R.holds(d['locks'], *team[i][:3], team[i][3] or ())]
                         for i in range(4)]
                for k in {k for row in pools for k in row}:
                    self.full_move(k)
                quiet = lambda k, code: all(self.actions[a]['method'] < 7 for a in moves[k]['action_ids']
                                            if self.actions[a]['kind'] == 1 and self.actions[a]['value'] == code)
                fists = [k for k in pools[0] if any(sp['type'] == 2 for sp in moves[k]['specs'])]
                distant = [k for k in fists if any(True for _ in self.pairs(moves[k]['conditions']))]
                currents = [stand if variant % 3 != 2 or i > 1 and not pools[i] else rng.choice(pools[i]) for i in range(2)] + \
                    [rng.choice(pools[i]) for i in (2, 3)]
                w = self.build(index, team, 2, currents, [b'Player', b'Enemy', b'ChildA', b'ChildB'])
                for step in range(8):
                    self.place(w)
                    source = rng.randrange(2)
                    target = rng.choice(distant if step % 2 == 0 else fists)
                    mine = self.keys_of(moves[target]['conditions'])
                    if mine:
                        self.press(0, mine)
                    self.press(1, self.keys_of(moves[rng.choice(fists)]['conditions']))
                    if step == 7:
                        events = [dict(type=rng.choice((1, 9, 11, 3)), source=source, stage=2, interval=(b'HitBox', 4))]
                    else:
                        events = [dict(type=2, source=0)] + [dict(type=c, source=s, interval=(b'Uninterrupt', 0)) for c, s in
                                                             (((10, 1),), ((12, 0), (2, 1)), ((13, 0), (13, 1)), ((10, 0), (10, 2)),
                                                              ((2, 1), (10, 3)), ((12, 1), (13, 1)), ((10, 0), (10, 1)))[step]]
                    events = [e for e in events if quiet(currents[e['source']], e['type'])]
                    if not events:
                        continue
                    if not self.update(w, events, f'w{index}/u{step}', selected):
                        break
                index += 1
        # The same press near and far: only Distance decides.
        low = by_name[b'LowKick']
        for number, gap in enumerate((60.0, 90.0, 250.0, 500.0, 70.0)):
            w = self.build(index, teams[0], 2, [stand, stand, *self.child_moves(teams[0])],
                           [b'Player', b'Enemy', b'ChildA', b'ChildB'])
            self.place(w, gap)
            self.press(0, self.keys_of(moves[low]['conditions']))
            picks = Counter()
            require(self.update(w, [dict(type=2, source=0)], f'low{number}', picks), 'LowKick update refused')
            self.low_kick = getattr(self, 'low_kick', []) + [(gap, dict(picks))]
            selected.update(picks)
            index += 1
        outcomes = {json.dumps(p, sort_keys=True) for _, p in self.low_kick}
        self.stats['near_far_changes'] = len(outcomes) - 1
        print('LowKick by gap:', self.low_kick, flush=True)
        self.stats['selected_moves'] = len(selected)
        return dict(sorted(selected.items()))

    def child_moves(self, team):
        return [next(k for k, d in enumerate(self.moves) if d['locks'] and R.holds(d['locks'], *team[i][:3], ())) for i in (2, 3)]

    def send(self, ev):
        o = self.o
        channel = next((c for c, code in R.CHANNEL_CODE.items() if code == ev['type']), None)
        raw = o.build_event_alloc(ev['type'], ev['source'], None, stage=ev.get('stage', 0),
                                  interval=ev.get('interval') if ev['type'] in (11, 12) else None, hit=None, expired_name=None)
        data = o.read32(raw + 8)
        if channel is None:
            o.post(ev['type'], o.obj(ev['source']), 0, data, 0)
            for p in self.portables:
                require(p.post(dict(ev, chained=0)) == OK, f'{p.m.name}: post')
            return
        o.notify(ev['source'], channel, o.obj(ev['source']), 0, data)
        for p in self.portables:
            require(p.observe(channel, dict(ev, chained=0)) == (OK, 1), f'{p.m.name}: observe {channel}')

    def snapshot(self, w):
        o = self.o
        model_of = {o.obj(i): i for i in range(16)}          # 4.. are the children of verify-fight-children.py
        pool = o.pool()
        index = {p: k for k, (p, _) in enumerate(pool)}
        out = dict(counter=o.read32(MANAGER + 0x20), rng=o.read32(RNG_STATE), queue=len(o.words(MANAGER + 0x70)),
                   events=[index[p] for p in o.words(MANAGER + 8)], pending=[index[p] for p in o.words(MANAGER + 0x14)], pool=[])
        for pointer, used in pool:
            e = o.event(pointer)
            out['pool'].append((model_of.get(e['source']), model_of.get(e['target']), e['type'], e['chained'], used))
        out['candidates'] = [[(w['arm_move'][mv], sign & 0xffffffff, b8, ch, cx, w10)
                              for mv, sign, b8, ch, cx, w10, _ in slot] for slot in o.read_candidates_table()]
        out['models'] = []
        for i in range(4):
            s, ctx = o.model_state(i), o.obj(i) + 0x2a4
            tracked, capacity = o.tracker(i)
            out['models'].append(dict(
                pending=s['pending'], state=s['state'], word_224=s['word_224'],
                tracker=([(w['arm_move'][struct.unpack_from('<I', r)[0]], r[4:].hex()) for r in tracked], capacity),
                nodes=[n.hex() for n in s['nodes']],
                context=(o.uc.mem_read(ctx + 0xa8, 1)[0], o.read32(ctx + 0x7c), o.read32(ctx + 0x88),
                         struct.unpack('<i', o.uc.mem_read(ctx + 0x84, 4))[0])))
        return out

    def update(self, w, events, label, selected):
        """One whole 0x4a489fa0; False when a refusal ends the world."""
        o = self.o
        for ev in events:
            self.send(ev)
        dispatched = [o.event(p) for p in o.words(MANAGER + 8)]
        conditions_of = {d['arm']: d['conditions'] for d in w['moves'] + self.triggers}
        calls = o.point_hits['distance'] + o.point_hits['direction']
        reason = None
        o.point_logs, o.fatal_logs = [], []
        try:
            o.update(w['active'])
        except R.UnportedPredicate as e:
            reason = f'predicate:{e}'
        except U.RefusedBody as e:
            reason = f'body:{e}'
        else:
            if any(R.unsupported(conditions_of[x['move']]) for x in o.cond_observations):
                reason = 'predicate:short_circuit'
            for phase in o.phases:
                if phase[0] == 'trigger':
                    d = next(d for d in self.triggers if d['actions_at'] == phase[2])
                    if any(self.actions[a]['method'] >= 7 for a in d['action_ids']):
                        reason = f'body:trigger {d["name"].decode()}'
        calls = o.point_hits['distance'] + o.point_hits['direction'] - calls
        for ev in dispatched:
            self.coverage.add(f'event:{ev["type"]}:{"refused" if reason else "ok"}')
        if w['fists']:
            require(reason is None, f'{label}: a complete Fists set was refused: {reason}')
            self.stats['fists_updates'] += 1
        if reason:
            self.stats['refused_updates'] += 1
            for x in o.cond_observations[-1:]:
                self.coverage.add('refused_move:' + next(d['name'].decode() for d in w['moves'] + self.triggers if d['arm'] == x['move']))
            self.coverage.add('refused_' + reason)
            for p in self.portables:
                rc = p.update()
                require(rc == UNSUPPORTED and not p.notes, f'{label}/{p.m.name}: rc={rc}, original {reason}')
            self.digest.update(json.dumps([label, reason]).encode())
            return False
        want = self.snapshot(w)
        for p in self.portables:
            rc = p.update()
            require(rc == OK, f'{label}/{p.m.name}: rc={rc}')
            require(len(p.notes) == len(o.notes), f'{label}/{p.m.name}: notifications')
            got = p.snapshot(w['order'])
            for key in want:
                require(got[key] == want[key], f'{label}/{p.m.name}: {key} {U.difference(got[key], want[key])}')
        self.stats['updates'] += 1
        self.stats['updates_with_distance'] += calls > 0
        self.stats['update_point_predicates'] += calls
        self.stats['events'] += len(dispatched)
        self.stats['candidates'] += sum(map(len, want['candidates']))
        self.stats['fighter_key_updates'] += any(e['type'] == 2 for e in dispatched)
        self.stats['fighter_end_updates'] += any(e['type'] == 10 and e['source'] in (o.obj(0), o.obj(1)) for e in dispatched)
        for pick in o.picks:
            selected[w['moves'][w['arm_move'][pick['move']]]['name'].decode()] += 1
        self.digest.update(json.dumps([label, want, calls], sort_keys=True, separators=(',', ':')).encode())
        return True


if __name__ == '__main__':
    main()
