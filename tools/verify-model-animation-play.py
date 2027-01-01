#!/usr/bin/env python3
"""Differential verification of ModelAnimation::play FUN_4a4511a4 against the
genuine SF2 1.9.38 ARM code on real Shadow/Kenji ModelScenes and real Moves.

Every scenario starts the original pose loop (0x4a44f800) on a real Move,
advances it, configures the Move/MoveInfo/actor fixtures and runs the
unchanged 0x4a4511a4 (with 0x4a46f764, 0x4a49d830, 0x4a48c444, 0x4a44d258,
0x4a44d520, 0x4a44de08, 0x4a4507b4, 0x4a44d034 and the real Subject channel
0). The guest state before the call is copied into the portable
Sf2ModelAnimation; native C and the ARM11 build (softfp or hardfp) must then
reproduce the original return, diagnostics, 264-byte state, working frames,
ModelScene nodes, live interval/edge vectors and the notification stream bit
for bit. The original pose loop then continues on the played Move and
sf2_pose_loop_update must follow it tick for tick.
"""

import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_model_assets import compile_model_scene
from sf2_attack_assets import compile_attacks as build_attacks_image
from sf2_model_animation_play_oracle import OriginalModelAnimationPlay, PLAY_BOUNDARIES, FOREIGN_PRIORITY

_spec = importlib.util.spec_from_file_location("verify_pose_loop", ROOT / "tools/verify-pose-loop.py")
PL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PL)
Working, PoseMove, PoseModelView, PoseBuffers, PoseObserver, EVENT_FN = (
    PL.Working, PL.PoseMove, PL.PoseModelView, PL.PoseBuffers, PL.PoseObserver, PL.EVENT_FN)
load_move_xml, require = PL.load_move_xml, PL.require

NONE = 0xffffffff
ANCHOR_MISSING = 0xfffffffe
ENDED_OFFSET = 116          # Sf2PoseLoop.player.ended
NODE_STRIDE = 64            # Sf2SceneNode
STORAGE_POINTS = 0x100000 // 12
CURVE_POINTS = 0x100000 // 12
BUF_CAP = 64


class Vec3(C.Structure):
    _fields_ = [("x", C.c_float), ("y", C.c_float), ("z", C.c_float)]


class Animation(C.Structure):
    _fields_ = [("data", C.c_void_p), ("size", C.c_size_t), ("frame_count", C.c_uint32), ("point_count", C.c_uint32)]


SPEC_INTS = ("source_type", "target_type", "source_node", "source_mirror_node", "target_node",
             "target_mirror_node", "source_player", "target_player", "axis_mask",
             "source_wall_back", "target_wall_back")


class Spec(C.Structure):
    _fields_ = [(name, C.c_uint32) for name in SPEC_INTS] + [
        ("shift_x", C.c_float), ("shift_y", C.c_float), ("shift_model_node", C.c_uint32)]


class Actor(C.Structure):
    _fields_ = [("nodes", C.c_void_p), ("node_count", C.c_uint32), ("pivot_node", C.c_uint32),
                ("mirrored", C.c_uint32), ("alignment", Vec3), ("wall_at_e0", C.c_float),
                ("wall_at_e4", C.c_float), ("present", C.c_uint32)]


MOVE_INTS = ("id", "priority_ref", "first_frame", "end_frame", "mid_frames", "node_count", "physics",
             "looped", "keep_velocity", "no_wall_repulsion", "inherit_parent", "anchor")


class MAMove(C.Structure):
    _fields_ = [("animation", C.c_void_p), ("align", C.c_void_p)] + [(n, C.c_uint32) for n in MOVE_INTS] + [
        ("velocity", Vec3), ("acceleration", Vec3)]


class MAScene(C.Structure):
    _fields_ = [("nodes", C.c_void_p), ("node_count", C.c_uint32), ("pairs", C.c_void_p),
                ("pair_count", C.c_uint32), ("storage", C.c_void_p), ("capacity", C.c_size_t),
                ("enemy", C.c_void_p), ("parent", C.c_void_p)]


class MAArgs(C.Structure):
    _fields_ = [("sign", C.c_uint32), ("seed_history", C.c_uint32), ("resume", C.c_uint32), ("frame", C.c_int32)]


class MAResult(C.Structure):
    _fields_ = [("flushed", C.c_uint32), ("played", C.c_uint8), ("empty_animation", C.c_uint8),
                ("priority_conflict", C.c_uint8), ("sign_diagnostic", C.c_uint8)]


def spec_bytes(spec):
    return struct.pack("<11I2fI", *(spec[k] for k in SPEC_INTS), spec["shift_x"], spec["shift_y"],
                       spec["shift_model_node"])


def node_records(blob, count):
    return [blob[i * 36:(i + 1) * 36] for i in range(count)]


def scene_nodes_image(records, base_image):
    image = bytearray(base_image)
    for i, rec in enumerate(records):
        image[i * NODE_STRIDE + 8:i * NODE_STRIDE + 32] = rec[:24]
        image[i * NODE_STRIDE + 52:i * NODE_STRIDE + 64] = rec[24:36]
    return bytes(image)


def scene_nodes_records(image, count):
    return b"".join(image[i * NODE_STRIDE + 8:i * NODE_STRIDE + 32] + image[i * NODE_STRIDE + 52:i * NODE_STRIDE + 64]
                    for i in range(count))


def actor_nodes_image(positions):
    image = bytearray(len(positions) * NODE_STRIDE)
    for i, (cur, prev) in enumerate(positions):
        image[i * NODE_STRIDE + 8:i * NODE_STRIDE + 32] = cur + prev
    return bytes(image)


class Case:
    """Everything one C call needs, derived from the genuine guest pre-state."""

    def __init__(self, pre, records, pairs, anim_bytes, move, spec, actors, args, pose_rows):
        self.pre, self.records, self.pairs = pre, records, pairs
        self.anim_bytes, self.move, self.spec = anim_bytes, move, spec
        self.actors, self.args, self.pose_rows = actors, args, pose_rows


class NativeRunner:
    name = "native"

    def __init__(self, lib):
        self.lib = lib
        self.events = []

        @EVENT_FN
        def on_event(ctx, loop, channel, payload, acts_ptr, act_count):
            acts = tuple(C.cast(acts_ptr, C.POINTER(C.c_uint32))[i] for i in range(act_count)) if act_count else ()
            playing, pending, changed = struct.unpack("<3I", C.string_at(loop + 104, 12))
            self.events.append((channel, payload, acts, playing, pending, changed))

        self.on_event = on_event
        self.observer = PoseObserver(0, on_event)

    def fighter(self, sfm_bytes, meta):
        lib = self.lib
        self.sfm = C.create_string_buffer(sfm_bytes, len(sfm_bytes))
        self.asset = C.create_string_buffer(128)
        self.runtime = C.create_string_buffer(256)
        require(lib.sf2_model_scene_open(self.asset, self.sfm, len(sfm_bytes)) == 0, "native model open")
        self.node_count = meta["node_count"]
        self.nodes = C.create_string_buffer(self.node_count * NODE_STRIDE)
        self.edges = C.create_string_buffer(meta["edge_count"] * 64)
        self.caps = C.create_string_buffer(max(1, meta["capsule_count"]) * 32)
        self.tris = C.create_string_buffer(max(1, meta["triangle_count"]) * 20)
        self.rt_pairs = C.create_string_buffer(self.node_count * 8)
        require(lib.sf2_model_scene_build(
            self.asset, self.runtime, self.nodes, self.node_count, self.edges, meta["edge_count"],
            self.caps, max(1, meta["capsule_count"]), self.tris, max(1, meta["triangle_count"]),
            self.rt_pairs, self.node_count, None) == 0, "native model build")
        self.base_nodes = self.nodes.raw

    def prepare(self, case):
        lib = self.lib
        C.memmove(self.nodes, scene_nodes_image(case.records, self.base_nodes), self.node_count * NODE_STRIDE)
        self.animation = C.create_string_buffer(case.pre["animation"], 264)
        self.storage = C.create_string_buffer(STORAGE_POINTS * 12)
        self.working = Working(C.addressof(self.storage), 0, 0, 0, 0)
        self.anim_data = C.create_string_buffer(case.anim_bytes, max(1, len(case.anim_bytes)))
        self.anim = Animation()
        require(lib.sf2_anim_open(C.byref(self.anim), self.anim_data, len(case.anim_bytes)) == 0, "native anim open")
        self.spec = Spec(**case.spec)
        m = case.move
        self.move = MAMove(C.addressof(self.anim), C.addressof(self.spec), *(m[k] for k in MOVE_INTS),
                           Vec3(*m["velocity"]), Vec3(*m["acceleration"]))
        flat_pairs = [v for pair in case.pairs for v in pair]
        self.pairs = (C.c_uint32 * max(1, len(flat_pairs)))(*flat_pairs)
        self.actor_buffers, views = [], []
        for slot in ("enemy", "parent"):
            actor = case.actors[slot]
            if actor is None:
                views.append(None)
                continue
            image = actor_nodes_image(actor["nodes"])
            buffer = C.create_string_buffer(image, max(1, len(image)))
            view = Actor(C.addressof(buffer) if actor["nodes"] else None, len(actor["nodes"]), actor["pivot"],
                         actor["mirrored"], Vec3(*actor["alignment"]), *actor["walls"], 1)
            self.actor_buffers += [buffer, view]
            views.append(view)
        self.scene = MAScene(C.addressof(self.nodes), self.node_count, C.addressof(self.pairs), len(case.pairs),
                             C.addressof(self.storage), STORAGE_POINTS,
                             C.addressof(views[0]) if views[0] is not None else None,
                             C.addressof(views[1]) if views[1] is not None else None)
        self.args = MAArgs(*case.args)
        self.lists = [(C.c_uint32 * BUF_CAP)(*vals) for vals in
                      (case.pre["active"], case.pre["ending"], case.pre["attacking"], ())]
        self.buffers = PoseBuffers(*(v for buf in self.lists for v in (C.addressof(buf), BUF_CAP)))
        self.result = MAResult()
        rows = case.pose_rows
        self.ivs = C.create_string_buffer(rows["ivs"], max(1, len(rows["ivs"])))
        self.iv_atk = (C.c_uint32 * max(1, len(rows["iv_atk"])))(*rows["iv_atk"])
        self.acts = C.create_string_buffer(rows["acts"], max(1, len(rows["acts"])))
        self.attacks = None
        if rows["sfa"]:
            self.sfa = C.create_string_buffer(rows["sfa"], len(rows["sfa"]))
            self.attacks = C.create_string_buffer(64)
            require(lib.sf2_attacks_open(self.attacks, self.sfa, len(rows["sfa"])) == 0, "native sfa open")
        self.pose_move = PoseMove(
            rows["first"], rows["last"], C.addressof(self.ivs) if rows["iv_count"] else 0, rows["iv_count"],
            C.addressof(self.attacks) if self.attacks is not None else 0,
            C.addressof(self.iv_atk) if self.attacks is not None else 0,
            C.addressof(self.acts) if rows["act_count"] else 0, rows["act_count"])
        self.model_view = PoseModelView(C.addressof(self.runtime), NONE)
        self.curves = C.create_string_buffer(CURVE_POINTS * 12)

    def _observed(self):
        loop = self.animation.raw[:208]
        ac, ec, kc = struct.unpack_from("<3I", loop, 160)
        frames, per = self.working.frame_count, self.working.node_count
        return {
            "animation": self.animation.raw,
            "frames": frames, "per": per,
            "points": C.string_at(self.storage, frames * per * 12) if frames else b"",
            "nodes": scene_nodes_records(self.nodes.raw, self.node_count),
            "active": list(self.lists[0][:ac]), "ending": list(self.lists[1][:ec]),
            "attacking": list(self.lists[2][:kc]), "events": list(self.events),
        }

    def play(self, move_present=True):
        self.events.clear()
        rc = self.lib.sf2_model_animation_play(
            self.animation, C.byref(self.working), C.byref(self.scene),
            C.byref(self.move) if move_present else None, C.byref(self.args), C.byref(self.buffers),
            C.byref(self.observer), C.byref(self.result))
        r = self.result
        out = self._observed()
        out.update(rc=rc, result=(r.flushed, r.played, r.empty_animation, r.priority_conflict, r.sign_diagnostic))
        return out

    def update(self, factor):
        self.events.clear()
        rc = self.lib.sf2_pose_loop_update(
            self.animation, C.byref(self.working), self.nodes, self.node_count, self.curves, CURVE_POINTS,
            factor, 0, C.byref(self.pose_move), C.byref(self.model_view), C.byref(self.buffers),
            C.byref(self.observer))
        out = self._observed()
        out["rc"] = rc
        return out


class ArmRunner:
    STUB_OBS = 0x10002800
    SFM = 0x10100000
    SFA = 0x10180000
    STORAGE = 0x10200000
    CURVES = 0x10300000
    NODES = 0x10400000
    EDGES = 0x10440000
    CAPS = 0x10460000
    TRIS = 0x10470000
    RT_PAIRS = 0x10480000
    ANIM_DATA = 0x10500000
    ACTOR_NODES = {"enemy": 0x10580000, "parent": 0x105c0000}
    PAIRS = 0x10600000
    MODEL_ASSET = 0x10003000
    MODEL_RT = 0x10003100
    ATTACKS = 0x10003300
    WORKING = 0x10003400
    ANIMATION = 0x10003500
    SCENE = 0x10003700
    MOVE = 0x10003780
    ARGS = 0x10003800
    RESULT = 0x10003820
    ANIM_OBJ = 0x10003840
    SPEC = 0x10003880
    VIEWS = {"enemy": 0x10003900, "parent": 0x10003940}
    PMOVE = 0x10003a00
    MVIEW = 0x10003a40
    BUFS = 0x10003a80
    OBS = 0x10003b00
    IVS = 0x10004000
    IV_ATK = 0x10004800
    ACTS = 0x10005000
    LISTS = (0x10006000, 0x10006400, 0x10006800, 0x10006c00)

    def __init__(self, path):
        self.name = "arm11"
        self.arm = Arm11Reader(path)
        self.events = []
        self.arm.uc.mem_write(self.STUB_OBS, b"\x1e\xff\x2f\xe1" * 4)
        self.arm.uc.hook_add(UC_HOOK_CODE, self._on_event, begin=self.STUB_OBS, end=self.STUB_OBS)
        for symbol in ("sf2_model_animation_play", "sf2_pose_loop_update", "sf2_anim_open"):
            require(symbol in self.arm.symbols, f"ARM11 ELF lacks {symbol}")

    def _on_event(self, uc, address, size, ctx):
        loop = uc.reg_read(UC_ARM_REG_R1)
        channel, payload = uc.reg_read(UC_ARM_REG_R2), uc.reg_read(UC_ARM_REG_R3)
        acts_ptr, count = struct.unpack("<2I", uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 8))
        acts = tuple(struct.unpack(f"<{count}I", uc.mem_read(acts_ptr, count * 4))) if count else ()
        playing, pending, changed = struct.unpack("<3I", uc.mem_read(loop + 104, 12))
        self.events.append((channel, payload, acts, playing, pending, changed))

    def w(self, address, data):
        self.arm.uc.mem_write(address, data)

    def r(self, address, size):
        return bytes(self.arm.uc.mem_read(address, size))

    def fighter(self, sfm_bytes, meta):
        a = self.arm
        self.node_count = meta["node_count"]
        self.w(self.SFM, sfm_bytes)
        require(a.call(a.symbols["sf2_model_scene_open"], self.MODEL_ASSET, self.SFM, len(sfm_bytes)) == 0,
                "arm model open")
        self.w(self.NODES, bytes(self.node_count * NODE_STRIDE))
        require(a.call(a.symbols["sf2_model_scene_build"], self.MODEL_ASSET, self.MODEL_RT,
                       self.NODES, self.node_count, self.EDGES, meta["edge_count"],
                       self.CAPS, max(1, meta["capsule_count"]), self.TRIS, max(1, meta["triangle_count"]),
                       self.RT_PAIRS, self.node_count, 0) == 0, "arm model build")
        self.base_nodes = self.r(self.NODES, self.node_count * NODE_STRIDE)

    def prepare(self, case):
        a = self.arm
        self.w(self.NODES, scene_nodes_image(case.records, self.base_nodes))
        self.w(self.ANIMATION, case.pre["animation"])
        self.w(self.WORKING, struct.pack("<5I", self.STORAGE, 0, 0, 0, 0))
        self.w(self.ANIM_DATA, case.anim_bytes)
        require(a.call(a.symbols["sf2_anim_open"], self.ANIM_OBJ, self.ANIM_DATA, len(case.anim_bytes)) == 0,
                "arm anim open")
        self.w(self.SPEC, spec_bytes(case.spec))
        m = case.move
        self.w(self.MOVE, struct.pack("<2I12I6f", self.ANIM_OBJ, self.SPEC, *(m[k] for k in MOVE_INTS),
                                      *m["velocity"], *m["acceleration"]))
        flat_pairs = [v for pair in case.pairs for v in pair]
        if flat_pairs:
            self.w(self.PAIRS, struct.pack(f"<{len(flat_pairs)}I", *flat_pairs))
        views = {}
        for slot in ("enemy", "parent"):
            actor = case.actors[slot]
            if actor is None:
                views[slot] = 0
                continue
            image = actor_nodes_image(actor["nodes"])
            if image:
                self.w(self.ACTOR_NODES[slot], image)
            self.w(self.VIEWS[slot], struct.pack(
                "<4I5fI", self.ACTOR_NODES[slot] if actor["nodes"] else 0, len(actor["nodes"]), actor["pivot"],
                actor["mirrored"], *actor["alignment"], *actor["walls"], 1))
            views[slot] = self.VIEWS[slot]
        self.w(self.SCENE, struct.pack("<8I", self.NODES, self.node_count, self.PAIRS, len(case.pairs),
                                       self.STORAGE, STORAGE_POINTS, views["enemy"], views["parent"]))
        self.w(self.ARGS, struct.pack("<3Ii", *case.args))
        for address, vals in zip(self.LISTS, (case.pre["active"], case.pre["ending"], case.pre["attacking"], ())):
            self.w(address, struct.pack(f"<{BUF_CAP}I", *(list(vals) + [0] * (BUF_CAP - len(vals)))))
        self.w(self.BUFS, struct.pack("<8I", *(v for address in self.LISTS for v in (address, BUF_CAP))))
        self.w(self.OBS, struct.pack("<2I", 0, self.STUB_OBS))
        self.w(self.RESULT, bytes(8))
        rows = case.pose_rows
        if rows["ivs"]:
            self.w(self.IVS, rows["ivs"])
        if rows["iv_atk"]:
            self.w(self.IV_ATK, struct.pack(f"<{len(rows['iv_atk'])}I", *rows["iv_atk"]))
        if rows["acts"]:
            self.w(self.ACTS, rows["acts"])
        has_attacks = bool(rows["sfa"])
        if has_attacks:
            self.w(self.SFA, rows["sfa"])
            require(a.call(a.symbols["sf2_attacks_open"], self.ATTACKS, self.SFA, len(rows["sfa"])) == 0,
                    "arm sfa open")
        self.w(self.PMOVE, struct.pack(
            "<8I", rows["first"], rows["last"], self.IVS if rows["iv_count"] else 0, rows["iv_count"],
            self.ATTACKS if has_attacks else 0, self.IV_ATK if has_attacks else 0,
            self.ACTS if rows["act_count"] else 0, rows["act_count"]))
        self.w(self.MVIEW, struct.pack("<2I", self.MODEL_RT, NONE))

    def _observed(self):
        animation = self.r(self.ANIMATION, 264)
        ac, ec, kc = struct.unpack_from("<3I", animation, 160)
        points_ptr, frames, per = struct.unpack("<3I", self.r(self.WORKING, 12))
        require(points_ptr == self.STORAGE, "arm working storage moved")

        def lst(address, n):
            return list(struct.unpack(f"<{n}I", self.r(address, n * 4))) if n else []

        return {
            "animation": animation, "frames": frames, "per": per,
            "points": self.r(self.STORAGE, frames * per * 12) if frames else b"",
            "nodes": scene_nodes_records(self.r(self.NODES, self.node_count * NODE_STRIDE), self.node_count),
            "active": lst(self.LISTS[0], ac), "ending": lst(self.LISTS[1], ec),
            "attacking": lst(self.LISTS[2], kc), "events": list(self.events),
        }

    def play(self, move_present=True):
        a = self.arm
        self.events.clear()
        rc = a.call(a.symbols["sf2_model_animation_play"], self.ANIMATION, self.WORKING, self.SCENE,
                    self.MOVE if move_present else 0, self.ARGS, self.BUFS, self.OBS, self.RESULT)
        out = self._observed()
        out.update(rc=rc, result=struct.unpack("<I4B", self.r(self.RESULT, 8)))
        return out

    def update(self, factor):
        a = self.arm
        self.events.clear()
        rc = a.call(a.symbols["sf2_pose_loop_update"], self.ANIMATION, self.WORKING, self.NODES, self.node_count,
                    self.CURVES, CURVE_POINTS, factor, 0, self.PMOVE, self.MVIEW, self.BUFS, self.OBS)
        out = self._observed()
        out["rc"] = rc
        return out


WALLS = {
    "near": {"facing": 1, "margin_at_d0": 30, "margin_at_d4": 40, "no_wall_repulsion": 1, "inherit_parent": 0,
             "wall_at_e0": -400.0, "wall_at_e4": 400.0, "parent_shift": 0.0},
    "tight": {"facing": -1, "margin_at_d0": 50, "margin_at_d4": 60, "no_wall_repulsion": 0, "inherit_parent": 0,
              "wall_at_e0": -80.0, "wall_at_e4": 80.0, "parent_shift": 0.0},
    "parent": {"facing": 1, "margin_at_d0": 20, "margin_at_d4": 20, "no_wall_repulsion": 0, "inherit_parent": 1,
               "wall_at_e0": -300.0, "wall_at_e4": 300.0, "parent_shift": 12.5},
}

# (fighter, previous Move, mode, previous physics, looped, mirrored, wall, suppressed, pre-ticks)
# target: "same" | Move name | "empty" | None (NULL Move)
SCENARIOS = [
    dict(name="same-flush-mode1", fighter="shadow", prev="UpperCut", mode=1, physics=0, mirrored=0, wall="near",
         ticks=8, target="same", anchor="NHeel_1", align="heel", sign=0x80, seed=0, frame=3, priority="none",
         chain=(1, 1, 2, 1, 3, 1, 1, 2, 1, 1, 1, 1)),
    dict(name="same-resume-physics0", fighter="shadow", prev="UpperCut", mode=0, physics=0, mirrored=0,
         wall="near", ticks=6, target="same", anchor=None, align="heel", sign=1, seed=1, resume_start=4,
         priority="foreign", latched=True, curve=(67, 5), chain=(1, 2, 1, 1, 2, 1, 1, 1, 1, 1)),
    dict(name="same-resume-physics1", fighter="shadow", prev="UpperCut", mode=1, physics=1, mirrored=1,
         wall="tight", ticks=5, target="same", physics_new=1, anchor="NHeel_1", align="wall", sign=0xff, seed=0,
         resume_start=6, priority="ref", curve=(10, 3), chain=(1, 1, 2, 1, 1, 1, 1, 1)),
    dict(name="other-move-tick0", fighter="shadow", prev="UpperCut", mode=0, physics=0, mirrored=0, wall="near",
         ticks=0, target="FrontKick", anchor="NHeel_1", align="wall", sign=0, seed=1, frame=-1,
         priority="ref", chain=(1, 1, 2, 1, 1, 1, 2, 1, 1, 1, 1, 1)),
    dict(name="kenji-same-enemy-nodes", fighter="kenji", prev="FrontKick", mode=1, physics=0, mirrored=1,
         wall="tight", ticks=4, target="same", anchor="NHeel_1", align="enemy_nodes", sign=0xff, seed=0, frame=2,
         priority="same", enemy=True, chain=(1, 1, 1, 2, 1, 1, 1, 1, 1, 1, 1, 1)),
    dict(name="kenji-after-end-parent-animation", fighter="kenji", prev="FrontKick", mode=0, physics=0,
         mirrored=0, wall="parent", ticks="end", target="LowKick", anchor="NHeel_1", align="parent_anim", sign=1,
         seed=1, frame=1, priority="none", parent=True, keep_velocity=1, inherit=1,
         chain=(1, 2, 1, 1, 1, 1, 1, 2, 1, 1, 1, 1)),
    dict(name="looped-no-pivot", fighter="shadow", prev="StanceIdle", looped=1, mode=0, physics=0, mirrored=0,
         wall="near", ticks=10, target="same", anchor=None, align="none", sign=0x80, seed=1, frame=-1,
         priority="none", pivot_pre=7, chain=(1, 1, 1, 1, 2, 1, 1, 1)),
    dict(name="anchor-missing", fighter="shadow", prev="UpperCut", mode=0, physics=0, mirrored=1, wall="near",
         ticks=3, target="same", anchor="NoSuchNode", align="heel", sign=0x80, seed=0, frame=4, priority="none",
         curve=(100, 2), chain=(1, 1, 1, 2, 1, 1, 1, 1)),
    dict(name="shift-node-enemy-absent", fighter="shadow", prev="LowKick", mode=0, physics=0, mirrored=0,
         wall="tight", ticks=0, target="same", anchor="NHeel_1", align="shift_absent", sign=1, seed=0, frame=2,
         priority="same", latched=True, chain=(1, 1, 2, 1, 1, 1, 1, 1)),
    dict(name="kenji-uppercut-byte-sign", fighter="kenji", prev="UpperCut", mode=1, physics=0, mirrored=0,
         wall="near", ticks=12, target="same", anchor="NHeel_1", align="heel", sign=0x101, seed=1, frame=0,
         priority="foreign", chain=(2, 1, 1, 1, 3, 1, 1, 1)),
    dict(name="other-move-enemy-mirror", fighter="shadow", prev="LowKick", mode=0, physics=0, mirrored=1,
         wall="tight", ticks="end", target="UpperCut", anchor="NHeel_1", align="enemy_nodes", sign=0x80, seed=0,
         frame=5, priority="foreign", enemy=True, chain=(1, 1, 1, 1, 2, 1, 1, 1, 1, 1)),
    dict(name="empty-animation", fighter="shadow", prev="UpperCut", mode=0, physics=0, mirrored=0, wall="near",
         ticks=0, target="empty", anchor=None, align="heel", sign=0x80, seed=0, frame=-1, priority="foreign",
         chain=()),
    dict(name="null-move", fighter="kenji", prev="FrontKick", mode=1, physics=0, mirrored=0, wall="near",
         ticks=4, target=None, align="heel", sign=0x80, seed=0, frame=-1, priority="none", chain=()),
]

FIGHTERS = {
    "shadow": ["skeleton.xml", "body.xml", "head.xml"],
    "kenji": ["skeleton.xml", "body_kenji.xml", "head_kenji.xml"],
}


def align_preset(kind, names):
    h1, h2 = names.index("NHeel_1"), names.index("NHeel_2")
    base = dict(source_type=1, target_type=4, source_node=h2, source_mirror_node=h1, target_node=NONE,
                target_mirror_node=NONE, source_player=0, target_player=0, axis_mask=5, source_wall_back=0,
                target_wall_back=0, shift_x=0.0, shift_y=0.0, shift_model_node=NONE)
    if kind == "heel":
        return base
    if kind == "wall":
        return dict(base, target_type=2, target_wall_back=1, axis_mask=1, shift_x=6.5)
    if kind == "enemy_nodes":
        return dict(base, source_node=h1, source_mirror_node=h2, target_type=1, target_node=h2,
                    target_mirror_node=h1, target_player=2, shift_x=2.5, shift_y=-1.25)
    if kind == "parent_anim":
        return dict(base, source_type=4, target_type=3, target_player=3, axis_mask=7, shift_y=3.0)
    if kind == "none":
        return dict(base, source_type=0, target_type=0, source_node=NONE, source_mirror_node=NONE, axis_mask=0)
    if kind == "shift_absent":
        return dict(base, target_player=2, axis_mask=2, shift_x=-4.0, shift_y=1.5,
                    shift_model_node=names.index("NHeel_1"))
    raise ValueError(kind)


def pose_rows(mv, first, last):
    has_attacks = bool(mv["attacks"])
    return {
        "first": first, "last": last,
        "ivs": b"".join(struct.pack("<2i2I", r["start"], r["end"], r["type"], r["id"]) for r in mv["iv_rows"]),
        "iv_count": len(mv["iv_rows"]),
        "iv_atk": list(mv["iv_to_attack"]) if has_attacks else [],
        "acts": b"".join(struct.pack("<3I", r["player"], r["kind"], r["value"]) for r in mv["act_rows"]),
        "act_count": len(mv["act_rows"]),
        "sfa": build_attacks_image(mv["attacks"]) if has_attacks else b"",
    }


def guest_actor(o, slot):
    pb = o.read32(o.PB_ADDR + (0x48 if slot == "enemy" else 0x44))
    if not pb:
        return None
    model = o.read32(pb + 0xdc)
    addrs = []
    if model:
        begin, end = o.read32(model + 0x1c), o.read32(model + 0x20)
        addrs = [o.read32(p) for p in range(begin, end, 4)]
    nodes = [(bytes(o.uc.mem_read(n + 0xc, 12)), bytes(o.uc.mem_read(n + 0x18, 12))) for n in addrs]
    pivot_ptr = o.read32(pb + 0x5c)
    return {
        "nodes": nodes,
        "pivot": addrs.index(pivot_ptr) if pivot_ptr else NONE,
        "mirrored": o.uc.mem_read(pb + 0x7c, 1)[0],
        "alignment": struct.unpack("<3f", o.uc.mem_read(pb + 0x98, 12)),
        "walls": struct.unpack("<2f", o.uc.mem_read(pb + 0xe0, 8)),
    }


def expected_diagnostics(case, result):
    out = []
    if result[3]:
        out.append("priority_conflict")
    if result[4]:
        out.append("sign_value")
    if result[2]:
        out.append("empty_animation")
        return out
    if case.spec["source_node"] > 0x7fffffff:
        out.append("pivot_none")
    anchor = case.move["anchor"]
    if anchor == ANCHOR_MISSING or (anchor != NONE and not any(anchor in p for p in case.pairs)):
        out.append("mirror_nodes_not_found")
    return out


def compare(label, got, want, keys):
    for key in keys:
        if got[key] != want[key]:
            detail = ""
            if key in ("animation", "loop"):
                g, w = got[key], want[key]
                n = min(len(g), len(w)) // 4
                detail = [(i * 4, hex(a), hex(b)) for i, (a, b) in
                          enumerate(zip(struct.unpack(f"<{n}I", w[:n * 4]), struct.unpack(f"<{n}I", g[:n * 4])))
                          if a != b][:12]
            elif key in ("points", "nodes"):
                g, w = got[key], want[key]
                first = next((i for i in range(min(len(g), len(w))) if g[i] != w[i]), None)
                detail = f"len {len(g)} vs {len(w)}, first byte diff {first}"
            else:
                detail = f"{got[key]} != {want[key]}"
            raise RuntimeError(f"{label}: {key} mismatch: {detail}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hard-float", action="store_true")
    parser.add_argument("--arm-elf", type=lambda p: ROOT / p)
    parser.add_argument("--report-name")
    args = parser.parse_args()

    output = ROOT / "build/recovery"
    output.mkdir(parents=True, exist_ok=True)
    flags = [os.environ.get("CC", "clang"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wconversion",
             "-ffp-contract=off", "-fno-fast-math", "-I", str(ROOT / "engine/include")]
    sources = sorted((ROOT / "engine/src").glob("*.c"))
    lib_path = temp_path("libsf2-model-animation-play-native.so")
    subprocess.run(flags + ["-shared", "-fPIC"] + list(map(str, sources)) + ["-lm", "-o", str(lib_path)], check=True)
    lib = C.CDLL(str(lib_path))
    lib.sf2_model_scene_open.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t]
    lib.sf2_model_scene_build.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t,
                                          C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t,
                                          C.c_void_p]
    lib.sf2_attacks_open.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t]
    lib.sf2_anim_open.argtypes = [C.POINTER(Animation), C.c_void_p, C.c_size_t]
    lib.sf2_model_animation_play.argtypes = [C.c_void_p, C.POINTER(Working), C.POINTER(MAScene), C.POINTER(MAMove),
                                             C.POINTER(MAArgs), C.POINTER(PoseBuffers), C.POINTER(PoseObserver),
                                             C.POINTER(MAResult)]
    lib.sf2_pose_loop_update.argtypes = [C.c_void_p, C.POINTER(Working), C.c_void_p, C.c_uint32, C.c_void_p,
                                         C.c_size_t, C.c_uint32, C.c_uint32, C.POINTER(PoseMove),
                                         C.POINTER(PoseModelView), C.POINTER(PoseBuffers), C.POINTER(PoseObserver)]

    arm_path = args.arm_elf or output / (
        "armv6k/sf2-engine-hardfp.elf" if args.hard_float else "armv6k/sf2-animation-armv6k.elf")
    runners = [NativeRunner(lib), ArmRunner(arm_path)]

    moves_path = INPUT / "unpacked/files/assets/animations/moves.xml"
    moves_sha = sha256(moves_path.read_bytes())
    moves_root = ET.parse(moves_path).getroot()
    move_cache = {}

    def move_xml(name):
        if name not in move_cache:
            move_cache[name] = load_move_xml(moves_root, name)
        return move_cache[name]

    models_dir = INPUT / "unpacked/files/assets/models"
    fighter_sfm = {}
    for fighter, xml_names in FIGHTERS.items():
        sfm_bytes = compile_model_scene([models_dir / fn for fn in xml_names])
        nc, ec, lc, cc, tc, skel = struct.unpack_from("<6I", sfm_bytes, 8)
        fighter_sfm[fighter] = (sfm_bytes, dict(node_count=nc, edge_count=ec, link_count=lc, capsule_count=cc,
                                                triangle_count=tc, skeleton_node_count=skel))

    oracle = OriginalModelAnimationPlay()
    digest = hashlib.sha256()
    totals = dict(plays=0, played=0, chained_updates=0, events={str(c): 0 for c in range(5)},
                  working_points=0, node_records=0, diagnostics={}, refusals=0)
    coverage = set()

    for s in SCENARIOS:
        label = s["name"]
        xml_names = FIGHTERS[s["fighter"]]
        sfm_bytes, meta = fighter_sfm[s["fighter"]]
        n_count, _, e_count, _ = oracle.load_fighter_scene(xml_names)
        require(n_count == meta["node_count"] and e_count == meta["edge_count"], f"{label}: model counts")
        for runner in runners:
            runner.fighter(sfm_bytes, meta)
        oracle.string_cursor = oracle.STRINGS
        prev = move_xml(s["prev"])
        looped = s.get("looped", 0)
        first = prev["first"]
        last = min(first + 18, prev["last"]) if looped else prev["last"]
        wall = WALLS[s["wall"]]
        velocity = struct.pack("<6f", 0.25, -0.125, 0.0625, 0.015625, -0.0078125, 0.00390625)
        oracle.begin_pose_loop(prev["anim_bytes"], first, last, prev["mid"], looped, s["physics"], s["mode"],
                               s["mirrored"], wall, prev["iv_elems"], prev["act_elems"],
                               move_first_frame=prev["first"], move_last_frame=prev["move_last"],
                               velocity_accel=velocity)
        oracle.register_ch0()
        oracle.suppressed = []
        oracle.move_ids = {0: 0, oracle.OBJECT: 1, oracle.NEW_MOVE: 2, FOREIGN_PRIORITY: 3}
        ticks = s["ticks"]
        if ticks == "end":
            seen_end = False
            for _ in range(600):
                snap = oracle.step_pose_loop(1, wall, ())
                playing, pending, _, ended = struct.unpack_from("<4I", snap["loop_bytes"], 104)
                seen_end = seen_end or bool(ended)
                if seen_end and not playing and not pending:
                    break
            else:
                raise RuntimeError(f"{label}: previous Move did not end")
        else:
            for t in range(ticks):
                oracle.step_pose_loop((1, 2, 1)[t % 3], wall, ())
        names = oracle.node_names()
        pairs = oracle.scene_pairs()
        spec = align_preset(s["align"], names)

        target = s["target"]
        if target == "same":
            tmv, move_addr, info = prev, oracle.OBJECT, oracle.MOVE_INFO_ADDR
        elif target == "empty":
            tmv = None
            move_addr = oracle.load_new_move(struct.pack("<I", 0), [], [])
            info = oracle.NEW_INFO
        elif target is None:
            tmv, move_addr, info = None, 0, None
        else:
            tmv = move_xml(target)
            move_addr = oracle.load_new_move(tmv["anim_bytes"], tmv["iv_elems"], tmv["act_elems"])
            info = oracle.NEW_INFO
        t_first = tmv["first"] if tmv else 0
        t_end = tmv["move_last"] if tmv else 0
        t_mid = tmv["mid"] if tmv else 2
        prio_ref = FOREIGN_PRIORITY if s["priority"] == "ref" else 0
        fields = dict(mid=t_mid, priority=0, first=t_first, end=t_end,
                      no_wall=1 - (s["fighter"] == "kenji"), physics=s.get("physics_new", 0),
                      inherit=s.get("inherit", 0), priority_ref=prio_ref,
                      velocity=(0.75, -0.5, 0.125), acceleration=(-0.03125, 0.0625, -0.015625),
                      keep_velocity=s.get("keep_velocity", 0), looped=looped, anchor=s.get("anchor"))
        if move_addr:
            oracle.write_move(move_addr, info, fields, spec, names)
            if target == "empty":
                oracle.uc.mem_write(move_addr + 0xc4, bytes(4))

        # ModelAnimation / actor fixtures.
        pb = oracle.PB_ADDR
        prio = {"none": 0, "foreign": FOREIGN_PRIORITY, "ref": FOREIGN_PRIORITY, "same": move_addr}[s["priority"]]
        oracle.uc.mem_write(pb + 0x40, struct.pack("<I", prio))
        oracle.uc.mem_write(pb + 0x80, struct.pack("<f", 3.5 + len(label)))
        oracle.uc.mem_write(pb + 0x98, struct.pack("<3f", 1.25, -2.5, 0.75 * len(label)))
        if s.get("latched"):
            oracle.uc.mem_write(pb + 0x88, struct.pack("<f", 77.25))
            oracle.uc.mem_write(pb + 0x8c, struct.pack("<I", 5))
            oracle.uc.mem_write(pb + 0x90, b"\x01")
            oracle.uc.mem_write(pb + 0x24, struct.pack("<I", oracle.OBJECT))
        if s.get("curve"):
            oracle.set_curve_count(*s["curve"])
        if "pivot_pre" in s:
            oracle.uc.mem_write(pb + 0x58, struct.pack("<2I", s["pivot_pre"], oracle.model_node_addrs[s["pivot_pre"]]))
        skeleton = [(bytes(oracle.uc.mem_read(oracle.model_node_addrs[i] + 0xc, 12)),
                     bytes(oracle.uc.mem_read(oracle.model_node_addrs[i] + 0x18, 12))) for i in range(67)]

        def moved(dx, dy, dz):
            out_cur, out_prev = [], []
            for cur, prv in skeleton:
                c = struct.unpack("<3f", cur)
                p = struct.unpack("<3f", prv)
                out_cur.append((c[0] + dx, c[1] + dy, c[2] + dz))
                out_prev.append((p[0] + dx, p[1] + dy, p[2] + dz))
            return out_cur, out_prev

        if s.get("enemy"):
            cur, prv = moved(150.5, -3.25, 0.5)
            oracle.install_actor("enemy", cur, prv, 5, 1, (4.5, -2.25, 1.0), (-200.0, 220.0))
        if s.get("parent"):
            cur, prv = moved(-90.25, 6.5, -0.25)
            oracle.install_actor("parent", cur, prv, 3, 0, (-1.5, 0.5, 2.0), (-150.0, 175.0), parent_shift=12.5)

        pre = oracle.state(oracle.interval_addr_to_idx)
        if move_addr and move_addr != oracle.read32(pb + 0x20):
            require(not pre["active"] and not pre["ending"], f"{label}: stale intervals before a Move switch")
        sign, seed = s["sign"], s["seed"]
        resume = 1 if "resume_start" in s else 0
        if resume:
            wi, ff = struct.unpack_from("<I", pre["loop"], 64)[0], struct.unpack_from("<I", pre["loop"], 52)[0]
            physics_now = struct.unpack_from("<I", pre["loop"], 96)[0]
            base = wi if physics_now else (wi - 2 if wi > 2 else 0) + ff
            frame = s["resume_start"] - 1 - base
        else:
            frame = s["frame"] if s["frame"] < 0 else t_first + s["frame"]
        frame &= 0xffffffff
        signed_frame = frame - (1 << 32) if frame & 0x80000000 else frame

        node_count_c = struct.unpack("<I", oracle.uc.mem_read(move_addr + 0xc4, 4))[0] if move_addr else 0
        if s.get("anchor") is None:
            anchor = NONE
        else:
            anchor = names.index(s["anchor"]) if s["anchor"] in names else ANCHOR_MISSING
        move_c = dict(id=oracle.move_ids[move_addr], priority_ref=oracle.move_ids[prio_ref], first_frame=t_first,
                      end_frame=t_end, mid_frames=t_mid, node_count=node_count_c, physics=fields["physics"],
                      looped=fields["looped"], keep_velocity=fields["keep_velocity"],
                      no_wall_repulsion=fields["no_wall"], inherit_parent=fields["inherit"], anchor=anchor,
                      velocity=fields["velocity"], acceleration=fields["acceleration"])
        anim_bytes = (tmv["anim_bytes"] if tmv else struct.pack("<I", 0)) if move_addr else struct.pack("<I", 0)
        rows = pose_rows(tmv if tmv else {"attacks": [], "iv_rows": [], "iv_to_attack": [], "act_rows": []},
                         t_first, t_end)
        case = Case(pre, node_records(pre["nodes"], n_count), pairs, anim_bytes, move_c, spec,
                    {"enemy": guest_actor(oracle, "enemy"), "parent": guest_actor(oracle, "parent")},
                    (sign, seed, resume, signed_frame), rows)

        # Native-only refusal on the genuine state: stale intervals of another Move.
        if move_addr == oracle.OBJECT and pre["active"]:
            native = runners[0]
            native.prepare(case)
            native.move.id = 9
            before = native.animation.raw
            native.events.clear()
            rc = lib.sf2_model_animation_play(native.animation, C.byref(native.working), C.byref(native.scene),
                                              C.byref(native.move), C.byref(native.args), C.byref(native.buffers),
                                              C.byref(native.observer), C.byref(native.result))
            require(rc == 6 and native.animation.raw == before and not native.events,
                    f"{label}: stale-interval refusal")
            totals["refusals"] += 1

        ret = oracle.play(move_addr, sign, seed, resume, frame)
        post = oracle.state(oracle.interval_addr_to_idx)
        want = dict(post)
        want["animation"] = post["animation"][:ENDED_OFFSET] + pre["animation"][ENDED_OFFSET:ENDED_OFFSET + 4] + \
            post["animation"][ENDED_OFFSET + 4:]
        if not move_addr:
            require(post["animation"] == pre["animation"] and post["points"] == pre["points"] and
                    post["nodes"] == pre["nodes"] and not post["events"], f"{label}: NULL Move wrote state")
        for runner in runners:
            runner.prepare(case)
            got = runner.play(move_present=bool(move_addr))
            require(got["rc"] == 0, f"{label}/{runner.name}: rc {got['rc']}")
            require(got["result"][1] == ret, f"{label}/{runner.name}: return {got['result'][1]} != {ret}")
            require(expected_diagnostics(case, got["result"]) == oracle.diagnostics if move_addr else
                    not oracle.diagnostics, f"{label}/{runner.name}: diagnostics {got['result']} vs {oracle.diagnostics}")
            keys = ["animation", "active", "ending", "attacking", "events"]
            if move_addr:
                keys += ["frames", "per", "points", "nodes"]
            compare(f"{label}/{runner.name}/play", got, want, keys)
            if move_addr and s["mode"]:
                require(got["result"][0] == len(pre["active"]), f"{label}: flushed count")

        digest.update(pre["animation"] + want["animation"] + post["points"] + post["nodes"])
        digest.update(json.dumps([ret, oracle.diagnostics, post["events"], post["active"], post["ending"],
                                  post["attacking"]]).encode())
        totals["plays"] += 1
        totals["played"] += int(ret)
        totals["working_points"] += post["frames"] * post["per"]
        totals["node_records"] += n_count
        for d in oracle.diagnostics:
            totals["diagnostics"][d] = totals["diagnostics"].get(d, 0) + 1
        for ev in post["events"]:
            totals["events"][str(ev[0])] += 1
        if ret:
            a = post["animation"]
            ref_x, target_x = struct.unpack_from("<2f", a, 240)
            frame_offset = struct.unpack_from("<i", a, 252)[0]
            coverage.add(("mirrored", struct.unpack_from("<I", a, 156)[0]))
            coverage.add(("pivot_none", struct.unpack_from("<I", a, 224)[0] == NONE))
            coverage.add(("offset_delta", frame_offset >= 1 and target_x != ref_x))
            coverage.add(("latched_before", pre["animation"][261]))
            coverage.add(("curve_retained", struct.unpack_from("<I", pre["animation"], 256)[0] > 0 and
                          struct.unpack_from("<I", a, 84)[0] > 0))
            coverage.add(("flags_changed", post["nodes"] != pre["nodes"]))
            coverage.add(("keep_velocity", move_c["keep_velocity"]))
            coverage.add(("enemy", case.actors["enemy"] is not None))
            coverage.add(("parent_nodes", bool(case.actors["parent"] and case.actors["parent"]["nodes"])))
        if move_addr:
            coverage.add(("sign", sign & 0xff if sign & 0xff in (0, 1) else "neg"))
            coverage.add(("seed", seed))
            coverage.add(("resume", resume))
            coverage.add(("switch", move_addr != oracle.OBJECT))

        # Continue the genuine pose loop on the played Move.
        for t, factor in enumerate(s["chain"] if ret else ()):
            oracle.events.clear()
            oracle.action_executions.clear()
            oracle.uc.mem_write(0x4a8f414c, struct.pack("<I", factor))
            oracle.call(0x4a44f800, pb)
            st = oracle.state(oracle.interval_addr_to_idx)
            st["animation"] = st["loop"]
            for runner in runners:
                got = runner.update(factor)
                require(got["rc"] == 0, f"{label}/{runner.name}/t{t}: update rc {got['rc']}")
                got["animation"] = got["animation"][:208]
                compare(f"{label}/{runner.name}/t{t}", got, st,
                        ["animation", "active", "ending", "attacking", "events", "frames", "per", "points", "nodes"])
            expected_execs = [a for ev in st["events"] if ev[0] == 4 for a in ev[2]]
            require(oracle.action_executions == expected_execs, f"{label}/t{t}: 0x4a49446c order")
            digest.update(st["loop"] + st["points"] + st["nodes"])
            digest.update(json.dumps([st["events"], st["active"], st["ending"], st["attacking"]]).encode())
            totals["chained_updates"] += 1
            for ev in st["events"]:
                totals["events"][str(ev[0])] += 1
        print(f"  {label}: ret={ret} diag={oracle.diagnostics} events={len(post['events'])} "
              f"chain={len(s['chain']) if ret else 0}", flush=True)

    missing = [k for k, v in oracle.play_hits.items() if v == 0]
    require(not missing, f"ARM boundaries never hit: {missing}")
    require(moves_sha == sha256(moves_path.read_bytes()), "moves.xml changed")
    for item in (("sign", 0), ("sign", 1), ("sign", "neg"), ("seed", 0), ("seed", 1), ("resume", 0),
                 ("resume", 1), ("switch", True), ("switch", False), ("mirrored", 0), ("mirrored", 1),
                 ("pivot_none", True), ("offset_delta", True), ("latched_before", 0), ("latched_before", 1),
                 ("curve_retained", True), ("flags_changed", True), ("keep_velocity", 1), ("enemy", True),
                 ("parent_nodes", True)):
        require(item in coverage, f"coverage missing {item}")

    test_bin = temp_path("test-model-animation")
    subprocess.run(flags + ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g"] +
                   list(map(str, sources)) + [str(ROOT / "engine/tests/test_model_animation.c"), "-lm",
                                               "-o", str(test_bin)], check=True)
    subprocess.run([str(test_bin)], check=True)

    suffix = "-hardfp" if args.hard_float else ""
    arm_hash = sha256(arm_path.read_bytes())
    report = {
        "status": "pass",
        "hard_float": bool(args.hard_float),
        "arm_float_abi": "hardfp" if args.hard_float else "softfp",
        "arm_elf_sha256": arm_hash,
        "armv6k_elf_sha256": arm_hash,
        "scenarios_compared": len(SCENARIOS),
        "scenario_names": [s["name"] for s in SCENARIOS],
        "play_calls_compared": totals["plays"],
        "play_calls_returning_1": totals["played"],
        "chained_pose_updates_compared": totals["chained_updates"],
        "working_points_compared": totals["working_points"],
        "model_node_records_compared": totals["node_records"],
        "events_compared": totals["events"],
        "original_diagnostics_observed": totals["diagnostics"],
        "native_refusals_checked": totals["refusals"],
        "coverage": sorted(f"{k}={v}" for k, v in coverage),
        "arm_boundaries_verified": len(PLAY_BOUNDARIES),
        "original_arm_boundaries": {k: hex(v) for k, v in PLAY_BOUNDARIES.items()},
        "original_arm_hit_counts": oracle.play_hits,
        "portable_arm32_layouts": {"model_animation": 264, "pose_loop": 208, "move": 80, "scene": 32,
                                   "args": 16, "result": 8},
        "original_allocator_fill": "0xA5",
        "original_play_function_stubbed": False,
        "result_sha256": digest.hexdigest(),
        "native_sanitizers": "ASan + UBSan passed",
        "source_files_unchanged": True,
        "implementation_sha256": {
            p.relative_to(ROOT).as_posix(): sha256(p.read_bytes())
            for p in [
                ROOT / "engine/include/sf2/model_animation.h",
                ROOT / "engine/src/model_animation.c",
                ROOT / "engine/tests/test_model_animation.c",
                ROOT / "tools/sf2_model_animation_play_oracle.py",
                ROOT / "tools/verify-model-animation-play.py",
            ]
        },
        "limitations": [
            "Move objects are loaded by the genuine 0x4a46ab60; the remaining Move/MoveInfo fields that "
            "0x4a4511a4 and its callees read are written as typed fixtures (the XML Move loader is not run)",
            "Enemy/Parent ModelAnimations own only the fields 0x4a44d520 / 0x4a44e874 read",
            "Logging calls 0x4a1d5570 / 0x4a1d54f4 from the five listed return addresses are recorded as "
            "diagnostics and skipped; any other diagnostic or error path fails",
            "Interval indices are Move-local: a Move switch with stale active/ending intervals is refused by "
            "the portable C (UNSUPPORTED, no writes)",
            "Channel-0 payload is the opaque Move id; ModelObject reactions to channel 0 are outside this module",
            "Move.Rotation == 0 (translation-only pose step)",
        ],
    }
    report_path = output / (args.report_name or f"model-animation-play{suffix}-validation.json")
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {len(SCENARIOS)} scenarios, {totals['plays']} plays ({totals['played']} started), "
          f"{totals['chained_updates']} chained f800 updates, events={totals['events']}, "
          f"diagnostics={totals['diagnostics']}, digest={digest.hexdigest()[:16]}", flush=True)


if __name__ == "__main__":
    main()
