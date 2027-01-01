#!/usr/bin/env python3
"""Differential verification of full pose loop (0x4a44f800 / 0x4a44f1cc)
against genuine SF2 1.9.38 ARM on real Shadow/Kenji models and real Moves."""

import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP,
)

from sf2_recovery import ROOT, INPUT, ANIMATIONS, Arm11Reader, sha256, temp_path
from sf2_model_assets import compile_model_scene
from sf2_interval_assets import definitions as interval_definitions
from sf2_attack_assets import attack_definition, compile_attacks as build_attacks_image
from sf2_action_assets import action_base
from sf2_pose_loop_oracle import OriginalPoseLoopOracle, POSE_BOUNDARIES


class Working(C.Structure):
    _fields_ = [
        ("points", C.c_void_p),
        ("frame_count", C.c_uint32),
        ("node_count", C.c_uint32),
        ("source_first", C.c_uint32),
        ("source_last", C.c_uint32),
    ]


class AnimWall(C.Structure):
    _fields_ = [
        ("facing", C.c_int32),
        ("margin_at_d0", C.c_int32),
        ("margin_at_d4", C.c_int32),
        ("no_wall_repulsion", C.c_uint32),
        ("inherit_parent", C.c_uint32),
        ("wall_at_e0", C.c_float),
        ("wall_at_e4", C.c_float),
        ("parent_shift", C.c_float),
        ("shift", C.c_float),
    ]


class PoseBeginConfig(C.Structure):
    _fields_ = [
        ("mid_frames", C.c_uint32),
        ("looped", C.c_uint32),
        ("physics", C.c_uint32),
        ("mode", C.c_uint32),
        ("mirrored", C.c_uint32),
        ("wall", AnimWall),
        ("suppressed_types", C.c_void_p),
        ("suppressed_count", C.c_uint32),
    ]


class PoseMove(C.Structure):
    _fields_ = [
        ("first_frame", C.c_uint32),
        ("last_frame", C.c_uint32),
        ("intervals", C.c_void_p),
        ("interval_count", C.c_uint32),
        ("attacks", C.c_void_p),
        ("interval_attack_index", C.c_void_p),
        ("actions", C.c_void_p),
        ("action_count", C.c_uint32),
    ]


class PoseModelView(C.Structure):
    _fields_ = [
        ("runtime", C.c_void_p),
        ("wall_pivot", C.c_uint32),
    ]


class PoseBuffers(C.Structure):
    _fields_ = [
        ("active_intervals", C.c_void_p),
        ("active_capacity", C.c_size_t),
        ("ending_intervals", C.c_void_p),
        ("ending_capacity", C.c_size_t),
        ("attacking_edges", C.c_void_p),
        ("attacking_capacity", C.c_size_t),
        ("action_scratch", C.c_void_p),
        ("action_capacity", C.c_size_t),
    ]


EVENT_FN = C.CFUNCTYPE(
    None, C.c_void_p, C.c_void_p, C.c_uint32, C.c_uint32, C.c_void_p, C.c_uint32
)


class PoseObserver(C.Structure):
    _fields_ = [
        ("context", C.c_void_p),
        ("on_event", EVENT_FN),
    ]


def require(cond, msg):
    if not cond:
        raise RuntimeError(msg)


def load_move_xml(moves_root, move_name):
    for m in moves_root.iter("Move"):
        if m.attrib.get("Name") == move_name:
            iv_block = m.find("Intervals")
            iv_elems = list(iv_block) if iv_block is not None else []
            iv_rows = interval_definitions(iv_block) if iv_block is not None else []
            act_block = m.find("Actions")
            act_elems = list(act_block) if act_block is not None else []
            act_rows = [action_base(c) for c in act_elems]
            attacks = []
            iv_to_attack = []
            for elem, row in zip(iv_elems, iv_rows):
                if row["type"] == 4:
                    iv_to_attack.append(len(attacks))
                    attacks.append(attack_definition(elem, move_name))
                else:
                    iv_to_attack.append(0xffffffff)
            anim_file = m.attrib["FileName"]
            anim_bytes = (ANIMATIONS / anim_file).read_bytes()
            total_frames = struct.unpack_from("<I", anim_bytes, 0)[0]
            first = int(m.get("FirstFrame", "0"))
            end = int(m.get("EndFrame", "0")) or (total_frames - 1)
            mid = int(m.get("MidFrames", "2"))
            return {
                "name": move_name,
                "anim_file": anim_file,
                "anim_bytes": anim_bytes,
                "first": first,
                "last": min(end, total_frames - 1),
                "move_last": end & 0xff,
                "mid": mid,
                "iv_elems": iv_elems,
                "iv_rows": iv_rows,
                "attacks": attacks,
                "iv_to_attack": iv_to_attack,
                "act_elems": act_elems,
                "act_rows": act_rows,
            }
    raise RuntimeError(f"Move not found: {move_name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hard-float", action="store_true")
    parser.add_argument("--arm-elf", type=lambda p: ROOT / p)
    parser.add_argument("--report-name")
    args = parser.parse_args()

    output = ROOT / "build/recovery"
    output.mkdir(parents=True, exist_ok=True)
    flags = [
        os.environ.get("CC", "clang"), "-std=c11", "-O2",
        "-Wall", "-Wextra", "-Werror", "-Wconversion",
        "-ffp-contract=off", "-fno-fast-math",
        "-I", str(ROOT / "engine/include"),
    ]
    sources = sorted((ROOT / "engine/src").glob("*.c"))
    lib_path = temp_path("libsf2-pose-loop-native.so")
    subprocess.run(flags + ["-shared", "-fPIC"] + list(map(str, sources)) + ["-lm", "-o", str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))

    # Bind native C signatures
    lib.sf2_model_scene_open.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t]
    lib.sf2_model_scene_build.argtypes = [
        C.c_void_p, C.c_void_p,
        C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t,
        C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t,
        C.c_void_p, C.c_size_t, C.c_void_p,
    ]
    lib.sf2_attacks_open.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t]
    lib.sf2_pose_loop_begin.argtypes = [C.c_void_p, C.POINTER(Working), C.POINTER(PoseBeginConfig)]
    lib.sf2_pose_loop_update.argtypes = [
        C.c_void_p, C.POINTER(Working), C.c_void_p, C.c_uint32,
        C.c_void_p, C.c_size_t, C.c_uint32, C.c_uint32,
        C.POINTER(PoseMove), C.POINTER(PoseModelView), C.POINTER(PoseBuffers), C.POINTER(PoseObserver),
    ]
    lib.sf2_pose_loop_update_physics_frame.argtypes = [
        C.c_void_p, C.POINTER(PoseMove), C.POINTER(PoseModelView),
        C.POINTER(PoseBuffers), C.POINTER(PoseObserver),
    ]

    arm_path = args.arm_elf or output / (
        "armv6k/sf2-engine-hardfp.elf" if args.hard_float else "armv6k/sf2-animation-armv6k.elf"
    )
    arm = Arm11Reader(arm_path)

    # ARM11 scratch addresses (all inside 0x10002000..0x10700000)
    ARM_STUB_OBS = 0x10002800
    ARM_SFM_BUF = 0x10100000
    ARM_SFA_BUF = 0x10180000
    ARM_WORK_PTS = 0x10200000
    ARM_CURVES = 0x10300000
    ARM_NODES = 0x10400000
    ARM_EDGES = 0x10440000
    ARM_CAPS = 0x10460000
    ARM_TRIS = 0x10470000
    ARM_PAIRS = 0x10480000
    ARM_MODEL_ASSET = 0x10003000
    ARM_MODEL_RT = 0x10003100
    ARM_ATTACKS_ASSET = 0x10003300
    ARM_WORKING = 0x10003400
    ARM_LOOP = 0x10003500
    ARM_CFG = 0x10003700
    ARM_MOVE = 0x10003800
    ARM_MVIEW = 0x10003900
    ARM_BUFS = 0x10003a00
    ARM_OBS = 0x10003b00
    ARM_IVS = 0x10004000
    ARM_IV_ATK = 0x10004800
    ARM_ACTS = 0x10005000
    ARM_SUPP = 0x10005800
    ARM_ACT_BUF = 0x10006000
    ARM_END_BUF = 0x10006400
    ARM_ATK_BUF = 0x10006800
    ARM_SCRATCH = 0x10006c00

    arm.uc.mem_write(ARM_STUB_OBS, b"\x1e\xff\x2f\xe1" * 4)
    arm_events = []
    arm_rearm = [0]

    def on_arm_obs(uc, address, size, ctx):
        loop_ptr = uc.reg_read(UC_ARM_REG_R1)
        ch = uc.reg_read(UC_ARM_REG_R2)
        payload = uc.reg_read(UC_ARM_REG_R3)
        sp = uc.reg_read(UC_ARM_REG_SP)
        acts_ptr, act_cnt = struct.unpack("<2I", uc.mem_read(sp, 8))
        acts = tuple(struct.unpack(f"<{act_cnt}I", uc.mem_read(acts_ptr, act_cnt * 4))) if act_cnt else ()
        playing, pending, changed = struct.unpack("<3I", uc.mem_read(loop_ptr + 104, 12))
        arm_events.append((ch, payload, acts, playing, pending, changed))
        if ch == 4 and arm_rearm[0] > 0:
            arm_rearm[0] -= 1
            uc.mem_write(loop_ptr + 112, struct.pack("<I", 1))

    arm.uc.hook_add(UC_HOOK_CODE, on_arm_obs, begin=ARM_STUB_OBS, end=ARM_STUB_OBS)

    moves_path = INPUT / "unpacked/files/assets/animations/moves.xml"
    moves_sha = sha256(moves_path.read_bytes())
    moves_root = ET.parse(moves_path).getroot()

    move_cache = {
        name: load_move_xml(moves_root, name)
        for name in ("UpperCut", "FrontKick", "LowKick", "StanceIdle")
    }

    oracle = OriginalPoseLoopOracle()
    digest = hashlib.sha256()

    scenarios = [
        # (fighter, move, mode, looped, physics, mirrored, wall_cfg, suppressed, rearm, factors, do_f1cc)
        ("shadow", "UpperCut", 0, 0, 0, 0,
         {"facing": 1, "margin_at_d0": 30, "margin_at_d4": 40, "no_wall_repulsion": 1, "inherit_parent": 0,
          "wall_at_e0": -400.0, "wall_at_e4": 400.0, "parent_shift": 0.0},
         (), 1, (1, 1, 2, 1, 3, 1), True),
        ("shadow", "UpperCut", 1, 0, 0, 1,
         {"facing": -1, "margin_at_d0": 50, "margin_at_d4": 60, "no_wall_repulsion": 0, "inherit_parent": 0,
          "wall_at_e0": -80.0, "wall_at_e4": 80.0, "parent_shift": 0.0},
         (), 0, (1, 2, 2, 1), False),
        ("kenji", "FrontKick", 0, 0, 0, 0,
         {"facing": 1, "margin_at_d0": 25, "margin_at_d4": 35, "no_wall_repulsion": 0, "inherit_parent": 0,
          "wall_at_e0": -60.0, "wall_at_e4": 60.0, "parent_shift": 0.0},
         (1, 2), 1, (1, 1, 2, 4, 2, 1), True),
        ("kenji", "FrontKick", 0, 0, 1, 1,
         {"facing": -1, "margin_at_d0": 20, "margin_at_d4": 20, "no_wall_repulsion": 0, "inherit_parent": 1,
          "wall_at_e0": -300.0, "wall_at_e4": 300.0, "parent_shift": 12.5},
         (4,), 0, (1, 2, 1), True),
        ("shadow", "LowKick", 0, 0, 0, 1,
         {"facing": -1, "margin_at_d0": 30, "margin_at_d4": 30, "no_wall_repulsion": 1, "inherit_parent": 0,
          "wall_at_e0": -400.0, "wall_at_e4": 400.0, "parent_shift": 0.0},
         (), 2, (2, 1, 3, 1), False),
        ("shadow", "StanceIdle", 0, 1, 0, 0,
         {"facing": 1, "margin_at_d0": 30, "margin_at_d4": 30, "no_wall_repulsion": 1, "inherit_parent": 0,
          "wall_at_e0": -400.0, "wall_at_e4": 400.0, "parent_shift": 0.0},
         (), 0, (1, 2, 1, 1), False),
    ]

    # Compile fighters once
    models_dir = INPUT / "unpacked/files/assets/models"
    fighter_sfm = {}
    for fname, xml_names in (
        ("shadow", ["skeleton.xml", "body.xml", "head.xml"]),
        ("kenji", ["skeleton.xml", "body_kenji.xml", "head_kenji.xml"]),
    ):
        sfm_bytes = compile_model_scene([models_dir / fn for fn in xml_names])
        nc, ec, lc, cc, tc, skel = struct.unpack_from("<6I", sfm_bytes, 8)
        meta = {
            "node_count": nc,
            "edge_count": ec,
            "link_count": lc,
            "capsule_count": cc,
            "triangle_count": tc,
            "skeleton_node_count": skel,
        }
        fighter_sfm[fname] = (xml_names, sfm_bytes, meta)

    total_ticks = 0
    total_f1cc = 0
    total_events = {1: 0, 2: 0, 3: 0, 4: 0}
    total_attack_edges = 0
    total_node_checks = 0
    velocity = struct.pack("<6f", 0.25, -0.125, 0.0625, 0.015625, -0.0078125, 0.00390625)

    for s_idx, (fighter_name, move_name, mode, looped, physics, mirrored,
                wall_cfg, suppressed, rearm_total, factors, do_f1cc) in enumerate(scenarios):
        xml_files, sfm_bytes, sfm_meta = fighter_sfm[fighter_name]
        mv = move_cache[move_name]

        # 1. Load fighter in Original ARM oracle
        n_count, skel_count, e_count, primary_idx = oracle.load_fighter_scene(xml_files)
        require(n_count == sfm_meta["node_count"] and e_count == sfm_meta["edge_count"],
                f"model count mismatch {fighter_name}")

        # 2. Load fighter in Native C
        nat_sfm = C.create_string_buffer(sfm_bytes, len(sfm_bytes))
        nat_asset = C.create_string_buffer(128)
        nat_rt = C.create_string_buffer(256)
        require(lib.sf2_model_scene_open(nat_asset, nat_sfm, len(sfm_bytes)) == 0, "nat model open")
        nat_nodes = C.create_string_buffer(sfm_meta["node_count"] * 64)
        nat_edges = C.create_string_buffer(sfm_meta["edge_count"] * 64)
        nat_caps = C.create_string_buffer(max(1, sfm_meta["capsule_count"]) * 32)
        nat_tris = C.create_string_buffer(max(1, sfm_meta["triangle_count"]) * 20)
        nat_pairs = C.create_string_buffer(sfm_meta["node_count"] * 8)
        require(lib.sf2_model_scene_build(
            nat_asset, nat_rt,
            nat_nodes, sfm_meta["node_count"],
            nat_edges, sfm_meta["edge_count"],
            nat_caps, max(1, sfm_meta["capsule_count"]),
            nat_tris, max(1, sfm_meta["triangle_count"]),
            nat_pairs, sfm_meta["node_count"],
            None,
        ) == 0, "nat model build")

        # 3. Load fighter in ARM11 C
        arm.uc.mem_write(ARM_SFM_BUF, sfm_bytes)
        require(arm.call(arm.symbols["sf2_model_scene_open"], ARM_MODEL_ASSET, ARM_SFM_BUF, len(sfm_bytes)) == 0,
                "arm model open")
        require(arm.call(
            arm.symbols["sf2_model_scene_build"],
            ARM_MODEL_ASSET, ARM_MODEL_RT,
            ARM_NODES, sfm_meta["node_count"],
            ARM_EDGES, sfm_meta["edge_count"],
            ARM_CAPS, max(1, sfm_meta["capsule_count"]),
            ARM_TRIS, max(1, sfm_meta["triangle_count"]),
            ARM_PAIRS, sfm_meta["node_count"],
            0,
        ) == 0, "arm model build")

        # 4. Build SFA1 attacks image for this move (if any Attack intervals)
        has_attacks = len(mv["attacks"]) > 0
        nat_attacks_obj = None
        if has_attacks:
            sfa_bytes = build_attacks_image(mv["attacks"])
            nat_sfa_buf = C.create_string_buffer(sfa_bytes, len(sfa_bytes))
            nat_attacks_obj = C.create_string_buffer(64)
            require(lib.sf2_attacks_open(nat_attacks_obj, nat_sfa_buf, len(sfa_bytes)) == 0, "nat sfa open")
            arm.uc.mem_write(ARM_SFA_BUF, sfa_bytes)
            require(arm.call(arm.symbols["sf2_attacks_open"], ARM_ATTACKS_ASSET, ARM_SFA_BUF, len(sfa_bytes)) == 0,
                    "arm sfa open")

        # 5. Begin pose loop in Original ARM oracle
        first = mv["first"]
        last = min(first + 18, mv["last"]) if looped else mv["last"]
        seeded_working, frame2, anim_nodes = oracle.begin_pose_loop(
            mv["anim_bytes"], first, last, mv["mid"],
            looped, physics, mode, mirrored, wall_cfg,
            mv["iv_elems"], mv["act_elems"], suppressed=suppressed,
            move_first_frame=mv["first"], move_last_frame=mv["move_last"],
            velocity_accel=velocity,
        )
        w_frames = last - first + 3

        # Sync frame2 pose to native & ARM11 nodes
        for i in range(anim_nodes):
            pt = frame2[i * 12:(i + 1) * 12]
            C.memmove(C.addressof(nat_nodes) + i * 64 + 8, pt, 12)
            C.memmove(C.addressof(nat_nodes) + i * 64 + 20, pt, 12)
            arm.uc.mem_write(ARM_NODES + i * 64 + 8, pt + pt)

        # Native C setup
        nat_work_pts = C.create_string_buffer(seeded_working, len(seeded_working))
        nat_working = Working(C.addressof(nat_work_pts), w_frames, anim_nodes, first, last)
        nat_supp = (C.c_uint32 * max(1, len(suppressed)))(*suppressed) if suppressed else None
        nat_wall = AnimWall(
            wall_cfg["facing"], wall_cfg["margin_at_d0"], wall_cfg["margin_at_d4"],
            wall_cfg["no_wall_repulsion"], wall_cfg["inherit_parent"],
            wall_cfg["wall_at_e0"], wall_cfg["wall_at_e4"], wall_cfg["parent_shift"], 0.0,
        )
        nat_cfg = PoseBeginConfig(
            mv["mid"], looped, physics, mode, mirrored, nat_wall,
            C.addressof(nat_supp) if nat_supp is not None else 0, len(suppressed),
        )
        nat_loop = C.create_string_buffer(208)
        require(lib.sf2_pose_loop_begin(nat_loop, C.byref(nat_working), C.byref(nat_cfg)) == 0, "nat begin")
        C.memmove(C.addressof(nat_loop) + 12, velocity, 24)

        iv_bytes = b"".join(struct.pack("<2i2I", r["start"], r["end"], r["type"], r["id"]) for r in mv["iv_rows"])
        nat_ivs = C.create_string_buffer(iv_bytes, max(1, len(iv_bytes)))
        nat_iv_atk = (C.c_uint32 * max(1, len(mv["iv_to_attack"])))(*mv["iv_to_attack"]) if mv["iv_to_attack"] else None
        act_bytes = b"".join(struct.pack("<3I", r["player"], r["kind"], r["value"]) for r in mv["act_rows"])
        nat_acts = C.create_string_buffer(act_bytes, max(1, len(act_bytes)))

        nat_move = PoseMove(
            mv["first"], mv["move_last"],
            C.addressof(nat_ivs) if mv["iv_rows"] else 0, len(mv["iv_rows"]),
            C.addressof(nat_attacks_obj) if has_attacks else 0,
            C.addressof(nat_iv_atk) if (has_attacks and nat_iv_atk is not None) else 0,
            C.addressof(nat_acts) if mv["act_rows"] else 0, len(mv["act_rows"]),
        )
        nat_mview = PoseModelView(C.addressof(nat_rt), 0xffffffff)
        buf_cap = 64
        nat_act_buf = (C.c_uint32 * buf_cap)()
        nat_end_buf = (C.c_uint32 * buf_cap)()
        nat_atk_buf = (C.c_uint32 * buf_cap)()
        nat_scratch = (C.c_uint32 * buf_cap)()
        nat_bufs = PoseBuffers(
            C.addressof(nat_act_buf), buf_cap,
            C.addressof(nat_end_buf), buf_cap,
            C.addressof(nat_atk_buf), buf_cap,
            C.addressof(nat_scratch), buf_cap,
        )
        nat_events = []
        nat_rearm = [0]

        @EVENT_FN
        def on_nat_obs(ctx, lp, ch, payload, acts_ptr, act_cnt):
            acts = tuple(C.cast(acts_ptr, C.POINTER(C.c_uint32))[i] for i in range(act_cnt)) if act_cnt else ()
            playing, pending, changed = struct.unpack("<3I", C.string_at(lp + 104, 12))
            nat_events.append((ch, payload, acts, playing, pending, changed))
            if ch == 4 and nat_rearm[0] > 0:
                nat_rearm[0] -= 1
                C.memmove(lp + 112, struct.pack("<I", 1), 4)

        nat_obs = PoseObserver(0, on_nat_obs)

        max_factor = max(factors)
        curve_cap = anim_nodes * (mv["mid"] + 1) * max_factor
        nat_curves = C.create_string_buffer(curve_cap * 12)

        # ARM11 C setup
        arm.uc.mem_write(ARM_WORK_PTS, seeded_working)
        arm.uc.mem_write(ARM_WORKING, struct.pack("<5I", ARM_WORK_PTS, w_frames, anim_nodes, first, last))
        if suppressed:
            arm.uc.mem_write(ARM_SUPP, struct.pack(f"<{len(suppressed)}I", *suppressed))
        arm_cfg_bytes = struct.pack(
            "<5I3i2I4f2I",
            mv["mid"], looped, physics, mode, mirrored,
            wall_cfg["facing"], wall_cfg["margin_at_d0"], wall_cfg["margin_at_d4"],
            wall_cfg["no_wall_repulsion"], wall_cfg["inherit_parent"],
            wall_cfg["wall_at_e0"], wall_cfg["wall_at_e4"], wall_cfg["parent_shift"], 0.0,
            ARM_SUPP if suppressed else 0, len(suppressed),
        )
        arm.uc.mem_write(ARM_CFG, arm_cfg_bytes)
        require(arm.call(arm.symbols["sf2_pose_loop_begin"], ARM_LOOP, ARM_WORKING, ARM_CFG) == 0, "arm begin")
        arm.uc.mem_write(ARM_LOOP + 12, velocity)
        if iv_bytes:
            arm.uc.mem_write(ARM_IVS, iv_bytes)
        if mv["iv_to_attack"]:
            arm.uc.mem_write(ARM_IV_ATK, struct.pack(f"<{len(mv['iv_to_attack'])}I", *mv["iv_to_attack"]))
        if act_bytes:
            arm.uc.mem_write(ARM_ACTS, act_bytes)
        arm.uc.mem_write(ARM_MOVE, struct.pack(
            "<8I",
            mv["first"], mv["move_last"],
            ARM_IVS if mv["iv_rows"] else 0, len(mv["iv_rows"]),
            ARM_ATTACKS_ASSET if has_attacks else 0,
            ARM_IV_ATK if (has_attacks and mv["iv_to_attack"]) else 0,
            ARM_ACTS if mv["act_rows"] else 0, len(mv["act_rows"]),
        ))
        arm.uc.mem_write(ARM_MVIEW, struct.pack("<2I", ARM_MODEL_RT, 0xffffffff))
        arm.uc.mem_write(ARM_BUFS, struct.pack(
            "<8I",
            ARM_ACT_BUF, buf_cap,
            ARM_END_BUF, buf_cap,
            ARM_ATK_BUF, buf_cap,
            ARM_SCRATCH, buf_cap,
        ))
        arm.uc.mem_write(ARM_OBS, struct.pack("<2I", 0, ARM_STUB_OBS))

        # Step through full move (or 80 ticks for looped)
        max_ticks = 80 if looped else 600
        rearm_left = rearm_total
        end_seen = False

        for tick in range(max_ticks):
            factor = factors[tick % len(factors)]
            tick_rearm = 1 if rearm_left > 0 else 0

            orig = oracle.step_pose_loop(factor, wall_cfg, suppressed, rearm_count=tick_rearm)
            if tick_rearm and any(e[0] == 4 for e in orig["events"]):
                rearm_left -= 1

            nat_events.clear()
            nat_rearm[0] = tick_rearm
            require(lib.sf2_pose_loop_update(
                nat_loop, C.byref(nat_working), nat_nodes, sfm_meta["node_count"],
                nat_curves, curve_cap, factor, 0,
                C.byref(nat_move), C.byref(nat_mview), C.byref(nat_bufs), C.byref(nat_obs),
            ) == 0, f"nat update s{s_idx}/t{tick}")

            arm_events.clear()
            arm_rearm[0] = tick_rearm
            require(arm.call(
                arm.symbols["sf2_pose_loop_update"],
                ARM_LOOP, ARM_WORKING, ARM_NODES, sfm_meta["node_count"],
                ARM_CURVES, curve_cap, factor, 0,
                ARM_MOVE, ARM_MVIEW, ARM_BUFS, ARM_OBS,
            ) == 0, f"arm update s{s_idx}/t{tick}")

            label = f"{fighter_name}/{move_name}/s{s_idx}/t{tick}"

            # Compare 208-byte Sf2PoseLoop bit-for-bit
            if nat_loop.raw != orig["loop_bytes"]:
                w = struct.unpack("<52I", orig["loop_bytes"])
                g = struct.unpack("<52I", nat_loop.raw)
                diffs = [(i, hex(a), hex(b)) for i, (a, b) in enumerate(zip(w, g)) if a != b]
                raise RuntimeError(f"native loop mismatch {label}: {diffs}")
            arm_loop_bytes = bytes(arm.uc.mem_read(ARM_LOOP, 208))
            require(arm_loop_bytes == orig["loop_bytes"], f"arm loop mismatch {label}")

            # Compare pose bytes (0 ULP)
            nat_pose = b"".join(nat_nodes.raw[i * 64 + 8:i * 64 + 32] for i in range(anim_nodes))
            require(nat_pose == orig["pose"], f"native pose mismatch {label}")
            arm_nodes_raw = bytes(arm.uc.mem_read(ARM_NODES, anim_nodes * 64))
            arm_pose = b"".join(arm_nodes_raw[i * 64 + 8:i * 64 + 32] for i in range(anim_nodes))
            require(arm_pose == orig["pose"], f"arm pose mismatch {label}")

            # Compare working frame_count
            require(nat_working.frame_count == orig["working_frames"], f"nat working_frames {label}")
            require(arm.read32(ARM_WORKING + 4) == orig["working_frames"], f"arm working_frames {label}")

            # Compare live vectors (active, ending, attacking edges)
            ac, ec, kc = struct.unpack_from("<3I", orig["loop_bytes"], 160)
            require(list(nat_act_buf[:ac]) == orig["active"], f"nat active {label}")
            require(list(nat_end_buf[:ec]) == orig["ending"], f"nat ending {label}")
            require(list(nat_atk_buf[:kc]) == orig["attacking"], f"nat attacking {label}")
            arm_act = list(struct.unpack(f"<{ac}I", arm.uc.mem_read(ARM_ACT_BUF, ac * 4))) if ac else []
            arm_end = list(struct.unpack(f"<{ec}I", arm.uc.mem_read(ARM_END_BUF, ec * 4))) if ec else []
            arm_atk = list(struct.unpack(f"<{kc}I", arm.uc.mem_read(ARM_ATK_BUF, kc * 4))) if kc else []
            require(arm_act == orig["active"], f"arm active {label}")
            require(arm_end == orig["ending"], f"arm ending {label}")
            require(arm_atk == orig["attacking"], f"arm attacking {label}")

            # Compare exact synchronous observer event stream (channels 1..4 + live flags)
            require(nat_events == orig["events"], f"nat events {label}: {nat_events} != {orig['events']}")
            require(arm_events == orig["events"], f"arm events {label}: {arm_events} != {orig['events']}")

            # Verify 0x4a49446c executed every dispatched channel-4 Action in exact order
            expected_execs = []
            for ev in orig["events"]:
                if ev[0] == 4:
                    expected_execs.extend(ev[2])
            require(orig["action_executions"] == expected_execs, f"4a49446c exec mismatch {label}")

            # Accumulate digest
            digest.update(orig["loop_bytes"])
            digest.update(orig["pose"])
            digest.update(struct.pack(f"<{ac}I", *orig["active"]) if ac else b"")
            digest.update(struct.pack(f"<{ec}I", *orig["ending"]) if ec else b"")
            digest.update(struct.pack(f"<{kc}I", *orig["attacking"]) if kc else b"")
            digest.update(json.dumps(orig["events"]).encode())

            total_ticks += 1
            total_node_checks += anim_nodes
            total_attack_edges += kc
            for ev in orig["events"]:
                total_events[ev[0]] += 1

            playing, pending, _, ended = struct.unpack_from("<4I", orig["loop_bytes"], 104)
            if ended:
                end_seen = True
            if end_seen and not playing and not pending:
                break

        if not looped:
            require(end_seen, f"scenario did not finish: {fighter_name}/{move_name}")

        # Exercise FUN_4a44f1cc (physics-mode frame advance) after pose loop ends
        if do_f1cc:
            for pf_step in range(8):
                orig = oracle.step_physics_frame(wall_cfg, suppressed, rearm_count=0)
                nat_events.clear()
                nat_rearm[0] = 0
                require(lib.sf2_pose_loop_update_physics_frame(
                    nat_loop, C.byref(nat_move), C.byref(nat_mview), C.byref(nat_bufs), C.byref(nat_obs),
                ) == 0, f"nat f1cc s{s_idx}/p{pf_step}")
                arm_events.clear()
                arm_rearm[0] = 0
                require(arm.call(
                    arm.symbols["sf2_pose_loop_update_physics_frame"],
                    ARM_LOOP, ARM_MOVE, ARM_MVIEW, ARM_BUFS, ARM_OBS,
                ) == 0, f"arm f1cc s{s_idx}/p{pf_step}")
                require(nat_loop.raw == orig["loop_bytes"], f"nat f1cc loop s{s_idx}/p{pf_step}")
                require(bytes(arm.uc.mem_read(ARM_LOOP, 208)) == orig["loop_bytes"], f"arm f1cc loop s{s_idx}/p{pf_step}")
                require(nat_events == orig["events"], f"nat f1cc events s{s_idx}/p{pf_step}")
                require(arm_events == orig["events"], f"arm f1cc events s{s_idx}/p{pf_step}")
                digest.update(orig["loop_bytes"])
                digest.update(json.dumps(orig["events"]).encode())
                total_f1cc += 1
                for ev in orig["events"]:
                    total_events[ev[0]] += 1

    # Verify every single original ARM boundary was actually executed!
    missing_hits = [k for k, v in oracle.pose_hits.items() if v == 0]
    require(not missing_hits, f"ARM boundaries never hit: {missing_hits}")
    require(moves_sha == sha256(moves_path.read_bytes()), "moves.xml changed")

    # Run native ASan + UBSan unit tests
    test_bin = temp_path("test-pose-loop")
    subprocess.run(
        flags + ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g"] +
        list(map(str, sources)) + [str(ROOT / "engine/tests/test_pose_loop.c"), "-lm", "-o", str(test_bin)],
        check=True,
    )
    subprocess.run([str(test_bin)], check=True)

    suffix = "-hardfp" if args.hard_float else ""
    arm_elf_hash = sha256(arm_path.read_bytes())
    report = {
        "status": "pass",
        "hard_float": bool(args.hard_float),
        "arm_float_abi": "hardfp" if args.hard_float else "softfp",
        "arm_elf_sha256": arm_elf_hash,
        "armv6k_elf_sha256": arm_elf_hash,
        "scenarios_compared": len(scenarios),
        "pose_updates_compared": total_ticks,
        "physics_frame_updates_compared": total_f1cc,
        "pose_node_records_compared": total_node_checks,
        "attacking_edge_bindings_compared": total_attack_edges,
        "events_compared": {str(k): v for k, v in total_events.items()},
        "arm_boundaries_verified": len(POSE_BOUNDARIES),
        "original_arm_boundaries": {k: hex(v) for k, v in POSE_BOUNDARIES.items()},
        "original_arm_hit_counts": oracle.pose_hits,
        "portable_arm32_layouts": {"player": 120, "wall": 36, "pose_loop": 208},
        "original_allocator_fill": "0xA5",
        "original_update_functions_stubbed": False,
        "result_sha256": digest.hexdigest(),
        "native_sanitizers": "ASan + UBSan passed",
        "source_files_unchanged": True,
        "implementation_sha256": {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [
                ROOT / "engine/include/sf2/pose_loop.h",
                ROOT / "engine/src/pose_loop.c",
                ROOT / "engine/tests/test_pose_loop.c",
                ROOT / "tools/sf2_pose_loop_oracle.py",
                ROOT / "tools/verify-pose-loop.py",
            ]
        },
        "limitations": [
            "Move.Rotation == 0 (sf2_anim_apply_step translation-only closure)",
            "Action vtable+8 payloads are verified through real 0x4a49446c dispatch order; individual Action subclass side effects (Sound, Shift, Bullet, etc.) are outside this loop module",
            "ModelScene physics/COM/MacroNode step after 0x4a44f800/0x4a44f1cc is verified separately by verify-model-scene.py",
        ],
    }
    report_path = output / (args.report_name or f"pose-loop{suffix}-validation.json")
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(
        f"PASS: {len(scenarios)} scenarios, {total_ticks} f800 ticks, {total_f1cc} f1cc ticks, "
        f"events={total_events}, atk_edges={total_attack_edges}, digest={digest.hexdigest()[:16]}",
        flush=True,
    )


if __name__ == "__main__":
    main()
