#!/usr/bin/env python3
"""Differential genuine ARM verifier for the sound Actions.

Corpus: every Action list of all 903 Moves (each frame and each event that
selects something) and 22 Triggers, through the original frame gate
0x4a44eff8, event selection 0x4a44f244 and Trigger delivery 0x4a497304, for
several Voices and generator states.

Attacks: LowKick, FrontKick, UpperCut and Sweep played frame by frame on a
complete fighter set: frame Actions, EveryFrame updates, the Strike update
with its RandomSound, AnimationEnd. No Action of these Moves is refused.

Updates: whole 0x4a489fa0 on fighter sets where RandomSound draws from the
generator before the selection of the same update.
"""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import os
import random
import struct
import subprocess
from collections import Counter

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_context_manager_oracle import MANAGER
from sf2_move_manager_update_oracle import RNG_STATE, RefusedBody
from sf2_move_points_oracle import MODELS_DIR, NullDereference
from sf2_move_sound_oracle import OriginalMoveSound, SOUND_BOUNDARIES, SOUND, RANDOM_SOUND, STOP


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


V = load('points', 'verify-move-points.py')
R, U, F, T, require, alloc = V.R, V.U, V.F, V.T, V.require, V.alloc
OK, ARGUMENT, RANGE, UNSUPPORTED = 0, 2, 5, 6
SOUNDS = (SOUND, RANDOM_SOUND, STOP)
R.METHODS[0x4a455314] = 11         # SetCooldown -> 0x4a4987c4, not met by the inherited worlds
STRIKE = 7
VOICES = (b'Male', b'Female', b'', b'Mal', b'male')
AUDIO_CALLBACK = U.CALLBACK + 0x10
AUDIO_NOTIFY = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p)
ARM32_LAYOUTS = dict(SoundAction=48, VoicedModel=292, SoundCall=12, Audio=8)
ATTACKS = (b'LowKick', b'FrontKick', b'UpperCut', b'Sweep')


def layouts(ptr):
    ty = V.layouts(ptr)
    W, P, B = C.c_uint32, ty['P'], C.c_uint8

    def struct_of(name, fields, base=C.Structure):
        ty[name] = type(name, (base,), {'_fields_': fields})
    struct_of('SoundAction', [('voice', ty['Text']), ('names', P), ('name_count', W), ('volume', W), ('any_voice', B),
                              ('looped', B), ('reserved', B * 2)], ty['UAction'])
    struct_of('VoicedModel', [('voice', ty['Text'])], ty['UModel'])
    struct_of('SoundCall', [('name', P), ('volume', W), ('kind', B), ('looped', B), ('reserved', B * 2)])
    struct_of('Audio', [('notify', P), ('context', P)])
    struct_of('Gate', [(n, W) for n in ('first', 'working', 'physics', 'changed', 'boundary')])
    if ptr == 4:
        got = {k: C.sizeof(ty[k]) for k in ARM32_LAYOUTS}
        require(got == ARM32_LAYOUTS, f'sound ARM32 layouts {got}')
    # Every Action and model of the inherited worlds gets the longer record.
    ty['UAction'], ty['UModel'] = ty['SoundAction'], ty['VoicedModel']
    return ty


class SoundMachine(V.PointMachine):
    def __init__(self, machine, ty):
        super().__init__(machine, ty)
        self.with_audio = True
        if machine.name == 'native':
            self.audio_callback = AUDIO_NOTIFY(self._native_audio)
            self.audio_address = C.cast(self.audio_callback, C.c_void_p).value
        else:
            self.audio_address = AUDIO_CALLBACK
            machine.arm.uc.hook_add(UC_HOOK_CODE, self._arm_audio, begin=AUDIO_CALLBACK, end=AUDIO_CALLBACK)

    def build_registered(self, w):
        super().build_registered(w)
        m, ty = self.m, self.ty
        self.audio = alloc(m, bytes(ty['Audio'](self.audio_address, self.manager)))
        for p, a in zip(self.actions, w['actions']):
            if 'sound' in a:
                self.put_sound(p, a)
        self.gate, self.indices, self.ran = m.alloc(C.sizeof(ty['Gate'])), m.alloc(4 * 64), m.alloc(8)
        self.bases = {}

    def put_sound(self, address, a):
        ty, m, s = self.ty, self.m, a['sound']
        x = self.get('SoundAction', address)
        x.voice, x.any_voice, x.looped, x.volume = F.text(m, ty['Text'], s['voice']), s['any_voice'], s['looped'], s['volume']
        x.names = alloc(m, b''.join(bytes(F.text(m, ty['Text'], n)) for n in s['names'])) if s['names'] else 0
        x.name_count = len(s['names'])
        self.put(address, x)

    def set_voice(self, i, voice):
        u = self.get('UModel', self.models[i])
        u.voice = F.text(self.m, self.ty['Text'], voice)
        self.put(self.models[i], u)

    def set_current(self, i, move):
        u = self.get('UModel', self.models[i])
        u.current = self.umoves[move] if move is not None else 0
        self.put(self.models[i], u)

    def clear_tracker(self, i):
        u = self.get('UModel', self.models[i])
        u.tracker.count = u.tracker.capacity = 0
        self.put(self.models[i], u)

    def tracker(self, i):
        u = self.get('UModel', self.models[i])
        return [self.umoves.index(U.P_at(self, 'TrackerRec', u.tracker.records, k).move) for k in range(u.tracker.count)]

    def seed(self, value):
        g = self.get('UManager', self.manager)
        g.rng = value
        self.put(self.manager, g)

    def state(self):
        return self.get('UManager', self.manager).rng

    # -------------------------------------------------------- callbacks
    def _audio(self, context, call):
        require(context == self.manager, 'audio context')
        x = self.get('SoundCall', call)
        require(bytes(x.reserved) == b'\0\0', 'reserved bytes of a sound call')
        self.notes.append((('play', 'stop')[x.kind], self.text_at(x.name), x.looped, x.volume))

    def _native_audio(self, context, call):
        try:
            self._audio(context, call)
        except Exception as error:      # ctypes would swallow it
            self.failure = error

    def _arm_audio(self, uc, address, size, _):
        self._audio(uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    # -------------------------------------------------------- calls
    def checked(self, rc):
        if self.failure:
            raise self.failure
        return rc

    def update(self, manager=None):
        if not self.with_audio:
            return super().update(manager)
        self.notes = []
        return self.checked(self.m.call('sf2_move_manager_update_audio', 'ppppp', self.manager if manager is None else manager,
                                        self.perks, self.audio, self.results, self.stats))

    def run_actions(self, i, rows, indices, audio=True):
        """The listener 0x4a49446c over a list of Action numbers."""
        self.notes = []
        key = tuple(rows)
        if key not in self.bases:
            self.bases[key] = self.ptrs([self.actions[a] for a in rows])
        if indices is not None:
            self.m.write(self.indices, struct.pack(f'<{len(indices)}I', *indices) or b'\0' * 4)
        return self.checked(self.m.call(
            'sf2_move_manager_run_actions', 'pppupupp', self.manager, self.models[i], self.bases[key], len(rows),
            self.indices if indices is not None else 0, 0 if indices is None else len(indices), self.audio if audio else 0,
            self.ran))

    def frame(self, i, rows, actions, first, working, physics, changed=1, boundary=1):
        """sf2_actions_dispatch, then the listener over what it selected."""
        m = self.m
        key = ('base', tuple(rows))
        if key not in self.bases:
            self.bases[key] = alloc(m, b''.join(struct.pack('<3I', actions[a]['player'], actions[a]['kind'], actions[a]['value'])
                                                for a in rows) or b'\0' * 4)
        self.put(self.gate, self.ty['Gate'](first, working, physics, changed, boundary))
        rc = m.call('sf2_actions_dispatch', 'ppupupppp'[:8], self.gate, self.bases[key], len(rows), self.indices, 64, self.ran, 0, 0)
        require(rc == OK, f'{m.name}: gate rc={rc}')
        count = struct.unpack('<I', m.read(self.ran, 4))[0]
        picked = struct.unpack(f'<{count}I', m.read(self.indices, 4 * count)) if count else ()
        rc = self.run_actions(i, rows, picked)
        return rc, self.get('Gate', self.gate).changed, list(picked)


class SoundWorld(V.World):
    def __init__(self, o, machines, types, moves, triggers):
        super().__init__(o, [], [], moves, triggers)
        self.portables = [SoundMachine(m, ty) for m, ty in zip(machines, types)]
        self.rng = random.Random(0x4965b0)
        self.children = None
        self.voices = [b''] * 4

    # ------------------------------------------------------------ views
    def action_ids(self, vector):
        known = len(self.actions)
        out = super().action_ids(vector)
        for a in self.actions[known:]:
            if a['method'] in SOUNDS:
                a['sound'] = self.o.read_sound(a['address'])
        return out

    def full_move(self, k, actions=True):
        return super().full_move(k, True)       # the corpus world runs Actions too

    def build(self, *args, voices=(b'Male', b'Female', b'', b''), **kw):
        for i in range(4):
            self.o.put32(self.o.obj(i) + 0x1f4, self.o.obj(i) + 0x1000)
        w = super().build(*args, **kw)
        for p in self.portables:
            p.with_audio = True
        for i, voice in enumerate(voices):
            self.set_voice(i, voice)
        return w

    def set_voice(self, i, voice):
        if self.o.read32(self.o.obj(i) + 0x1f4) != self.o.obj(i) + 0x1000:
            raise RuntimeError('attributes moved')
        self.voices[i] = voice
        self.o.set_voice(i, voice)
        for p in self.portables:
            p.set_voice(i, voice)

    # ------------------------------------------------------------ comparisons
    def notes(self):
        """Original notifications in the portable notation, sounds in place."""
        o, out = self.o, []
        model_of = {o.obj(i): i for i in range(16)}
        for row in o.notes:
            if row[0] in ('play', 'stop'):
                out.append(row)
                continue
            channel, model, payload = row
            what = None if channel == 14 else (model_of[payload] if payload else None) if channel == 5 else \
                self.action_index[payload]
            out.append((channel, model_of[model], what))
        return out

    def compare_run(self, i, seed, original, portable, label):
        """One delivery of a list: notes, generator, tracker, refusal."""
        o = self.o
        o.put32(o.obj(i) + 0x648, 0)
        o.put32(o.obj(i) + 0x64c, 0)
        o.put32(o.obj(i) + 0x650, 0)
        try:
            state, refused = original(), None
        except RefusedBody as e:
            state, refused = None, str(e)
        want = self.notes()
        rows = [self.arm_move[struct.unpack_from('<I', r)[0]] for r in o.tracker(i)[0]] if refused is None else None
        for p in self.portables:
            p.seed(seed)
            p.clear_tracker(i)
            rc = portable(p)
            tag = f'{label}/{p.m.name}'
            if refused:
                require((rc, p.notes, p.state(), p.tracker(i)) == (UNSUPPORTED, [], seed, []), f'{tag}: rc={rc}, original {refused}')
                continue
            require(rc == OK, f'{tag}: rc={rc}')
            require(p.notes == want, f'{tag}: {p.notes} != {want}')
            require(p.state() == state, f'{tag}: generator {p.state():#x} != {state:#x}')
            require(p.tracker(i) == rows, f'{tag}: tracker')
        for row in want:
            self.stats['sounds_played' if row[0] == 'play' else 'sounds_stopped' if row[0] == 'stop' else 'other_notes'] += 1
        self.stats['lists_refused' if refused else 'lists_run'] += 1
        if refused:
            self.coverage.add(f'refused:{refused}')
        self.digest.update(json.dumps([label, refused, want, state], default=lambda b: b.decode()).encode())
        return refused, want, state

    def actions_of(self, ids, kind, value):
        return [n for n, a in enumerate(ids) if self.actions[a]['kind'] == kind and self.actions[a]['value'] == value]

    # ------------------------------------------------------------ corpus
    def corpus_lists(self):
        o, rng = self.o, self.rng
        team = [((), 10, (), None)] * 4
        stand = next(k for k, d in enumerate(self.moves) if d['name'] == b'StanceIdle')
        w = self.build(1, team, 2, [stand] * 4, [b'Player', b'Enemy', b'C', b'D'], forced=range(len(self.moves)))
        self.arm_move = w['arm_move']
        for p in self.portables:
            p.failure = None
        for a in self.actions:
            if 'sound' in a:
                self.stats[{SOUND: 'corpus_sounds', RANDOM_SOUND: 'corpus_random_sounds', STOP: 'corpus_stop_sounds'}[a['method']]] += 1
                self.coverage.add(f'voice_attribute:{a["sound"]["voice"].decode() or ("absent" if a["sound"]["any_voice"] else "empty")}')
        marks = [p.m.cursor for p in self.portables]
        for k, d in enumerate(w['moves']):
            ids = d['action_ids']
            if not ids:
                continue
            i = k % 4
            o.put32(o.obj(i) + 0x2000 + 0x20, d['arm'])
            for p, mark in zip(self.portables, marks):
                p.m.cursor = mark
                p.bases = {}
                p.set_current(i, k)
            frames = sorted({self.actions[a]['value'] for a in ids if self.actions[a]['kind'] == 0})
            events = sorted({self.actions[a]['value'] for a in ids if self.actions[a]['kind'] == 1})
            first = o.read32(d['arm'] + 0x74)
            for n, frame in enumerate(frames + [997]):
                for voice in VOICES[:2] if k % 3 else VOICES:
                    self.set_voice(i, voice)
                    seed = rng.getrandbits(31)
                    if d['physical']:
                        start, working = first, frame
                    else:
                        start, working = (first, frame - first + 2) if frame > first else (frame, rng.randrange(3))
                    gates = (1, 1) if frame != 997 or k % 5 else ((0, 1), (1, 0))[k % 2]
                    result = {}

                    def original():
                        state, result['gate'] = o.run_frame(i, seed, d['arm'], start, working, d['physical'], *gates)
                        return state

                    def portable(p):
                        rc, changed, picked = p.frame(i, ids, self.actions, start, working, d['physical'], *gates)
                        if 'gate' in result:
                            require(changed == result['gate'], f'{d["name"]}: gate {changed}')
                        require(gates != (1, 1) or picked == self.actions_of(ids, 0, frame), f'{d["name"]}: frame selection')
                        return rc
                    self.compare_run(i, seed, original, portable, f'{d["name"].decode()}/{frame}/{voice.decode()}')
                    self.stats['frame_lists'] += 1
            for code in events:
                for voice in VOICES[:2]:
                    self.set_voice(i, voice)
                    seed = rng.getrandbits(31)
                    picked = self.actions_of(ids, 1, code)
                    self.compare_run(i, seed, lambda: o.traced(seed, 0x4a44f244, o.obj(i) + 0x2000, code),
                                     lambda p: p.run_actions(i, ids, picked), f'{d["name"].decode()}/event{code}/{voice.decode()}')
                    self.stats['event_lists'] += 1
        for p in self.portables:
            p.set_current(0, stand)
        o.put32(o.obj(0) + 0x2000 + 0x20, self.moves[stand]['arm'])
        for d in self.triggers:
            for voice in VOICES[:2]:
                self.set_voice(0, voice)
                seed = rng.getrandbits(31)
                self.compare_run(0, seed, lambda: o.traced(seed, 0x4a497304, o.obj(0), d['actions_at']),
                                 lambda p: p.run_actions(0, d['action_ids'], None), f'{d["name"].decode()}/{voice.decode()}')
                self.stats['trigger_lists'] += 1
        print(f'Corpus lists: {self.stats["frame_lists"]} frames / {self.stats["event_lists"]} events / '
              f'{self.stats["trigger_lists"]} Triggers', flush=True)
        self.draws()
        self.fixtures()

    def draws(self):
        """The RandomSound draw alone, including a draw equal to the count."""
        o, rng = self.o, self.rng
        inverse = pow(0x41c64e6d, -1, 1 << 31)
        before = lambda target: (target - 0x3039) * inverse & 0x7fffffff
        lists = {}
        for a in self.actions:
            if a['method'] == RANDOM_SOUND:
                lists.setdefault(len(a['sound']['names']), a)
        self.stats['random_sound_sizes'] = len(lists)
        for count, a in sorted(lists.items()):
            names = o.read32(a['address'] + 0x1c)
            for n in range(120):
                seed = rng.getrandbits(31) if n < 100 else before((0x7fffffff, 0x7fffffc0, 0x7fffffbf, 0x7fffff80, 0)[n % 5])
                o.put32(RNG_STATE, seed)
                index, extra = divmod(o._run(0x4a454930, a['address']) - names, 12)
                state = o.read32(RNG_STATE)
                require(not extra, 'random name pointer')
                number = self.action_index[a['address']]
                for p in self.portables:
                    p.seed(seed)
                    rc = p.run_actions(0, [number], None)
                    if index >= count:
                        require((rc, p.notes, p.state()) == (RANGE, [], seed), f'{p.m.name}: draw past the list rc={rc}')
                        self.coverage.add('draw:past_end')
                    else:
                        require((rc, p.state()) == (OK, state) and p.notes == [('play', a['sound']['names'][index], 0, 0x3f800000)],
                                f'{p.m.name}: draw {p.notes} != {index}')
                        self.coverage.add(f'draw:{count}:{index}')
                self.digest.update(struct.pack('<4I', count, seed, index, state))
                self.stats['draws'] += 1

    def fixtures(self):
        """Attributes the corpus does not use, through the real parser."""
        o = self.o
        text = ('<Sound/><Sound Name="empty_voice" Voice=""/><Sound Name="m" Voice="Male" Volume="0.25" Looped="1"/>'
                '<Sound Name="half" Volume="-1.5" Looped="true"/><Sound Name="bad" Volume="nan" Looped="0"/>'
                '<RandomSound Event="Strike" Voice="Female"><Sound Name="a" Volume="0.5" Voice="Male" Looped="1"/><Sound/></RandomSound>'
                '<StopSound/><RandomSound Event="Strike"/>')
        pointers = o.build_actions(text)
        rows = []
        for pointer in pointers:
            a = o.read_action(pointer)
            rows.append(dict(a, method=R.METHODS[a['execute']], id=0x4000 + len(rows), sound=o.read_sound(pointer)))
        require(rows[0]['sound'] == dict(any_voice=1, voice=b'', names=[b''], volume=0x3f800000, looped=0), 'Sound defaults')
        for p in self.portables:
            p.extra = []
            for a in rows:
                address = alloc(p.m, bytes(p.ty['UAction'](a['player'], a['kind'], a['value'], a['method'], a['id'], 0)))
                p.put_sound(address, a)
                p.extra.append(address)
        for n, a in enumerate(rows):
            for voice in VOICES:
                self.set_voice(1, voice)
                seed = 0x1234567 + n
                label = f'fixture{n}/{voice.decode()}'
                empty = a['method'] == RANDOM_SOUND and not a['sound']['names']
                try:
                    o.faulting(RNG_STATE and 0x4a49446c, o.obj(1), self.one(a['address'])) if empty else \
                        self.trace_one(seed, a['address'])
                except NullDereference:
                    require(empty and o.empty_logs, f'{label}: NULL access')
                    for p in self.portables:
                        p.seed(seed)
                        rc = self.call_extra(p, n)
                        require((rc, p.notes, p.state()) == (UNSUPPORTED, [], seed), f'{label}/{p.m.name}: rc={rc}')
                    self.coverage.add('empty_random_sound')
                    continue
                require(not empty, f'{label}: an empty RandomSound returned')
                want, state = self.notes(), o.read32(RNG_STATE)
                for p in self.portables:
                    p.seed(seed)
                    rc = self.call_extra(p, n)
                    require((rc, p.notes, p.state()) == (OK, want, state), f'{label}/{p.m.name}: rc={rc} {p.notes} != {want}')
                self.digest.update(json.dumps([label, want, state], default=lambda b: b.decode()).encode())
                self.stats['fixture_runs'] += 1
        # Refusals before any write.
        sound = next(k for k, a in enumerate(self.actions) if a['method'] == SOUND and a['sound']['any_voice'])
        zoom = next(k for k, a in enumerate(self.actions) if a['method'] == 6)
        other = next(k for k, a in enumerate(self.actions) if a['method'] == 8)
        for p in self.portables:
            p.seed(77)
            for label, rows, indices, audio, want in (
                    ('no_audio', [zoom, sound], None, False, UNSUPPORTED), ('create_player', [sound, other], None, True, UNSUPPORTED),
                    ('index', [zoom, sound], [0, 2], True, RANGE)):
                rc = p.run_actions(0, rows, indices, audio)
                require((rc, p.notes, p.state()) == (want, [], 77), f'{p.m.name}: {label} rc={rc}')
                self.coverage.add('refusal:' + label)
                self.stats['refusals'] += 1
            rc = p.run_actions(0, [zoom, sound], [1, 0, 1], True)
            require(rc == OK and [x[0] for x in p.notes] == ['play', 17, 'play'], f'{p.m.name}: repeated indices')

    def one(self, action):
        vector = self.o.fixture(struct.pack('<I', action))
        return self.o.fixture(struct.pack('<3I', vector, vector + 4, vector + 4))

    def trace_one(self, seed, action):
        self.o.traced(seed, 0x4a49446c, self.o.obj(1), self.one(action))

    def call_extra(self, p, n):
        p.notes = []
        return p.checked(p.m.call('sf2_move_manager_run_actions', 'pppupupp', p.manager, p.models[1], p.ptrs([p.extra[n]]), 1, 0, 0,
                                  p.audio, p.ran))

    # ------------------------------------------------------------ whole updates
    def send(self, ev):
        if ev['type'] != STRIKE:
            return super().send(ev)
        o = self.o      # 0x4a4863b8 reads the attacker from the second word
        hit = dict(class_kind=2, parts=[(b'Fist', 0, 100)], physics_active=0, physics_frame=0, animation_move=1,
                   animation_start=0, animation_counter=0, critical=0, shock=0)
        raw = o.build_event_alloc(STRIKE, ev['source'], None, hit=hit)
        o.post(STRIKE, o.obj(ev['source'] ^ 1), o.obj(ev['source']), o.read32(raw + 8), 0)
        for p in self.portables:
            require(p.post(dict(ev, chained=0, hit=hit)) == OK, f'{p.m.name}: Strike post')

    def update(self, w, events, label, selected):
        """One whole 0x4a489fa0 with its sounds; False after a refusal."""
        o = self.o
        for ev in events:
            self.send(ev)
        conditions_of = {d['arm']: d['conditions'] for d in w['moves'] + self.triggers}
        reason, seed = None, o.read32(RNG_STATE)
        o.point_logs, o.fatal_logs, o.sounds = [], [], []
        o.notes = []
        try:
            o.update(w['active'])
        except R.UnportedPredicate as e:
            reason = f'predicate:{e}'
        except RefusedBody as e:
            reason = f'body:{e}'
        else:
            if any(R.unsupported(conditions_of[x['move']]) for x in o.cond_observations):
                reason = 'predicate:short_circuit'
        if reason:
            self.stats['refused_updates'] += 1
            self.coverage.add('refused_' + reason)
            for p in self.portables:
                rc = p.update()
                require(rc == UNSUPPORTED and not p.notes and p.state() == seed, f'{label}/{p.m.name}: rc={rc}, original {reason}')
            self.digest.update(json.dumps([label, reason]).encode())
            return False
        want, notes = self.snapshot(w), self.notes()
        for p in self.portables:
            rc = p.update()
            require(rc == OK, f'{label}/{p.m.name}: rc={rc}')
            require(p.notes == notes, f'{label}/{p.m.name}: notifications {p.notes} != {notes}')
            got = p.snapshot(w['order'])
            for key in want:
                require(got[key] == want[key], f'{label}/{p.m.name}: {key} {U.difference(got[key], want[key])}')
        random_draws = sum(1 for r in notes if r[0] == 'play' and r[1].startswith(b'hit'))
        self.stats['updates'] += 1
        self.stats['update_sounds'] += sum(r[0] in ('play', 'stop') for r in notes)
        self.stats['updates_with_random_sound'] += random_draws > 0
        picks = [x for x in o.picks if 'random' in x]
        self.stats['tied_picks'] += sum(x['top'] > 1 for x in picks)
        for pick in picks:
            selected[w['moves'][w['arm_move'][pick['move']]]['name'].decode()] += 1
        if random_draws and picks:
            self.stats['selections_after_random_sound'] += 1
            # The same update without the sound draws would pick by these.
            state = seed
            for pick in picks:
                state, value = scaled(state, pick['top'])
                if value != pick['random']:
                    self.stats['picks_changed_by_random_sound'] += 1
        self.last_sounds = [r for r in notes if r[0] in ('play', 'stop')]
        self.digest.update(json.dumps([label, want, notes], sort_keys=True, separators=(',', ':'), default=lambda b: b.decode()).encode())
        return True

    def attacks(self):
        o, rng, moves = self.o, self.rng, self.moves
        skeleton = (b'Skeleton', b'Skeleton', b'SKELETON')
        fighter = (((skeleton, (b'Weapon', b'Fists', b'WEAPON')), 10, (), None))
        magic = (((b'Skeleton', b'SkeletonMagic', b'SkeletonMagic'), (b'Weapon', b'FireBall', b'MAGIC')), 10, (), None)
        missile = (((b'Skeleton', b'SkeletonMissile', b'SkeletonMissile'), (b'Weapon', b'Shuriken', b'RANGED')), 10, (), None)
        team = [fighter, fighter, magic, missile]
        by_name = {d['name']: k for k, d in enumerate(moves)}
        stand = by_name[b'StanceIdle']
        children = self.child_moves(team)
        selected, index, timeline = Counter(), 100, {}
        for name in ATTACKS:
            for attacker, voices in ((0, (b'Male', b'Female')), (1, (b'Male', b'Female')), (0, (b'', b'Male'))):
                currents = [stand, stand]
                currents[attacker] = by_name[name]
                w = self.build(index, team, 2, currents + children, [b'Player', b'Enemy', b'ChildA', b'ChildB'],
                               voices=(*voices, b'', b''))
                self.arm_move = w['arm_move']
                k = w['current'][attacker]
                d = w['moves'][k]
                ids = d['action_ids']
                first = o.read32(d['arm'] + 0x74)
                require(all(self.actions[a]['method'] in (*range(7), *SOUNDS) for a in ids), f'{name}: unported Action')
                heard, strike = [], max(self.actions[a]['value'] for a in ids if self.actions[a]['kind'] == 0) + 3
                last = strike + 12
                for working in range(last - first + 3):
                    frame = first + max(working - 2, 0)
                    changed = int(working > 2 or working == 0)      # a new source frame
                    seed = o.read32(RNG_STATE)
                    result = {}

                    def original():
                        state, result['gate'] = o.run_frame(attacker, seed, d['arm'], first, working, 0, changed)
                        return state
                    label = f'w{index}/{name.decode()}/{working}'
                    refused, notes, _ = self.compare_run(attacker, seed, original, lambda p: p.frame(
                        attacker, ids, self.actions, first, working, 0, changed)[0], label)
                    require(refused is None, f'{label}: refused {refused}')
                    heard += [(frame, *r[:2]) for r in notes]
                    events = [dict(type=13, source=s) for s in range(2)]
                    if frame == strike:
                        events.insert(0, dict(type=STRIKE, source=attacker))
                        self.press(attacker ^ 1, self.keys_of(moves[by_name[b'FrontKick']]['conditions']))
                        events.append(dict(type=2, source=attacker ^ 1))
                    if frame == last:
                        events.append(dict(type=10, source=attacker))
                    self.place(w, 90.0)
                    require(self.update(w, events, label, selected), f'{label}: update refused')
                    heard += [(frame, *r[:2]) for r in self.last_sounds]
                    self.stats['attack_frames'] += 1
                timeline[f'{name.decode()}/{attacker}/{voices[attacker].decode() or "none"}'] = \
                    [(f, r, n.decode()) for f, r, n in heard]
                index += 1
        for key, rows in timeline.items():
            require(sum(n.startswith('hit') for _, _, n in rows) == 1, f'{key}: one Strike sound')
            spoken = [n for _, _, n in rows if '_pl_attack' in n]
            require(len(spoken) == (not key.endswith('none')) and all(n[0] == ('m' if key.endswith('/Male') else 'f') for n in spoken),
                    f'{key}: voices {spoken}')
        self.timeline = timeline
        print('Attack sounds:', json.dumps(timeline['LowKick/0/Male']), json.dumps(timeline['LowKick/1/Female']), flush=True)

        # Mixed updates: several current Moves, Strike before the selections.
        pools = [[k for k, d in enumerate(moves) if d['locks'] and R.holds(d['locks'], *team[i][:3], team[i][3] or ())]
                 for i in range(4)]
        runs = lambda k, code: all(self.actions[a]['method'] in (*range(7), *SOUNDS) for a in moves[k]['action_ids']
                                   if self.actions[a]['kind'] == 1 and self.actions[a]['value'] == code)
        for k in {k for row in pools for k in row}:
            self.full_move(k)
        strikers = [k for k in pools[0] if any(self.actions[a]['kind'] == 1 and self.actions[a]['value'] == STRIKE and
                                              self.actions[a]['method'] == RANDOM_SOUND for a in moves[k]['action_ids'])]
        keyed = [k for k in pools[0] if any(sp['type'] == 2 for sp in moves[k]['specs']) and self.keys_of(moves[k]['conditions'])]
        for _ in range(16):
            currents = [rng.choice(strikers), rng.choice((stand, rng.choice(strikers)))] + children
            w = self.build(index, team, 2, currents, [b'Player', b'Enemy', b'ChildA', b'ChildB'],
                           voices=(rng.choice(VOICES), rng.choice(VOICES), b'', b''))
            self.arm_move = w['arm_move']
            for step in range(6):
                self.place(w)
                for i in (0, 1):
                    self.press(i, self.keys_of(moves[rng.choice(keyed)]['conditions']))
                codes = [(STRIKE, 0), (2, 1), (2, 0), (10, 1), (STRIKE, 1), (10, 0), (13, 1)]
                rng.shuffle(codes)
                events = [dict(type=c, source=s) for c, s in codes[:2 + step % 4] if runs(currents[s], c)]
                if events and not self.update(w, events, f'w{index}/u{step}', selected):
                    break
            index += 1
        self.refused_without_audio(w, index)
        index = self.tied_moves(team, children, by_name, index + 1, selected)
        self.perk_triggers(team, stand, children, index, selected)
        self.stats['selected_moves'] = len(selected)
        return dict(sorted(selected.items()))

    def tied_moves(self, team, children, by_name, index, selected):
        """One near Down+Kick with LowKick and Sweep at equal Priority (a
        fixture edit of Sweep +0x68: the other updates never tied). The
        draw decides, and the RandomSound of a Strike in the same update
        moves that draw."""
        o, sweep, low = self.o, self.moves[by_name[b'Sweep']], self.full_move(by_name[b'LowKick'])
        old, stand = self.full_move(by_name[b'Sweep'])['priority'], by_name[b'StanceIdle']

        def put(value):
            sweep['priority'] = value
            o.put32(sweep['arm'] + 0x68, value)
        put(low['priority'])
        outcomes = {}
        for variant in range(24):
            w = self.build(index, team, 2, [by_name[b'LowKick'], stand] + children, [b'Player', b'Enemy', b'ChildA', b'ChildB'])
            self.arm_move = w['arm_move']
            self.place(w, 60.0)
            self.press(1, self.keys_of(low['conditions']))
            events = [dict(type=STRIKE, source=0), dict(type=2, source=1)][variant % 4 == 3:]
            picks = Counter()
            require(self.update(w, events, f'w{index}/tie', picks), 'tied update refused')
            require(set(picks) <= {'LowKick', 'Sweep'}, f'tied picks {picks}')
            outcomes.update(picks)
            selected.update(picks)
            index += 1
        require(len(outcomes) == 2, 'the tie always fell to one Move')
        put(old)
        return index

    def refused_without_audio(self, w, index):
        """sf2_move_manager_update keeps refusing the same Strike."""
        o = self.o
        self.send(dict(type=STRIKE, source=0))
        for p in self.portables:
            p.with_audio = False
            before = p.state()
            rc = p.update()
            require((rc, p.notes, p.state()) == (UNSUPPORTED, [], before), f'{p.m.name}: update without audio rc={rc}')
            p.with_audio = True
        self.coverage.add('refusal:update_without_audio')

    def perk_triggers(self, team, stand, children, index, selected):
        """Triggers that loop and stop a sound, by the expiring names."""
        names = [(d, sp['name']) for d in self.triggers for sp in d['specs']
                 if sp['type'] == 15 and any(self.actions[a]['method'] in SOUNDS for a in d['action_ids'])]
        perks = tuple(sorted({n for d, _ in names for l in R.loadouts_for(d['locks']) for n in l[2]}))
        own = (team[0][0], 10, perks, ())
        w = self.build(index, [own, *team[1:]], 2, [stand, stand] + children, [b'Player', b'Enemy', b'ChildA', b'ChildB'])
        self.arm_move = w['arm_move']
        o = self.o
        for step, (d, name) in enumerate(names * 2):
            raw = o.build_event_alloc(15, 0, None, expired_name=name)
            o.post(15, o.obj(0), 0, o.read32(raw + 8), 0)
            for p in self.portables:
                require(p.post(dict(type=15, source=0, expired_name=name, chained=0)) == OK, 'ModExpires post')
            self.place(w)
            if not self.update(w, [], f'w{index}/{d["name"].decode()}{step}', selected):
                self.coverage.add('trigger_refused:' + d['name'].decode())
                w = self.build(index + 1 + step, [own, *team[1:]], 2, [stand, stand] + children, [b'Player', b'Enemy', b'ChildA', b'ChildB'])
                self.arm_move = w['arm_move']
                continue
            self.stats['trigger_updates'] += 1
            self.stats['trigger_update_sounds'] += len(self.last_sounds)
            self.coverage.update(f'trigger_sound:{r[0]}:{r[1].decode()}' for r in self.last_sounds)


def scaled(state, n):
    """0x4a20ef80 in integers is checked elsewhere; this only counts effects."""
    f = lambda x: struct.unpack('<f', struct.pack('<f', x))[0]
    a = state = (state * 0x41c64e6d + 0x3039) & 0x7fffffff
    b = state = (state * 0x41c64e6d + 0x3039) & 0x7fffffff
    total = f(f(f(a) / 2 ** 31) + f(f(f(b) / 2 ** 31) / 2 ** 31))
    return state, int(f(n * total))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-move-sound' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(C.CDLL(str(lib)), 48 << 20), T.ArmMachine(arm)]
    types = [layouts(m.ptr) for m in machines]

    o = OriginalMoveSound()
    source = INPUT / 'unpacked/files/assets/animations/moves.xml'
    raw = source.read_bytes()
    model_files = sorted({f for row in V.SCENE_FILES for f in row})
    before = {f: sha256((MODELS_DIR / f).read_bytes()) for f in model_files}
    move_pointers, trigger_pointers = o.load_corpus(raw)
    o.build_scenes(V.SCENE_FILES)
    moves = [o.read_registry_move(p) for p in move_pointers]
    triggers = [o.read_registry_trigger(p) for p in trigger_pointers]
    require((len(moves), len(triggers)) == (903, 22), 'corpus size')
    o.reset_fixtures()
    world = SoundWorld(o, machines, types, moves, triggers)
    print('Original corpus and scenes loaded', flush=True)
    world.corpus_lists()
    selected = world.attacks()
    stats, coverage, digest = world.stats, world.coverage, world.digest

    require(sha256(source.read_bytes()) == sha256(raw), 'source moves.xml changed')
    require(before == {f: sha256((MODELS_DIR / f).read_bytes()) for f in model_files}, 'source models changed')
    missing = [k for k, v in o.sound_hits.items() if not v]
    require(not missing, f'missing ARM boundaries: {missing}')
    for name in ('voice_attribute:Male', 'voice_attribute:Female', 'voice_attribute:absent', 'draw:past_end', 'empty_random_sound',
                 'refused:CreatePlayer', 'refused:AddBullets', 'refusal:no_audio', 'refusal:index', 'refusal:create_player',
                 'refusal:update_without_audio'):
        require(name in coverage, f'scenario coverage lacks {name}')
    for name in ('sounds_played', 'sounds_stopped', 'corpus_random_sounds', 'updates_with_random_sound', 'attack_frames',
                 'selections_after_random_sound', 'tied_picks', 'picks_changed_by_random_sound', 'trigger_update_sounds'):
        require(stats[name] > 0, f'scenario coverage lacks {name}')

    binary = temp_path('test-move-sound' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] + list(map(str, sources)) +
                   [str(ROOT / 'engine/tests/test_move_sound.c'), '-lm', '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

    paths = ['engine/include/sf2/move_sound.h', 'engine/src/move_sound.c', 'engine/tests/test_move_sound.c',
             'engine/include/sf2/move_manager_update.h', 'engine/src/move_manager_update.c', 'engine/src/random.c',
             'engine/src/action.c', 'engine/Makefile', 'tools/sf2_move_sound_oracle.py', 'tools/verify-move-sound.py',
             'tools/sf2_move_points_oracle.py', 'tools/verify-move-points.py', 'docs/recovery/move-sound-arm-inspection.txt']
    report = dict(
        status='pass', step='move-sound', hard_float=args.hard_float,
        arm_float_abi='hardfp' if args.hard_float else 'softfp', arm_elf_sha256=sha256(arm.read_bytes()),
        statistics={k: int(v) for k, v in sorted(stats.items())}, coverage=sorted(coverage),
        corpus_moves=len(moves), corpus_triggers=len(triggers), selected_moves=selected, attack_timeline=world.timeline,
        original_arm_boundaries={k: hex(v) for k, v in SOUND_BOUNDARIES.items()}, original_arm_hit_counts=o.sound_hits,
        arm_boundaries_verified=len(SOUND_BOUNDARIES), portable_arm32_layouts=ARM32_LAYOUTS,
        original_functions_stubbed=False, audio_calls_recorded=['0x4a2302e8', '0x4a22e110'],
        original_arm_code_sha256=sha256(o.sound_code), result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed', source_files_unchanged=True, source_sha256=sha256(raw),
        model_source_sha256=before, implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'The audio calls 0x4a2302e8 and 0x4a22e110 are the boundary: their arguments are compared, the file name, channel '
            'list and s3eSound mixer behind them are not executed; no sound is decoded or heard',
            'The Voice of a model (attributes +0xc0), ModelAnimation frame fields of the gate, node positions and the '
            'ModelObjects are typed fixtures around real Actions, Moves, Triggers and scenes',
            'Attack sequences advance the working index and post Strike and AnimationEnd themselves: the pose loop, the hit '
            'that causes Strike and the loading of the selected pending Move are not part of this step',
            'Two Moves of equal Priority are a fixture edit of Sweep +0x68; the other updates of this series never tied',
            'A RandomSound draw equal to its count reads past the vector in the original and is refused in C',
            'HitEffect, SetCooldown, CreatePlayer, AddBullets, Event Conditions and Enemy stay refused; not integrated into fighter',
        ],
        sound_4a4965b0=True, random_sound_4a49661c=True, stop_sound_4a496604=True, frame_gate_4a44eff8=True,
        audio_mixer=False, hit_effect=False, enemy=False, integrated_into_fighter_preview=False)
    out = ROOT / 'build/recovery' / (args.report_name or ('move-sound' + suffix + '-validation.json'))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(report=out.name, statistics=report['statistics'], selected=selected,
                          result_sha256=report['result_sha256']), indent=2))


if __name__ == '__main__':
    main()
