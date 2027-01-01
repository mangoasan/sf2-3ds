#!/usr/bin/env python3
"""Differential genuine ARM verifier for Move sets, buckets and registration.

Sets: the original reload 0x4a49ac08 and Trigger load 0x4a44acec/0x4a49a5e8
over all 903 Moves and 22 Triggers built by the original loader, against
native C and ARM11 (softfp or hardfp): chosen list, every bucket in order,
Align node indices of every Move, flags, diagnostics and call counts.

Fight: the registered sets of four models are fed to the registration
0x4a485848, the eight listeners, and whole updates 0x4a489fa0.
"""
import argparse
import ctypes as C
import hashlib
import importlib.util
import itertools
import json
import os
import random
import struct
import subprocess
from collections import Counter

from unicorn import UC_HOOK_CODE

from sf2_recovery import ROOT, INPUT, read_skeleton, sha256, temp_path
from sf2_move_context_manager_oracle import MANAGER
from sf2_move_manager_update_oracle import RNG_STATE
from sf2_move_registration_oracle import (OriginalMoveRegistration, BOUNDARIES, CHANNEL_LISTENERS, FIGHT)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


U = load('update', 'verify-move-manager-update.py')
P, A, F, T, require, alloc = U.P, U.A, U.F, U.T, U.require, U.alloc
OK, ARGUMENT, RANGE, UNSUPPORTED = 0, 2, 5, 6
ITEM, SCREEN, PERK, OPERATOR = range(4)
ARM32_LAYOUTS = dict(Lock=40, LockItem=24, LockCtx=28, AlignNodes=48, NodeScene=16, NodeScenes=12, RegMove=20,
                     RegTrigger=12, Vec=12, MoveSet=352, SetStats=24, MgrModels=16)
STATS = ('tested', 'predicates', 'locked', 'excluded', 'added', 'diagnostics')


def layouts(ptr):
    ty = U.layouts(ptr)
    W, V, I, B = C.c_uint32, ty['P'], C.c_int32, C.c_uint8

    def struct_of(name, fields):
        ty[name] = type(name, (C.Structure,), {'_fields_': fields})
    text, names = ty['Text'], type(ty['ProdMove']().names)
    struct_of('Lock', [('children', V), ('child_count', W), ('type', text), ('sub_type', text), ('name', text),
                       ('value', W), ('kind', B), ('player', B), ('negate', B), ('reserved', B)])
    struct_of('LockItem', [('type', text), ('sub_type', text), ('name', text)])
    struct_of('LockCtx', [('items', V), ('item_count', W), ('screen', W), ('perks', names), ('enemy_perks', names)])
    struct_of('AlignNodes', [('pivot_name', text), ('position_name', text), ('pivot_object', W), ('position_object', W),
                             ('pivot_player', W), ('position_player', W), ('nodes', I * 4)])
    struct_of('NodeScene', [('names', V), ('node_count', W), ('pairs', V), ('pair_count', W)])
    struct_of('NodeScenes', [('self', V), ('enemy', V), ('parent', V)])
    struct_of('RegMove', [('move', V), ('locks', V), ('lock_count', W), ('nodes', V), ('flag_58', B), ('reserved', B * 3)])
    struct_of('RegTrigger', [('trigger', V), ('locks', V), ('lock_count', W)])
    struct_of('Vec', [('items', V), ('count', W), ('capacity', W)])
    struct_of('MoveSet', [('moves', ty['Vec']), ('triggers', ty['Vec']), ('move_buckets', ty['Vec'] * 14),
                          ('trigger_buckets', ty['Vec'] * 13), ('moves_changed', B), ('info_changed', B),
                          ('points_unbound', B), ('reserved', B)])
    struct_of('SetStats', [(n, W) for n in STATS])
    struct_of('MgrModels', [('manager', V), ('models', V), ('owners', V), ('capacity', W)])
    ty['Names'] = names
    if ptr == 4:
        got = {k: C.sizeof(ty[k]) for k in ARM32_LAYOUTS}
        require(got == ARM32_LAYOUTS, f'registration ARM32 layouts {got}')
    return ty


class Registry:
    """Portable copy of the loaded Moves/Triggers on one machine."""

    def __init__(self, machine, ty, moves, triggers, move_array, trigger_pointers):
        self.m, self.ty = machine, ty
        self.move_array = move_array
        size = C.sizeof(ty['ProdMove'])
        self.selects = [self.get('ProdMove', move_array + k * size).select for k in range(len(moves))]
        self.nodes, self.moves = [], []
        for k, d in enumerate(moves):
            n = ty['AlignNodes'](F.text(machine, ty['Text'], d['pivot_name']), F.text(machine, ty['Text'], d['position_name']),
                                 d['pivot_object'], d['position_object'], d['pivot_player'], d['position_player'],
                                 (C.c_int32 * 4)(*d['nodes']))
            self.nodes.append(alloc(machine, bytes(n)))
            locks = self.locks(d['locks'])
            self.moves.append(alloc(machine, bytes(ty['RegMove'](move_array + k * size, locks, len(d['locks']),
                                                                 self.nodes[k], d['flag_58']))))
        self.triggers = [alloc(machine, bytes(ty['RegTrigger'](p, self.locks(d['locks']), len(d['locks']))))
                         for p, d in zip(trigger_pointers, triggers)]
        self.trigger_pointers = trigger_pointers
        self.all_moves, self.all_triggers = self.pointers(self.moves), self.pointers(self.triggers)
        self.stats = machine.alloc(24)
        self.mark = machine.cursor

    def get(self, name, address):
        return self.ty[name].from_buffer_copy(self.m.read(address, C.sizeof(self.ty[name])))

    def put(self, address, value):
        self.m.write(address, bytes(value))

    def pointers(self, values):
        return alloc(self.m, b''.join((v or 0).to_bytes(self.m.ptr, 'little') for v in values)) if values else 0

    def locks(self, locks):
        return self.pointers([self.lock(x) for x in locks])

    def lock(self, d):
        text = lambda k: F.text(self.m, self.ty['Text'], d[k]) if d[k] else self.ty['Text'](0, 0)
        return alloc(self.m, bytes(self.ty['Lock'](self.locks(d['children']), len(d['children']), text('type'),
                                                   text('sub_type'), text('name'), d['value'], d['kind'], d['player'],
                                                   d['negate'])))

    def context(self, items, screen, perks, enemy_perks):
        ty, m = self.ty, self.m
        raw = b''.join(bytes(ty['LockItem'](*[F.text(m, ty['Text'], t) for t in row])) for row in items)
        present = lambda names: F.names(m, ty, [n for n in names or () if n is not None])
        return alloc(m, bytes(ty['LockCtx'](alloc(m, raw) if raw else 0, len(items), screen, present(perks),
                                            present(enemy_perks))))

    def names(self, names):
        return alloc(self.m, bytes(F.names(self.m, self.ty, names)))

    def scene(self, names, pairs):
        if names is None:
            return 0
        ty, m = self.ty, self.m
        texts = b''.join(bytes(F.text(m, ty['Text'], n)) for n in names)
        raw = b''.join(struct.pack('<2I', *p) for p in pairs)
        return alloc(m, bytes(ty['NodeScene'](alloc(m, texts) if texts else 0, len(names), alloc(m, raw) if raw else 0,
                                              len(pairs))))

    def new_set(self, capacity=1200, trigger_capacity=256):
        ty, m = self.ty, self.m
        s = ty['MoveSet']()
        s.moves = ty['Vec'](m.alloc(capacity * m.ptr), 0, capacity)
        s.triggers = ty['Vec'](m.alloc(trigger_capacity * m.ptr), 0, trigger_capacity)
        for b in range(14):
            s.move_buckets[b] = ty['Vec'](m.alloc(capacity * C.sizeof(ty['ProdMove'])), 0, capacity)
        for b in range(13):
            s.trigger_buckets[b] = ty['Vec'](m.alloc(trigger_capacity * m.ptr), 0, trigger_capacity)
        return alloc(m, bytes(s))

    def words(self, vec):
        raw = self.m.read(vec.items, vec.count * self.m.ptr) if vec.count else b''
        return [int.from_bytes(raw[k:k + self.m.ptr], 'little') for k in range(0, len(raw), self.m.ptr)]

    def read_set(self, address):
        s = self.get('MoveSet', address)
        size = C.sizeof(self.ty['ProdMove'])
        buckets = []
        for b in range(14):
            v = s.move_buckets[b]
            raw = self.m.read(v.items, v.count * size) if v.count else b''
            row = []
            for k in range(v.count):
                piece = raw[k * size:(k + 1) * size]
                index = self.index_of[int.from_bytes(piece[:self.m.ptr], 'little')]
                require(piece == self.sources[index], 'bucket entry is not a copy of its Move')
                row.append(index)
            buckets.append(row)
        return dict(moves=[self.moves.index(p) for p in self.words(s.moves)],
                    triggers=[self.triggers.index(p) for p in self.words(s.triggers)], move_buckets=buckets,
                    trigger_buckets=[[self.trigger_pointers.index(p) for p in self.words(s.trigger_buckets[b])]
                                     for b in range(13)],
                    flags=(s.moves_changed, s.info_changed))

    def remember(self):
        size = C.sizeof(self.ty['ProdMove'])
        raw = self.m.read(self.move_array, size * len(self.moves))
        self.sources = [raw[k * size:(k + 1) * size] for k in range(len(self.moves))]
        self.index_of = {p: k for k, p in enumerate(self.selects)}

    def node_words(self):
        offset = self.ty['AlignNodes'].nodes.offset
        return [struct.unpack('<4i', self.m.read(p + offset, 16)) for p in self.nodes]

    def set_node_words(self, rows):
        offset = self.ty['AlignNodes'].nodes.offset
        for p, row in zip(self.nodes, rows):
            self.m.write(p + offset, struct.pack('<4i', *row))


def lock_choices(lock):
    """Loadout fragments (items, screen, perks, enemy perks) making it true."""
    if lock['negate']:
        return [((), None, (), ())]
    if lock['kind'] == ITEM:
        return [(((lock['type'] or b'Weapon', lock['sub_type'] or b'AnySub', lock['name'] or b'ANY'),), None, (), ())]
    if lock['kind'] == SCREEN:
        return [((), lock['value'], (), ())]
    if lock['kind'] == PERK:
        both = lock['player'] == 5
        mine = lock['player'] != 2
        return [((), None, (lock['name'],) if mine else (), (lock['name'],) if both or not mine else ())]
    return [c for child in lock['children'] for c in lock_choices(child)]


def loadouts_for(locks):
    for combination in itertools.product(*[lock_choices(x) for x in locks]):
        items = tuple(dict.fromkeys(i for c in combination for i in c[0]))
        screens = [c[1] for c in combination if c[1] is not None]
        if len(set(screens)) > 1:
            continue
        yield items, screens[0] if screens else 10, tuple(dict.fromkeys(p for c in combination for p in c[2])), \
            tuple(dict.fromkeys(p for c in combination for p in c[3]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-move-registration' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(C.CDLL(str(lib))), T.ArmMachine(arm)]
    types = [layouts(m.ptr) for m in machines]

    o = OriginalMoveRegistration()
    source = INPUT / 'unpacked/files/assets/animations/moves.xml'
    raw = source.read_bytes()
    move_pointers, trigger_pointers = o.load_corpus(raw)
    moves = [o.read_registry_move(p) for p in move_pointers]
    triggers = [o.read_registry_trigger(p) for p in trigger_pointers]
    require((len(moves), len(triggers)) == (903, 22), 'corpus size')
    require(all(d['nodes'] == (-1, -1, -1, -1) for d in moves), 'loader leaves Align unresolved')
    o.reset_fixtures()
    print(f'Original loader: {len(moves)} Moves / {len(triggers)} Triggers / {len(o.file_names)} animation files', flush=True)

    stats, coverage, digest = Counter(), set(), hashlib.sha256()
    screens = {}
    for d in moves + triggers:
        stack = list(d['locks'])
        while stack:
            x = stack.pop()
            stack += x['children']
            stats[f'corpus_locks_{("item", "screen", "perk", "operator")[x["kind"]]}'] += 1
            if x['kind'] == SCREEN:
                screens[x['screen_name']] = x['value']

    run_sets(o, machines, types, moves, triggers, screens, stats, coverage, digest)
    selected = run_fight(o, machines, types, moves, triggers, stats, coverage, digest)

    require(sha256(source.read_bytes()) == sha256(raw), 'source moves.xml changed')
    missing = [k for k, v in o.registration_hits.items() if not v]
    require(not missing, f'missing ARM boundaries: {missing}')
    for name in ('stale_mod_expires_bucket', 'trigger_buckets_appended', 'flagged_bucket', 'base_bucket_twice', 'enemy:True',
                 'enemy:False', 'parent:True', 'node:position_scene_missing', 'node:pivot_node_missing',
                 'node:aligned_to_self', *(f'channel:{c}' for c in CHANNEL_CODE)):
        require(name in coverage, f'scenario coverage lacks {name}')
    for name in ('moves_excluded', 'fight_rebinds', 'candidates', 'triggers_delivered', 'refused_updates', 'notifications'):
        require(stats[name] > 0, f'scenario coverage lacks {name}')

    binary = temp_path('test-move-registration' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_move_registration.c'), '-lm', '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

    paths = ['engine/include/sf2/move_registration.h', 'engine/src/move_registration.c',
             'engine/tests/test_move_registration.c', 'engine/src/move_event_dispatch.c', 'engine/src/move_manager_update.c',
             'engine/Makefile', 'tools/sf2_move_registration_oracle.py', 'tools/verify-move-registration.py',
             'tools/sf2_move_manager_update_oracle.py', 'tools/verify-move-manager-update.py',
             'docs/recovery/move-registration-arm-inspection.txt']
    report = dict(
        status='pass', step='move-registration', hard_float=args.hard_float,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()),
        statistics={k: int(v) for k, v in sorted(stats.items())}, coverage=sorted(coverage),
        corpus_moves=len(moves), corpus_triggers=len(triggers), corpus_animation_files=len(o.file_names),
        every_corpus_move_selected=True, every_corpus_trigger_selected=True, selected_moves=selected,
        original_arm_boundaries={k: hex(v) for k, v in BOUNDARIES.items()}, original_arm_hit_counts=o.registration_hits,
        arm_boundaries_verified=len(BOUNDARIES), portable_arm32_layouts=ARM32_LAYOUTS, original_functions_stubbed=False,
        original_arm_code_sha256=sha256(o.registration_code), result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed', source_files_unchanged=True, source_sha256=sha256(raw),
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'Moves, MoveInfo and Triggers are the real objects of the original loader 0x4a44a248; its file, config, allocator and '
            'single-thread runtime services are adapters',
            'Models, their ItemInfo words (+0x2c, +0x6c), item/perk name records and named scene nodes are typed fixtures; the '
            'item/perk enumeration 0x4a6d6adc and the texture/sound preloading 0x4a496330/0x4a4963a0 are not executed',
            'Point caches 0x4a48281c behind 0x4a49505c run in the original and are verified by the step move-points; here the '
            'Conditions carry no points, so Distance and Direction refuse every update that tests one of them',
            'Byte +0x58 and Event codes 0/4/5/8/16 in the buckets are fixture edits of real objects; the corpus does not use them',
            'Channel 6 (newborn model 0x4a4869f8), Enemy updates and sound Actions stay refused; not integrated into fighter',
        ],
        reload_4a49ac08=True, trigger_sets_4a44acec=True, registration_4a485848=True, point_caches_4a49505c=False,
        newborn_phase=False, enemy=False, integrated_into_fighter_preview=False)
    out = ROOT / 'build/recovery' / (args.report_name or ('move-registration' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], selected=selected,
                          result_sha256=report['result_sha256']), indent=2))


def run_sets(o, machines, types, moves, triggers, screens, stats, coverage, digest):
    rng = random.Random(0x49ac08)
    blank = lambda d: dict(word_5c=0, conditions=[], word_80=0, identity=1, names=d.get('names', []),
                           specs=[dict(name=b'', type_name=b'', type=t, player=1, stage=0, negate=0, address=1)
                                  for t in d['spec_types']])
    registries = []
    for m, ty in zip(machines, types):
        m.reset()
        st = dict(m=m, ty=ty)
        array, _, _ = P.write_portable_moves(st, [blank(d) for d in moves])
        pointers, _ = A.write_triggers(st, [blank(d) for d in triggers])
        r = Registry(m, ty, moves, triggers, array, pointers)
        r.remember()
        registries.append(r)
    for name, value in list(screens.items()) + [(b'', 0), (b'Figh', 0), (b'Fights', 0), (b'shopruby', 0)]:
        for r in registries:
            lock = r.m
            got = screen_id(r, name)
            require(got == value, f'{lock.name}: screen {name} {got} != {value}')
    stats['screen_names'] = len(screens)

    move_index = {d['arm']: k for k, d in enumerate(moves)}
    trigger_index = {d['arm']: k for k, d in enumerate(triggers)}
    skeletons = {}
    models = INPUT / 'unpacked/files/assets/models'
    for name in ('skeleton', 'skeleton_magic', 'skeleton_missile', 'skeleton_heavy'):
        skeletons[name] = [n['name'].encode() for n in read_skeleton(models / f'{name}.xml')['nodes']]
    kinds = list(skeletons)

    wanted = {}
    for d in moves + triggers:
        for loadout in loadouts_for(d['locks']):
            wanted.setdefault(loadout, d['name'])
    loadouts = list(wanted)
    base = [(b'Skeleton', b'Skeleton', b'SKELETON')]
    weapons = sorted({i for l in loadouts for i in l[0] if i[0] != b'Skeleton'})
    perks = sorted({p for l in loadouts for p in l[2] + l[3]})
    for k in range(60):     # full equipment, every screen, unrelated Perks, Null entries
        items = base + rng.sample(weapons, rng.randrange(1, 5))
        mine = rng.sample(perks, rng.randrange(0, 6)) + [b'PERK_UNKNOWN', None][:k % 3]
        theirs = None if k % 4 == 0 else rng.sample(perks, rng.randrange(0, 8)) + [None][:k % 2]
        loadouts.append((tuple(items), k % 11, tuple(mine), theirs if theirs is None else tuple(theirs)))
    loadouts.append(((), 0, (), None))
    rows = [(*l, k >= len(wanted)) for k, l in enumerate(loadouts)]
    rows += [(*l, True) for l in rng.sample(list(wanted), 30)]

    all_names = sorted({n for d in moves for n in d['names']})
    reached = [set(), set()]

    def snapshot():
        return [o.node_words(d['info']) for d in moves]

    def original_set(i):
        s = o.read_set(i)
        return dict(moves=[move_index[p] for p in s['moves']], triggers=[trigger_index[p] for p in s['triggers']],
                    move_buckets=[[move_index[p] for p in b] for b in s['move_buckets']],
                    trigger_buckets=[[trigger_index[p] for p in b] for b in s['trigger_buckets']], flags=s['flags'])

    def group(index, rows, fixture=None):
        """One model reloaded several times without clearing it."""
        o.reset_fixtures()
        fresh = index % 5 == 0
        if fresh:
            for d in moves:
                o.uc.mem_write(d['info'] + 0x70, struct.pack('<4i', -1, -1, -1, -1))
            for r in registries:
                r.set_node_words([(-1,) * 4] * len(moves))
        me = index % 4
        enemy, parent = (None, 1, 2)[index % 3], (None, None, 3)[index % 3]
        enemy = None if enemy is None else (me + enemy) % 4
        parent = None if parent is None else (me + parent) % 4
        scenes, excluded_rows = {}, []
        for i in {me, enemy, parent} - {None}:
            names = list(skeletons[kinds[(index + i) % 4]])
            if i != me and index % 2:
                names = names[::-1]
            scenes[i] = (names, o.put_set_model(i, 0, [], names))
        obj = o.obj(me)
        o.put32(obj + 0x1e4, 0 if enemy is None else o.obj(enemy))
        o.put32(obj + 0x620, 0 if parent is None else o.obj(parent))
        state = []
        for r in registries:
            r.m.cursor = r.mark
            address = r.new_set()
            s = alloc(r.m, bytes(r.ty['NodeScenes'](*[r.scene(*scenes.get(i, (None, None))) for i in (me, enemy, parent)])))
            state.append((address, s))
        if fixture:
            fixture()
        for step, (items, screen, mine, theirs, named) in enumerate(rows):
            excluded = [] if not named or (index + step) % 3 == 0 else rng.sample(all_names, 1 + index % 4) + [b'NoSuchMove']
            o.put32(obj + 0x1000 + 0x2c, screen)
            o.uc.mem_write(obj + 0x1000 + 0x6c, o.fixture_vector(b''.join(o.fixture_string(t) for t in excluded)))
            vectors = [o.put_items(items), o.put_perks(mine), o.put_perks(theirs)]
            with_fight = fixture is None and index % 7 == 3
            if with_fight:      # 0x4a408db0 over registered models, lists +0x234/+0x240
                o.uc.mem_write(FIGHT + 0x234, o.pointer_vector([obj]) + o.pointer_vector([]))
            o.put32(0x4a902364, FIGHT if with_fight else 0)
            before = dict(o.registration_hits)
            count_before = len(o.words(obj + 0x6e0))
            log = o.reload(me, *vectors)
            hits = {k: o.registration_hits[k] - before[k] for k in before}
            predicates = hits['lock_item'] + hits['lock_screen'] + hits['lock_perk'] + hits['lock_operator']
            require(hits['fight_rebind'] == int(with_fight) and hits['points_all'] == 2 * int(with_fight), 'Fight rebind')
            o.load_triggers(me, *vectors)
            o.put32(0x4a902364, 0)
            want, nodes = original_set(me), snapshot()
            unlocked = hits['exclusion_names']
            want_stats = (len(moves), predicates, len(moves) - unlocked, unlocked - len(want['moves']), len(want['moves']),
                          len(log))
            for r, (address, scene) in zip(registries, state):
                tag = f'set {index}/{step}/{r.m.name}'
                context = r.context(items, screen, mine, theirs)
                rc = r.m.call('sf2_move_set_reload', 'ppupppp', address, r.all_moves, len(moves), context,
                              r.names(excluded), scene, r.stats)
                require(rc == OK, f'{tag}: reload rc={rc}')
                got_stats = struct.unpack('<6I', r.m.read(r.stats, 24))
                require(got_stats == want_stats, f'{tag}: stats {got_stats} != {want_stats}')
                rc = r.m.call('sf2_move_set_select_triggers', 'ppupp', address, r.all_triggers, len(triggers), context, r.stats)
                require(rc == OK, f'{tag}: Triggers rc={rc}')
                rc = r.m.call('sf2_move_set_build_trigger_buckets', 'p', address)
                require(rc == OK, f'{tag}: Trigger buckets rc={rc}')
                got = r.read_set(address)
                require(got == want, f'{tag}: {U.difference(got, want)}')
                require(r.node_words() == nodes, f'{tag}: {U.difference(r.node_words(), nodes, "nodes")}')
            reached[0].update(want['moves'])
            reached[1].update(want['triggers'])
            stats['reloads'] += 1
            stats['moves_selected'] += len(want['moves'])
            stats['moves_excluded'] += want_stats[3]
            stats['triggers_selected'] += len(want['triggers'])
            stats['move_bucket_entries'] += sum(map(len, want['move_buckets']))
            stats['trigger_bucket_entries'] += sum(map(len, want['trigger_buckets']))
            stats['lock_predicates'] += predicates
            stats['node_diagnostics'] += len(log)
            stats['fight_rebinds'] += with_fight
            coverage.update('node:' + x for x in log)
            if step and set(want['move_buckets'][12]) - set(want['moves']):
                coverage.add('stale_mod_expires_bucket')
            if count_before:
                coverage.add('trigger_buckets_appended')
            if want['move_buckets'][13]:
                coverage.add('flagged_bucket')
            if len(want['move_buckets'][0]) > len(want['moves']):
                coverage.add('base_bucket_twice')
            coverage.add(f'enemy:{enemy is not None}')
            coverage.add(f'parent:{parent is not None}')
            digest.update(json.dumps([index, step, want, want_stats, log], sort_keys=True, default=repr).encode())
            digest.update(b''.join(struct.pack('<4i', *n) for n in nodes))

    for index, start in enumerate(range(0, len(rows), 3)):
        group(index, rows[start:start + 3])
        if index % 40 == 39:
            print(f'Move sets: {stats["reloads"]} reloads', flush=True)
    require(len(reached[0]) == len(moves) and len(reached[1]) == len(triggers),
            f'unreached: {[moves[k]["name"] for k in set(range(len(moves))) - reached[0]][:9]}')

    # Typed fixtures over real objects: byte +0x58 (unset in the corpus) and
    # Event codes without a bucket of their own.
    edits = [k for k, d in enumerate(moves) if d['locks'] and len(d['spec_types']) > 1][:8]

    def poke():
        for n, k in enumerate(edits):
            d = moves[k]
            spec = o.words(d['info'] + 4)[n % 2]
            code = (0, 4, 5, 8, 16, 14, 0xffffffff, 15)[n]
            o.put32(spec + 8, code)
            o.uc.mem_write(d['info'] + 0x58, bytes([n % 2]))
            for r in registries:
                pm = r.get('ProdMove', r.move_array + k * C.sizeof(r.ty['ProdMove']))
                p = pm.events + (n % 2) * C.sizeof(r.ty['ProdEventSpec'])
                e = r.get('ProdEventSpec', p)
                e.spec.type = code
                r.put(p, e)
                entry = r.get('RegMove', r.moves[k])
                entry.flag_58 = n % 2
                r.put(r.moves[k], entry)
    special = [(*next(iter(loadouts_for(moves[k]['locks']))), False) for k in edits]
    group(10, special + special[:2], poke)
    stats['fixture_edits'] = len(edits)

    for p, k in enumerate(edits):       # the corpus is used again by the Fight part
        o.put32(o.words(moves[k]['info'] + 4)[p % 2] + 8, moves[k]['spec_types'][p % 2])
        o.uc.mem_write(moves[k]['info'] + 0x58, b'\0')
    for r in registries:
        refusals(r, skeletons['skeleton'], stats, coverage)


def screen_id(r, name):
    """Sf2MoveText by value: two words on both ABIs."""
    address = alloc(r.m, name + b'\0')
    if r.m.name == 'native':
        fn = r.m.lib.sf2_move_lock_screen
        fn.restype, fn.argtypes = C.c_uint32, [r.ty['Text']]
        return fn(r.ty['Text'](address, len(name)))
    return r.m.arm.call(r.m.arm.symbols['sf2_move_lock_screen'], address, len(name))


def refusals(r, node_names, stats, coverage):
    """Portable refusals; every one leaves the set and all Moves unchanged."""
    m, ty = r.m, r.ty
    m.cursor = r.mark
    many = len(r.moves)
    context = r.context([(b'Skeleton', b'Skeleton', b'S'), (b'Weapon', b'Fists', b'W')], 10, (), None)
    scenes = lambda self_scene: alloc(m, bytes(ty['NodeScenes'](self_scene, 0, 0)))
    scene = scenes(r.scene(node_names, []))
    none = r.names([])
    r.set_node_words([(-1,) * 4] * many)
    reload = lambda s, c=context, e=none, n=scene, a=r.all_moves, k=many: \
        m.call('sf2_move_set_reload', 'ppupppp', s, a, k, c, e, n, r.stats)

    def unchanged(label, address, call, rc):
        before = m.read(address, C.sizeof(ty['MoveSet'])), r.node_words()
        got = call()
        require(got == rc, f'{m.name}: {label} rc={got}')
        require((m.read(address, C.sizeof(ty['MoveSet'])), r.node_words()) == before, f'{m.name}: {label} wrote')
        stats['refusals'] += 1
        coverage.add('refusal:' + label)

    full = r.new_set()
    small = r.get('MoveSet', full)
    small.moves.capacity = 100
    unchanged('move_list_full', a := alloc(m, bytes(small)), lambda: reload(a), RANGE)
    for b, label in ((0, 'base_bucket_full'), (5, 'event_bucket_full')):
        small = r.get('MoveSet', full)
        small.move_buckets[b].capacity = 3
        unchanged(label, c := alloc(m, bytes(small)), lambda: reload(c), RANGE)
    unchanged('null_context', full, lambda: reload(full, c=0), ARGUMENT)
    unchanged('null_scenes', full, lambda: reload(full, n=0), ARGUMENT)
    unchanged('null_self_scene', full, lambda: reload(full, n=scenes(0)), ARGUMENT)
    unchanged('null_move', full, lambda: reload(full, a=r.pointers([0]), k=1), ARGUMENT)

    entry = r.get('RegMove', r.moves[0])
    lock = ty['Lock'](0, 0, kind=9)
    entry.locks, entry.lock_count = r.pointers([alloc(m, bytes(lock))]), 1
    bad = r.pointers([r.moves[1], alloc(m, bytes(entry))])
    unchanged('unknown_lock', full, lambda: reload(full, a=bad, k=2), UNSUPPORTED)
    deep = alloc(m, bytes(ty['Lock'](0, 0, kind=SCREEN, value=10)))
    for _ in range(16):
        deep = alloc(m, bytes(ty['Lock'](r.pointers([deep]), 1, kind=OPERATOR, value=1)))
    entry.locks = r.pointers([deep])
    unchanged('deep_lock', full, lambda: reload(full, a=r.pointers([alloc(m, bytes(entry))]), k=1), UNSUPPORTED)

    # A pivot of a missing scene is a NULL dereference in the original.
    entry = r.get('RegMove', r.moves[0])
    nodes = r.get('AlignNodes', r.nodes[0])
    nodes.pivot_object, nodes.pivot_player, nodes.nodes[0] = 1, 3, -1
    entry.locks, entry.lock_count, entry.nodes = 0, 0, alloc(m, bytes(nodes))
    unchanged('pivot_without_scene', full, lambda: reload(full, a=r.pointers([alloc(m, bytes(entry))]), k=1), UNSUPPORTED)

    require(m.call('sf2_move_set_select_triggers', 'ppupp', full, r.all_triggers, len(r.triggers), context, r.stats) == OK,
            'Triggers refused')
    small = r.get('MoveSet', full)
    small.triggers.capacity = 2
    small.triggers.count = 0
    unchanged('trigger_list_full', t := alloc(m, bytes(small)),
              lambda: m.call('sf2_move_set_select_triggers', 'ppupp', t, r.all_triggers, len(r.triggers), context, r.stats), RANGE)
    small = r.get('MoveSet', full)
    small.trigger_buckets[0].capacity = 1
    unchanged('trigger_bucket_full', q := alloc(m, bytes(small)),
              lambda: m.call('sf2_move_set_build_trigger_buckets', 'p', q), RANGE)


class FightMachine(U.Portable):
    """The portable world of the update verifier with registered sets."""

    def build_registered(self, w):
        self.build(w)
        m, ty = self.m, self.ty
        first = self.get('UModel', self.models[0])
        array = first.dispatch.move_buckets[0].moves
        self.registry = Registry(m, ty, w['moves'], w['triggers'], array, self.utriggers)
        self.registry.remember()
        self.sets = []
        scenes = [self.registry.scene(names, pairs) for names, pairs in w['scenes']]
        for i in range(4):
            r = self.registry
            address = r.new_set(400, 48)
            items, screen, mine, theirs = w['loadouts'][i]
            context = r.context(items, screen, mine, theirs)
            parent = w['parents'][i]
            s = alloc(m, bytes(ty['NodeScenes'](scenes[i], 0, 0 if parent is None else scenes[parent])))
            require(m.call('sf2_move_set_reload', 'ppupppp', address, r.all_moves, len(w['moves']), context, r.names([]), s,
                           r.stats) == OK, f'{m.name}: registered reload')
            require(m.call('sf2_move_set_select_triggers', 'ppupp', address, r.all_triggers, len(w['triggers']), context,
                           r.stats) == OK, f'{m.name}: registered Triggers')
            require(m.call('sf2_move_set_build_trigger_buckets', 'p', address) == OK, f'{m.name}: registered Trigger buckets')
            m.call('sf2_move_set_publish', 'pp', address, self.models[i] + ty['UModel'].dispatch.offset)
            self.sets.append(address)
        # An empty manager over growable arrays.
        g = self.get('UManager', self.manager)
        contexts = self.get('Manager', g.contexts)
        models, owners = m.alloc(4 * m.ptr), m.alloc(4 * m.ptr)
        g.models, g.model_count, contexts.models, contexts.model_count = models, 0, owners, 0
        self.put(g.contexts, contexts)
        self.put(self.manager, g)
        self.growing = alloc(m, bytes(ty['MgrModels'](self.manager, models, owners, 4)))
        self.flag = m.alloc(4)

    def register(self, i):
        rc = self.m.call('sf2_move_manager_register', 'ppp', self.growing, self.models[i], self.flag)
        return rc, struct.unpack('<I', self.m.read(self.flag, 4))[0]

    def registered(self):
        g = self.get('UManager', self.manager)
        c = self.get('Manager', g.contexts)
        read = lambda p, n: [int.from_bytes(self.m.read(p + k * self.m.ptr, self.m.ptr), 'little') for k in range(n)]
        owners = read(c.models, c.model_count)
        models = [self.models.index(p) for p in read(g.models, g.model_count)]
        require(owners == [self.st['objects'][i] for i in models], 'context owners follow the models')
        return models

    def observe(self, channel, ev):
        interval, hit, expired = self.payload_parts(ev)
        source = self.models[ev['source']]
        self.put(self.payload, self.ty['Payload'](source, 0, interval, 0, hit, expired))
        rc = self.m.call('sf2_move_manager_observe', 'ppupp', self.manager, source, channel, self.payload, self.flag)
        return rc, struct.unpack('<I', self.m.read(self.flag, 4))[0]


class UnportedPredicate(Exception):
    pass


def unsupported(conditions):
    return any(c.get('unsupported') or unsupported(c['children']) for c in conditions)


METHODS = dict(U.METHODS)
METHODS.update({0x4a452090: 7, 0x4a45281c: 8, 0x4a4540a8: 9})
CHANNEL_CODE = {0: 11, 1: 12, 2: 9, 3: 10, 4: 13, 10: 2, 11: 3}


def run_fight(o, machines, types, moves, triggers, stats, coverage, digest):
    rng = random.Random(0x485848)
    portables = [FightMachine(m, ty) for m, ty in zip(machines, types)]
    o.node_table = {}

    def stop(uc, address, size, name):
        if o.updating:
            raise UnportedPredicate(name)
    for address, name in ((0x4a45a83c, 'Distance'), (0x4a459cdc, 'Direction'), (0x4a45aeb8, 'Event')):
        o.uc.hook_add(UC_HOOK_CODE, stop, user_data=name, begin=address, end=address)

    # ------------------------------------------------------------ full views
    actions, action_index = [], {}

    def action_ids(vector):
        out = []
        for p in o.words(vector):
            if p not in action_index:
                a = o.read_action(p)
                require(a['execute'] in METHODS, f'Action vtable+8 {a["execute"]:#x}')
                action_index[p] = len(actions)
                actions.append(dict(a, method=METHODS[a['execute']], id=len(actions)))
            out.append(action_index[p])
        return out

    def full_move(k):
        d = moves[k]
        if 'specs' in d:
            return d
        move, info = d['arm'], d['info']
        d.update(
            specs=[o.read_spec(p) for p in o.words(info + 4)],
            conditions=[o.read_condition(p) for p in o.words(info + 0x10)],
            tactics=len(o.words(info + 0x1c)), records=[o.read_record(p) for p in o.words(info + 0x40)],
            action_ids=action_ids(info + 0x4c), priority=struct.unpack('<i', o.uc.mem_read(move + 0x68, 4))[0],
            word_5c=o.read32(move + 0x5c), word_80=o.read32(info + 0x80), physical=o.uc.mem_read(move + 0x99, 1)[0],
            velocity_bits=struct.unpack('<3I', o.uc.mem_read(move + 0xd8, 12)), others=o.words(move + 4), identity=k + 1)
        return d

    for k, d in enumerate(triggers):
        data = o.read32(d['arm'] + 4)
        d.update(specs=[o.read_spec(p) for p in o.words(data + 4)],
                 conditions=[o.read_condition(p) for p in o.words(data + 0x10)], action_ids=action_ids(data + 0x28),
                 names=[], word_5c=0, word_80=0, identity=k + 1, actions_at=data + 0x28)

    # Perks and expiring names of the Triggers whose Actions are all portable.
    quiet = [d for d in triggers if all(actions[a]['method'] < 7 for a in d['action_ids']) and not unsupported(d['conditions'])]
    trigger_perks = tuple(sorted({n for d in quiet for c in [loadouts_for(d['locks'])] for l in c for n in l[2]}))
    expiring = sorted({sp['name'] for d in quiet for sp in d['specs'] if sp['type'] == 15}) + [b'Nobody']
    skeleton = (b'Skeleton', b'Skeleton', b'SKELETON')
    fighter = lambda weapon, *more: ((skeleton, (b'Weapon', weapon, b'WEAPON'), *more), 10, (), None)
    magic = lambda kind: (((b'Skeleton', b'SkeletonMagic', b'SkeletonMagic'), (b'Weapon', kind, b'MAGIC')), 10, (), None)
    missile = (((b'Skeleton', b'SkeletonMissile', b'SkeletonMissile'), (b'Weapon', b'Shuriken', b'RANGED')), 10, (), None)
    shop = lambda weapon, screen: ((skeleton, (b'Weapon', weapon, b'WEAPON')), screen, (), None)
    teams = [
        [fighter(b'Fists'), fighter(b'Fists'), magic(b'FireBall'), missile],
        [fighter(b'Fists'), fighter(b'Knives', (b'Magic', b'Fireball', b'M')), missile, magic(b'EnergyBall')],
        [fighter(b'Katana'), fighter(b'Staff', (b'Ranged', b'Shuriken', b'R')), magic(b'WaterBall'), magic(b'IceBall')],
        [shop(b'Fists', 2), shop(b'Katana', 9), magic(b'MassBomb'), missile],
        [((skeleton, (b'Weapon', b'Fists', b'W')), 10, (b'PERK_DOUBLE_SWEEP', b'PERK_BACK_FLIP_KICK'), (b'PERK_WASPFLY',)),
         fighter(b'Axes'), magic(b'FireBall'), missile],
        [((skeleton, (b'Weapon', b'Fists', b'W')), 10, trigger_perks, trigger_perks), fighter(b'Fists'), magic(b'MagicSaw'), magic(b'Snowball')],
        [((skeleton, (b'Weapon', b'Katana', b'W')), 10, trigger_perks, ()), shop(b'Staff', 5), magic(b'EnergyBall'), magic(b'MagicBomb')],
    ]
    parents, children = [None, None, 0, 1], [[2], [3], [], []]
    skeletons = ['skeleton', 'skeleton', 'skeleton_magic', 'skeleton_missile']
    models_dir = INPUT / 'unpacked/files/assets/models'
    nodes_of = {n: [x['name'].encode() for x in read_skeleton(models_dir / f'{n}.xml')['nodes']] for n in set(skeletons)}
    groups = [[[(b'PerkA', b'Buff', b'ModFlag', 0)]]]
    initial = dict(intervals=[], moves=[b'InitMove'],
                   animations=[[b'old-me'], [b'old-enemy'], [b'old-parent'], [b'old-child']], physics=[0, 0, 0])
    index_of = {d['arm']: k for k, d in enumerate(moves)}
    selected = Counter()

    def allowed(current, code):
        """Every Action the current Move runs for this event is portable."""
        return all(actions[a]['method'] < 7 for a in moves[current]['action_ids']
                   if actions[a]['kind'] == 1 and actions[a]['value'] == code)

    def name_values(conditions):
        return [c['name'] for c in conditions if c['kind'] == 0x11] + [n for c in conditions for n in name_values(c['children'])]

    def build(index, team, stage, currents, model_names):
        o.reset_fixtures()
        for k in range(len(moves)):
            o.uc.mem_write(moves[k]['info'] + 0x70, struct.pack('<4i', -1, -1, -1, -1))
        rows = [P.encode_row(i, stage=stage, check=1, anim_names=moves[currents[i]]['names']) for i in range(4)]
        w = dict(index=index, order=[0, 1, 2, 3], rows=rows, parents=parents, children=children, active=bool(index & 1),
                 groups=groups, loadouts=team, seed=rng.getrandbits(31), counter=0x1234 + index, chain=False)
        o.initialize(initial, 0x12345678, 4)
        w['encoded'] = o.update_sources(rows, parents, children)
        if w['active']:
            o.update_manager(groups, [])
        for i in range(4):
            ctx = o.obj(i) + 0x2a4
            for offset, value in ((0x7c, 0), (0x84, 0xffffffff), (0x88, 0x1234)):
                o.put32(ctx + offset, value)
            o.uc.mem_write(ctx + 0xa8, b'\0')
            o.uc.mem_write(ctx + 0x5c, o.fixture_string(model_names[i]))
        o.run_manager(w['order'], w['active'])
        o.reset_producer_arena(4)
        w['models'] = [dict(nodes=[((T.fbits(1.5 + k), T.fbits(-2.25), T.fbits(0.5 * k)), (T.fbits(9.0), T.fbits(-9.0), 0))
                                   for k in range(i)], pending=(0x70 + i, i, 0x71, i & 1, -1 + i),
                            state=struct.pack('<6I', 0x2180 + i, 0x21c0 + i, i, 0x22402240, 0xdead0000 + i, 0xfeed0000 + i))
                       for i in range(4)]
        w['scenes'] = []
        for i in range(4):
            o.setup_model(i, w['models'][i], U.OTHER[i], dict(capacity=0, rows=[]))
            names = nodes_of[skeletons[i]]
            w['scenes'].append((names, o.put_set_model(i, team[i][1], [], names)))
            o.set_model_hit_flags(i, *U.FLAGS[i])
            o.set_model_hit_target_anim(i, 0, 0, moves[currents[i]]['arm'], 0, 0)
        o.put32(0x4a902364, 0)
        sets = []
        for i in range(4):
            items, screen, mine, theirs = team[i]
            vectors = [o.put_items(items), o.put_perks(mine), o.put_perks(theirs)]
            o.reload(i, *vectors)
            o.load_triggers(i, *vectors)
            sets.append(o.read_set(i))
        for a in actions:
            o.put32(a['address'] + 0x10, 0)
        o.setup_manager([], w['seed'], w['counter'])

        union = sorted({index_of[p] for s in sets for p in s['moves']} | set(currents))
        place = {k: n for n, k in enumerate(union)}
        w['union'] = union
        w['moves'] = [dict(full_move(k), excludes=[place[index_of[p]] for p in full_move(k)['others'] if index_of[p] in place])
                      for k in union]
        for d in w['moves'] + triggers:
            for sp in d['specs']:
                o.put32(sp['address'] + 4, 0)
        stats['exclusions_outside_the_sets'] += sum(len(d['others']) - len(d['excludes']) for d in w['moves'])
        w['arm_move'] = {d['arm']: n for n, d in enumerate(w['moves'])}
        w['arm_move'][0] = None
        w['triggers'], w['actions'] = triggers, actions
        w['current'] = [place[k] for k in currents]
        w['trackers'] = [dict(capacity=0, rows=[]) for _ in range(4)]
        w['move_buckets'] = {b: list(range(len(union))) if b == 0 else [] for b in range(13)}
        w['trigger_buckets'] = {b: list(range(len(triggers))) if b == 0 else [] for b in range(13)}
        for p in portables:
            p.build_registered(w)
            for i in range(4):
                own = p.get('Owned', p.st['objects'][i])
                own.context.ctx.model_name = F.text(p.m, p.ty['Text'], model_names[i])
                p.put(p.st['objects'][i], own)
            for i in range(4):
                want = dict(moves=[w['arm_move'][a] for a in sets[i]['moves']],
                            triggers=[[d['arm'] for d in triggers].index(a) for a in sets[i]['triggers']],
                            move_buckets=[[w['arm_move'][a] for a in b] for b in sets[i]['move_buckets']],
                            trigger_buckets=[[[d['arm'] for d in triggers].index(a) for a in b]
                                             for b in sets[i]['trigger_buckets']], flags=sets[i]['flags'])
                got = p.registry.read_set(p.sets[i])
                require(got == want, f'world {index}/{p.m.name}: model {i} set {U.difference(got, want)}')
        # 0x4a485848 in this order; the repeated models are ignored.
        for step, i in enumerate([0, 1, 0, 2, 3, 2][index % 2:] + [0, 3]):
            before = o.words(MANAGER + 0x24)
            fresh = o.obj(i) not in before
            subject = o.subject(i)
            o.register(i)
            require(o.words(MANAGER + 0x24) == before + [o.obj(i)] * fresh, 'original registration order')
            if fresh:
                added = [(c, row) for c, row in o.subject(i) if any(x[0] == MANAGER for x in row)]
                require(added == [(c, [(MANAGER, f, 0)]) for c, f in CHANNEL_LISTENERS.items()], f'eight listeners {added}')
            else:
                require(o.subject(i) == subject, 'repeated registration subscribed again')
            for p in portables:
                require(p.register(i) == (OK, int(fresh)), f'{p.m.name}: register')
                require([o.obj(k) for k in p.registered()] == o.words(MANAGER + 0x24), f'{p.m.name}: models')
            stats['registrations'] += fresh
            stats['repeated_registrations'] += not fresh
        order = [k for k in range(4) if o.obj(k) in o.words(MANAGER + 0x24)]
        w['order'] = [next(k for k in order if o.obj(k) == a) for a in o.words(MANAGER + 0x24)]
        return w

    def event_data(ev):
        raw = o.build_event_alloc(ev['type'], ev['source'], None, stage=ev.get('stage', 0), interval=ev.get('interval'),
                                  hit=ev.get('hit'), expired_name=ev.get('expired_name'))
        return o.read32(raw + 8)

    def send(ev):
        """Through the model's channel when it has one, else a direct post."""
        channel = next((c for c, code in CHANNEL_CODE.items() if code == ev['type']), None)
        data = event_data(ev)
        if channel is None:
            o.post(ev['type'], o.obj(ev['source']), 0, data, 0)
            for p in portables:
                require(p.post(dict(ev, chained=0)) == OK, f'{p.m.name}: post')
            stats['direct_posts'] += 1
            return
        o.notify(ev['source'], channel, o.obj(ev['source']), 0, data)
        for p in portables:
            require(p.observe(channel, dict(ev, chained=0)) == (OK, 1), f'{p.m.name}: observe {channel}')
        stats['observed_events'] += 1
        coverage.add(f'channel:{channel}')

    def arm_snapshot(w):
        model_of = {o.obj(i): i for i in range(4)}
        pool = o.pool()
        index = {p: k for k, (p, _) in enumerate(pool)}
        out = dict(counter=o.read32(MANAGER + 0x20), rng=o.read32(RNG_STATE), queue=len(o.words(MANAGER + 0x70)),
                   events=[index[p] for p in o.words(MANAGER + 8)], pending=[index[p] for p in o.words(MANAGER + 0x14)], pool=[])
        for pointer, used in pool:
            e = o.event(pointer)
            out['pool'].append((model_of.get(e['source']), model_of.get(e['target']), e['type'], e['chained'], used))
        out['candidates'] = [[(w['arm_move'][mv], sign & 0xffffffff, b8, ch, cx, w10)
                              for mv, sign, b8, ch, cx, w10, _ in slot] for slot in o.read_candidates_table()]
        out['links'] = {a['id']: model_of[o.read32(a['address'] + 0x10)] for a in actions if o.read32(a['address'] + 0x10)}
        out['models'] = []
        for i in range(4):
            s = o.model_state(i)
            tracked, capacity = o.tracker(i)
            ctx = o.obj(i) + 0x2a4
            out['models'].append(dict(
                pending=s['pending'], state=s['state'], word_224=s['word_224'],
                tracker=([(w['arm_move'][struct.unpack_from('<I', r)[0]], r[4:].hex()) for r in tracked], capacity),
                nodes=[n.hex() for n in s['nodes']],
                context=(o.uc.mem_read(ctx + 0xa8, 1)[0], o.read32(ctx + 0x7c), o.read32(ctx + 0x88),
                         struct.unpack('<i', o.uc.mem_read(ctx + 0x84, 4))[0])))
        return out

    def update(w, events, label):
        """One whole update; False when the world is spent by a refusal."""
        for ev in events:
            send(ev)
        dispatched = [o.event(p) for p in o.words(MANAGER + 8)]
        conditions_of = {d['arm']: d['conditions'] for d in w['moves'] + triggers}
        reason = None
        try:
            o.update(w['active'])
        except UnportedPredicate as e:
            reason = f'predicate:{e}'
        except U.RefusedBody as e:
            reason = f'body:{e}'
        else:
            # Not reached by the original, but still refused as a whole list.
            for x in o.cond_observations:
                if unsupported(conditions_of[x['move']]):
                    reason = 'predicate:short_circuit'
            for phase in o.phases:
                if phase[0] == 'trigger':
                    d = next(d for d in triggers if d['actions_at'] == phase[2])
                    if any(actions[a]['method'] >= 7 for a in d['action_ids']):
                        reason = f'body:trigger {d["name"].decode()}'
        stats['updates'] += reason is None
        for ev in dispatched:
            coverage.add(f'event:{ev["type"]}:{"refused" if reason else "ok"}')
        if reason:
            stats['refused_updates'] += 1
            coverage.add('refused_' + reason)
            for p in portables:
                g = p.get('UManager', p.manager)
                rc = p.update()
                require(rc == UNSUPPORTED, f'{label}/{p.m.name}: rc={rc}, original {reason}')
                after = p.get('UManager', p.manager)
                require(not p.notes and (after.counter, after.rng) == (g.counter, g.rng), f'{label}/{p.m.name}: refusal ran')
            digest.update(json.dumps([label, reason]).encode())
            return False
        want = arm_snapshot(w)
        notes = []
        model_of = {o.obj(i): i for i in range(4)}
        for channel, model, payload in o.notes:
            what = None if channel == 14 else (model_of[payload] if payload else None) if channel == 5 else action_index[payload]
            notes.append((channel, model_of[model], what))
        for p in portables:
            rc = p.update()
            require(rc == OK, f'{label}/{p.m.name}: rc={rc}')
            require(p.notes == notes, f'{label}/{p.m.name}: notifications {p.notes} != {notes}')
            got = p.snapshot(w['order'])
            for key in want:
                require(got[key] == want[key], f'{label}/{p.m.name}: {key} {U.difference(got[key], want[key])}')
        stats['events'] += len(dispatched)
        stats['candidates'] += sum(map(len, want['candidates']))
        stats['notifications'] += len(notes)
        stats['triggers_delivered'] += sum(p[0] == 'trigger' for p in o.phases)
        for pick in o.picks:
            selected[w['moves'][w['arm_move'][pick['move']]]['name'].decode()] += 1
        digest.update(json.dumps([label, want, notes], sort_keys=True, separators=(',', ':')).encode())
        return True

    index = 0
    for team_index, team in enumerate(teams):
        for variant in range(8):
            stage = (1, 2, 2, 3, 2, 7, 2, 1)[variant]
            # Current Moves come from the sets these models will register.
            pools = []
            for i in range(4):
                items, screen, mine, theirs = team[i]
                pools.append([k for k, d in enumerate(moves) if d['locks'] and holds(d['locks'], items, screen, mine, theirs or ())])
            for k in {k for row in pools for k in row}:
                full_move(k)
            model_names = [b'Player', b'Enemy'] + [rng.choice(sorted({n for k in pools[i] for n in name_values(moves[k]['conditions'])})
                                                              or [b'Child']) for i in (2, 3)]
            # A child usually plays a Move of its own projectile.
            own = [[k for k in row if name in name_values(moves[k]['conditions'])] or row
                   for row, name in zip(pools, model_names)]
            currents = [rng.choice(own[i] if i > 1 and variant % 4 else pools[i]) for i in range(4)]
            w = build(index, team, stage, currents, model_names)
            stats['worlds'] += 1
            for step in range(8):
                events = [dict(type=1, source=i, stage=stage) for i in (0, 1) if allowed(currents[i], 1)] if not step else []
                if step in (1, 2):
                    events = [dict(type=(10, 14)[(step + i) % 2], source=i) for i in (2, 3)
                              if allowed(currents[i], (10, 14)[(step + i) % 2])]
                if step == 3 and team[0][2]:        # Perk Triggers of the first fighter
                    events = [dict(type=15, source=0, expired_name=n) for n in expiring]
                for _ in range(1 + (step + variant) % 3 if step > 2 else 0):
                    # Fighters reach Distance on most events, their children rarely do.
                    source = rng.choice((0, 1, 2, 3, 2, 3))
                    code = rng.choice((1, 15, 9, 3, 11, 14, 1, 15) if source < 2 and step < 5 else
                                      (14, 10, 10, 13, 12, 9, 1) if step < 7 else (2, 6, 10, 13, 12))
                    if not allowed(currents[source], code) or (code == 6 and U.OTHER[source] is None):
                        continue
                    ev = dict(type=code, source=source)
                    if code == 1:
                        ev['stage'] = stage
                    elif code in (11, 12):
                        ev['interval'] = (b'HitBox', 4)
                    elif code == 15:
                        ev['expired_name'] = rng.choice(expiring)
                    elif code == 6:
                        c, s, _ = U.FLAGS[source]
                        ev['hit'] = dict(class_kind=2, parts=[(b'Fist', 0, 100)], physics_active=0, physics_frame=0,
                                         animation_move=1, animation_start=0, animation_counter=0, critical=c, shock=s)
                    events.append(ev)
                if not update(w, events, f'w{index}/u{step}'):
                    break
            index += 1
    stats['selected_moves'] = len(selected)

    # ------------------------------------------------------------ refusals
    for p in portables:
        m = p.m
        ev = dict(type=10, source=1)
        before = p.get('UManager', p.manager)

        def same():
            g = p.get('UManager', p.manager)
            return (g.event_count, g.pending_count, g.pool_count, g.model_count) == \
                (before.event_count, before.pending_count, before.pool_count, before.model_count)
        require(p.observe(6, ev) == (UNSUPPORTED, 0) and same(), f'{m.name}: newborn channel')
        for channel in (5, 7, 12, 99):
            require(p.observe(channel, ev) == (OK, 0) and same(), f'{m.name}: channel without listener')
        g = p.get('UManager', p.manager)
        g.model_count = 1
        c = p.get('Manager', g.contexts)
        c.model_count = 1
        p.put(p.manager, g)
        p.put(g.contexts, c)
        stranger = next(i for i in range(4) if i != w['order'][0])
        before = p.get('UManager', p.manager)
        require(p.observe(3, dict(ev, source=stranger)) == (OK, 0) and same(), f'{m.name}: unregistered model')
        q = p.get('MgrModels', p.growing)
        q.capacity = 1
        p.put(p.growing, q)
        require(p.register(stranger) == (RANGE, 0) and same(), f'{m.name}: full model vector')
        require(p.register(w['order'][0]) == (OK, 0) and same(), f'{m.name}: repeated model in a full vector')
        q.capacity, q.models = 4, q.owners
        p.put(p.growing, q)
        require(p.register(stranger) == (ARGUMENT, 0), f'{m.name}: foreign vector')
        stats['refusals'] += 8
    coverage.add('refusal:newborn_channel')
    return dict(sorted(selected.items()))


def holds(locks, items, screen, mine, theirs):
    """Only picks plausible current Moves; the sets come from the original."""
    def one(x):
        if x['kind'] == ITEM:
            r = any(all(not x[k] or x[k] == v for k, v in zip(('type', 'sub_type', 'name'), i)) for i in items)
        elif x['kind'] == SCREEN:
            r = x['value'] == screen
        elif x['kind'] == PERK:
            r = x['name'] in (theirs if x['player'] == 2 else mine)
        else:
            r = any(map(one, x['children']))
        return r != bool(x['negate'])
    return all(map(one, locks))


if __name__ == '__main__':
    main()
