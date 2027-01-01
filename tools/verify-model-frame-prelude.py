#!/usr/bin/env python3
"""Frame prelude + pose-gated block of ModelObject::update 0x4a49b21c
(0x4a49b284..0x4a49b308): original ARM vs native C vs ARM11 softfp/hardfp.

The genuine range clears +0x6f8, counts the +0x65c idle countdown under the
+0x4dc byte (a zero countdown reaches 0x4a49aff0, which is not ported and is
probed as a stop), decays +0x670 by the frame time *(0x4a6b1db0()+4),
extends the visual bounds by the node x positions in 0x4a49567c /
0x4a49f404, and then runs the verified pose-gated block (0x4a44f800,
0x4a48d124, 0x4a44ef48 / 0x4a49f934, 0x4a44f1cc) on the real Shadow/Kenji
pose-loop fixture with a genuinely constructed ModelController.
"""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import math
import os
import random
import struct
import subprocess
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_model_assets import compile_model_scene
from sf2_attack_assets import compile_attacks as build_attacks_image
from sf2_pose_loop_oracle import POSE_BOUNDARIES
from sf2_model_frame_oracle import CONTROLLER_BOUNDARIES
from sf2_model_frame_prelude_oracle import (OriginalModelFramePrelude, PRELUDE_ENTRY, IDLE_START, TERMINAL,
                                            CORE_RANGES, PRELUDE_BOUNDARIES, M_KEY_LATCH)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


P = load('verify_pose_loop', 'tools/verify-pose-loop.py')
H = load('verify_input_history', 'tools/verify-input-history.py')
F = load('verify_model_frame', 'tools/verify-model-frame.py')
U8, U32 = C.c_uint8, C.c_uint32
Gates, Animation, FramePose = F.Gates, F.Animation, F.FramePose
TRACE_FIELDS, KEYS, CLOCKS, FLIPS, SCENARIOS = F.TRACE_FIELDS, F.KEYS, F.CLOCKS, F.FLIPS, F.SCENARIOS
GATE_PROFILES = F.GATE_PROFILES


class Prelude(C.Structure):
    _fields_ = [('idle_countdown', C.c_int32), ('fade_bits', U32), ('limit_min_bits', U32),
                ('limit_max_bits', U32), ('bound_min_bits', U32), ('bound_max_bits', U32),
                ('idle_animation', U8), ('key_latch', U8), ('reserved', U8 * 2)]


class PreludeResult(C.Structure):
    _fields_ = [('idle_counted', U8), ('fade_clamped', U8), ('bounds_checked', U8), ('bounds_written', U8),
                ('reserved', U8 * 4)]


assert (C.sizeof(Prelude), C.sizeof(PreludeResult)) == (28, 8)
PRELUDE_FIELDS = ('idle_countdown', 'fade_bits', 'limit_min_bits', 'limit_max_bits', 'bound_min_bits',
                  'bound_max_bits', 'idle_animation', 'key_latch')


def fbits(value):
    return struct.unpack('<I', struct.pack('<f', value))[0]


QNAN = 0x7fc00123
COUNTDOWNS = (-1, -7, -0x80000000, 0, 1, 2, 3, 5, 9, 0x7fffffff)
FADES = tuple(map(fbits, (0.0, -0.0, 0.25, 1.0, 1 / 60, 3.5, 100.0, 1e-3, -2.0))) + (QNAN,)
FRAME_TIMES = tuple(map(fbits, (0.0, 1 / 60, 1 / 30, 0.05, 0.5, 2.0, -0.0, -1 / 60, 1e-3)))
LIMITS = tuple((fbits(a) if isinstance(a, float) else a, fbits(b) if isinstance(b, float) else b) for a, b in (
    (-400.0, 400.0), (-10.0, 10.0), (-50.0, 30.0), (0.0, 0.0), (-0.0, 0.0), (20.0, -20.0),
    (QNAN, QNAN), (-math.inf, math.inf), (QNAN, 15.0), (-15.0, QNAN), (-1e30, 1e30), (-120.0, -60.0)))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def prelude_values(p):
    return [getattr(p, f) for f in PRELUDE_FIELDS]


def unpack_prelude(raw):
    values = struct.unpack('<i5I2B2x', raw)
    return list(values)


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
    lib_path = temp_path('libsf2-model-frame-native' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    lib.sf2_model_scene_open.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t]
    lib.sf2_model_scene_build.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t,
                                          C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t,
                                          C.c_void_p]
    lib.sf2_attacks_open.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t]
    lib.sf2_pose_loop_begin.argtypes = [C.c_void_p, C.POINTER(P.Working), C.POINTER(P.PoseBeginConfig)]
    lib.sf2_model_frame_pose.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32, C.c_void_p, C.c_void_p]
    lib.sf2_model_frame_core.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32, C.c_void_p, C.c_uint32, C.c_void_p,
                                         C.c_uint32, C.c_void_p, C.c_void_p, C.c_void_p]
    lib.sf2_model_frame_prelude.argtypes = [C.c_void_p, C.c_uint8, C.c_uint32, C.c_void_p, C.c_uint32, C.c_void_p]
    lib.sf2_input_history_init.argtypes = [C.c_void_p]
    for name in ('press', 'release'):
        getattr(lib, 'sf2_input_history_' + name).argtypes = [C.c_void_p, C.c_uint32, C.c_void_p]

    arm_path = args.arm_elf or output / ('armv6k/sf2-engine-hardfp.elf' if args.hard_float
                                         else 'armv6k/sf2-animation-armv6k.elf')
    arm = Arm11Reader(arm_path)
    A = dict(STUB_OBS=0x10002800, SFM=0x10100000, SFA=0x10180000, WORK_PTS=0x10200000, CURVES=0x10300000,
             NODES=0x10400000, EDGES=0x10440000, CAPS=0x10460000, TRIS=0x10470000, PAIRS=0x10480000,
             MODEL_ASSET=0x10003000, MODEL_RT=0x10003100, ATTACKS_ASSET=0x10003300, WORKING=0x10003400,
             LOOP=0x10003500, CFG=0x10003700, MOVE=0x10003800, MVIEW=0x10003900, BUFS=0x10003a00,
             OBS=0x10003b00, GATES=0x10003c04, ANIM=0x10003c40, RESULT=0x10003c84, IVS=0x10004000,
             IV_ATK=0x10004800, ACTS=0x10005000, SUPP=0x10005800, ACT_BUF=0x10006000, END_BUF=0x10006400,
             ATK_BUF=0x10006800, SCRATCH=0x10006c00, CTRL=0x10490004, NOTIFY=0x10492000,
             PRELUDE=0x10003d04, PRES=0x10003d44)
    arm.uc.mem_write(A['STUB_OBS'], b'\x1e\xff\x2f\xe1' * 4)
    arm_events, arm_ctl = [], dict(rearm=0, flip=(0, 0), flipped=False)

    def on_arm_obs(uc, address, size, ctx):
        loop_ptr = uc.reg_read(UC_ARM_REG_R1)
        ch, payload, sp = uc.reg_read(UC_ARM_REG_R2), uc.reg_read(UC_ARM_REG_R3), uc.reg_read(UC_ARM_REG_SP)
        acts_ptr, act_cnt = struct.unpack('<2I', uc.mem_read(sp, 8))
        acts = tuple(struct.unpack(f'<{act_cnt}I', uc.mem_read(acts_ptr, act_cnt * 4))) if act_cnt else ()
        playing, pending, changed = struct.unpack('<3I', uc.mem_read(loop_ptr + 104, 12))
        arm_events.append((ch, payload, acts, playing, pending, changed))
        if ch == 4 and arm_ctl['rearm'] > 0:
            arm_ctl['rearm'] -= 1
            uc.mem_write(loop_ptr + 112, struct.pack('<I', 1))
        if ch == 4 and not arm_ctl['flipped'] and any(arm_ctl['flip']):
            arm_ctl['flipped'] = True
            g = bytearray(uc.mem_read(A['GATES'], 4))
            g[1] ^= arm_ctl['flip'][0]
            g[2] ^= arm_ctl['flip'][1]
            uc.mem_write(A['GATES'], bytes(g))

    arm.uc.hook_add(UC_HOOK_CODE, on_arm_obs, begin=A['STUB_OBS'], end=A['STUB_OBS'])

    moves_path = INPUT / 'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves_path.read_bytes())
    moves_root = ET.parse(moves_path).getroot()
    move_cache = {name: P.load_move_xml(moves_root, name)
                  for name in sorted({s[1] for s in SCENARIOS})}
    models_dir = INPUT / 'unpacked/files/assets/models'
    fighter_sfm = {}
    for fname, xml_names in (('shadow', ['skeleton.xml', 'body.xml', 'head.xml']),
                             ('kenji', ['skeleton.xml', 'body_kenji.xml', 'head_kenji.xml'])):
        sfm_bytes = compile_model_scene([models_dir / fn for fn in xml_names])
        nc, ec, lc, cc, tc, skel = struct.unpack_from('<6I', sfm_bytes, 8)
        fighter_sfm[fname] = (xml_names, sfm_bytes, dict(node_count=nc, edge_count=ec, capsule_count=cc,
                                                         triangle_count=tc))

    oracle = OriginalModelFramePrelude()
    digest = hashlib.sha256()
    stats = dict(scenarios=0, frames=0, idle_start_refusals=0, idle_counted=0, idle_held_by_4dc=0,
                 idle_negative=0, fade_clamped=0, fade_stored=0, fade_nan=0, bounds_checked=0,
                 bounds_written=0, bounds_physics_skipped=0, bound_min_extended=0, bound_max_extended=0,
                 key_latch_cleared=0, node_x_inputs=0, limits_on_node_x=0, blocks=0, gate_closed_blocks=0, pose_updates=0, controller_ticks=0,
                 accept_closed=0, playing_checks=0, physics_checks=0, physics_frames=0, physics_closed=0,
                 gate_flips=0, flips_seen_by_block=0, controller_press=0, controller_release=0,
                 controller_notifications=0, frame_resets=0, recent_resets=0, pose_node_records=0,
                 attacking_edges=0, moves_finished=0)
    events_total = {1: 0, 2: 0, 3: 0, 4: 0}
    velocity = struct.pack('<6f', 0.25, -0.125, 0.0625, 0.015625, -0.0078125, 0.00390625)
    buf_cap = 64

    for s_idx, (fighter, move_name, mode, looped, physics, mirrored, wall, suppressed, rearm_total,
                factors, seed, post) in enumerate(SCENARIOS):
        xml_files, sfm_bytes, meta = fighter_sfm[fighter]
        mv = move_cache[move_name]
        # One genuine ModelScene per scenario (the arena is not reclaimed);
        # begin_pose_loop reseeds every animated node for each gate profile.
        n_count, _, e_count, _ = oracle.load_fighter_scene(xml_files)
        require(n_count == meta['node_count'] and e_count == meta['edge_count'], 'model count mismatch')
        for profile_idx, profile in enumerate(GATE_PROFILES):
            rng = random.Random(seed * 101 + profile_idx)
            caps, tris = max(1, meta['capsule_count']), max(1, meta['triangle_count'])
            nat_sfm = C.create_string_buffer(sfm_bytes, len(sfm_bytes))
            nat_asset, nat_rt = C.create_string_buffer(128), C.create_string_buffer(256)
            require(lib.sf2_model_scene_open(nat_asset, nat_sfm, len(sfm_bytes)) == 0, 'nat model open')
            nat_nodes = C.create_string_buffer(meta['node_count'] * 64)
            nat_edges = C.create_string_buffer(meta['edge_count'] * 64)
            nat_caps, nat_tris = C.create_string_buffer(caps * 32), C.create_string_buffer(tris * 20)
            nat_pairs = C.create_string_buffer(meta['node_count'] * 8)
            require(lib.sf2_model_scene_build(nat_asset, nat_rt, nat_nodes, meta['node_count'], nat_edges,
                                              meta['edge_count'], nat_caps, caps, nat_tris, tris, nat_pairs,
                                              meta['node_count'], None) == 0, 'nat model build')
            arm.uc.mem_write(A['SFM'], sfm_bytes)
            require(arm.call(arm.symbols['sf2_model_scene_open'], A['MODEL_ASSET'], A['SFM'], len(sfm_bytes)) == 0,
                    'arm model open')
            require(arm.call(arm.symbols['sf2_model_scene_build'], A['MODEL_ASSET'], A['MODEL_RT'], A['NODES'],
                             meta['node_count'], A['EDGES'], meta['edge_count'], A['CAPS'], caps, A['TRIS'], tris,
                             A['PAIRS'], meta['node_count'], 0) == 0, 'arm model build')
            has_attacks = bool(mv['attacks'])
            nat_attacks = None
            if has_attacks:
                sfa = build_attacks_image(mv['attacks'])
                nat_sfa = C.create_string_buffer(sfa, len(sfa))
                nat_attacks = C.create_string_buffer(64)
                require(lib.sf2_attacks_open(nat_attacks, nat_sfa, len(sfa)) == 0, 'nat sfa open')
                arm.uc.mem_write(A['SFA'], sfa)
                require(arm.call(arm.symbols['sf2_attacks_open'], A['ATTACKS_ASSET'], A['SFA'], len(sfa)) == 0,
                        'arm sfa open')

            first = mv['first']
            last = min(first + 18, mv['last']) if looped else mv['last']
            seeded, frame2, anim_nodes = oracle.begin_pose_loop(
                mv['anim_bytes'], first, last, mv['mid'], looped, physics, mode, mirrored, wall,
                mv['iv_elems'], mv['act_elems'], suppressed=suppressed, move_first_frame=mv['first'],
                move_last_frame=mv['move_last'], velocity_accel=velocity)
            oracle.prepare_model()
            oracle.prepare_prelude()
            state = dict(countdown=rng.choice(COUNTDOWNS[4:]), fade=rng.choice(FADES),
                         limits=rng.choice(LIMITS))
            w_frames = last - first + 3
            for i in range(anim_nodes):
                pt = frame2[i * 12:(i + 1) * 12]
                C.memmove(C.addressof(nat_nodes) + i * 64 + 8, pt, 12)
                C.memmove(C.addressof(nat_nodes) + i * 64 + 20, pt, 12)
                arm.uc.mem_write(A['NODES'] + i * 64 + 8, pt + pt)

            # Native ModelAnimation state (verified pose_loop types).
            nat_pts = C.create_string_buffer(seeded, len(seeded))
            nat_working = P.Working(C.addressof(nat_pts), w_frames, anim_nodes, first, last)
            nat_supp = (C.c_uint32 * max(1, len(suppressed)))(*suppressed) if suppressed else None
            nat_wall = P.AnimWall(wall['facing'], wall['margin_at_d0'], wall['margin_at_d4'],
                                  wall['no_wall_repulsion'], wall['inherit_parent'], wall['wall_at_e0'],
                                  wall['wall_at_e4'], wall['parent_shift'], 0.0)
            nat_cfg = P.PoseBeginConfig(mv['mid'], looped, physics, mode, mirrored, nat_wall,
                                        C.addressof(nat_supp) if nat_supp is not None else 0, len(suppressed))
            nat_loop = C.create_string_buffer(208)
            require(lib.sf2_pose_loop_begin(nat_loop, C.byref(nat_working), C.byref(nat_cfg)) == 0, 'nat begin')
            C.memmove(C.addressof(nat_loop) + 12, velocity, 24)
            iv_bytes = b''.join(struct.pack('<2i2I', r['start'], r['end'], r['type'], r['id']) for r in mv['iv_rows'])
            nat_ivs = C.create_string_buffer(iv_bytes, max(1, len(iv_bytes)))
            nat_iv_atk = ((C.c_uint32 * max(1, len(mv['iv_to_attack'])))(*mv['iv_to_attack'])
                          if mv['iv_to_attack'] else None)
            act_bytes = b''.join(struct.pack('<3I', r['player'], r['kind'], r['value']) for r in mv['act_rows'])
            nat_acts = C.create_string_buffer(act_bytes, max(1, len(act_bytes)))
            nat_move = P.PoseMove(mv['first'], mv['move_last'], C.addressof(nat_ivs) if mv['iv_rows'] else 0,
                                  len(mv['iv_rows']), C.addressof(nat_attacks) if has_attacks else 0,
                                  C.addressof(nat_iv_atk) if (has_attacks and nat_iv_atk is not None) else 0,
                                  C.addressof(nat_acts) if mv['act_rows'] else 0, len(mv['act_rows']))
            nat_mview = P.PoseModelView(C.addressof(nat_rt), 0xffffffff)
            nat_bufs_arr = [(C.c_uint32 * buf_cap)() for _ in range(4)]
            nat_bufs = P.PoseBuffers(*sum(([C.addressof(b), buf_cap] for b in nat_bufs_arr), []))
            nat_gates = Gates()
            nat_events, nat_ctl = [], dict(rearm=0, flip=(0, 0), flipped=False)

            @P.EVENT_FN
            def on_nat_obs(ctx, lp, ch, payload, acts_ptr, act_cnt):
                acts = tuple(C.cast(acts_ptr, C.POINTER(C.c_uint32))[i] for i in range(act_cnt)) if act_cnt else ()
                playing, pending, changed = struct.unpack('<3I', C.string_at(lp + 104, 12))
                nat_events.append((ch, payload, acts, playing, pending, changed))
                if ch == 4 and nat_ctl['rearm'] > 0:
                    nat_ctl['rearm'] -= 1
                    C.memmove(lp + 112, struct.pack('<I', 1), 4)
                if ch == 4 and not nat_ctl['flipped'] and any(nat_ctl['flip']):
                    nat_ctl['flipped'] = True
                    nat_gates.controls_accept ^= nat_ctl['flip'][0]
                    nat_gates.physics_active ^= nat_ctl['flip'][1]

            nat_obs = P.PoseObserver(0, on_nat_obs)
            curve_cap = anim_nodes * (mv['mid'] + 1) * max(factors)
            nat_curves = C.create_string_buffer(curve_cap * 12)
            nat_anim = Animation(C.addressof(nat_loop), C.addressof(nat_working), C.addressof(nat_nodes),
                                 meta['node_count'], C.addressof(nat_curves), curve_cap, 0, C.addressof(nat_move),
                                 C.addressof(nat_mview), C.addressof(nat_bufs), C.addressof(nat_obs))
            ctrl = H.State()
            lib.sf2_input_history_init(C.byref(ctrl))

            # ARM11 state.
            arm.uc.mem_write(A['WORK_PTS'], seeded)
            arm.uc.mem_write(A['WORKING'], struct.pack('<5I', A['WORK_PTS'], w_frames, anim_nodes, first, last))
            if suppressed:
                arm.uc.mem_write(A['SUPP'], struct.pack(f'<{len(suppressed)}I', *suppressed))
            arm.uc.mem_write(A['CFG'], struct.pack(
                '<5I3i2I4f2I', mv['mid'], looped, physics, mode, mirrored, wall['facing'], wall['margin_at_d0'],
                wall['margin_at_d4'], wall['no_wall_repulsion'], wall['inherit_parent'], wall['wall_at_e0'],
                wall['wall_at_e4'], wall['parent_shift'], 0.0, A['SUPP'] if suppressed else 0, len(suppressed)))
            require(arm.call(arm.symbols['sf2_pose_loop_begin'], A['LOOP'], A['WORKING'], A['CFG']) == 0, 'arm begin')
            arm.uc.mem_write(A['LOOP'] + 12, velocity)
            if iv_bytes:
                arm.uc.mem_write(A['IVS'], iv_bytes)
            if mv['iv_to_attack']:
                arm.uc.mem_write(A['IV_ATK'], struct.pack(f"<{len(mv['iv_to_attack'])}I", *mv['iv_to_attack']))
            if act_bytes:
                arm.uc.mem_write(A['ACTS'], act_bytes)
            arm.uc.mem_write(A['MOVE'], struct.pack(
                '<8I', mv['first'], mv['move_last'], A['IVS'] if mv['iv_rows'] else 0, len(mv['iv_rows']),
                A['ATTACKS_ASSET'] if has_attacks else 0, A['IV_ATK'] if (has_attacks and mv['iv_to_attack']) else 0,
                A['ACTS'] if mv['act_rows'] else 0, len(mv['act_rows'])))
            arm.uc.mem_write(A['MVIEW'], struct.pack('<2I', A['MODEL_RT'], 0xffffffff))
            arm.uc.mem_write(A['BUFS'], struct.pack('<8I', A['ACT_BUF'], buf_cap, A['END_BUF'], buf_cap,
                                                    A['ATK_BUF'], buf_cap, A['SCRATCH'], buf_cap))
            arm.uc.mem_write(A['OBS'], struct.pack('<2I', 0, A['STUB_OBS']))
            arm.uc.mem_write(A['ANIM'], struct.pack('<11I', A['LOOP'], A['WORKING'], A['NODES'], meta['node_count'],
                                                    A['CURVES'], curve_cap, 0, A['MOVE'], A['MVIEW'], A['BUFS'],
                                                    A['OBS']))
            arm.uc.mem_write(A['CTRL'] - 4, b'\x5a' * 5520)
            arm.call(arm.symbols['sf2_input_history_init'], A['CTRL'])

            def compare_controller(expected, label):
                actual = H.state_value(ctrl)
                arm_state = H.unpack_state(bytes(arm.uc.mem_read(A['CTRL'], 5512)))
                require(actual == expected, f'native controller mismatch {label}: {actual} / {expected}')
                require(arm_state == expected, f'arm controller mismatch {label}')
                require(bytes(arm.uc.mem_read(A['CTRL'] - 4, 4)) + bytes(arm.uc.mem_read(A['CTRL'] + 5512, 4))
                        == b'\x5a' * 8, f'arm controller canary {label}')

            clocks = CLOCKS[(s_idx + profile_idx * 3) % len(CLOCKS)]
            oracle.configure(clocks=clocks)
            ctrl.frame_ticks, ctrl.recent_ticks = clocks
            arm.uc.mem_write(A['CTRL'], H.pack_state(ctrl))
            compare_controller(oracle.snapshot(), f's{s_idx}/{profile}/init')

            held = set()
            rearm_left = rearm_total
            end_seen, post_left = False, post
            max_ticks = 80 if looped else 700
            for tick in range(max_ticks):
                label = f'{fighter}/{move_name}/s{s_idx}/{profile}/t{tick}'
                # Controller input between frames, through the genuine producer.
                for _ in range(rng.choice((0, 0, 0, 1, 2))):
                    if held and rng.random() < 0.45:
                        op, key = 'release', rng.choice(sorted(held) + [rng.choice(KEYS)])
                    else:
                        op, key = 'press', rng.choice(KEYS)
                    notes = oracle.controller_event(op, key)
                    note = H.Notification()
                    rc = getattr(lib, 'sf2_input_history_' + op)(C.byref(ctrl), key, C.byref(note))
                    arm.uc.mem_write(A['NOTIFY'], b'\x5a' * 8)
                    arc = arm.call(arm.symbols['sf2_input_history_' + op], A['CTRL'], key, A['NOTIFY'])
                    require(rc == 0 and arc == 0, f'controller {op} rejected {label}')
                    require(bytes(arm.uc.mem_read(A['NOTIFY'], 8)) == bytes(note), f'arm notification {label}')
                    expected_notes = [[note.channel, H.frame_value(ctrl.current)]] if note.emitted else []
                    require(notes == expected_notes, f'controller notification {label}: {notes} / {expected_notes}')
                    compare_controller(oracle.snapshot(), label + f'/{op}{key}')
                    stats['controller_' + op] += 1
                    stats['controller_notifications'] += len(notes)
                    (held.add if op == 'press' else held.discard)(key)
                    digest.update(json.dumps([op, key, notes]).encode())

                if profile == 'always':
                    gates = (1, 1, 1)
                elif profile == 'closed_pose' and tick % 5 == 0:
                    gates = (0, rng.randint(0, 1), rng.randint(0, 1))
                else:
                    gates = (int(rng.random() < 0.85), int(rng.random() < 0.7), int(rng.random() < 0.6))
                flip = rng.choice(FLIPS) if rng.random() < 0.18 else (0, 0)
                factor = factors[tick % len(factors)]
                tick_rearm = 1 if rearm_left > 0 else 0
                ft_before, rt_before = ctrl.frame_ticks, ctrl.recent_ticks

                # The node x positions the genuine 4a49567c scans equal the portable inputs.
                guest_x = oracle.node_x()
                require(len(guest_x) == meta['node_count'], f'node vector length {label}')
                arm_nodes_raw = bytes(arm.uc.mem_read(A['NODES'], meta['node_count'] * 64))
                for i, gx in enumerate(guest_x):
                    require(nat_nodes.raw[i * 64 + 8:i * 64 + 12] == gx == arm_nodes_raw[i * 64 + 8:i * 64 + 12],
                            f'node x input {i} {label}')
                stats['node_x_inputs'] += len(guest_x)

                # Prelude inputs: caller-owned ModelObject/visual fields and the frame time.
                if rng.random() < 0.12:
                    # Limits exactly equal to node x values separate < from <= in both scans.
                    state['limits'] = tuple(struct.unpack('<I', rng.choice(guest_x))[0] for _ in range(2))
                    stats['limits_on_node_x'] += 1
                if rng.random() < 0.2:
                    state['countdown'] = rng.choice(COUNTDOWNS)
                if rng.random() < 0.3:
                    state['fade'] = rng.choice(FADES)
                if rng.random() < 0.25:
                    state['limits'] = rng.choice(LIMITS)
                idle_animation = int(rng.random() < 0.2)
                key_latch = rng.randrange(256)
                bounds_seed = (rng.getrandbits(32), rng.getrandbits(32))
                frame_time = rng.choice(FRAME_TIMES)
                oracle.set_gates(*gates)
                nat_gates.pose_enabled, nat_gates.controls_accept, nat_gates.physics_active = gates

                def prelude_tuple():
                    return [state['countdown'], state['fade'], *state['limits'], *bounds_seed, idle_animation,
                            key_latch]

                def load_prelude():
                    values = prelude_tuple()
                    oracle.set_prelude(idle_animation, key_latch, state['countdown'], state['fade'],
                                       *state['limits'], *bounds_seed, frame_time)
                    nat_pre = Prelude(values[0], *values[1:6], values[6], values[7], (U8 * 2)(0x5a, 0x5a))
                    arm.uc.mem_write(A['PRELUDE'] - 4, b'\x5a' * 4 + bytes(nat_pre) + b'\x5a' * 4)
                    arm.uc.mem_write(A['GATES'] - 4, b'\x5a' * 4 + bytes(gates) + b'\x00' + b'\x5a' * 4)
                    return nat_pre

                if not idle_animation and state['countdown'] == 0:
                    # 4a49aff0 is not ported: both portable builds refuse before any write
                    # while the genuine code stops at its entry having cleared +0x6f8.
                    nat_pre = load_prelude()
                    before = bytes(nat_pre)
                    pres, pose_res = PreludeResult(), FramePose()
                    C.memset(C.byref(pres), 0x5a, 8)
                    C.memset(C.byref(pose_res), 0x5a, 8)
                    rc = lib.sf2_model_frame_core(C.byref(nat_pre), C.byref(nat_gates), frame_time,
                                                  C.addressof(nat_nodes), meta['node_count'], C.byref(nat_anim),
                                                  factor, C.byref(ctrl), C.byref(pres), C.byref(pose_res))
                    require(rc == 6 and bytes(nat_pre) == before and bytes(pres) == bytes(pose_res) == b'\x5a' * 8,
                            f'native idle-start refusal {label}')
                    arm.uc.mem_write(A['PRES'] - 4, b'\x5a' * 16)
                    arm.uc.mem_write(A['RESULT'] - 4, b'\x5a' * 16)
                    arc = arm.call(arm.symbols['sf2_model_frame_core'], A['PRELUDE'], A['GATES'], frame_time,
                                   A['NODES'], meta['node_count'], A['ANIM'], factor, A['CTRL'], A['PRES'],
                                   A['RESULT'])
                    require(arc == 6 and bytes(arm.uc.mem_read(A['PRELUDE'] - 4, 36)) == b'\x5a' * 4 + before
                            + b'\x5a' * 4 and bytes(arm.uc.mem_read(A['PRES'] - 4, 16)) == b'\x5a' * 16
                            and bytes(arm.uc.mem_read(A['RESULT'] - 4, 16)) == b'\x5a' * 16,
                            f'arm idle-start refusal {label}')
                    writes = oracle.probe_idle_start()
                    require(writes == ({M_KEY_LATCH: 0} if key_latch else {}), f'idle-start writes {label}: {writes}')
                    stats['idle_start_refusals'] += 1
                    digest.update(json.dumps(['idle_start', prelude_tuple(), sorted(writes.items())]).encode())
                    state['countdown'] = rng.choice((-1, 1, 2, 4))

                nat_pre = load_prelude()
                pre_before = prelude_tuple()
                orig = oracle.run_core(factor, wall, suppressed, rearm_count=tick_rearm, flip=flip)
                if tick_rearm and any(e[0] == 4 for e in orig['loop']['events']):
                    rearm_left -= 1

                nat_events.clear()
                nat_ctl.update(rearm=tick_rearm, flip=flip, flipped=False)
                nat_res, nat_pres = FramePose(), PreludeResult()
                C.memset(C.byref(nat_res), 0x5a, 8)
                C.memset(C.byref(nat_pres), 0x5a, 8)
                rc = lib.sf2_model_frame_core(C.byref(nat_pre), C.byref(nat_gates), frame_time,
                                              C.addressof(nat_nodes), meta['node_count'], C.byref(nat_anim),
                                              factor, C.byref(ctrl), C.byref(nat_pres), C.byref(nat_res))
                require(rc == 0, f'native core rc {rc} {label}')

                arm.uc.mem_write(A['RESULT'] - 4, b'\x5a' * 16)
                arm.uc.mem_write(A['PRES'] - 4, b'\x5a' * 16)
                arm_events.clear()
                arm_ctl.update(rearm=tick_rearm, flip=flip, flipped=False)
                arc = arm.call(arm.symbols['sf2_model_frame_core'], A['PRELUDE'], A['GATES'], frame_time,
                               A['NODES'], meta['node_count'], A['ANIM'], factor, A['CTRL'], A['PRES'], A['RESULT'])
                require(arc == 0, f'arm core rc {arc} {label}')

                # Prelude state and calls.
                pre_after = prelude_values(nat_pre)
                require(pre_after == orig['prelude'], f'native prelude mismatch {label}: {pre_after} / {orig["prelude"]}')
                arm_pre = bytes(arm.uc.mem_read(A['PRELUDE'] - 4, 36))
                require(arm_pre[:4] == arm_pre[32:] == b'\x5a' * 4 and arm_pre[4:32] == bytes(nat_pre)
                        and bytes(nat_pre.reserved) == b'\x5a\x5a', f'arm prelude mismatch {label}')
                require(bytes(arm.uc.mem_read(A['PRES'] - 4, 16)) == b'\x5a' * 4 + bytes(nat_pres) + b'\x5a' * 4,
                        f'arm prelude result {label}')
                require(bytes(nat_pres.reserved) == b'\0' * 4, f'prelude result reserved {label}')
                expected_prelude_trace = ['frame_time'] * (1 if nat_pres.fade_clamped else 2)
                expected_prelude_trace += ['bounds_query'] if nat_pres.bounds_checked else []
                expected_prelude_trace += ['bounds_write'] if nat_pres.bounds_written else []
                require(orig['prelude_trace'] == expected_prelude_trace,
                        f'prelude trace {label}: {orig["prelude_trace"]} / {expected_prelude_trace}')
                require(nat_pres.bounds_checked == 1 and nat_pres.bounds_written == int(not gates[2]),
                        f'bounds gate {label}')
                require(nat_pres.idle_counted == int(not idle_animation and pre_before[0] >= 0),
                        f'idle gate {label}')
                state['countdown'], state['fade'] = pre_after[0], pre_after[1]
                stats['frames'] += 1
                stats['idle_counted'] += nat_pres.idle_counted
                stats['idle_held_by_4dc'] += int(idle_animation and pre_before[0] >= 0)
                stats['idle_negative'] += int(pre_before[0] < 0)
                stats['fade_clamped'] += nat_pres.fade_clamped
                stats['fade_stored'] += int(not nat_pres.fade_clamped)
                stats['fade_nan'] += int((pre_after[1] & 0x7fffffff) > 0x7f800000)
                stats['bounds_checked'] += nat_pres.bounds_checked
                stats['bounds_written'] += nat_pres.bounds_written
                stats['bounds_physics_skipped'] += int(not nat_pres.bounds_written)
                stats['bound_min_extended'] += int(nat_pres.bounds_written and pre_after[4] != pre_before[2])
                stats['bound_max_extended'] += int(nat_pres.bounds_written and pre_after[5] != pre_before[3])
                stats['key_latch_cleared'] += int(key_latch != 0)
                digest.update(json.dumps(['prelude', pre_before, frame_time, gates, pre_after,
                                          bytes(nat_pres).hex(), orig['prelude_trace']]).encode())

                trace = [name for field, name in TRACE_FIELDS if getattr(nat_res, field)]
                require(bytes(nat_res.reserved) == b'\0' * 3 and all(getattr(nat_res, f) in (0, 1)
                                                                     for f, _ in TRACE_FIELDS), f'result {label}')
                require(trace == orig['trace'], f'trace mismatch {label}: {trace} / {orig["trace"]}')
                raw = bytes(arm.uc.mem_read(A['RESULT'] - 4, 16))
                require(raw == b'\x5a' * 4 + bytes(nat_res) + b'\x5a' * 4, f'arm result {label}')
                ng = [nat_gates.pose_enabled, nat_gates.controls_accept, nat_gates.physics_active]
                graw = bytes(arm.uc.mem_read(A['GATES'] - 4, 12))
                require(ng == orig['gates'] and list(graw[4:7]) == orig['gates'] and graw[:4] == graw[8:] == b'\x5a' * 4
                        and graw[7] == 0, f'gates mismatch {label}: {ng} / {orig["gates"]}')
                require(nat_ctl['flipped'] == orig['flipped'] == arm_ctl['flipped'], f'flip mismatch {label}')

                loop = orig['loop']
                if nat_loop.raw != loop['loop_bytes']:
                    w = struct.unpack('<52I', loop['loop_bytes']); g = struct.unpack('<52I', nat_loop.raw)
                    diffs = [(i, hex(a), hex(b)) for i, (a, b) in enumerate(zip(w, g)) if a != b]
                    raise RuntimeError(f'native loop mismatch {label}: trace={trace} {diffs} events={loop["events"]}/{nat_events}')
                require(bytes(arm.uc.mem_read(A['LOOP'], 208)) == loop['loop_bytes'], f'arm loop mismatch {label}')
                nat_pose = b''.join(nat_nodes.raw[i * 64 + 8:i * 64 + 32] for i in range(anim_nodes))
                arm_raw = bytes(arm.uc.mem_read(A['NODES'], anim_nodes * 64))
                arm_pose = b''.join(arm_raw[i * 64 + 8:i * 64 + 32] for i in range(anim_nodes))
                require(nat_pose == loop['pose'] == arm_pose, f'pose mismatch {label}')
                require(nat_working.frame_count == loop['working_frames'] == arm.read32(A['WORKING'] + 4),
                        f'working frames {label}')
                ac, ec, kc = struct.unpack_from('<3I', loop['loop_bytes'], 160)
                for buf, addr, n, key in ((nat_bufs_arr[0], A['ACT_BUF'], ac, 'active'),
                                          (nat_bufs_arr[1], A['END_BUF'], ec, 'ending'),
                                          (nat_bufs_arr[2], A['ATK_BUF'], kc, 'attacking')):
                    arm_list = list(struct.unpack(f'<{n}I', arm.uc.mem_read(addr, n * 4))) if n else []
                    require(list(buf[:n]) == loop[key] == arm_list, f'{key} mismatch {label}')
                require(nat_events == loop['events'] == arm_events, f'events mismatch {label}')
                expected_execs = [i for ev in loop['events'] if ev[0] == 4 for i in ev[2]]
                require(loop['action_executions'] == expected_execs, f'4a49446c exec mismatch {label}')
                compare_controller(orig['controller'], label)
                require(orig['notifications'] == [], f'unexpected tick notification {label}')

                stats['blocks'] += 1
                stats['gate_closed_blocks'] += int(not gates[0])
                stats['pose_updates'] += nat_res.pose_updated
                stats['controller_ticks'] += nat_res.controller_ticked
                stats['accept_closed'] += int(nat_res.pose_updated and not nat_res.controller_ticked)
                stats['playing_checks'] += nat_res.playing_checked
                stats['physics_checks'] += nat_res.physics_checked
                stats['physics_frames'] += nat_res.physics_frame
                stats['physics_closed'] += int(nat_res.physics_checked and not nat_res.physics_frame)
                stats['gate_flips'] += int(orig['flipped'])
                stats['flips_seen_by_block'] += int(orig['flipped'] and gates[1:] != tuple(orig['gates'][1:]))
                if nat_res.controller_ticked:
                    stats['frame_resets'] += int(ft_before == 30)
                    stats['recent_resets'] += int(15 <= rt_before < 0x80000000)
                stats['pose_node_records'] += anim_nodes if nat_res.pose_updated else 0
                stats['attacking_edges'] += kc
                for ev in loop['events']:
                    events_total[ev[0]] += 1
                digest.update(json.dumps([trace, gates, flip, orig['gates'], orig['controller']]).encode())
                digest.update(loop['loop_bytes'] + loop['pose'])
                digest.update(json.dumps([loop['active'], loop['ending'], loop['attacking'], loop['events']]).encode())

                playing, pending, _, ended = struct.unpack_from('<4I', loop['loop_bytes'], 104)
                end_seen |= bool(ended)
                if looped:
                    continue
                if end_seen and not playing and not pending:
                    if post_left == 0:
                        break
                    post_left -= 1
            if not looped:
                require(end_seen and post_left == 0, f'scenario did not finish: s{s_idx}/{profile}')
                stats['moves_finished'] += 1
            stats['scenarios'] += 1

    # Portable-only rejections: NULL objects (embedded in the original) and
    # NULL scene nodes when the bounds would be scanned; no write on refusal.
    rejected = 0
    pre = Prelude(-1, 0, 0, 0, 0, 0, 0, 1, (U8 * 2)(0, 0))
    pre_raw = bytes(pre)
    res, pres = FramePose(), PreludeResult()
    node = C.create_string_buffer(64)
    open_gates = Gates(1, 1, 0, 0)
    for args_ in ((None, C.byref(open_gates), 0, C.addressof(node), 1, C.byref(nat_anim), 1, C.byref(ctrl),
                   C.byref(pres), C.byref(res)),
                  (C.byref(pre), None, 0, C.addressof(node), 1, C.byref(nat_anim), 1, C.byref(ctrl), C.byref(pres),
                   C.byref(res)),
                  (C.byref(pre), C.byref(open_gates), 0, None, 1, C.byref(nat_anim), 1, C.byref(ctrl), C.byref(pres),
                   C.byref(res)),
                  (C.byref(pre), C.byref(open_gates), 0, C.addressof(node), 1, None, 1, C.byref(ctrl), C.byref(pres),
                   C.byref(res)),
                  (C.byref(pre), C.byref(open_gates), 0, C.addressof(node), 1, C.byref(nat_anim), 1, None,
                   C.byref(pres), C.byref(res)),
                  (C.byref(pre), C.byref(open_gates), 0, C.addressof(node), 1, C.byref(nat_anim), 1, C.byref(ctrl),
                   None, C.byref(res)),
                  (C.byref(pre), C.byref(open_gates), 0, C.addressof(node), 1, C.byref(nat_anim), 1, C.byref(ctrl),
                   C.byref(pres), None)):
        C.memset(C.byref(res), 0x5a, 8)
        C.memset(C.byref(pres), 0x5a, 8)
        require(lib.sf2_model_frame_core(*args_) == 2, 'NULL core argument accepted')
        require(bytes(res) == bytes(pres) == b'\x5a' * 8 and bytes(pre) == pre_raw, 'rejected core call wrote')
        rejected += 1
    for args_ in ((None, 0, 0, C.addressof(node), 1, C.byref(pres)),
                  (C.byref(pre), 0, 0, None, 1, C.byref(pres)),
                  (C.byref(pre), 0, 0, C.addressof(node), 1, None)):
        C.memset(C.byref(pres), 0x5a, 8)
        require(lib.sf2_model_frame_prelude(*args_) == 2, 'NULL prelude argument accepted')
        require(bytes(pres) == b'\x5a' * 8 and bytes(pre) == pre_raw, 'rejected prelude call wrote')
        rejected += 1
    # Physics byte set: the node vector is never read, so NULL is accepted.
    C.memset(C.byref(pres), 0x5a, 8)
    require(lib.sf2_model_frame_prelude(C.byref(pre), 1, 0, None, 5, C.byref(pres)) == 0 and
            (pres.bounds_checked, pres.bounds_written, pre.key_latch, pre.idle_countdown) == (1, 0, 0, -1),
            'physics-gated NULL nodes')
    for pre_addr, gates_addr, nodes_addr in ((0, A['GATES'], A['NODES']), (A['PRELUDE'], A['GATES'], 0)):
        arm.uc.mem_write(A['PRELUDE'], pre_raw)
        arm.uc.mem_write(A['GATES'], b'\x00\x01\x00\x00')
        arm.uc.mem_write(A['PRES'], b'\x5a' * 8)
        arm.uc.mem_write(A['RESULT'], b'\x5a' * 8)
        require(arm.call(arm.symbols['sf2_model_frame_core'], pre_addr, gates_addr, 0, nodes_addr, 1, A['ANIM'], 1,
                         A['CTRL'], A['PRES'], A['RESULT']) == 2, 'arm NULL core argument accepted')
        require(bytes(arm.uc.mem_read(A['PRES'], 8)) == bytes(arm.uc.mem_read(A['RESULT'], 8)) == b'\x5a' * 8
                and bytes(arm.uc.mem_read(A['PRELUDE'], 28)) == pre_raw, 'arm rejected core call wrote')
        rejected += 1

    boundaries = {name: hex(address) for name, address in POSE_BOUNDARIES.items()}
    boundaries.update({name: hex(address) for name, address in CONTROLLER_BOUNDARIES.items()
                       if name not in ('tick',)})
    boundaries['controller_tick'] = hex(CONTROLLER_BOUNDARIES['tick'])
    boundaries.update({name: hex(address) for name, address in PRELUDE_BOUNDARIES.items()})
    boundaries['idle_start_stop'] = hex(IDLE_START)
    hits = dict(oracle.pose_hits)
    hits.update({k: v for k, v in oracle.frame_hits.items()
                 if k not in ('tick', 'block_terminal', 'model_frame_block')})
    hits['controller_tick'] = oracle.frame_hits['tick']
    hits.update({k: v for k, v in oracle.prelude_hits.items() if k != 'core_terminal'})
    require(set(hits) == set(boundaries), f'boundary inventory mismatch {set(hits) ^ set(boundaries)}')
    missing = [k for k, v in hits.items() if v == 0]
    require(not missing, f'ARM boundaries never hit: {missing}')
    require(oracle.prelude_hits['core_terminal'] == stats['frames'] == stats['blocks']
            == oracle.prelude_hits['pose_block'], 'core run count mismatch')
    require(oracle.prelude_hits['frame_prelude'] == stats['frames'] + stats['idle_start_refusals']
            == oracle.prelude_hits['core_terminal'] + oracle.prelude_hits['idle_start_stop'], 'entry count mismatch')
    for key in ('gate_closed_blocks', 'controller_ticks', 'accept_closed', 'physics_frames', 'physics_closed',
                'gate_flips', 'flips_seen_by_block', 'frame_resets', 'recent_resets', 'controller_release',
                'idle_start_refusals', 'idle_counted', 'idle_held_by_4dc', 'idle_negative', 'fade_clamped',
                'fade_stored', 'fade_nan', 'bounds_written', 'bounds_physics_skipped', 'bound_min_extended',
                'bound_max_extended', 'limits_on_node_x'):
        require(stats[key] > 0, f'coverage missing: {key}')
    require(moves_sha == sha256(moves_path.read_bytes()), 'moves.xml changed')

    test_bin = temp_path('test-model-frame-prelude' + suffix)
    subprocess.run(flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g'] +
                   list(map(str, sources)) + [str(ROOT / 'engine/tests/test_model_frame_prelude.c'), '-lm', '-o',
                                              str(test_bin)], check=True)
    subprocess.run([str(test_bin)], check=True)

    arm_hash = sha256(arm_path.read_bytes())
    report = dict(
        status='pass', hard_float=bool(args.hard_float), arm_float_abi='hardfp' if args.hard_float else 'softfp',
        arm_elf_sha256=arm_hash, armv6k_elf_sha256=arm_hash,
        internal_range=dict(member='0x4a49b21c', entry=hex(PRELUDE_ENTRY), terminal=hex(TERMINAL),
                            refused_stop=hex(IDLE_START),
                            ranges=[[hex(lo), hex(hi)] for lo, hi in CORE_RANGES], live_in='r4=ModelObject'),
        **stats, gate_profiles=list(GATE_PROFILES), portable_rejections=rejected,
        events_compared={str(k): v for k, v in events_total.items()},
        arm_boundaries_verified=len(boundaries), original_arm_boundaries=boundaries,
        original_arm_hit_counts=hits,
        portable_arm32_layouts=dict(prelude=28, prelude_result=8, gates=4, animation=44, pose_result=8,
                                    pose_loop=208, controller=5512),
        original_functions_stubbed=False, result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed', source_files_unchanged=True,
        implementation_sha256={p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in [
            ROOT / 'engine/include/sf2/model_frame.h', ROOT / 'engine/src/model_frame.c',
            ROOT / 'engine/tests/test_model_frame_prelude.c', ROOT / 'tools/sf2_model_frame_oracle.py',
            ROOT / 'tools/sf2_model_frame_prelude_oracle.py', ROOT / 'tools/verify-model-frame-prelude.py']},
        limitations=[
            'Only 0x4a49b284..0x4a49b308 of 0x4a49b21c runs; the +0x218 transition (0x4a4950d4) / 0x4a494c18 '
            '(virtual 0x4a4940bc -> ModelAnimation::play 0x4a4511a4) and the physics/visual/channel-4/0x4a4955b8 '
            'tail are not ported',
            '0x4a49aff0 (idle animation start) is not ported: +0x4dc == 0 with +0x65c == 0 is refused by C with '
            'SF2_ANIM_UNSUPPORTED before any write; the genuine code is probed to its entry (it has cleared +0x6f8)',
            'The 0x4a6b1db0 static is marked constructed (guard 0x4a90cddc) and its word +4 holds the frame time; '
            'the ModelObject embedded scene node vector (+0x414/+0x418) aliases the genuine pose-loop ModelScene',
            'ModelObject is a fixture region: +0x1f4 settings own +0x108/+0x8f, the visual object owns +0x24 and '
            '+0x10/+0x14; ModelAnimation +0x630 is the verified pose-loop fixture (Rotation == 0, Action vtable+8 '
            'observed, not executed) and the controller +0x4fc is genuinely constructed with an empty Subject',
            'C rejects NULL prelude/gates/results, NULL scene nodes when scanned and, with the pose gate open, NULL '
            'animation/loop/controller before any mutation; the original has embedded objects and no such path',
            'Frame-time and fade operands avoid infinity-minus-infinity (host default-NaN sign differs); quiet-NaN '
            'fade and NaN limits are covered',
        ])
    report_path = output / (args.report_name or f'model-frame-prelude{suffix}-validation.json')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f"PASS: {stats['scenarios']} scenarios, {stats['frames']} frames, {stats['idle_start_refusals']} "
          f"idle-start refusals, {stats['idle_counted']} countdowns, {stats['fade_clamped']} clamps, "
          f"{stats['bounds_written']} bounds, {stats['pose_updates']} f800, {stats['controller_ticks']} ticks, "
          f"{stats['physics_frames']} f1cc, events={events_total}, digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == '__main__':
    main()
