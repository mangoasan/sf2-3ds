#!/usr/bin/env python3
"""Deferred-Move setter 0x4a494ab8 of ModelObject against the genuine SF2
1.9.38 ARM code, followed by ModelObject::update 0x4a49b21c..0x4a49b308.

Each scenario builds the genuine fixture of verify-model-update-play.py
(real ModelScene Shadow/Kenji, pose loop running a real Move, genuine
ModelObject vtable 0x4a8d1680, controller from 0x4a48dcc0) and copies the
complete guest state into the portable C. Then, in lockstep, the original
setter runs from its entry 0x4a494ab8 (Move velocity 0x4a46c1fc, the
1e-6 test, 0x4a44f3e0 over the ModelScene nodes) and
sf2_model_object_set_pending must reproduce the deferred-Move fields, the
offset passed to 0x4a44f3e0 and every node bit for bit; the update frames
that follow (0x4a494c18 -> 0x4a4940bc -> 0x4a4511a4, prelude, pose block)
are compared as in verify-model-update-play.py. Native C and the ARM11
build (softfp or hardfp) are both compared; refusals happen before any
write.
"""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import math
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_model_assets import compile_model_scene
from sf2_model_animation_play_oracle import FOREIGN_PRIORITY
from sf2_model_update_play_oracle import UPDATE_BOUNDARIES
from sf2_model_pending_set_oracle import OriginalModelPendingSet, SETTER_BOUNDARIES


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


UP = load('verify_model_update_play', 'tools/verify-model-update-play.py')
VP, require, pack_struct = UP.VP, UP.require, UP.pack_struct
NONE, ANCHOR_MISSING, ENDED, NODE_STRIDE = UP.NONE, UP.ANCHOR_MISSING, UP.ENDED, UP.NODE_STRIDE
CONTROLLER_SIZE, ARGUMENT, UNSUPPORTED = UP.CONTROLLER_SIZE, UP.ARGUMENT, UP.UNSUPPORTED
FR, frames = UP.FR, UP.frames
QNAN_PAYLOAD = struct.unpack('<f', struct.pack('<I', 0x7fc12345))[0]


def bits3(raw):
    return list(struct.unpack('<3I', raw))


class World(UP.World):
    def set_pending(self, key, sign, resume, frame):
        m = self.m
        m.write(self.result, b'\xee' * 20)
        m.events.clear()
        move = self.moves[key]['play'] if key else 0
        rc = m.call('sf2_model_object_set_pending', 'pppuuip', self.state + 4, self.target, move,
                    sign, resume, frame, self.result)
        return rc, self.observed()


# ---------------------------------------------------------------- scenarios
# steps: ('set', key, sign, resume, frame) with frame an int (-1, absolute
# via 'first+k', or 'resume' computed from the running Move), or a frame dict.

def S(key, sign, resume=0, frame=-1):
    return ('set', key, sign, resume, frame)


SCENARIOS = [
    dict(name='frontkick-shift-sign-zero', fighter='shadow', prev='UpperCut', mode=0, physics=0, mirrored=0,
         wall='near', ticks='end', target='FrontKick', align='heel', anchor='NHeel_1', priority='none',
         velocity=(-2.5, 0.75, -0.5), prev_velocity=(0.0, 0.0, 0.0), player_byte=1,
         visual34=0x11223344, member24=0x55667788,
         steps=[S('target', 0)] + frames(dict(), dict(factor=2), dict(), dict(accept=0), dict(factor=3), dict()),
         run_to_end=400),
    dict(name='kenji-negative-sign-enemy', fighter='kenji', prev='UpperCut', mode=1, physics=0, mirrored=0,
         wall='near', ticks='end', target='LowKick', align='enemy_nodes', anchor='NHeel_1', priority='same',
         enemy=True, velocity=(1.25, -0.5, 0.0), prev_velocity=(0.0, 0.0, 0.0),
         steps=[S('target', 0xffffffff, 0, 'first+2')] + frames(dict(accept=0), dict(), dict(factor=2),
                                                              dict(latch=1), dict())),
    dict(name='below-threshold-same-resume', fighter='shadow', prev='UpperCut', mode=1, physics=0, mirrored=0,
         wall='near', ticks=6, target='same', align='heel', anchor=None, priority='foreign',
         velocity=(5e-7, -4.5e-7, 30.0), visual34=0xcafef00d, member24=7,
         steps=[S('target', 0xff, 0x301, ('resume', 4))] + frames(dict(physics=1), dict(), dict(factor=2), dict())),
    dict(name='sign-word-257-gate-closed', fighter='kenji', prev='FrontKick', mode=0, physics=0, mirrored=1,
         wall='tight', ticks='end', target='LowKick', align='wall', anchor='NHeel_1', priority='ref',
         velocity=(0.0078125, 0.03125, -0.25), prev_velocity=(0.0, 0.0, 0.0), visual34=0x1234, member24=0x5678,
         steps=[S('target', 0x101)] + frames(dict(pose=0), dict(pose=0, physics=1), dict(), dict(factor=2), dict())),
    dict(name='overwrite-before-play', fighter='shadow', prev='LowKick', mode=0, physics=0, mirrored=0,
         wall='tight', ticks='end', target='UpperCut', align='heel', anchor='NHeel_1', priority='none',
         velocity=(3.0, 1.5, 0.25), prev_velocity=(-0.375, 0.0, 2.0),
         steps=[S('prev', 0xfffffffe, 0x100, -1)] + frames(dict(pose=0)) +
               [S('target', 1, 0, 'first+1')] + frames(dict(), dict(factor=2), dict(), dict())),
    dict(name='y-only-and-nan-setter', fighter='kenji', prev='UpperCut', mode=0, physics=0, mirrored=0,
         wall='near', ticks='end', target='FrontKick', align='heel', anchor=None, priority='none',
         velocity=(0.0, -0.0625, 0.5), prev_velocity=(math.inf, 0.0, 0.0),
         steps=[S('target', 0x80000000, 0x200, -1)] + frames(dict(), dict()) +
               [('velocity', 'target', (-0.0, 1e-6, 0.0)), S('target', 3, 0, -1),
                ('velocity', 'target', (5e-7, 5e-7, -1.0)), S('target', 3, 0, -1),
                ('velocity', 'target', (4.75e-7, 5e-7, -1.0)), S('target', 3, 0, -1),
                ('velocity', 'prev', (math.inf, 0.0, 0.0)), S('prev', 0xffffffff, 0, -1),
                ('velocity', 'target', (0.0, QNAN_PAYLOAD, 0.0)), S('target', 2, 0, -1), ('stop',)]),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    parser.add_argument('--arm-elf', type=lambda p: ROOT / p)
    parser.add_argument('--report-name')
    args = parser.parse_args()
    output = ROOT / 'build/recovery'
    output.mkdir(parents=True, exist_ok=True)
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include')]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    suffix = '-hardfp' if args.hard_float else ''
    lib_path = temp_path('libsf2-model-pending-set-native' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    arm_path = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float
                                         else 'armv6k/sf2-animation-armv6k.elf')
    machines = [UP.NativeMachine(lib), UP.ArmMachine(arm_path)]
    require('sf2_model_object_set_pending' in machines[1].arm.symbols, 'ARM11 ELF lacks sf2_model_object_set_pending')

    moves_path = INPUT / 'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves_path.read_bytes())
    moves_root = ET.parse(moves_path).getroot()
    move_cache = {}

    def move_xml(name):
        if name not in move_cache:
            move_cache[name] = VP.load_move_xml(moves_root, name)
        return move_cache[name]

    models_dir = INPUT / 'unpacked/files/assets/models'
    fighter_sfm = {}
    for fighter, xml_names in VP.FIGHTERS.items():
        sfm_bytes = compile_model_scene([models_dir / fn for fn in xml_names])
        nc, ec, lc, cc, tc, skel = struct.unpack_from('<6I', sfm_bytes, 8)
        fighter_sfm[fighter] = (sfm_bytes, dict(node_count=nc, edge_count=ec, capsule_count=cc, triangle_count=tc))

    oracle = OriginalModelPendingSet()
    digest = hashlib.sha256()
    stats = dict(setter_calls=0, shifts=0, no_shift=0, nodes_shifted=0, nan_shift=0, overwrites=0,
                 update_frames=0, plays=0, plays_returning_1=0, pending_cleared=0, pending_retained=0,
                 physics_cleared=0, default_sign=0, gate_closed_with_pending=0, pose_updates=0,
                 controller_ticks=0, native_refusals=0, events={str(c): 0 for c in range(5)}, node_records=0,
                 diagnostics={})
    coverage = set()
    velocity_ab = struct.pack('<6f', 0.25, -0.125, 0.0625, 0.015625, -0.0078125, 0.00390625)

    for s in SCENARIOS:
        label = s['name']
        sfm_bytes, meta = fighter_sfm[s['fighter']]
        n_count, _, e_count, _ = oracle.load_fighter_scene(VP.FIGHTERS[s['fighter']])
        require(n_count == meta['node_count'] and e_count == meta['edge_count'], f'{label}: model counts')
        oracle.string_cursor = oracle.STRINGS
        prev = move_xml(s['prev'])
        first, last = prev['first'], prev['last']
        wall = VP.WALLS[s['wall']]
        oracle.begin_pose_loop(prev['anim_bytes'], first, last, prev['mid'], 0, s['physics'], s['mode'],
                               s['mirrored'], wall, prev['iv_elems'], prev['act_elems'],
                               move_first_frame=prev['first'], move_last_frame=prev['move_last'],
                               velocity_accel=velocity_ab)
        oracle.register_ch0()
        oracle.suppressed = []
        oracle.move_ids = {0: 0, oracle.OBJECT: 1, oracle.NEW_MOVE: 2, FOREIGN_PRIORITY: 3}
        if s['ticks'] == 'end':
            seen_end = False
            for _ in range(600):
                snap = oracle.step_pose_loop(1, wall, ())
                playing, pending_end, _, ended = struct.unpack_from('<4I', snap['loop_bytes'], 104)
                seen_end = seen_end or bool(ended)
                if seen_end and not playing and not pending_end:
                    break
            else:
                raise RuntimeError(f'{label}: previous Move did not end')
        else:
            for t in range(s['ticks']):
                oracle.step_pose_loop((1, 2, 1)[t % 3], wall, ())
        oracle.prepare_model()
        oracle.prepare_prelude()
        oracle.prepare_update()
        oracle.set_player_byte(s.get('player_byte', 0))
        names = oracle.node_names()
        pairs = oracle.scene_pairs()
        spec = VP.align_preset(s['align'], names)

        target = s['target']
        prev_info = oracle.MOVE_INFO_ADDR
        prev_fields = dict(mid=prev['mid'], priority=0, first=prev['first'], end=prev['move_last'],
                           no_wall=1 - (s['fighter'] == 'kenji'), physics=s['physics'], inherit=0, priority_ref=0,
                           velocity=tuple(s['velocity']), acceleration=(-0.03125, 0.0625, -0.015625),
                           keep_velocity=0, looped=0, anchor=s.get('anchor'))
        if target == 'same':
            tmv, move_addr, info = prev, oracle.OBJECT, prev_info
        else:
            tmv = move_xml(target)
            move_addr = oracle.load_new_move(tmv['anim_bytes'], tmv['iv_elems'], tmv['act_elems'])
            info = oracle.NEW_INFO
        t_first, t_end = tmv['first'], tmv['move_last']
        prio_ref = FOREIGN_PRIORITY if s['priority'] == 'ref' else 0
        fields = dict(prev_fields, mid=tmv['mid'], first=t_first, end=t_end,
                      physics=s['physics'] if target == 'same' else 0, priority_ref=prio_ref)
        oracle.write_move(move_addr, info, fields, spec, names)
        for addr in {oracle.OBJECT, move_addr}:
            oracle.uc.mem_write(addr + 0x9c, bytes([0]))
        if target != 'same':
            # The previous (running) Move is a setter argument too: its typed fields
            # are written as for a 'same' target, with its own velocity.
            prev_fields = dict(prev_fields, velocity=tuple(s['prev_velocity']))
            oracle.write_move(oracle.OBJECT, prev_info, prev_fields, spec, names)
        pb = oracle.PB_ADDR
        prio = {'none': 0, 'foreign': FOREIGN_PRIORITY, 'ref': FOREIGN_PRIORITY, 'same': move_addr}[s['priority']]
        oracle.uc.mem_write(pb + 0x40, struct.pack('<I', prio))
        oracle.uc.mem_write(pb + 0x80, struct.pack('<f', 3.5 + len(label)))
        if s.get('enemy'):
            skeleton = [(bytes(oracle.uc.mem_read(oracle.model_node_addrs[i] + 0xc, 12)),
                         bytes(oracle.uc.mem_read(oracle.model_node_addrs[i] + 0x18, 12))) for i in range(67)]
            cur = [tuple(a + d for a, d in zip(struct.unpack('<3f', c), (150.5, -3.25, 0.5))) for c, _ in skeleton]
            prv = [tuple(a + d for a, d in zip(struct.unpack('<3f', q), (150.5, -3.25, 0.5))) for _, q in skeleton]
            oracle.install_actor('enemy', cur, prv, 5, 1, (4.5, -2.25, 1.0), (-200.0, 220.0))

        node_count_of = lambda addr: struct.unpack('<I', oracle.uc.mem_read(addr + 0xc4, 4))[0]
        anchor_c = NONE if s.get('anchor') is None else (
            names.index(s['anchor']) if s['anchor'] in names else ANCHOR_MISSING)

        def move_c(addr, f):
            vel_acc = struct.unpack('<6f', oracle.uc.mem_read(addr + 0xd8, 24))
            return dict(id=oracle.move_ids[addr], priority_ref=oracle.move_ids[f['priority_ref']],
                        first_frame=f['first'], end_frame=f['end'], mid_frames=f['mid'], node_count=node_count_of(addr),
                        physics=f['physics'], looped=f['looped'], keep_velocity=f['keep_velocity'],
                        no_wall_repulsion=f['no_wall'], inherit_parent=f['inherit'], anchor=anchor_c,
                        velocity=vel_acc[:3], acceleration=vel_acc[3:])

        prev_rows = VP.pose_rows(prev, prev['first'], prev['move_last'])
        key_fields = {'prev': fields if target == 'same' else prev_fields, 'target': fields}
        keys = {'prev': (oracle.OBJECT, move_c(oracle.OBJECT, key_fields['prev']),
                         prev_rows, prev['anim_bytes'], prev['first'])}
        if target != 'same':
            keys['target'] = (move_addr, move_c(move_addr, fields), VP.pose_rows(tmv, t_first, t_end),
                              tmv['anim_bytes'], t_first)
        else:
            keys['target'] = keys['prev']
        diag = {k: UP.DiagCase(spec, v[1], pairs) for k, v in keys.items()}

        oracle.set_members(s.get('visual34', 0), s.get('member24', 0))
        worlds = [World(m, sfm_bytes, meta) for m in machines]

        def add_moves():
            for w in worlds:
                w.moves.clear()
                w.add_move('prev', keys['prev'][2], keys['prev'][3], keys['prev'][1], spec, 0)
                if target != 'same':
                    w.add_move('target', keys['target'][2], keys['target'][3], keys['target'][1], spec, 0)
                else:
                    w.moves['target'] = w.moves['prev']

        add_moves()
        cur_key = 'prev'
        pend_key = None

        def configure(fr):
            oracle.set_gates(fr['pose'], fr['accept'], fr['physics'])
            oracle.set_prelude(fr['idle'], fr['latch'], fr['countdown'], fr['fade'], *fr['limits'], *fr['bounds'],
                               fr['time'])

        def copy_to_worlds():
            pre = oracle.state(oracle.interval_addr_to_idx)
            curves = UP.guest_curves(oracle, pre['loop'])
            st = dict(transition=struct.unpack('<I', oracle.uc.mem_read(oracle.MODEL + 0x218, 4))[0],
                      pending=oracle.pending_state(), members=oracle.members_state(),
                      prelude=oracle.prelude_state(), gates=oracle.gates(),
                      controller_struct=UP.controller_struct(oracle.snapshot()))
            records = VP.node_records(pre['nodes'], n_count)
            actors = {'enemy': VP.guest_actor(oracle, 'enemy'), 'parent': VP.guest_actor(oracle, 'parent')}
            for w in worlds:
                w.load_state(pre, curves, records, pairs, actors, st)
            return pre

        first_frame = next(st for st in s['steps'] if isinstance(st, dict))
        configure(first_frame)
        pre = copy_to_worlds()
        prev_ended = pre['animation'][ENDED:ENDED + 4]
        ended_seen = [False]
        frame_index = [0]

        def set_step(key, sign, resume, frame_spec):
            nonlocal pend_key
            addr, mc, _, _, k_first = keys[key]
            if frame_spec == 'first+1' or frame_spec == 'first+2':
                frame = k_first + int(frame_spec[-1])
            elif isinstance(frame_spec, tuple):
                st_anim = oracle.state(oracle.interval_addr_to_idx)
                wi = struct.unpack_from('<I', st_anim['loop'], 64)[0]
                ff = struct.unpack_from('<I', st_anim['loop'], 52)[0]
                phys = struct.unpack_from('<I', st_anim['loop'], 96)[0]
                base = wi if phys else (wi - 2 if wi > 2 else 0) + ff
                frame = frame_spec[1] - 1 - base
            else:
                frame = frame_spec
            slabel = f'{label}/set{stats["setter_calls"]}'
            had_pending = oracle.pending_state()[0]
            # Refusal on both machines first: NULL Move, nothing written.
            for w in worlds:
                before = (w.m.read(w.state, 64), w.m.read(w.nodes, w.node_count * NODE_STRIDE))
                rc, got = w.set_pending(None, sign, resume, frame)
                require(rc == ARGUMENT and not got['events'] and before == (
                    w.m.read(w.state, 64), w.m.read(w.nodes, w.node_count * NODE_STRIDE)),
                    f'{slabel}/{w.m.name}: NULL Move refusal rc={rc}')
            stats['native_refusals'] += 1
            orig = oracle.run_setter(addr, sign, resume, frame)
            after = oracle.state(oracle.interval_addr_to_idx)
            want_nodes = after['nodes']
            for w in worlds:
                anim_before = w.m.read(w.animation, 264)
                rc, got = w.set_pending(key, sign, resume, frame)
                require(rc == 0, f'{slabel}/{w.m.name}: rc {rc}')
                require(got['state']['pending'] == orig['pending'],
                        f"{slabel}/{w.m.name}: pending {got['state']['pending']} != {orig['pending']}")
                require(got['nodes'] == want_nodes, f'{slabel}/{w.m.name}: nodes differ')
                offset, nodes_shifted, shifted = struct.unpack_from('<12sIB', got['result'], 0)
                require(bool(shifted) == (orig['shift'] is not None), f'{slabel}/{w.m.name}: shift decision')
                if shifted:
                    require(offset == orig['shift'], f'{slabel}/{w.m.name}: offset {bits3(offset)} != '
                                                     f"{bits3(orig['shift'])}")
                    require(nodes_shifted == n_count, f'{slabel}/{w.m.name}: shifted node count')
                require(not got['events'] and got['animation'] == anim_before,
                        f'{slabel}/{w.m.name}: events or ModelAnimation written')
                require(got['state']['members'] == oracle.members_state() and
                        got['state']['gates'] == oracle.gates(), f'{slabel}/{w.m.name}: members/gates')
            stats['setter_calls'] += 1
            stats['overwrites'] += int(bool(had_pending))
            if orig['shift'] is not None:
                stats['shifts'] += 1
                stats['nodes_shifted'] += n_count
                vx, vy = struct.unpack('<3f', orig['shift'])[:2]
                stats['nan_shift'] += int(vy != vy or vx != vx)
                coverage.add(('nan_shift', vy != vy or vx != vx))
                coverage.add(('x_sign', 'zero' if sign == 0 else ('neg' if sign & 0x80000000 else 'pos')))
            else:
                stats['no_shift'] += 1
            coverage.add(('shifted', orig['shift'] is not None))
            coverage.add(('overwrite', bool(had_pending)))
            coverage.add(('resume_masked', resume > 0xff))
            pend_key = key
            digest.update(json.dumps([label, 'set', key, sign, resume, frame, orig['pending'],
                                      orig['shift'].hex() if orig['shift'] else None]).encode() + orig['nodes'])
            print(f"  {slabel}: key={key} sign={sign:#x} pending={orig['pending']} "
                  f"shift={bits3(orig['shift']) if orig['shift'] else None}", flush=True)

        def frame_step(fr):
            nonlocal prev_ended, cur_key
            i = frame_index[0]
            frame_index[0] += 1
            flabel = f'{label}/f{i}'
            configure(fr)
            for w in worlds:
                raw = bytearray(w.m.read(w.state, 64))
                raw[32:60] = struct.pack('<i5I2B2x', fr['countdown'], fr['fade'], *fr['limits'],
                                         *fr['bounds'], fr['idle'], fr['latch'])
                raw[60:63] = bytes([fr['pose'], fr['accept'], fr['physics']])
                w.m.write(w.state, bytes(raw))
            pre_pending = oracle.pending_state()
            orig = oracle.run_update(fr['factor'], oracle.interval_addr_to_idx)
            want = dict(orig)
            if not {'pose', 'physics_frame'} & set(orig['trace']):
                want['animation'] = orig['animation'][:ENDED] + prev_ended + orig['animation'][ENDED + 4:]
            want_state = dict(transition=0, pending=orig['pending'], members=orig['members'],
                              prelude=orig['prelude'], gates=orig['gates'])
            for w in worlds:
                pend = pend_key if pre_pending[0] else None
                rc, got = w.update(cur_key, pend, fr['time'], fr['factor'])
                require(rc == 0, f'{flabel}/{w.m.name}: rc {rc}')
                res = UP.unpack_result(got['result'])
                require(got['state'] == want_state, f"{flabel}/{w.m.name}: state {got['state']} != {want_state}")
                UP.compare(f'{flabel}/{w.m.name}', got, want,
                           ['animation', 'active', 'ending', 'attacking', 'events', 'frames', 'per', 'points',
                            'nodes'])
                require(got['controller'] == orig['controller'], f'{flabel}/{w.m.name}: controller')
                require(res['returned'] == orig['pending_return'], f'{flabel}/{w.m.name}: 0x4a494c18 return')
                require(UP.expected_path({'pending': pre_pending}, res) == orig['path_trace'],
                        f"{flabel}/{w.m.name}: path {orig['path_trace']}")
                require(UP.expected_prelude_trace(res) == orig['prelude_trace'], f'{flabel}/{w.m.name}: prelude')
                pose_trace = [n for n, v in zip(UP.POSE_NAMES, res['pose']) if v]
                require(pose_trace == orig['trace'], f"{flabel}/{w.m.name}: pose {pose_trace} != {orig['trace']}")
                if res['play_called']:
                    pa = orig['play_args']
                    require(pa is not None and oracle.move_ids[pa[0]] == pre_pending[0] and pa[1] == res['sign'] and
                            pa[2] == res['seed'] and pa[3] == pre_pending[3] and
                            pa[4] == pre_pending[4] & 0xffffffff, f'{flabel}/{w.m.name}: play args {pa}')
                    play_res = (res['flushed'], res['played'], res['empty'], res['priority'], res['sign_diag'])
                    want_diag = ['play_log'] + VP.expected_diagnostics(diag[pend_key], play_res)
                else:
                    want_diag = []
                require(want_diag == orig['diagnostics'], f"{flabel}/{w.m.name}: diagnostics {orig['diagnostics']}")
            res = UP.unpack_result(worlds[0].observed()['result'])
            prev_ended = want['animation'][ENDED:ENDED + 4]
            if res['play_called']:
                cur_key = pend_key
                stats['plays'] += 1
                stats['plays_returning_1'] += res['played']
                coverage.add(('played_after_set', res['played']))
                coverage.add(('default_sign', res['default_sign']))
            stats['update_frames'] += 1
            stats['pending_cleared'] += res['pending_cleared']
            stats['pending_retained'] += int(bool(pre_pending[0]) and not res['pending_cleared'])
            stats['physics_cleared'] += res['physics_cleared']
            stats['default_sign'] += res['default_sign']
            stats['gate_closed_with_pending'] += int(bool(pre_pending[0]) and not fr['pose'])
            stats['pose_updates'] += res['pose'][0]
            stats['controller_ticks'] += res['pose'][1]
            stats['node_records'] += n_count
            for ev in orig['events']:
                stats['events'][str(ev[0])] += 1
            ended_seen[0] = ended_seen[0] or any(ev[0] == 1 for ev in orig['events'])
            for d in orig['diagnostics']:
                stats['diagnostics'][d] = stats['diagnostics'].get(d, 0) + 1
            coverage.add(('pending_retained', int(bool(pre_pending[0]) and not res['pending_cleared'])))
            coverage.add(('latch_checked', res['latch_checked']))
            stats['latch_checked'] = stats.get('latch_checked', 0) + res['latch_checked']
            coverage.add(('move_end', any(ev[0] == 1 for ev in orig['events'])))
            digest.update(want['animation'] + orig['points'] + orig['nodes'])
            digest.update(json.dumps([orig['events'], orig['active'], orig['ending'], orig['attacking'],
                                      orig['path_trace'], orig['trace'], orig['prelude_trace'], orig['pending'],
                                      orig['members'], orig['prelude'], orig['gates'], orig['controller'],
                                      orig['diagnostics'], orig['pending_return']]).encode())
            print(f"  {flabel}: ret={orig['pending_return']} path={orig['path_trace']} pose={orig['trace']} "
                  f"events={len(orig['events'])}", flush=True)

        stopped = False
        for step in s['steps']:
            if isinstance(step, dict):
                frame_step(step)
            elif step[0] == 'set':
                set_step(*step[1:])
            elif step[0] == 'velocity':
                # Typed Move fixture +0xd8 changed between calls (guest and both C copies).
                addr = keys[step[1]][0]
                oracle.uc.mem_write(addr + 0xd8, struct.pack('<3f', *step[2]))
                for k, v in list(keys.items()):
                    if v[0] == addr:
                        keys[k] = (v[0], move_c(addr, key_fields[k]), v[2], v[3], v[4])
                add_moves()
            elif step[0] == 'stop':
                stopped = True
                break
        if not stopped:
            for _ in range(s.get('run_to_end', 0)):
                if ended_seen[0]:
                    break
                frame_step(dict(FR))

    missing = [k for k, v in oracle.setter_hits.items() if v == 0]
    missing += [k for k in UPDATE_BOUNDARIES if oracle.update_hits[k] == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')
    for item in (('shifted', True), ('shifted', False), ('nan_shift', True), ('x_sign', 'zero'), ('x_sign', 'neg'),
                 ('x_sign', 'pos'), ('overwrite', True), ('resume_masked', True), ('played_after_set', 1),
                 ('pending_retained', 1), ('move_end', True), ('default_sign', 1), ('default_sign', 0),
                 ('latch_checked', 1)):
        require(item in coverage, f'coverage missing {item}')

    test_bin = temp_path('test-model-play-setter')
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_model_play.c'), '-lm',
                                               '-o', str(test_bin)], check=True)
    subprocess.run([str(test_bin)], check=True)

    arm_hash = sha256(arm_path.read_bytes())
    boundaries = dict(SETTER_BOUNDARIES)
    boundaries.update(UPDATE_BOUNDARIES)
    hits = dict(oracle.setter_hits)
    hits.update({k: oracle.update_hits[k] for k in UPDATE_BOUNDARIES})
    report = {
        'status': 'pass',
        'hard_float': bool(args.hard_float),
        'arm_float_abi': 'hardfp' if args.hard_float else 'softfp',
        'arm_elf_sha256': arm_hash,
        'armv6k_elf_sha256': arm_hash,
        'scenarios_compared': len(SCENARIOS),
        'scenario_names': [s['name'] for s in SCENARIOS],
        'statistics': stats,
        'coverage': sorted(f'{k}={v}' for k, v in coverage),
        'arm_boundaries_verified': len(boundaries),
        'original_arm_boundaries': {k: hex(v) for k, v in boundaries.items()},
        'original_arm_hit_counts': hits,
        'portable_layouts': {'set_pending_result': 20, 'pending_move': 20, 'update_state': 64,
                             'target_arm32': 20, 'play_move_arm32': 8},
        'original_functions_stubbed': False,
        'result_sha256': digest.hexdigest(),
        'native_sanitizers': 'ASan + UBSan passed',
        'source_files_unchanged': True,
        'implementation_sha256': {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [ROOT / 'engine/include/sf2/model_play.h', ROOT / 'engine/src/model_play.c',
                      ROOT / 'engine/tests/test_model_play.c', ROOT / 'tools/sf2_model_pending_set_oracle.py',
                      ROOT / 'tools/sf2_model_update_play_oracle.py', ROOT / 'tools/verify-model-pending-set.py',
                      ROOT / 'tools/verify-model-update-play.py']
        },
        'limitations': [
            'Move objects: genuine 0x4a46ab60 animation; other Move/MoveInfo fields (incl. velocity +0xd8 and '
            '+0x9c) are typed fixtures',
            'The callers 0x4a483b00 (transition records Move+0x94 +0x40, Condition lists 0x4a47ffe0) and '
            '0x4a4a1c0c are not ported; the setter is called directly with its documented arguments',
            'Settings (+0x1f4), visual (+0x628) and member (+0x62c) objects are fixtures owning only the bytes read',
            'Log 0x4a1d54f4 of 0x4a4940bc is recorded and skipped; it has no game state',
            'FPSCR is 0 (round to nearest, no flush-to-zero, NaN propagation) as in the other oracles',
            'Only the ModelObject vtable 0x4a8d1680 (+0xc = 0x4a4940bc) is modelled',
        ],
    }
    report_path = output / (args.report_name or f'model-pending-set{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {len(SCENARIOS)} scenarios, {stats['setter_calls']} setter calls ({stats['shifts']} shifts), "
          f"{stats['update_frames']} update frames, {stats['plays']} plays, events={stats['events']}, "
          f"digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
