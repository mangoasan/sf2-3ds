#!/usr/bin/env python3
"""Differential genuine ARM verifier for the no-enemy MoveManager update 0x4a489fa0.

Sequences of posts (0x4a4863b8) and whole updates (entry -> return) on four
related models. Current Moves are whole corpus Moves with their complete
Actions lists, candidates are whole corpus Moves with their Events,
Conditions, Transitions and Priority plus fixture Moves. After every update
native C and ARM11 (softfp or hardfp) are compared with the original: final
observer notifications in order, Action links, per-Move tracker records,
candidates, random draws, chosen candidates and their application, pending
Moves, node shifts, +0x218..+0x22c, event/pending vectors, pool slots,
counter and +0x224.
"""
import argparse
import ctypes as C
import copy
import hashlib
import importlib.util
import json
import os
import random
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, \
    UC_ARM_REG_R3, UC_ARM_REG_SP

from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
from sf2_action_assets import action_base
import sf2_move_transition_assets as TA
from sf2_move_context_manager_oracle import MANAGER
from sf2_move_manager_update_oracle import OriginalMoveManagerUpdate, BOUNDARIES, RNG_STATE, RefusedBody


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


D = load('dispatch', 'verify-move-event-dispatch.py')
S = load('select', 'verify-move-select.py')
P, A, F, T, require, alloc = D.P, D.A, D.F, D.T, D.require, D.alloc

NONE = 0xffffffff
OK, ARGUMENT, RANGE, UNSUPPORTED = 0, 2, 5, 6
# vtable+8 of the genuinely constructed Action -> portable method.
METHODS = {0x4a4533ac: 0, 0x4a453574: 1, 0x4a4567ac: 2, 0x4a456f04: 3, 0x4a457dd0: 4, 0x4a455b78: 5, 0x4a457ff0: 6,
           0x4a4547c4: 10, 0x4a455f44: 12, 0x4a45765c: 13}
SUPPORTED_TAGS = {'Delete', 'Effect', 'StopEffect', 'StopFollowEffect', 'TryOnEnd', 'ShakeScreen', 'ZoomEffect'}
CHANNEL_OF = {0: 5, 1: 7, 2: 8, 3: 9, 4: 14, 5: 15, 6: 17}
REP_TYPE = {0: 0, 1: 1, 2: 2, 3: 3, 4: 9, 5: 10, 6: 11, 7: 12, 8: 6, 9: 7, 10: 13, 11: 14, 12: 15}
OTHER = [1, 0, 3, None]            # ModelObject +0x150
FLAGS = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, 0)]
CALLBACK = 0x1007e000
NOTIFY = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_uint32, C.c_void_p, C.c_void_p)
ARM32_LAYOUTS = dict(UAction=24, UMove=60, UTrigger=28, TrackerRec=28, TrackerList=16, UModel=284, Slot=40,
                     Scratch=28, UManager=116, Payload=28, Result=84, Stats2=116, Choice=16)


def layouts(ptr):
    ty = D.layouts(ptr)
    U, V, I, B, R = C.c_uint32, ty['P'], C.c_int32, C.c_uint8, C.c_float

    def struct_of(name, fields):
        ty[name] = type(name, (C.Structure,), {'_fields_': fields})
    struct_of('UAction', [(n, U) for n in ('player', 'kind', 'value', 'method', 'id')] + [('linked', V)])
    struct_of('SelMove', [('play', V), ('transitions', V), ('transition_count', U), ('ref', U), ('priority', I),
                          ('word_5c', U), ('physical', B), ('reserved', B * 3)])
    struct_of('Excl', [('items', V), ('count', U)])
    struct_of('Inner', [('exclusions', ty['Excl']), ('conditions', V), ('condition_count', U), ('tactics', V),
                        ('tactic_count', U)])
    struct_of('UMove', [('select', ty['SelMove']), ('inner', ty['Inner']), ('actions', V), ('action_count', U)])
    struct_of('UTrigger', [('trigger', ty['Trigger']), ('actions', V), ('action_count', U)])
    struct_of('TrackerRec', [('move', V)] + [(n, R) for n in ('f04', 'f08', 'f0c', 'f10', 'f14')] + [('w18', U)])
    struct_of('TrackerList', [('records', V), ('count', U), ('capacity', U), ('storage', U)])
    struct_of('UModel', [('producer', ty['ProdModel']), ('dispatch', ty['DispatchModel']), ('pending', V),
                         ('target', V), ('state', V), ('current', V), ('other', V), ('word_224', U),
                         ('tracker', ty['TrackerList'])])
    struct_of('Slot', [('event', ty['ProdEvent']), ('used', B), ('reserved', B * 3)])
    struct_of('Scratch', [(n, V) for n in ('dispatch', 'contexts', 'candidates', 'info', 'work')] +
              [('models', U), ('inner', U)])
    struct_of('UManager', [('contexts', V), ('models', V), ('model_count', U), ('pool', V), ('pool_count', U),
                           ('pool_capacity', U), ('events', V), ('event_count', U), ('event_capacity', U),
                           ('pending', V), ('pending_count', U), ('pending_capacity', U),
                           ('candidates', ty['CandTable']), ('queue', ty['Queue']), ('counter', U), ('rng', U),
                           ('notify', V), ('context', V), ('scratch', ty['Scratch'])])
    struct_of('Payload', [('first', V), ('second', V), ('interval', V), ('stage', I), ('hit', V),
                          ('expired', ty['Text'])])
    struct_of('Result', [('shift', U * 5), ('predicate', U * 3), ('transition_index', U), ('tested', U), ('frame', I),
                         ('pad', U), ('chosen', U), ('top', U), ('random', U), ('applied', B), ('r0', B * 3),
                         ('kept', U), ('filtered', U), ('calls', U), ('brain', B), ('r1', B * 3), ('outcome', B),
                         ('r2', B * 3)])
    struct_of('Stats2', [('dispatch', ty['DispatchStats'])] + [(n, U) for n in (
        'event_actions', 'triggers', 'trigger_actions', 'notifications', 'released', 'lost', 'rotated', 'overwritten')])
    struct_of('Choice', [('top', U), ('random', U), ('chosen', U), ('chained', B), ('reserved', B * 3)])
    if ptr == 4:
        got = {k: C.sizeof(ty[k]) for k in ARM32_LAYOUTS}
        require(got == ARM32_LAYOUTS, f'update ARM32 layouts {got}')
    return ty


class Portable:
    """One machine's Sf2MoveManager for the running sequence."""

    def __init__(self, machine, ty):
        self.m, self.ty = machine, ty
        self.notes, self.reentrant = [], {}
        if machine.name == 'native':
            self.callback = NOTIFY(self._native_notify)
            self.callback_address = C.cast(self.callback, C.c_void_p).value
        else:
            self.callback_address = CALLBACK
            machine.arm.uc.hook_add(UC_HOOK_CODE, self._arm_notify, begin=CALLBACK, end=CALLBACK)

    def ptrs(self, values):
        return alloc(self.m, b''.join((v or 0).to_bytes(self.m.ptr, 'little') for v in values)) if values else 0

    def get(self, name, address):
        return self.ty[name].from_buffer_copy(self.m.read(address, C.sizeof(self.ty[name])))

    def put(self, address, value):
        self.m.write(address, bytes(value))

    # -------------------------------------------------------- callbacks
    def _note(self, model, channel, action, target):
        i = self.models.index(model)
        what = self.models.index(target) if target else None
        self.notes.append((channel, i, self.get('UAction', action).id if action else what))
        wanted = self.reentrant.get(channel)
        if wanted == 'drop_child':
            u = self.get('UModel', model)
            own = self.get('Owned', self.st['objects'][i])
            if own.model.child_count:
                own.model.child_count -= 1
                last = self.m.read(own.model.children + (own.model.child_count - 1) * self.m.ptr, self.m.ptr) \
                    if own.model.child_count else b'\0'
                last = int.from_bytes(last, 'little')
                u.producer.last_child = self.models[self.st['objects'].index(last)] if last else 0
                self.put(self.st['objects'][i], own)
                self.put(model, u)
            return None
        if wanted is None:
            return None
        code, _, interval = wanted
        self.put(self.reentrant_payload, self.ty['Payload'](model, 0, interval[self.m.name], 0, 0))
        return code

    def _native_notify(self, context, model, channel, action, target):
        try:
            require(context == self.manager, 'notify context')
            code = self._note(model, channel, action, target)
            if code is not None:
                rc = self.m.call('sf2_move_manager_post', 'pupu', self.manager, code, self.reentrant_payload, 0)
                require(rc == OK, 'reentrant post refused')
        except Exception as error:      # ctypes would swallow it
            self.failure = error

    def _arm_notify(self, uc, address, size, _):
        context, model, channel, action = (uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                                                                    UC_ARM_REG_R3))
        target = struct.unpack('<I', uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 4))[0]
        require(context == self.manager, 'notify context')
        code = self._note(model, channel, action, target)
        if code is None:
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        for register, value in ((UC_ARM_REG_R0, self.manager), (UC_ARM_REG_R1, code),
                                (UC_ARM_REG_R2, self.reentrant_payload), (UC_ARM_REG_R3, 0)):
            uc.reg_write(register, value)
        uc.reg_write(UC_ARM_REG_PC, self.m.arm.symbols['sf2_move_manager_post'])

    # -------------------------------------------------------- build
    def build(self, w):
        m, ty = self.m, self.ty
        self.failure = None
        st = self.st = P.setup_portable_state(m, ty, 0x12345678, w['order'], w['rows'], w['parents'], w['children'],
                                              w['encoded'], w['active'], w['groups'], [], {})
        self.action_memory = {}
        raw = b''.join(bytes(ty['UAction'](a['player'], a['kind'], a['value'], a['method'], a['id'], 0))
                       for a in w['actions'])
        base = alloc(m, raw)
        size = C.sizeof(ty['UAction'])
        self.actions = [base + k * size for k in range(len(w['actions']))]

        # Moves: candidates and current Moves.
        moves = w['moves']
        arr, _, _ = P.write_portable_moves(st, moves)
        self.umoves = [m.alloc(C.sizeof(ty['UMove'])) for _ in moves]
        for k, d in enumerate(moves):
            pm = P_at(self, 'ProdMove', arr, k)
            move_id = d['arm']
            u = ty['UMove']()
            u.select.play = S.put_move_fields(m, move_id, d['velocity_bits'])
            u.select.transitions = T.put_transitions(m, d['records'])
            u.select.transition_count = len(d['records'])
            u.select.ref = move_id + 0xa8
            u.select.priority = d['priority']
            u.select.word_5c = d['word_5c']
            u.select.physical = d['physical']
            u.inner.exclusions = ty['Excl'](self.ptrs([self.umoves[j] for j in d['excludes']]), len(d['excludes']))
            u.inner.conditions, u.inner.condition_count = pm.conditions, pm.condition_count
            if d['tactics']:
                # Only the count is read by the ported inner selector.
                u.inner.tactics = self.ptrs([self.umoves[k]] * d['tactics'])
                u.inner.tactic_count = d['tactics']
            u.actions = self.ptrs([self.actions[a] for a in d['action_ids']])
            u.action_count = len(d['action_ids'])
            self.put(self.umoves[k], u)
            pm.select = self.umoves[k]
            m.write(arr + k * C.sizeof(ty['ProdMove']), bytes(pm))
        trs, _ = A.write_triggers(st, w['triggers'])
        self.utriggers = []
        for p, d in zip(trs, w['triggers']):
            u = ty['UTrigger'](self.get('Trigger', p), self.ptrs([self.actions[a] for a in d['action_ids']]),
                               len(d['action_ids']))
            self.utriggers.append(alloc(m, bytes(u)))

        # Models.
        msize = C.sizeof(ty['ProdMove'])
        move_rows, trigger_rows = {}, {}
        for b in range(13):
            raw = b''.join(m.read(arr + k * msize, msize) for k in w['move_buckets'][b])
            move_rows[b] = (alloc(m, raw) if raw else 0, len(w['move_buckets'][b]))
            trigger_rows[b] = (self.ptrs([self.utriggers[k] for k in w['trigger_buckets'][b]]),
                               len(w['trigger_buckets'][b]))
        self.models = [m.alloc(C.sizeof(ty['UModel'])) for _ in range(4)]
        old = st['pmodels']
        self.shells = []
        for i in range(4):
            u = ty['UModel']()
            pm = self.get('ProdModel', old[i])
            pm.parent = self.models[old.index(pm.parent)] if pm.parent else 0
            pm.last_child = self.models[old.index(pm.last_child)] if pm.last_child else 0
            pm.critical, pm.shock, pm.block = FLAGS[i]
            pm.move_word_80 = 0x1234
            u.producer = pm
            u.dispatch.model = self.models[i]
            u.dispatch.word_228, u.dispatch.word_22c = struct.unpack_from('<2I', w['models'][i]['state'], 0x10)
            for b in range(13):
                u.dispatch.move_buckets[b] = ty['MoveBucket'](*move_rows[b])
                u.dispatch.trigger_buckets[b] = ty['TriggerBucket'](*trigger_rows[b])
            shell = S.put_model(m, w['models'][i])
            self.shells.append(shell)
            u.pending, u.target, u.state = shell['pending'], shell['target'], shell['state']
            u.current = self.umoves[w['current'][i]] if w['current'][i] is not None else 0
            u.other = 0 if OTHER[i] is None else self.models[OTHER[i]]
            u.word_224 = 0x22402240
            storage = 16
            rows = w['trackers'][i]
            recs = m.alloc(storage * C.sizeof(ty['TrackerRec']))
            m.write(recs, bytes(storage * C.sizeof(ty['TrackerRec'])))
            for k, (mv, words) in enumerate(rows['rows']):
                rec = ty['TrackerRec'].from_buffer_copy(
                    (self.umoves[mv] if mv is not None else 0).to_bytes(m.ptr, 'little') + struct.pack('<6I', *words))
                m.write(recs + k * C.sizeof(ty['TrackerRec']), bytes(rec))
            u.tracker = ty['TrackerList'](recs, len(rows['rows']), rows['capacity'], storage)
            self.put(self.models[i], u)
            own = self.get('Owned', st['objects'][i])
            own.context.ctx.direction = -1
            self.put(st['objects'][i], own)
        st['pmodels'] = self.models

        n = len(w['order'])
        cand = C.sizeof(ty['Candidate'])
        buffers = alloc(m, b''.join(bytes(ty['CandBuf'](m.alloc(96 * cand), 0, 96)) for _ in range(4)))
        self.pool = m.alloc(64 * C.sizeof(ty['Slot']))
        m.write(self.pool, bytes(64 * C.sizeof(ty['Slot'])))
        g = ty['UManager']()
        g.contexts = st['manager']
        g.models, g.model_count = self.ptrs([self.models[i] for i in w['order']]), n
        g.pool, g.pool_capacity = self.pool, 64
        g.events, g.event_capacity = m.alloc(64 * m.ptr), 64
        g.pending, g.pending_capacity = m.alloc(64 * m.ptr), 64
        g.candidates = ty['CandTable'](buffers, 0, 4)
        g.queue = ty['Queue'](m.alloc(512 * 2 * m.ptr), 0, 512)
        g.counter, g.rng = w['counter'], w['seed']
        self.manager = m.alloc(C.sizeof(ty['UManager']))
        g.notify, g.context = self.callback_address, self.manager
        g.scratch = ty['Scratch'](m.alloc(4 * m.ptr), m.alloc(4 * m.ptr), m.alloc(97 * cand),
                                  m.alloc(97 * C.sizeof(ty['Inner'])), m.alloc(97 * 4), 4, 97)
        self.put(self.manager, g)
        self.payload = m.alloc(C.sizeof(ty['Payload']))
        self.reentrant_payload = m.alloc(C.sizeof(ty['Payload']))
        self.results = m.alloc(4 * 84)
        self.stats = m.alloc(116)
        self.perks = F.put_manager(m, ty, w['groups'], []) if w['active'] else 0

    # -------------------------------------------------------- calls
    def payload_parts(self, ev):
        """(interval, hit, expired) written by the shared event writer."""
        e = self.get('ProdEvent', P.write_portable_event(self.st, dict(ev, target=None)))
        return e.base.interval, e.hit, e.expired_name

    def post(self, ev):
        ty = self.ty
        interval, hit, expired = self.payload_parts(ev)
        first = self.models[ev['source']]
        second = 0
        if ev['type'] == 7:
            first, second = self.models[ev['source'] ^ 1], first
        self.put(self.payload, ty['Payload'](first, second, interval, ev.get('stage', 0), hit, expired))
        return self.m.call('sf2_move_manager_post', 'pupu', self.manager, ev['type'], self.payload, ev['chained'])

    def update(self, manager=None):
        self.notes = []
        self.m.write(self.results, b'\xee' * (4 * 84))
        self.m.write(self.stats, b'\xee' * 116)
        rc = self.m.call('sf2_move_manager_update', 'pppp', self.manager if manager is None else manager, self.perks,
                         self.results, self.stats)
        if self.failure:
            raise self.failure
        return rc

    # -------------------------------------------------------- state
    def slots(self, pointer, count):
        size = C.sizeof(self.ty['Slot'])
        raw = self.m.read(pointer, count * self.m.ptr) if count else b''
        return [(int.from_bytes(raw[k:k + self.m.ptr], 'little') - self.pool) // size
                for k in range(0, len(raw), self.m.ptr)]

    def snapshot(self, order):
        m, ty = self.m, self.ty
        g = self.get('UManager', self.manager)
        out = dict(counter=g.counter, rng=g.rng, queue=g.queue.count, events=self.slots(g.events, g.event_count),
                   pending=self.slots(g.pending, g.pending_count), pool=[])
        index = lambda p: self.models.index(p) if p else None
        for k in range(g.pool_count):
            s = P_at(self, 'Slot', self.pool, k)
            out['pool'].append((index(s.event.source), index(s.event.target), s.event.base.type,
                                s.event.base.chained, s.used))
        out['candidates'] = []
        require(g.candidates.count == len(order), 'candidate table count')
        for k in range(g.candidates.count):
            b = P_at(self, 'CandBuf', g.candidates.buffers, k)
            row = []
            for j in range(b.count):
                c = P_at(self, 'Candidate', b.items, j)
                row.append((self.umoves.index(c.move), c.sign, c.byte_8, c.chained, c.context, c.word_10))
            out['candidates'].append(row)
        out['links'] = {}
        for k, p in enumerate(self.actions):
            linked = self.get('UAction', p).linked
            if linked:
                out['links'][k] = self.models.index(linked)
        out['models'] = []
        for i in range(4):
            u = self.get('UModel', self.models[i])
            sh = self.shells[i]
            pend = struct.unpack('<3Ii', m.read(sh['pending'], 16)) + (m.read(sh['pending'] + 16, 1)[0],)
            s = m.read(sh['state'], 17)
            state = struct.unpack_from('<4I', s) + (s[16],)
            require((u.dispatch.word_228, u.dispatch.word_22c) == state[2:4], 'dispatch/state word mirror')
            tracker = []
            for k in range(u.tracker.count):
                r = P_at(self, 'TrackerRec', u.tracker.records, k)
                tracker.append((self.umoves.index(r.move) if r.move else None,
                                bytes(r)[m.ptr:m.ptr + 24].hex()))
            own = self.get('Owned', self.st['objects'][i])
            out['models'].append(dict(
                pending=pend, state=state, word_224=u.word_224, tracker=(tracker, u.tracker.capacity),
                nodes=[m.read(sh['node_mem'] + 64 * k + 8, 24).hex() for k in range(sh['count'])],
                context=(own.context.ctx.check, u.producer.event_link, u.producer.move_word_80,
                         own.context.ctx.direction)))
        return out


def difference(got, want, path=''):
    """First differing element, for diagnostics."""
    if type(got) is type(want) and isinstance(got, (list, tuple)) and len(got) == len(want):
        for k, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return difference(a, b, f'{path}[{k}]')
    if isinstance(got, dict) and isinstance(want, dict) and got.keys() == want.keys():
        for k in got:
            if got[k] != want[k]:
                return difference(got[k], want[k], f'{path}.{k}')
    return f'{path}: {got} != {want}'


def P_at(portable, name, base, index):
    return portable.get(name, base + index * C.sizeof(portable.ty[name]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-move-manager-update' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    portables = [Portable(m, layouts(m.ptr)) for m in (T.NativeMachine(C.CDLL(str(lib))), T.ArmMachine(arm))]

    o = OriginalMoveManagerUpdate()
    o.node_table = {}
    source = INPUT / 'unpacked/files/assets/animations/moves.xml'
    source_sha = sha256(source.read_bytes())
    root, _ = preprocess(ET.parse(source).getroot())

    # ------------------------------------------------------------ corpus
    supported = {'RoundStage', 'Keys', 'Player', 'Health', 'Operator', 'CurrentInterval', 'CurrentAnimation',
                 'PhysicsFrameNumber', 'RoundResult', 'Bullets', 'Name', 'ModExists'}

    def supports(el):
        return el is None or all(c.tag in supported and (c.tag != 'Operator' or supports(c)) for c in el)

    def selectable(el):
        ev = el.find('Events')
        return ev is not None and supports(el.find('Conditions')) and all(e.tag != 'IntervalStart' for e in ev)

    def event_groups(el):
        """event code -> all matching Actions supported, for one source Move."""
        groups = {}
        for a in el.find('Actions') if el.find('Actions') is not None else ():
            b = action_base(a)
            if b['kind'] == 1:
                groups.setdefault(b['value'], []).append(a.tag in SUPPORTED_TAGS)
        return {k: all(v) for k, v in groups.items()}

    def has_create(el):
        return el.find('Actions') is not None and any(a.tag == 'CreatePlayer' for a in el.find('Actions'))

    all_moves = [el for el in root.find('Moves')]
    wanted = {'StanceIdle', 'FrontKick', 'UpperCut', 'LowKick', 'WalkForward', 'WalkBackward', 'HitHead', 'Block'}
    candidates = []
    for el in all_moves:
        if selectable(el) and not has_create(el) and (el.get('Name') in wanted or len(candidates) < 20):
            candidates.append(el)
    currents = [el for el in all_moves if not has_create(el) and any(event_groups(el).values())]
    create_excluded = sum(1 for el in all_moves if has_create(el) and any(
        ok for ok in event_groups(el).values()))
    # One refusal source: whole Move whose Strike group holds a sound.
    refused_current = next(el for el in all_moves if not has_create(el) and event_groups(el).get(7) is False and
                           any(a.tag == 'RandomSound' for a in el.find('Actions')))

    fixture_xml = [
        '<Move Name="EndA" Priority="10"><Events><AnimationEnd Player="Me"/></Events><Conditions><RoundStage Name="Fight"/></Conditions></Move>',
        '<Move Name="EndB" Priority="10"><Events><AnimationEnd Player="Both"/><AnimationStart Player="Both"/></Events></Move>',
        '<Move Name="EveryA" Priority="5"><Events><EveryFrame Player="Both"/></Events></Move>',
        '<Move Name="EveryB" Priority="5"><Events><EveryFrame Player="Me"/></Events></Move>',
        '<Move Name="Physical" Priority="7"><Events><Birth Player="Both"/><Hit Player="Both"/></Events></Move>',
        '<Move Name="IntervalMove" Priority="3"><Events><IntervalEnd Player="Both" Type="Attack" Name="HitBox"/></Events></Move>',
        '<Move Name="ChainA" Priority="4"><Events><KeyPressed Player="Me"/></Events><Conditions><Keys><Key Button="Punch" Type="Tap"/></Keys></Conditions></Move>',
        '<Move Name="ChainB" Priority="4"><Events><KeyPressed Player="Both"/></Events></Move>',
        '<Move Name="BaseMiss" Priority="1"><Events><EveryFrame Player="Enemy"/></Events></Move>',
    ]
    fixtures = [ET.fromstring(x) for x in fixture_xml]
    trigger_els = [t for t in root.find('Triggers') if selectable(t)
                   and all(a.tag in SUPPORTED_TAGS for a in t.find('Actions'))]
    trigger_excluded = {t.get('Name'): ('Conditions/Events' if not selectable(t) else 'Actions')
                        for t in root.find('Triggers') if t not in trigger_els}
    # Fixture Triggers hold copies of genuine source Action nodes.
    sample = {}
    for node in root.iter():
        if node.tag in SUPPORTED_TAGS | {'Sound'}:
            sample.setdefault(node.tag, node)

    def fixture_trigger(name, events, tags, conditions=''):
        t = ET.fromstring(f'<Trigger Name="{name}"><Events>{events}</Events>{conditions}<Actions/></Trigger>')
        for tag in tags:
            name_of, _, player = tag.partition(':')
            node = copy.deepcopy(sample[name_of])
            if player:
                node.set('Player', player)
            t.find('Actions').append(node)
        return t
    trigger_fixtures = [
        fixture_trigger('EveryAll', '<EveryFrame Player="Me"/>',
                        ('Effect', 'StopEffect', 'StopFollowEffect', 'ZoomEffect', 'ShakeScreen', 'TryOnEnd')),
        fixture_trigger('DeleteAll', '<KeyReleased Player="Both"/><Birth Player="Me"/>',
                        ('Delete:Me', 'Delete:Parent', 'Delete:Child', 'Delete:Enemy', 'Delete:Both', 'Delete:Null')),
        fixture_trigger('Empty', '<EveryFrame Player="Both"/>', ()),
        fixture_trigger('EndZoom', '<AnimationEnd Player="Both"/>', ('ZoomEffect',),
                        '<Conditions><RoundStage Name="Fight"/></Conditions>'),
        fixture_trigger('IntervalFx', '<IntervalEnd Player="Both" Type="Attack" Name="HitBox"/>', ('Effect',)),
        fixture_trigger('BaseFx', '<EveryFrame Player="Enemy"/>', ('StopEffect',)),
        fixture_trigger('Noisy', '<EveryFrame Player="Both"/>', ('ZoomEffect', 'Sound')),
    ]

    # ------------------------------------------------------------ genuine parsing
    move_els = candidates + fixtures + currents + [refused_current]
    trigger_all = trigger_els + trigger_fixtures
    empty = ET.Element('Events')

    def wrap(conditions):
        w = ET.Element('Transitions')
        tr = ET.SubElement(w, 'Transition')
        if conditions is not None:
            tr.append(copy.deepcopy(conditions))
        return w

    def part(el, name):
        found = el.find(name)
        return copy.deepcopy(found) if found is not None else ET.Element(name)
    event_rows = o.parse_events([copy.deepcopy(el.find('Events')) if el in candidates or el in fixtures or el in trigger_all
                                 else empty for el in move_els + trigger_all])
    n_bucket = len(candidates) + len(fixtures)
    tactics_of = lambda el: el.find('Tactics/Conditions')
    condition_rows = o.parse_all([wrap(el.find('Conditions')) for el in move_els[:n_bucket] + trigger_all] +
                                 [wrap(tactics_of(el)) for el in move_els[:n_bucket]])
    transition_rows = o.parse_all([part(el, 'Transitions') for el in move_els[:n_bucket]])
    action_rows = o.parse_actions([part(el, 'Actions') for el in move_els + trigger_all])

    actions, action_index = [], {}
    for el, row in zip(move_els + trigger_all, action_rows):
        for node, (tag, pointer) in zip(part(el, 'Actions'), row):
            a = o.read_action(pointer)
            require((a['player'], a['kind'], a['value']) == tuple(action_base(node)[k] for k in ('player', 'kind', 'value')),
                    f'{el.get("Name")}/{tag}: Action base')
            require(a['execute'] in METHODS and (METHODS[a['execute']] < 7) == (tag in SUPPORTED_TAGS),
                    f'{tag}: vtable+8 {a["execute"]:#x}')
            a.update(method=METHODS[a['execute']], id=len(actions), tag=tag)
            action_index[pointer] = len(actions)
            actions.append(a)

    rng = random.Random(0x489fa0)
    velocities = [(0.0, 0.0, 0.0), (1.5, -0.25, 3.0), (-0.75, 0.0, -0.5)]
    move_defs = []
    for k, el in enumerate(move_els):
        bucketed = k < n_bucket
        records = [o.read_record(p) for p in transition_rows[k][0]] if bucketed else []
        if bucketed:
            require(T.strip(records) == TA.transitions(part(el, 'Transitions')), f'{el.get("Name")}: transitions converter')
        specs = event_rows[k][0]
        tactics = tactics_of(el)
        move_defs.append(dict(
            name=el.get('Name'), names=[el.get('Name').encode()], spec_ptrs=specs,
            specs=[o.read_spec(p) for p in specs], cond_rec=condition_rows[k][0][0] if bucketed else None,
            conditions=o.read_record(condition_rows[k][0][0])['conditions'] if bucketed else [],
            tactics_rec=condition_rows[n_bucket + len(trigger_all) + k][0][0] if bucketed and tactics is not None else None,
            tactics=len(tactics) if bucketed and tactics is not None else 0,
            transition_ptrs=transition_rows[k][0] if bucketed else [], records=records,
            action_ptrs=[p for _, p in action_rows[k]], action_ids=[action_index[p] for _, p in action_rows[k]],
            priority=int(el.get('Priority') or 0), word_5c=0x5c000 + k, word_80=0x100 + k,
            physical=int(el.get('Name') == 'Physical'),
            velocity_bits=tuple(T.fbits(v) for v in velocities[k % 3]), excludes=[], identity=k + 1))
    by_name = {d['name']: k for k, d in enumerate(move_defs[:n_bucket])}
    trigger_defs = []
    for k, el in enumerate(trigger_all):
        specs = event_rows[len(move_els) + k][0]
        rec = condition_rows[n_bucket + k][0][0]
        row = action_rows[len(move_els) + k]
        trigger_defs.append(dict(name=el.get('Name'), spec_ptrs=specs, specs=[o.read_spec(p) for p in specs],
                                 cond_rec=rec, conditions=o.read_record(rec)['conditions'], names=[], word_5c=0,
                                 word_80=0, identity=k + 1, action_ptrs=[p for _, p in row],
                                 action_ids=[action_index[p] for _, p in row]))
    expired_names = sorted({sp['name'] for d in trigger_defs for sp in d['specs'] if sp['type'] == 15}) + [b'Nobody']
    stage_names = sorted({sp['stage'] for d in trigger_defs for sp in d['specs'] if sp['type'] == 1}) or [2]

    stats, coverage, digest = Counter(), set(), hashlib.sha256()
    delivered, selected = Counter(), Counter()
    model_of = {o.obj(i): i for i in range(4)}
    groups = [[[(b'PerkA', b'Buff', b'ModFlag', 0)]]]
    initial = dict(intervals=[], moves=[b'InitMove'],
                   animations=[[b'old-me'], [b'old-enemy'], [b'old-parent'], [b'old-child']], physics=[0, 0, 0])
    parents, children = [1, None, None, None], [[2, 3], [], [], []]
    current_index = {id(el): n_bucket + k for k, el in enumerate(currents + [refused_current])}

    def bucket_rows(defs, skip, base):
        rows = {b: [] for b in range(13)}
        for k, d in enumerate(defs):
            if skip(d):
                continue
            if d['name'] == base:
                rows[0].append(k)
                continue
            for b in dict.fromkeys(D.bidx(sp['type']) for sp in d['specs']):
                rows[b].append(k)
        return rows

    def make_world(index, els, chain):
        order = [[0, 1, 2, 3], [3, 1, 0, 2], [0, 2], [2, 0, 1]][index % 4]
        rows = [P.encode_row(i, stage=2, check=int(i == 1),
                             anim_names=[els[i].get('Name').encode()]) for i in range(4)]
        current = [current_index[id(els[i])] for i in range(4)]
        nodes = lambda i: [((T.fbits(1.5 + k + i), T.fbits(-2.25 * k), T.fbits(0.125 * k)),
                            (T.fbits(9.0), T.fbits(-9.0), T.fbits(float(k)))) for k in range((index + i) % 4)]
        models = [dict(nodes=nodes(i), pending=(0x70 + i, i, 0x71, i & 1, -1 + i),
                       state=struct.pack('<6I', 0x2180 + i, 0x21c0 + i, 0x20 + i, 0x22402240, 0xdead0000 + i, 0xfeed0000 + i))
                  for i in range(4)]
        for i in range(4):      # byte +0x220 only, the rest of the word is not modelled
            models[i]['state'] = models[i]['state'][:8] + bytes([i, 0, 0, 0]) + models[i]['state'][12:]
        trackers = []
        for i in range(4):
            count = (index + i) % 4
            picked = [current[0], current[1], None][:count] if index % 2 else [current[3], current[2], 0][:count]
            picked = list(dict.fromkeys(picked))
            trackers.append(dict(capacity=len(picked) + (index + i) % 2, rows=[
                (mv, (T.fbits(1.5 + k), T.fbits(-0.5), T.fbits(7.0), T.fbits(-1.25 * k), T.fbits(3.0), 0x1800 + k))
                for k, mv in enumerate(picked)]))
        moves = [dict(d, excludes=[]) for d in move_defs]
        if chain and index % 3:
            moves[by_name['ChainA']]['excludes'] = [by_name['ChainB']]
        skip_move = lambda d: move_defs.index(d) >= n_bucket or (chain and d['tactics'])
        return dict(index=index, order=order, rows=rows, parents=parents, children=children,
                    active=bool(index & 1), groups=groups, current=current, models=models, trackers=trackers,
                    moves=moves, triggers=trigger_defs, actions=actions, seed=rng.getrandbits(31),
                    counter=(0, 0xfffffffe, 0x1234)[index % 3], chain=chain, els=els,
                    move_buckets=bucket_rows(move_defs, skip_move, 'BaseMiss'),
                    trigger_buckets=bucket_rows(trigger_defs, lambda d: d['name'] == 'Noisy', 'BaseFx'))

    def build_arm(w):
        o.initialize(initial, 0x12345678, 4)
        for a in actions:
            o.put32(a['address'] + 0x10, 0)
        w['encoded'] = o.update_sources(w['rows'], parents, children)
        if w['active']:
            o.update_manager(groups, [])
        for i in range(4):
            ctx = o.obj(i) + 0x2a4
            o.put32(ctx + 0x7c, 0)
            o.put32(ctx + 0x84, 0xffffffff)
            o.put32(ctx + 0x88, 0x1234)
            o.uc.mem_write(ctx + 0xa8, b'\0')
        o.run_manager(w['order'], w['active'])
        o.reset_producer_arena(4)
        for d in w['moves'][:n_bucket] + w['triggers']:
            for sp in d['specs']:
                o.uc.mem_write(sp['address'] + 0x1c, o.prod_string(sp['type_name']))
                o.put32(sp['address'] + 4, 0)
        used = set(range(n_bucket)) | set(w['current'])
        for k, d in enumerate(w['moves']):
            d['arm'] = o.build_update_move(d) if k in used else 0
        for d in w['moves']:
            if d['excludes']:
                o.set_exclusions(d['arm'], [w['moves'][j]['arm'] for j in d['excludes']])
        w['arm_move'] = {d['arm']: k for k, d in enumerate(w['moves']) if d['arm']}
        w['arm_move'][0] = None
        w['arm_triggers'] = [o.build_update_trigger(d) for d in w['triggers']]
        w['trigger_info'] = {o.read32(t + 4) + 0x28: d['name'] for t, d in zip(w['arm_triggers'], w['triggers'])}
        for i in range(4):
            o.clear_model_buckets(i)
            for b in range(13):
                o.set_model_move_bucket(i, REP_TYPE[b], [w['moves'][k]['arm'] for k in w['move_buckets'][b]])
                o.set_model_trigger_bucket(i, REP_TYPE[b], [w['arm_triggers'][k] for k in w['trigger_buckets'][b]])
            t = w['trackers'][i]
            o.setup_model(i, w['models'][i], OTHER[i], dict(capacity=t['capacity'], rows=[
                struct.pack('<7I', 0 if mv is None else w['moves'][mv]['arm'], *words) for mv, words in t['rows']]))
            o.set_model_hit_flags(i, *FLAGS[i])
            o.set_model_hit_target_anim(i, 0, 0, w['moves'][w['current'][i]]['arm'], 0, 0)
        o.setup_manager(w['order'], w['seed'], w['counter'])
        # Only the Moves that exist in the original arena are portable ids.
        for k, d in enumerate(w['moves']):
            if not d['arm']:
                d['arm'] = 0x50000000 + k

    def build_all(w):
        build_arm(w)
        interval = o.build_event_alloc(12, 0, None, interval=(b'HitBox', 4))
        w['interval'] = dict(arm_original=o.read32(interval + 8))
        for p in portables:
            p.build(w)
            w['interval'][p.m.name] = p.payload_parts(dict(type=12, source=0, interval=(b'HitBox', 4)))[0]

    def post_all(ev):
        data = 0
        if ev['type'] in (6, 7):
            c, s, _ = FLAGS[ev['source']]
            ev['hit'] = dict(class_kind=2, parts=[(b'Fist', 0, 100)], physics_active=0, physics_frame=0,
                             animation_move=1, animation_start=0, animation_counter=0, critical=c, shock=s)
        raw = o.build_event_alloc(ev['type'], ev['source'], None, stage=ev.get('stage', 0), interval=ev.get('interval'),
                                  hit=ev.get('hit'), expired_name=ev.get('expired_name'))
        data = o.read32(raw + 8)
        first, second = o.obj(ev['source']), 0
        if ev['type'] == 7:
            first, second = o.obj(ev['source'] ^ 1), first
        o.post(ev['type'], first, second, data, ev['chained'])
        for p in portables:
            require(p.post(ev) == OK, f'{p.m.name}: post {ev["type"]} refused')

    def arm_snapshot(w):
        index = {p: k for k, (p, _) in enumerate(o.pool())}
        out = dict(counter=o.read32(MANAGER + 0x20), rng=o.read32(RNG_STATE), queue=len(o.words(MANAGER + 0x70)),
                   events=[index[p] for p in o.words(MANAGER + 8)], pending=[index[p] for p in o.words(MANAGER + 0x14)],
                   pool=[])
        for pointer, used in o.pool():
            e = o.event(pointer)
            out['pool'].append((model_of.get(e['source']), model_of.get(e['target']), e['type'], e['chained'], used))
        out['candidates'] = [[(w['arm_move'][mv], sign & 0xffffffff, b8, ch, cx, w10)
                              for mv, sign, b8, ch, cx, w10, _ in slot] for slot in o.read_candidates_table()]
        out['links'] = {a['id']: model_of[o.read32(a['address'] + 0x10)] for a in actions
                        if o.read32(a['address'] + 0x10)}
        out['models'] = []
        for i in range(4):
            s = o.model_state(i)
            rows, capacity = o.tracker(i)
            ctx = o.obj(i) + 0x2a4
            out['models'].append(dict(
                pending=s['pending'], state=s['state'], word_224=s['word_224'],
                tracker=([(w['arm_move'][struct.unpack_from('<I', r)[0]], r[4:].hex()) for r in rows], capacity),
                nodes=[n.hex() for n in s['nodes']],
                context=(o.uc.mem_read(ctx + 0xa8, 1)[0], o.read32(ctx + 0x7c), o.read32(ctx + 0x88),
                         struct.unpack('<i', o.uc.mem_read(ctx + 0x84, 4))[0])))
        return out

    def arm_notes():
        out = []
        for channel, model, payload in o.notes:
            if channel == 5:
                what = model_of[payload] if payload else None
            elif channel == 14:
                require(payload == 0, 'TryOnEnd payload')
                what = None
            else:
                what = action_index[payload]
            out.append((channel, model_of[model], what))
        return out

    def check_phases(w, posted):
        """Order inside 0x4a489d18, from the original's own call sites."""
        names = [p[0] for p in o.phases]
        require(names[0] == 'dispatch' and names.count('dispatch') == 1 and names.count('select') == 1, 'phase count')
        last_event = max((k for k, n in enumerate(names) if n == 'event_actions'), default=0)
        triggers = [k for k, n in enumerate(names) if n == 'trigger']
        require(not triggers or last_event < triggers[0], 'event Actions precede Trigger delivery')
        require(all(k < names.index('select') for k in triggers), 'Trigger delivery precedes selection')
        require(names.count('event_actions') == posted, 'one 0x4a44f244 per dispatched event')
        info = w['trigger_info']
        require(all(p[2] in info and p[1] in model_of for p in o.phases if p[0] == 'trigger'), '0x4a497304 arguments')
        return names

    def step(w, posts, reentrant, label):
        for ev in posts:
            post_all(ev)
        o.reentrant = {k: v if v == 'drop_child' else (v, w['interval']['arm_original'] if v == 12 else 0)
                       for k, v in reentrant.items()}
        for p in portables:
            p.reentrant = {k: v if v == 'drop_child' else (v, 0, w['interval'] if v == 12 else {p.m.name: 0})
                           for k, v in reentrant.items()}
        dispatched = len(o.words(MANAGER + 8))
        before_rng = o.read32(RNG_STATE)
        o.update(w['active'])
        names = check_phases(w, dispatched)
        want, notes = arm_snapshot(w), arm_notes()
        require(len(o.deleted) == len(set(o.deleted)) == names.count('trigger'), 'every queue record is freed once')
        picks = list(o.picks)
        # Reentrant posts by phase: lost with the released vector or kept.
        first_trigger = names.index('trigger') if 'trigger' in names else len(names)
        posting = [k for k, p in enumerate(o.phases) if p[0] == 'note' and isinstance(reentrant.get(p[1]), int)
                   and reentrant[p[1]] != 12]
        lost = sum(k < first_trigger for k in posting)
        kept = len(posting) - lost
        rotated = 'rotate' in names
        for p in portables:
            tag = f'{label}/{p.m.name}'
            rc = p.update()
            require(rc == OK, f'{tag}: update rc={rc}')
            require(p.notes == notes, f'{tag}: notifications {p.notes} != {notes}')
            got = p.snapshot(w['order'])
            for key in want:
                require(got[key] == want[key], f'{tag}: {key} {difference(got[key], want[key])}')
            it = iter(picks)
            lists = o.words(MANAGER + 0x58) and struct.unpack('<I', o.uc.mem_read(MANAGER + 0x58, 4))[0]
            for k in range(len(w['order'])):
                r = P_at(p, 'Result', p.results, k)
                if not want['candidates'][k]:
                    require((r.outcome, r.chosen) == (0, NONE), f'{tag}: empty list result')
                    continue
                pick = next(it)
                begin = o.read32(lists + 12 * k)
                require((r.top, r.random, r.chosen) == (pick['top'], pick['random'], (pick['candidate'] - begin) // 0x18),
                        f'{tag}: draw')
                require(pick['model'] == o.obj(w['order'][k]), f'{tag}: applied model')
                if pick['applied'] == 'inner':
                    require((r.outcome, r.applied, r.kept) == (2, 0, pick['kept']), f'{tag}: inner selection')
                else:
                    require((r.outcome, r.applied) == (1, {'transition': 1, 'physical': 2}[pick['applied']]),
                            f'{tag}: applied {pick}')
            st = p.get('Stats2', p.stats)
            require((st.notifications, st.event_actions + st.trigger_actions) == (len(notes), len(notes)),
                    f'{tag}: action counters')
            require((st.triggers, st.lost, st.released) == (names.count('trigger'), lost, dispatched + lost),
                    f'{tag}: event counters')
            require((st.rotated, st.overwritten) == ((len(want['events']), kept) if rotated else (0, 0)),
                    f'{tag}: rotation counters')
            require(st.dispatch.events_processed == dispatched, f'{tag}: dispatch stats')
        stats['updates'] += 1
        stats['events_dispatched'] += dispatched
        stats['event_action_notifications'] += sum(p[0] == 'note' for p in o.phases[:first_trigger])
        stats['trigger_notifications'] += sum(p[0] == 'note' for p in o.phases[first_trigger:])
        stats['triggers_delivered'] += names.count('trigger')
        stats['candidates'] += sum(map(len, want['candidates']))
        stats['events_lost'] += lost
        stats['events_kept_from_delivery'] += 0 if rotated else kept
        stats['events_overwritten'] += kept if rotated else 0
        stats['pending_rotations'] += rotated
        stats['empty_updates'] += not dispatched
        stats['draws'] += len(picks)
        stats['ties'] += sum(p['top'] > 1 for p in picks)
        require(bool(picks) == (want['rng'] != before_rng), 'draws move the random state')
        for phase in o.phases:
            if phase[0] == 'trigger':
                delivered[w['trigger_info'][phase[2]]] += 1
        for pick in picks:
            if pick['applied'] != 'inner':
                selected[w['moves'][w['arm_move'][pick['move']]]['name']] += 1
            stats['applied_' + pick['applied']] += 1
            if pick['applied'] == 'inner':
                coverage.add(f'inner_kept:{pick["kept"] < pick["inner"]}')
        for channel, _, what in notes:
            coverage.add(f'channel:{channel}')
            if channel == 5:
                coverage.add(f'delete_target:{what is not None}')
        for ev in posts:
            coverage.add(f'event:{ev["type"]}')
        for k, v in reentrant.items():
            if any(n[0] == k for n in notes):
                coverage.add(f'reentrant:{k}:{v}')
        digest.update(json.dumps([label, want, notes, [{k: v for k, v in p.items() if k in ('top', 'random', 'applied',
                                                                                          'inner', 'kept')}
                                                        for p in picks], names], sort_keys=True,
                                 separators=(',', ':')).encode())
        return want, notes

    # ------------------------------------------------------------ sequences
    def choose_posts(w, count):
        posts = []
        for _ in range(count):
            source = rng.randrange(4)
            groups_of = event_groups(w['els'][source])
            code = rng.choice((10, 10, 9, 13, 13, 2, 3, 6, 7, 12, 12, 14, 15, 15, 1, 0, 4))
            if groups_of.get(code) is False or (code == 6 and OTHER[source] is None) or \
                    (code == 7 and OTHER[source] is None):
                continue
            ev = dict(type=code, source=source, chained=int(code == 2 and w['chain'] and rng.random() < 0.7))
            if code == 1:
                ev['stage'] = rng.choice(stage_names + [2])
            elif code == 12:
                ev['interval'] = (b'HitBox', 4)
            elif code == 15:
                ev['expired_name'] = rng.choice(expired_names)
            posts.append(ev)
        return posts

    fired = Counter()
    batches = [currents[k:k + 4] for k in range(0, len(currents), 4)]
    batches[-1] = (batches[-1] + currents)[:4]
    for index, els in enumerate(batches):
        # Model 3 has no +0x150 target, which Hit/Strike matching needs.
        els = sorted(els, key=lambda el: not any(event_groups(el).get(c) for c in (6, 7)))
        chain = index % 3 == 2
        w = make_world(index, els, chain)
        build_all(w)
        # Every supported event group of every current Move at least once.
        direct = []
        for i, el in enumerate(els):
            for code, ok in sorted(event_groups(el).items()):
                if ok and (code not in (6, 7) or OTHER[i] is not None):
                    ev = dict(type=code, source=i, chained=0)
                    direct.append(ev)
                    fired[el.get('Name'), code] += 1
                elif ok:
                    fired[el.get('Name'), code] += 0
        step(w, direct, {}, f's{index}/direct')
        for k in range(9):
            mode = [{}, {5: 'drop_child'}, {14: 13}, {17: 10}, {7: 13}, {15: 9, 17: 12}, {}, {8: 3, 5: 14}, {9: 12}][k]
            # Reentrant codes reach the next dispatch: keep their event groups runnable.
            if any(isinstance(v, int) and any(event_groups(el).get(v) is False for el in els) for v in mode.values()):
                mode = {}
            posts = [] if k == 6 else choose_posts(w, 2 + (index + k) % 5)
            step(w, posts, mode, f's{index}/u{k}')
        stats['sequences'] += 1
        if (index + 1) % 10 == 0:
            print(f'MoveManager update: {index + 1}/{len(batches)} sequences / {stats["updates"]} updates', flush=True)
    missing_groups = [k for k, v in fired.items() if not v]
    stats['corpus_event_groups_run'] = sum(1 for v in fired.values() if v)

    # ------------------------------------------------------------ tracker 0x4a49fd08 alone
    for count in range(5):
        for spare in (0, 1):
            for pick in range(count + 1):
                for kind in (0, 1):
                    values = [0x3fc00000, 0x80000000, 0x00000001, 0x7f800000, 0xff7fffff, 0x33333333]
                    ids = [0x100 + k for k in range(count)]
                    rows = [struct.pack('<7I', ids[k], *[values[(k + j + pick) % 6] for j in range(5)], 0x55 + k)
                            for k in range(count)]
                    move = ids[pick] if pick < count else 0x999
                    want_rows, want_capacity = o.fold_direct(rows, count + spare, kind, move)
                    if kind:
                        require((want_rows, want_capacity) == previous, 'both tracker lists use one algorithm')
                        continue
                    previous = (want_rows, want_capacity)
                    for p in portables:
                        m, ty = p.m, p.ty
                        size = C.sizeof(ty['TrackerRec'])
                        mem = m.alloc(size * 6)
                        m.write(mem, b''.join(int.from_bytes(r[:4], 'little').to_bytes(m.ptr, 'little') + r[4:] +
                                              bytes(size - m.ptr - 24) for r in rows))
                        lp = alloc(m, bytes(ty['TrackerList'](mem, count, count + spare, 6)))
                        require(m.call('sf2_move_tracker_fold', 'pp', lp, move) == OK, 'fold refused')
                        li = p.get('TrackerList', lp)
                        got = [m.read(mem + k * size, size) for k in range(li.count)]
                        got = [struct.pack('<I', int.from_bytes(g[:m.ptr], 'little')) + g[m.ptr:m.ptr + 24] for g in got]
                        require((got, li.capacity) == previous, f'{m.name}: tracker fold {count}/{spare}/{pick}')
                    stats['tracker_folds'] += 1
                    digest.update(b''.join(want_rows) + struct.pack('<I', want_capacity))

    # ------------------------------------------------------------ refusals
    def refuse(label, change, posts, rc, original=None, writes=False):
        """The original reaches the body the port refuses (when given); C
        refuses before payloads, draws and the counter."""
        els = [refused_current if k == 0 else currents[k] for k in range(4)]
        w = make_world(4, els, False)
        change(w)
        build_all(w)
        for ev in posts:
            post_all(ev)
        reached = None
        if original:
            try:
                o.update(w['active'])
            except RefusedBody as body:
                reached = str(body)
            require(reached == original, f'{label}: original reached {reached}')
            stats['original_refused_bodies'] += 1
        for p in portables:
            if 'after' in w:
                w['after'](p)
            before = p.snapshot_raw()
            got = p.update()
            require(got == rc, f'{label}/{p.m.name}: rc={got}')
            require(not p.notes, f'{label}/{p.m.name}: payload ran')
            g = p.get('UManager', p.manager)
            require((g.counter, g.rng) == (w['counter'], w['seed']), f'{label}/{p.m.name}: draw/counter moved')
            if not writes:
                require(p.snapshot_raw() == before, f'{label}/{p.m.name}: refusal wrote')
            stats['refusals'] += 1
        coverage.add('refusal:' + label)

    def snapshot_raw(self):
        out = [self.m.read(self.manager, C.sizeof(self.ty['UManager']))]
        for i in range(4):
            out += [self.m.read(self.models[i], C.sizeof(self.ty['UModel'])),
                    self.m.read(self.st['objects'][i], C.sizeof(self.ty['Owned'])),
                    self.m.read(self.shells[i]['state'], 20), self.m.read(self.shells[i]['pending'], 20)]
        return out
    Portable.snapshot_raw = snapshot_raw

    every = [dict(type=13, source=0, chained=0)]
    nothing = lambda w: None

    def noisy(w):
        k = next(k for k, d in enumerate(trigger_defs) if d['name'] == 'Noisy')
        w['trigger_buckets'] = {b: [k] if b == 10 else [] for b in range(13)}
    sound_el = event_groups(refused_current)
    require(sound_el[7] is False, 'refused current Move')
    first_refused = next(a.tag for a in refused_current.find('Actions') if action_base(a)['kind'] == 1 and
                         action_base(a)['value'] == 7 and a.tag not in SUPPORTED_TAGS)
    refuse('event_action_sound', nothing, [dict(type=7, source=0, chained=0)], UNSUPPORTED, first_refused, writes=True)
    refuse('trigger_sound', noisy, every, UNSUPPORTED, 'Sound', writes=True)

    def tactics(w):
        k = next(k for k, d in enumerate(move_defs[:n_bucket]) if d['tactics'] and
                 any(sp['type'] == 2 and sp['player'] in (1, 5) for sp in d['specs']))
        w['move_buckets'] = {b: [k] if b == 2 else [] for b in range(13)}
        w['trigger_buckets'] = {b: [] for b in range(13)}
    refuse('chained_tactics', tactics, [dict(type=2, source=0, chained=1)], UNSUPPORTED, writes=True)

    def edit(name, **fields):
        def change(w):
            def after(p):
                base = p.manager if name == 'UManager' else p.models[w['order'][0]] if name == 'UModel' else p.st['objects'][w['order'][0]]
                v = p.get(name, base)
                for k, x in fields.items():
                    target = v
                    *path, leaf = k.split('__')
                    for part_name in path:
                        target = getattr(target, part_name)
                    setattr(target, leaf, x(p) if callable(x) else x)
                p.put(base, v)
            w['after'] = after
        return change
    refuse('enemy', edit('Owned', model__enemy=lambda p: p.st['objects'][1]), every, UNSUPPORTED)
    refuse('scratch_models', edit('UManager', scratch__models=1), every, RANGE)
    refuse('null_scratch', edit('UManager', scratch__dispatch=0), every, ARGUMENT)
    refuse('pending_larger_than_events', edit('UManager', event_capacity=1), every, ARGUMENT)
    refuse('null_state', edit('UModel', state=0), every, ARGUMENT)
    refuse('foreign_dispatch_model', edit('UModel', dispatch__model=lambda p: p.models[3]), every, ARGUMENT)
    for p in portables:
        g = p.get('UManager', p.manager)
        g.pool_capacity = g.pool_count
        p.put(p.manager, g)
        require(p.post(dict(type=13, source=0, chained=0)) == RANGE, 'full pool')
        g.pool_capacity = 64
        g.event_capacity = g.event_count
        p.put(p.manager, g)
        require(p.post(dict(type=13, source=0, chained=0)) == RANGE, 'full event vector')
        require(p.get('UManager', p.manager).pool_count == g.pool_count, 'refused post wrote')
        require(p.m.call('sf2_move_manager_post', 'pupu', p.manager, 13, alloc(p.m, bytes(p.ty['Payload']())), 0) ==
                ARGUMENT, 'NULL source')
        stats['refusals'] += 3

    missing = [k for k, v in o.update_hits.items() if not v]
    require(not missing, f'missing ARM boundaries: {missing}')
    require(sha256(source.read_bytes()) == source_sha, 'source moves.xml changed')
    for name in ('applied_transition', 'applied_physical', 'applied_inner', 'events_lost', 'events_overwritten',
                 'events_kept_from_delivery', 'pending_rotations', 'ties', 'empty_updates'):
        require(stats[name] > 0, f'scenario coverage lacks {name}')

    binary = temp_path('test-move-manager-update' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_move_manager_update.c'), '-lm', '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

    paths = ['engine/include/sf2/move_manager_update.h', 'engine/src/move_manager_update.c',
             'engine/tests/test_move_manager_update.c', 'engine/include/sf2/move_select.h', 'engine/src/move_select.c',
             'engine/src/move_inner.c', 'engine/src/move_event_dispatch.c', 'engine/Makefile',
             'tools/sf2_move_manager_update_oracle.py', 'tools/verify-move-manager-update.py',
             'tools/sf2_move_event_dispatch_oracle.py', 'tools/verify-move-event-dispatch.py',
             'docs/recovery/move-manager-update-arm-inspection.txt']
    report = dict(
        status='pass', step='move-manager-update', hard_float=args.hard_float,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()),
        statistics={k: int(v) for k, v in sorted(stats.items())}, coverage=sorted(coverage),
        candidate_corpus_moves=len(candidates), candidate_fixture_moves=len(fixtures),
        current_corpus_moves=len(currents), current_moves_excluded_create_player=create_excluded,
        event_groups_not_run=[list(k) for k in missing_groups], delivered_triggers=dict(sorted(delivered.items())),
        selected_moves=dict(sorted(selected.items())),
        corpus_triggers=[t.get('Name') for t in trigger_els], fixture_triggers=len(trigger_fixtures),
        excluded_whole_triggers=trigger_excluded, genuine_actions=len(actions),
        genuine_action_tags=dict(sorted(Counter(a['tag'] for a in actions).items())),
        original_arm_boundaries={k: hex(v) for k, v in BOUNDARIES.items()}, original_arm_hit_counts=o.update_hits,
        arm_boundaries_verified=len(BOUNDARIES), portable_arm32_layouts=ARM32_LAYOUTS,
        original_functions_stubbed=False, original_arm_code_sha256=sha256(o.update_code),
        source_current_move_inventory=sha256(b''.join(ET.tostring(el, encoding='utf-8') for el in currents)),
        source_candidate_inventory={el.get('Name'): sha256(ET.tostring(el, encoding='utf-8')) for el in candidates},
        source_trigger_inventory={el.get('Name'): sha256(ET.tostring(el, encoding='utf-8')) for el in trigger_els},
        result_sha256=digest.hexdigest(), native_sanitizers='ASan + UBSan passed', source_files_unchanged=True,
        source_sha256=source_sha, implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'No-enemy 0x4a489fa0 entry to return; Enemy, the newborn phase (+0x30/+0x64) behind CreatePlayer 0x4a49a410, '
            'and the inner selector with an enemy remain open',
            'Delete/Effect/StopEffect/StopFollowEffect/TryOnEnd/ShakeScreen/ZoomEffect bodies run; AddBullets/CreatePlayer/'
            'HitEffect/RandomSound/SetCooldown/Sound/StopSound are refused as whole updates before the first payload',
            'Final model listeners are recording fixtures (Fight/visual consumers of channels 5/7/8/9/14/15/17 are not connected); '
            'reentrant posts are genuine 0x4a4863b8 tail calls',
            'Buckets, Move/MoveInfo/Trigger shells, physical flag, velocity, exclusions and current Moves are typed fixtures around '
            'genuinely parsed data; registration/Locks, loading a selected pending Move and ModelObject update are not included',
            'Bounded caller-owned pool, vectors, queue and scratch; no C++ allocation-failure proof; not integrated into fighter',
        ],
        update_4a489fa0_no_enemy=True, event_post_4a4863b8=True, event_actions_4a44f244=True,
        trigger_delivery_4a497304=True, selection_4a487ac0_connected=True, newborn_phase=False, enemy=False,
        locks_and_bucket_registration=False, integrated_into_fighter_preview=False)
    out = ROOT / 'build/recovery' / (args.report_name or ('move-manager-update' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], result_sha256=report['result_sha256']), indent=2))


if __name__ == '__main__':
    main()
