#!/usr/bin/env python3
"""Differential verification: Original ARM ModelScene vs native C and ARM11 softfp/hardfp."""

import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess

from sf2_recovery import ROOT, INPUT, ANIMATIONS, Arm11Reader, sha256, temp_path
from sf2_model_assets import compile_model_scene
from sf2_model_scene_oracle import OriginalModelSceneOracle, BOUNDARIES


MODELS_DIR = INPUT / "unpacked/files/assets/models"


class ModelSceneStruct(C.Structure):
    _fields_ = [("data", C.c_void_p), ("size", C.c_size_t)] + [
        (name, C.c_uint32)
        for name in (
            "node_count", "edge_count", "link_count", "capsule_count", "triangle_count",
            "skeleton_node_count", "primary_node", "com_first_link", "com_link_count",
            "nodes_offset", "edges_offset", "links_offset", "capsules_offset",
            "triangles_offset", "strings_offset", "strings_size",
        )
    ]


class Vec3(C.Structure):
    _fields_ = [("x", C.c_float), ("y", C.c_float), ("z", C.c_float)]


class ModelRuntimeStruct(C.Structure):
    _fields_ = [
        ("asset", C.c_void_p),
        ("nodes", C.c_void_p),
        ("edges", C.c_void_p),
        ("capsules", C.c_void_p),
        ("triangles", C.c_void_p),
        ("mirror_pairs", C.c_void_p),
        ("node_count", C.c_uint32),
        ("edge_count", C.c_uint32),
        ("capsule_count", C.c_uint32),
        ("triangle_count", C.c_uint32),
        ("mirror_pair_count", C.c_uint32),
        ("skeleton_node_count", C.c_uint32),
        ("primary_node", C.c_uint32),
        ("com_position", Vec3),
        ("com_previous", Vec3),
        ("total_mass", C.c_float),
        ("pixel_sprite_scale", C.c_float),
        ("shock_mode", C.c_uint8),
        ("pixel_sprite_retained", C.c_uint8),
        ("pixel_sprite_running", C.c_uint8),
        ("reserved", C.c_uint8),
    ]


class ModelPhysicsStruct(C.Structure):
    _fields_ = [
        ("gravitation", C.c_float),
        ("friction", C.c_float),
        ("iterations", C.c_int32),
        ("left_wall", C.c_float),
        ("right_wall", C.c_float),
        ("time_scale", C.c_uint32),
        ("ragdoll_active", C.c_uint8),
        ("reserved", C.c_uint8 * 3),
        ("physics_frames", C.c_uint32),
    ]


def require(cond, msg):
    if not cond:
        raise RuntimeError(msg)


def f32_ulp_diff(a_bits, b_bits):
    if a_bits == b_bits:
        return 0
    # Signed magnitude to ordered int
    def to_ordered(u):
        return (u - 0x80000000) if (u & 0x80000000) == 0 else (0x80000000 - u)
    # Check NaN
    if (a_bits & 0x7fffffff) > 0x7f800000 or (b_bits & 0x7fffffff) > 0x7f800000:
        return 0x7fffffff
    return abs(to_ordered(a_bits) - to_ordered(b_bits))


class PortableModelScene:
    # ARM11 memory layout in 0x10000000..0x10800000
    SFM_ADDR = 0x10100000
    ASSET_ADDR = 0x10002000
    RUNTIME_ADDR = 0x10002100
    PHYSICS_ADDR = 0x10002200
    NODES_ADDR = 0x10200000
    EDGES_ADDR = 0x10240000
    CAPS_ADDR = 0x10280000
    TRIS_ADDR = 0x102a0000
    PAIRS_ADDR = 0x102c0000
    CAP_VIS_ADDR = 0x10300000
    TRI_VERTS_ADDR = 0x10340000
    ANIM_ADDR = 0x10400000

    def __init__(self, hard, arm_elf=None):
        self.hard = hard
        self.flags = [
            os.environ.get("CC", "clang"),
            "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wconversion",
            "-fno-fast-math", "-ffp-contract=off",
            "-I", str(ROOT / "engine/include"),
        ]
        self.sources = [
            str(ROOT / "engine/src/model_scene.c"),
            str(ROOT / "engine/src/animation.c"),
            str(ROOT / "engine/src/vector.c"),
        ]
        so = temp_path("libsf2-model-scene" + ("-hardfp" if hard else "") + ".so")
        subprocess.run(self.flags + ["-O2", "-shared", "-fPIC", *self.sources, "-lm", "-o", str(so)], check=True)
        self.lib = C.CDLL(str(so))
        self.lib.sf2_model_scene_open.argtypes = [C.POINTER(ModelSceneStruct), C.c_void_p, C.c_size_t]
        self.lib.sf2_model_scene_build.argtypes = [
            C.POINTER(ModelSceneStruct), C.POINTER(ModelRuntimeStruct),
            C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t,
            C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t,
            C.c_void_p, C.c_size_t, C.c_void_p,
        ]
        self.lib.sf2_model_scene_destroy.argtypes = [C.POINTER(ModelRuntimeStruct), C.c_void_p]
        self.lib.sf2_model_scene_shift.argtypes = [C.POINTER(ModelRuntimeStruct), Vec3, C.c_uint32]
        self.lib.sf2_model_scene_sync_previous.argtypes = [C.POINTER(ModelRuntimeStruct)]
        self.lib.sf2_model_scene_physics_step.argtypes = [C.POINTER(ModelRuntimeStruct), C.POINTER(ModelPhysicsStruct)]
        self.lib.sf2_model_scene_update_com.argtypes = [C.POINTER(ModelRuntimeStruct)]
        self.lib.sf2_model_scene_update_macros.argtypes = [C.POINTER(ModelRuntimeStruct)]
        self.lib.sf2_model_scene_build_visuals.argtypes = [
            C.POINTER(ModelRuntimeStruct), C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t
        ]
        self.elf = arm_elf or (ROOT / "build/recovery/armv6k" / ("sf2-engine-hardfp.elf" if hard else "sf2-animation-armv6k.elf"))
        self.arm = Arm11Reader(self.elf)

    def _call_arm_shift(self, target_xyz, ref_node):
        # On hardfp, Sf2Vec3 (3 floats HFA) is passed in s0, s1, s2; r0=runtime, r1=ref_node.
        # On softfp, r0=runtime, r1=x, r2=y, r3=z, [sp]=ref_node.
        from unicorn.arm_const import UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_S2
        bx, by, bz = struct.unpack("<3I", struct.pack("<3f", *target_xyz))
        if self.hard:
            self.arm.uc.reg_write(UC_ARM_REG_S0, bx)
            self.arm.uc.reg_write(UC_ARM_REG_S1, by)
            self.arm.uc.reg_write(UC_ARM_REG_S2, bz)
            return self.arm.call(self.arm.symbols["sf2_model_scene_shift"], self.RUNTIME_ADDR, ref_node)
        else:
            return self.arm.call(self.arm.symbols["sf2_model_scene_shift"], self.RUNTIME_ADDR, bx, by, bz, ref_node)

    def open_and_build(self, sfm_bytes):
        self.sfm_buf = C.create_string_buffer(b"\0" + sfm_bytes)
        self.asset = ModelSceneStruct()
        require(self.lib.sf2_model_scene_open(C.byref(self.asset), C.addressof(self.sfm_buf) + 1, len(sfm_bytes)) == 0, "native open")
        self.nodes_buf = C.create_string_buffer(max(self.asset.node_count, 1) * 64)
        self.edges_buf = C.create_string_buffer(max(self.asset.edge_count, 1) * 64)
        self.caps_buf = C.create_string_buffer(max(self.asset.capsule_count, 1) * 32)
        self.tris_buf = C.create_string_buffer(max(self.asset.triangle_count, 1) * 20)
        self.pairs_buf = C.create_string_buffer(max(self.asset.node_count, 1) * 8)
        self.cap_vis_buf = C.create_string_buffer(max(self.asset.capsule_count, 1) * 48)
        self.tri_verts_buf = C.create_string_buffer(max(self.asset.triangle_count * 3, 1) * 8)
        self.rt = ModelRuntimeStruct()
        require(self.lib.sf2_model_scene_build(
            C.byref(self.asset), C.byref(self.rt),
            self.nodes_buf, self.asset.node_count,
            self.edges_buf, self.asset.edge_count,
            self.caps_buf, self.asset.capsule_count,
            self.tris_buf, self.asset.triangle_count,
            self.pairs_buf, self.asset.node_count,
            None,
        ) == 0, "native build")

        # ARM11 open + build (unaligned +1 to verify -mno-unaligned-access)
        self.arm.uc.mem_write(self.SFM_ADDR + 1, sfm_bytes)
        require(self.arm.call(self.arm.symbols["sf2_model_scene_open"], self.ASSET_ADDR, self.SFM_ADDR + 1, len(sfm_bytes)) == 0, "ARM11 open")
        require(self.arm.call(
            self.arm.symbols["sf2_model_scene_build"],
            self.ASSET_ADDR, self.RUNTIME_ADDR,
            self.NODES_ADDR, self.asset.node_count,
            self.EDGES_ADDR, self.asset.edge_count,
            self.CAPS_ADDR, self.asset.capsule_count,
            self.TRIS_ADDR, self.asset.triangle_count,
            self.PAIRS_ADDR, self.asset.node_count,
            0,
        ) == 0, "ARM11 build")

    def write_node_poses(self, poses, set_animated_flag=True):
        for i, (pos, prev) in enumerate(poses):
            raw = struct.pack("<3f3f", *pos, *prev)
            base = i * 64
            self.nodes_buf[base + 8:base + 32] = raw
            self.arm.uc.mem_write(self.NODES_ADDR + base + 8, raw)
            if set_animated_flag:
                self.nodes_buf[base + 63:base + 64] = b"\x01"
                self.arm.uc.mem_write(self.NODES_ADDR + base + 63, b"\x01")

    def set_physics(self, gravitation, friction, iterations, left_wall, right_wall,
                    time_scale, ragdoll_active, shock_mode):
        prev_frames = self.phys.physics_frames if hasattr(self, "phys") else 0
        self.phys = ModelPhysicsStruct(
            gravitation, friction, iterations, left_wall, right_wall,
            time_scale, ragdoll_active, (0, 0, 0), prev_frames
        )
        self.rt.shock_mode = shock_mode
        raw = struct.pack("<2fi2fIB3xI", gravitation, friction, iterations, left_wall,
                          right_wall, time_scale, ragdoll_active, prev_frames)
        self.arm.uc.mem_write(self.PHYSICS_ADDR, raw)
        # shock_mode offset in ARM32 Sf2ModelRuntime: 6*4 + 7*4 + 24 + 8 = 84
        self.arm.uc.mem_write(self.RUNTIME_ADDR + 84, bytes([shock_mode & 0xff]))

    def shift(self, target_xyz, ref_node=0xffffffff):
        require(self.lib.sf2_model_scene_shift(C.byref(self.rt), Vec3(*target_xyz), ref_node) == 0, "native shift")
        require(self._call_arm_shift(target_xyz, ref_node) == 0, "ARM11 shift")

    def sync_previous(self):
        require(self.lib.sf2_model_scene_sync_previous(C.byref(self.rt)) == 0, "native sync_prev")
        require(self.arm.call(self.arm.symbols["sf2_model_scene_sync_previous"], self.RUNTIME_ADDR) == 0, "ARM11 sync_prev")

    def physics_step(self):
        require(self.lib.sf2_model_scene_physics_step(C.byref(self.rt), C.byref(self.phys)) == 0, "native physics")
        require(self.arm.call(self.arm.symbols["sf2_model_scene_physics_step"], self.RUNTIME_ADDR, self.PHYSICS_ADDR) == 0, "ARM11 physics")

    def update_com(self):
        require(self.lib.sf2_model_scene_update_com(C.byref(self.rt)) == 0, "native com")
        require(self.arm.call(self.arm.symbols["sf2_model_scene_update_com"], self.RUNTIME_ADDR) == 0, "ARM11 com")

    def update_macros(self):
        require(self.lib.sf2_model_scene_update_macros(C.byref(self.rt)) == 0, "native macros")
        require(self.arm.call(self.arm.symbols["sf2_model_scene_update_macros"], self.RUNTIME_ADDR) == 0, "ARM11 macros")

    def build_visuals(self):
        require(self.lib.sf2_model_scene_build_visuals(
            C.byref(self.rt),
            self.cap_vis_buf, self.asset.capsule_count,
            self.tri_verts_buf, self.asset.triangle_count * 3,
        ) == 0, "native visuals")
        require(self.arm.call(
            self.arm.symbols["sf2_model_scene_build_visuals"],
            self.RUNTIME_ADDR,
            self.CAP_VIS_ADDR, self.asset.capsule_count,
            self.TRI_VERTS_ADDR, self.asset.triangle_count * 3,
        ) == 0, "ARM11 visuals")
        arm_caps = bytes(self.arm.uc.mem_read(self.CAP_VIS_ADDR, self.asset.capsule_count * 48)) if self.asset.capsule_count else b""
        arm_tris = bytes(self.arm.uc.mem_read(self.TRI_VERTS_ADDR, self.asset.triangle_count * 24)) if self.asset.triangle_count else b""
        nat_caps = self.cap_vis_buf.raw[:self.asset.capsule_count * 48] if self.asset.capsule_count else b""
        nat_tris = self.tri_verts_buf.raw[:self.asset.triangle_count * 24] if self.asset.triangle_count else b""
        return nat_caps, nat_tris, arm_caps, arm_tris

    def destroy(self, is_running=0):
        self.rt.pixel_sprite_running = is_running
        self.arm.uc.mem_write(self.RUNTIME_ADDR + 86, bytes([is_running & 0xff]))
        require(self.lib.sf2_model_scene_destroy(C.byref(self.rt), None) == 0, "native destroy")
        require(self.arm.call(self.arm.symbols["sf2_model_scene_destroy"], self.RUNTIME_ADDR, 0) == 0, "ARM11 destroy")
        arm_retained = bytes(self.arm.uc.mem_read(self.RUNTIME_ADDR + 85, 1))[0]
        require(self.rt.pixel_sprite_retained == arm_retained, "retained mismatch after destroy")
        return self.rt.pixel_sprite_retained

    def read_states(self):
        nc = self.asset.node_count
        arm_nodes = bytes(self.arm.uc.mem_read(self.NODES_ADDR, nc * 64))
        nat_nodes = self.nodes_buf.raw[:nc * 64]
        require(nat_nodes == arm_nodes, "native vs ARM11 node state mismatch")
        arm_rt = bytes(self.arm.uc.mem_read(self.RUNTIME_ADDR, 88))
        arm_com = arm_rt[52:76]
        nat_com = struct.pack(
            "<6f",
            self.rt.com_position.x, self.rt.com_position.y, self.rt.com_position.z,
            self.rt.com_previous.x, self.rt.com_previous.y, self.rt.com_previous.z,
        )
        require(nat_com == arm_com, "native vs ARM11 COM mismatch")
        arm_mass = struct.unpack_from("<I", arm_rt, 76)[0]
        nat_mass = struct.unpack("<I", struct.pack("<f", self.rt.total_mass))[0]
        require(nat_mass == arm_mass, "native vs ARM11 total_mass mismatch")
        arm_pframes = self.arm.read32(self.PHYSICS_ADDR + 28)
        require(self.phys.physics_frames == arm_pframes, "native vs ARM11 physics_frames mismatch")
        return nat_nodes, nat_com, nat_mass, arm_pframes

    def sanitizers(self, sfm_path):
        binary = temp_path("test-model-scene-sanitize" + ("-hardfp" if self.hard else ""))
        subprocess.run(
            self.flags + [
                "-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                str(ROOT / "engine/src/model_scene.c"),
                str(ROOT / "engine/tests/test_model_scene.c"),
                "-lm", "-o", str(binary),
            ],
            check=True,
        )
        subprocess.run([str(binary), str(sfm_path)], check=True)


def parse_stance_idle_frames(max_frames=16):
    """Read real stance_idle.bin frames (flipped Y, matching 0x4a46f764) using original binary."""
    raw = (ANIMATIONS / "stance_idle.bin").read_bytes()
    # Use portable sf2_anim_open / sf2_anim_frame logic (verified in verify-animation.py)
    # Format: uint32 frame_count, then for each frame: uint32 point_count + point_count * 3 floats
    # Wait: let's read through sf2_anim_open via C to be 100% format-independent!
    return raw


class AnimFrameStruct(C.Structure):
    _fields_ = [("xyz_le", C.c_void_p), ("point_count", C.c_uint32), ("source_flags", C.c_uint8)]


def load_real_stance_frames(lib, count=12):
    """Extract real stance_idle.bin poses using already-verified sf2_anim_open/frame/point."""
    raw = (ANIMATIONS / "stance_idle.bin").read_bytes()
    anim_buf = C.create_string_buffer(raw)
    anim_obj = C.create_string_buffer(64)
    lib.sf2_anim_open.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t]
    lib.sf2_anim_frame.argtypes = [C.c_void_p, C.c_uint32, C.POINTER(AnimFrameStruct)]
    lib.sf2_anim_point.argtypes = [C.POINTER(AnimFrameStruct), C.c_uint32, C.POINTER(Vec3)]
    require(lib.sf2_anim_open(anim_obj, anim_buf, len(raw)) == 0, "stance_idle open")
    frames = []
    frame_desc = AnimFrameStruct()
    pt = Vec3()
    for fi in range(count):
        require(lib.sf2_anim_frame(anim_obj, fi, C.byref(frame_desc)) == 0, f"stance_idle frame {fi}")
        pts = []
        for pi in range(frame_desc.point_count):
            require(lib.sf2_anim_point(C.byref(frame_desc), pi, C.byref(pt)) == 0, f"stance pt {fi}/{pi}")
            pts.append((pt.x, pt.y, pt.z))
        frames.append(pts)
    return frames


def compare_build(oracle_snap, portable, sfm_bytes):
    require(len(oracle_snap["nodes"]) == portable.asset.node_count, "node count mismatch")
    require(len(oracle_snap["edges"]) == portable.asset.edge_count, "edge count mismatch")
    require(len(oracle_snap["capsules"]) == portable.asset.capsule_count, "capsule count mismatch")
    require(len(oracle_snap["triangles"]) == portable.asset.triangle_count, "triangle count mismatch")
    require(oracle_snap["skeleton_node_count"] == portable.rt.skeleton_node_count, "skeleton_node_count mismatch")
    require(oracle_snap["primary_node"] == portable.rt.primary_node, "primary_node mismatch")
    nat_mass = struct.unpack("<I", struct.pack("<f", portable.rt.total_mass))[0]
    require(oracle_snap["total_mass_bits"] == nat_mass, "total_mass mismatch")

    # Compare mirror pairs
    pair_count = portable.rt.mirror_pair_count
    expected_pairs = b"".join(struct.pack("<2I", *p) for p in oracle_snap["mirror_pairs"])
    require(portable.pairs_buf.raw[:pair_count * 8] == expected_pairs, "native mirror pairs mismatch")
    arm_pairs = bytes(portable.arm.uc.mem_read(portable.PAIRS_ADDR, pair_count * 8))
    require(arm_pairs == expected_pairs, "ARM11 mirror pairs mismatch")

    # Compare every node initial state & defined flags
    nc = portable.asset.node_count
    nat_nodes = portable.nodes_buf.raw[:nc * 64]
    arm_nodes = bytes(portable.arm.uc.mem_read(portable.NODES_ADDR, nc * 64))
    require(nat_nodes == arm_nodes, "native vs ARM11 initial nodes mismatch")
    for i, on in enumerate(oracle_snap["nodes"]):
        actual = nat_nodes[i * 64:(i + 1) * 64]
        require(actual[8:32] == on["state"], f"init node state {i}")
        require(actual[32:40] == on["mass_attenuation"], f"init node mass/att {i}")
        source_kind = struct.unpack_from("<I", actual, 48)[0]
        defined = range(12) if source_kind != 2 else (*range(8), 11)
        require(all(actual[52 + j] == on["flags"][j] for j in defined), f"init node flags {i}")

    # Compare every capsule parameters and edge endpoints
    for i, oc in enumerate(oracle_snap["capsules"]):
        rec = portable.caps_buf.raw[i * 32:(i + 1) * 32]
        edge_idx = struct.unpack_from("<I", rec, 8)[0]
        edge_rec = portable.edges_buf.raw[edge_idx * 64:(edge_idx + 1) * 64]
        e1, e2 = struct.unpack_from("<2I", edge_rec, 8)
        require((e1, e2) == (oc["end1_node"], oc["end2_node"]), f"capsule {i} endpoints mismatch")
        require(rec[12:32] == oc["params"], f"capsule {i} params/diameter mismatch")

    # Compare every triangle node indices
    for i, ot in enumerate(oracle_snap["triangles"]):
        rec = portable.tris_buf.raw[i * 20:(i + 1) * 20]
        n1, n2, n3 = struct.unpack_from("<3I", rec, 8)
        require((n1, n2, n3) == ot["nodes"], f"triangle {i} nodes mismatch")


def compare_step(oracle, portable, digest, stats):
    snap = oracle.snapshot_scene()
    nat_nodes, nat_com, nat_mass, pframes = portable.read_states()
    require(snap["com_state"] == nat_com, "COM position/previous mismatch vs original")
    require(snap["physics_frames"] == pframes, "physics_frames mismatch vs original")
    for i, on in enumerate(snap["nodes"]):
        actual = nat_nodes[i * 64:(i + 1) * 64]
        require(actual[8:32] == on["state"], f"step node {i} ({on['name']}) pos/prev mismatch")
        require(actual[52 + 7] == on["flags"][7], f"step node {i} active flag mismatch")
        require(actual[52 + 11] == on["flags"][11], f"step node {i} animated flag mismatch")

    orig_caps, orig_tris = oracle.build_visuals()
    nat_caps, nat_tris, arm_caps, arm_tris = portable.build_visuals()
    require(orig_tris == nat_tris == arm_tris, "triangle 2D vertices mismatch")

    cap_count = portable.asset.capsule_count
    require(len(orig_caps) == cap_count * 48 and len(nat_caps) == cap_count * 48 and len(arm_caps) == cap_count * 48,
            "capsule visual byte length mismatch")
    for i in range(cap_count):
        base = i * 48
        # p1(12) + p2(12) + mid(12) + len(4) + angle(4) + diam(4)
        # Non-atan2f fields MUST be 0 ULP bit-exact!
        require(orig_caps[base:base + 40] == nat_caps[base:base + 40] == arm_caps[base:base + 40],
                f"capsule {i} p1/p2/mid/len bit mismatch")
        require(orig_caps[base + 44:base + 48] == nat_caps[base + 44:base + 48] == arm_caps[base + 44:base + 48],
                f"capsule {i} diameter bit mismatch")
        o_ang = struct.unpack_from("<I", orig_caps, base + 40)[0]
        n_ang = struct.unpack_from("<I", nat_caps, base + 40)[0]
        a_ang = struct.unpack_from("<I", arm_caps, base + 40)[0]
        ulp_arm = f32_ulp_diff(o_ang, a_ang)
        ulp_nat = f32_ulp_diff(o_ang, n_ang)
        if ulp_arm > 1:
            raise RuntimeError(f"capsule {i} ARM11 angle ULP {ulp_arm} > 1: orig={o_ang:#x} arm={a_ang:#x}")
        if ulp_nat > 2:
            raise RuntimeError(f"capsule {i} native angle ULP {ulp_nat} > 2: orig={o_ang:#x} nat={n_ang:#x}")
        stats["max_arm_angle_ulp"] = max(stats["max_arm_angle_ulp"], ulp_arm)
        stats["max_native_angle_ulp"] = max(stats["max_native_angle_ulp"], ulp_nat)

    stats["steps"] += 1
    stats["node_checks"] += len(snap["nodes"])
    stats["capsule_checks"] += cap_count
    stats["triangle_checks"] += portable.asset.triangle_count
    digest.update(nat_nodes)
    digest.update(nat_com)
    digest.update(arm_caps)
    digest.update(arm_tris)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hard-float", action="store_true")
    parser.add_argument("--arm-elf", type=lambda p: ROOT / p)
    parser.add_argument("--report-name")
    args = parser.parse_args()

    original_elf_sha256 = sha256((INPUT / "ShadowFight2.elf").read_bytes())
    require(original_elf_sha256 == "88fe05c2643ea7f08bfa3a27fec94f42a45d91d86bbab23edb562a9f22e6bcc2",
            "unexpected original ELF")

    oracle = OriginalModelSceneOracle()
    portable = PortableModelScene(args.hard_float, arm_elf=args.arm_elf)
    stance_frames = load_real_stance_frames(portable.lib, count=12)

    xml_names = ["skeleton.xml", "body.xml", "head.xml", "body_kenji.xml", "head_kenji.xml"]
    source_before = {fn: sha256((MODELS_DIR / fn).read_bytes()) for fn in xml_names}
    xml_map = {f"assets/models/{fn}": (MODELS_DIR / fn).read_bytes() for fn in xml_names}

    configs = [
        ("shadow", ["assets/models/skeleton.xml", "assets/models/.xml", "assets/models/body.xml", "assets/models/head.xml"],
         ["skeleton.xml", "body.xml", "head.xml"]),
        ("kenji", ["assets/models/skeleton.xml", "assets/models/body_kenji.xml", "assets/models/head_kenji.xml"],
         ["skeleton.xml", "body_kenji.xml", "head_kenji.xml"]),
        ("shadow_body_only", ["assets/models/skeleton.xml", "assets/models/body.xml"],
         ["skeleton.xml", "body.xml"]),
        ("skeleton_only", ["assets/models/skeleton.xml"], ["skeleton.xml"]),
    ]

    digest = hashlib.sha256()
    stats = dict(
        configs=0, lifecycle_cycles=0, steps=0, node_checks=0,
        capsule_checks=0, triangle_checks=0,
        max_arm_angle_ulp=0, max_native_angle_ulp=0,
    )
    config_records = []

    for name, asset_paths, xml_files in configs:
        sfm_bytes = compile_model_scene([MODELS_DIR / fn for fn in xml_files])
        # Test 2 full create -> update -> destroy -> recreate cycles for Shadow, 1 for others
        cycles = 2 if name == "shadow" else 1
        for cycle in range(cycles):
            # Poison heap on cycle 1 to confirm defined fields match with 0xA5 fill
            oracle.allocation_fill = 0xa5 if cycle == 1 else 0
            snap = oracle.create_and_load(asset_paths, xml_map)
            # Confirm textures/misc/pixel.png adapter contract in original ARM!
            require(oracle.sprite_events[0] == ("create", "textures/misc/pixel.png", 0xffffffff),
                    f"unexpected pixel.png create: {oracle.sprite_events[0]}")
            require(oracle.sprite_events[1][0] == "set_scale" and oracle.sprite_events[1][2] == 0x41200000,
                    f"unexpected pixel.png scale: {oracle.sprite_events[1]}")
            require(snap["sprite_refcount"] == 2, f"expected retained refcount 2, got {snap['sprite_refcount']}")

            if hasattr(portable, "phys"):
                del portable.phys
            portable.open_and_build(sfm_bytes)
            compare_build(snap, portable, sfm_bytes)

            # Initial setup matching ModelObject::init (0x4a49b538): shift -> physics -> COM -> macros -> sync_prev
            target = (200.0 + cycle * 40.0, -150.0, 0.0)
            oracle.shift(target)
            portable.shift(target)
            oracle.set_physics_params(0.4, 0.2, 2, -400.0, 400.0, 1, 0, 0)
            portable.set_physics(0.4, 0.2, 2, -400.0, 400.0, 1, 0, 0)
            oracle.physics_step()
            portable.physics_step()
            oracle.update_com()
            portable.update_com()
            oracle.update_macros()
            portable.update_macros()
            oracle.sync_previous()
            portable.sync_previous()
            compare_step(oracle, portable, digest, stats)

            # Real StanceIdle frames driving skeleton nodes -> cloth physics -> COM -> MacroNodes -> Visuals
            prev_pts = stance_frames[0]
            frame_count = len(stance_frames) if name in ("shadow", "kenji") else 4
            for fi in range(frame_count):
                cur_pts = stance_frames[fi]
                poses = [(cur_pts[j], prev_pts[j]) for j in range(len(cur_pts))]
                oracle.write_node_poses(poses, set_animated_flag=True)
                portable.write_node_poses(poses, set_animated_flag=True)
                oracle.physics_step()
                portable.physics_step()
                oracle.update_com()
                portable.update_com()
                oracle.update_macros()
                portable.update_macros()
                compare_step(oracle, portable, digest, stats)
                prev_pts = cur_pts

            # Directed physics stress scenarios on Shadow cycle 0:
            # (a) ragdoll + floor friction + wall clamp + time_scale=2
            # (b) shock_mode=1 skipping Shock edges + wall-disabled (left==right)
            if name == "shadow" and cycle == 0:
                # Push model low and near right wall so floor & wall branches trigger
                oracle.shift((395.0, 10.0, 0.0))
                portable.shift((395.0, 10.0, 0.0))
                oracle.set_physics_params(0.4, 0.2, 2, -400.0, 400.0, 2, 1, 0)
                portable.set_physics(0.4, 0.2, 2, -400.0, 400.0, 2, 1, 0)
                for _ in range(3):
                    oracle.physics_step()
                    portable.physics_step()
                    oracle.update_com()
                    portable.update_com()
                    oracle.update_macros()
                    portable.update_macros()
                    compare_step(oracle, portable, digest, stats)

                # Push near left wall + shock_mode=1
                oracle.shift((-395.0, 5.0, 0.0))
                portable.shift((-395.0, 5.0, 0.0))
                oracle.set_physics_params(0.4, 0.2, 2, -400.0, 400.0, 1, 0, 1)
                portable.set_physics(0.4, 0.2, 2, -400.0, 400.0, 1, 0, 1)
                for _ in range(2):
                    oracle.physics_step()
                    portable.physics_step()
                    oracle.update_com()
                    portable.update_com()
                    oracle.update_macros()
                    portable.update_macros()
                    compare_step(oracle, portable, digest, stats)

                # Wall-disabled (left_wall == right_wall) early return in 0x4a49f578
                oracle.set_physics_params(0.4, 0.2, 2, 0.0, 0.0, 1, 1, 0)
                portable.set_physics(0.4, 0.2, 2, 0.0, 0.0, 1, 1, 0)
                oracle.physics_step()
                portable.physics_step()
                oracle.update_com()
                portable.update_com()
                oracle.update_macros()
                portable.update_macros()
                compare_step(oracle, portable, digest, stats)

            # Teardown: test is_running=1 on cycle 1 of shadow, is_running=0 otherwise
            is_running = 1 if (name == "shadow" and cycle == 1) else 0
            dinfo = oracle.destroy_scene(is_running=is_running)
            retained = portable.destroy(is_running=is_running)
            if is_running:
                require(dinfo["ref_after"] == dinfo["ref_before"] and retained == 1,
                        "running pixel sprite must not be released")
            else:
                require(dinfo["ref_after"] == dinfo["ref_before"] - 1 and retained == 0,
                        "non-running pixel sprite must be released")
            require(all(b == 1 and a == 0 for b, a in zip(dinfo["doc_refs_before"], dinfo["doc_refs_after"])),
                    "XML doc refcounts must decrement to 0 on destroy")
            stats["lifecycle_cycles"] += 1

        stats["configs"] += 1
        config_records.append({
            "name": name,
            "compiled_sha256": sha256(sfm_bytes),
            "compiled_bytes": len(sfm_bytes),
            "nodes": portable.asset.node_count,
            "skeleton_nodes": portable.asset.skeleton_node_count,
            "edges": portable.asset.edge_count,
            "capsules": portable.asset.capsule_count,
            "triangles": portable.asset.triangle_count,
            "mirror_pairs": len(snap["mirror_pairs"]),
        })

    # Verify all original ARM boundaries were genuinely executed!
    missing_hits = [k for k, v in oracle.hit_counts.items() if v == 0]
    require(not missing_hits, f"unexecuted ARM boundaries: {missing_hits}")

    # Verify source XML files untouched
    for fn, before in source_before.items():
        require(sha256((MODELS_DIR / fn).read_bytes()) == before, f"source changed: {fn}")

    # Run ASan/UBSan sanitizer suite on compiled shadow.sfm
    sfm_shadow = ROOT / "build/recovery/models/shadow.sfm"
    require(sfm_shadow.exists(), "compile-models.py must run before verify-model-scene.py")
    portable.sanitizers(sfm_shadow)

    out_dir = ROOT / "build/recovery"
    out_dir.mkdir(parents=True, exist_ok=True)
    report_name = args.report_name or ("model-scene-hardfp-validation.json" if args.hard_float else "model-scene-validation.json")
    result_digest = digest.hexdigest()

    impl_files = [
        ROOT / "engine/include/sf2/model_scene.h",
        ROOT / "engine/src/model_scene.c",
        ROOT / "engine/tests/test_model_scene.c",
        ROOT / "tools/sf2_model_assets.py",
        ROOT / "tools/compile-models.py",
        ROOT / "tools/sf2_model_scene_oracle.py",
        ROOT / "tools/verify-model-scene.py",
        ROOT / "tools/sf2_recovery.py",
    ]
    if args.arm_elf and "sf2-fighter-preview.elf" in str(args.arm_elf):
        impl_files += [
            ROOT / "fighter/source/main.cpp",
            ROOT / "fighter/Makefile",
            ROOT / "fighter/3dsx-armv6k.specs",
            ROOT / "tools/prepare-fighter-preview.py",
            ROOT / "tools/build-fighter-preview",
        ]
    report = {
        "status": "pass",
        "abi": "hardfp" if args.hard_float else "softfp",
        "hard_float": bool(args.hard_float),
        "result_sha256": result_digest,
        "original_elf_sha256": original_elf_sha256,
        "arm_elf_sha256": sha256(portable.elf.read_bytes()),
        "portable_arm32_layouts": {
            "capsule": 32,
            "triangle": 20,
            "capsule_visual": 48,
            "vertex2d": 8,
            "physics": 32,
            "runtime": 88,
        },
        "implementation_sha256": {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in impl_files},
        "source_models_sha256": {f"input/marmalade-1.9.38/unpacked/files/assets/models/{fn}": h for fn, h in source_before.items()},
        "stance_idle_sha256": sha256((ANIMATIONS / "stance_idle.bin").read_bytes()),
        "configs": config_records,
        "stats": stats,
        "arm_boundaries_verified": len(BOUNDARIES),
        "arm_boundary_hits": oracle.hit_counts,
        "oracle_xml_loads": oracle.xml_loads,
        "oracle_decimal_index_calls": oracle.formatted_indices,
        "native_sanitizers": "ASan + UBSan passed",
        "source_files_unchanged": True,
        "adapters": [
            "bounded new/delete arena (realloc 0x4a78c88c / 0x4a78f420 untouched)",
            "0x4a48fcf8 decimal index -> C++ string for ChildNode/LCC",
            "0x4a19013c CCSprite::create('textures/misc/pixel.png', -1) explicit sprite adapter",
            "0x4a905564 XML cache pre-populated via genuine pugixml 0x4a239ad8/0x4a23a0cc (0x4a48e810 runs unhooked)",
        ],
        "limitations": [
            "Covers ModelScene composition, pixel.png adapter lifecycle, physics/cloth, COM, MacroNodes, and Capsule/Triangle visuals; complete ModelObject (0x4a49b8d8/0x4a497d80/0x4a49a410) and pose-loop event dispatch remain separate",
            "Capsule angle uses libm atan2f (<= 1 ULP ARM11, <= 2 ULP native host); all node/COM/MacroNode/p1/p2/mid/length/diameter/triangle outputs are 0 ULP bit-exact",
            "Arena free observes calls without reclaiming memory; not a 3DS heap measurement",
        ],
    }
    (out_dir / report_name).write_text(json.dumps(report, indent=2) + "\n")
    print(
        f"PASS ({report['abi']}): {stats['configs']} configs, {stats['lifecycle_cycles']} cycles, "
        f"{stats['steps']} steps, {stats['node_checks']} nodes, {stats['capsule_checks']} capsules, "
        f"{stats['triangle_checks']} triangles, {len(BOUNDARIES)}/{len(BOUNDARIES)} ARM boundaries, "
        f"max angle ULP arm={stats['max_arm_angle_ulp']} host={stats['max_native_angle_ulp']}, "
        f"digest={result_digest}"
    )


if __name__ == "__main__":
    main()
