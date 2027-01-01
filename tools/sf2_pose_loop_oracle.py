"""Genuine ARM oracle for full FUN_4a44f800 + FUN_4a44f1cc pose/event loop."""

import copy
import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR, UC_ARM_REG_PC,
)

from sf2_recovery import INPUT
from sf2_model_scene_oracle import OriginalModelSceneOracle


POSE_BOUNDARIES = {
    "pose_update": 0x4a44f800,
    "pose_physics_frame": 0x4a44f1cc,
    "pose_wall": 0x4a44e874,
    "pose_curve": 0x4a44dfa4,
    "pose_step": 0x4a44f5a0,
    "interval_dispatch": 0x4a44e40c,
    "interval_select": 0x4a46a290,
    "attack_bind_edges": 0x4a44e17c,
    "scene_edge_by_name": 0x4a49c61c,
    "action_dispatch": 0x4a44eff8,
    "action_matches": 0x4a452640,
    "subject_notify": 0x4a202560,
    "subject_dispatch": 0x4a202330,
    "model_on_actions": 0x4a49446c,
}


class OriginalPoseLoopOracle(OriginalModelSceneOracle):
    """Executes genuine SF2 1.9.38 ARM 0x4a44f800 / 0x4a44f1cc on real
    multi-file ModelScene (Shadow/Kenji) with real Attack/IntervalAnimation/
    Action objects and real Subject observers on channels 1, 2, 3, and 4.
    """

    PB_ADDR = 0x10040000
    PARENT_PB_ADDR = 0x10040400
    MOVE_INFO_ADDR = 0x10041000
    IV_PTRS_ADDR = 0x10042000
    ACT_PTRS_ADDR = 0x10042400
    ACT_VTABLE_ADDR = 0x10042800
    SUPP_SET_ADDR = 0x10043000
    MEMBER_ADDR = 0x10044000
    CONTEXT_ADDR = 0x10045000
    CURVE_SPANS_ADDR = 0x10046000
    XML_DOC_ADDR = 0x10048000
    XML_RES_ADDR = 0x10048100
    XML_HOLD_ADDR = 0x10048200
    XML_CHILD_ADDR = 0x10048300
    XML_ATTR_ADDR = 0x10048400
    XML_STR_ADDR = 0x10048500
    XML_PAIR_ADDR = 0x10048600

    STUB_CH1 = 0x10049000
    STUB_CH2 = 0x10049010
    STUB_CH3 = 0x10049020
    STUB_ACT_EXEC = 0x10049030

    def __init__(self):
        super().__init__()
        self.allocation_fill = 0xa5

        # Write real ARM `bx lr` thunks for observer leaf endpoints only
        self.uc.mem_write(self.STUB_CH1, b"\x1e\xff\x2f\xe1" * 16)
        self.uc.hook_add(UC_HOOK_CODE, self._on_ch1, begin=self.STUB_CH1, end=self.STUB_CH1)
        self.uc.hook_add(UC_HOOK_CODE, self._on_ch2, begin=self.STUB_CH2, end=self.STUB_CH2)
        self.uc.hook_add(UC_HOOK_CODE, self._on_ch3, begin=self.STUB_CH3, end=self.STUB_CH3)
        self.uc.hook_add(UC_HOOK_CODE, self._on_act_exec, begin=self.STUB_ACT_EXEC, end=self.STUB_ACT_EXEC)
        self.uc.hook_add(UC_HOOK_CODE, self._on_model_actions, begin=0x4a49446c, end=0x4a49446c)

        self.pose_hits = {name: 0 for name in POSE_BOUNDARIES}
        for name, addr in POSE_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._record_pose_hit, user_data=name, begin=addr, end=addr)

        self.events = []
        self.action_executions = []
        self.interval_addr_to_idx = {}
        self.action_addr_to_idx = {}
        self.edge_addr_to_idx = {}
        self.model_node_addrs = []
        self.skeleton_node_count = 0
        self.rearm_remaining = 0

    def _record_pose_hit(self, uc, address, size, name):
        self.pose_hits[name] += 1

    def _on_ch1(self, uc, address, size, ctx):
        if uc.reg_read(UC_ARM_REG_R0) != self.CONTEXT_ADDR:
            raise RuntimeError("ch1 bad this pointer")
        self.events.append((
            1, 0, (),
            uc.mem_read(self.PB_ADDR + 0x50, 1)[0],
            uc.mem_read(self.PB_ADDR + 0x51, 1)[0],
            uc.mem_read(self.PB_ADDR + 0x52, 1)[0],
        ))

    def _on_ch2(self, uc, address, size, ctx):
        if uc.reg_read(UC_ARM_REG_R0) != self.CONTEXT_ADDR:
            raise RuntimeError("ch2 bad this pointer")
        iv_addr = uc.reg_read(UC_ARM_REG_R1)
        idx = self.interval_addr_to_idx[iv_addr]
        self.events.append((
            2, idx, (),
            uc.mem_read(self.PB_ADDR + 0x50, 1)[0],
            uc.mem_read(self.PB_ADDR + 0x51, 1)[0],
            uc.mem_read(self.PB_ADDR + 0x52, 1)[0],
        ))

    def _on_ch3(self, uc, address, size, ctx):
        if uc.reg_read(UC_ARM_REG_R0) != self.CONTEXT_ADDR:
            raise RuntimeError("ch3 bad this pointer")
        iv_addr = uc.reg_read(UC_ARM_REG_R1)
        idx = self.interval_addr_to_idx[iv_addr]
        self.events.append((
            3, idx, (),
            uc.mem_read(self.PB_ADDR + 0x50, 1)[0],
            uc.mem_read(self.PB_ADDR + 0x51, 1)[0],
            uc.mem_read(self.PB_ADDR + 0x52, 1)[0],
        ))

    def _on_model_actions(self, uc, address, size, ctx):
        if uc.reg_read(UC_ARM_REG_R0) != self.CONTEXT_ADDR:
            raise RuntimeError("ch4 bad this pointer (ARM member adjustment)")
        vec_ptr = uc.reg_read(UC_ARM_REG_R1)
        begin, end, cap = struct.unpack("<3I", uc.mem_read(vec_ptr, 12))
        if not (begin <= end <= cap):
            raise RuntimeError("invalid Action vector in 0x4a49446c")
        indices = tuple(
            self.action_addr_to_idx[self.read32(p)]
            for p in range(begin, end, 4)
        )
        self.events.append((
            4, 0, indices,
            uc.mem_read(self.PB_ADDR + 0x50, 1)[0],
            uc.mem_read(self.PB_ADDR + 0x51, 1)[0],
            uc.mem_read(self.PB_ADDR + 0x52, 1)[0],
        ))
        if self.rearm_remaining > 0:
            self.rearm_remaining -= 1
            uc.mem_write(self.PB_ADDR + 0x52, b"\x01")

    def _on_act_exec(self, uc, address, size, ctx):
        if uc.reg_read(UC_ARM_REG_R1) != self.CONTEXT_ADDR:
            raise RuntimeError("Action vtable+8 received wrong model")
        act_addr = uc.reg_read(UC_ARM_REG_R0)
        self.action_executions.append(self.action_addr_to_idx[act_addr])

    def load_fighter_scene(self, xml_filenames):
        """Load genuine multi-file ModelScene (Shadow / Kenji) via 0x4a49ecd0 + 0x4a493134."""
        models_dir = INPUT / "unpacked/files/assets/models"
        asset_paths = [f"assets/models/{fn}" for fn in xml_filenames]
        xml_map = {f"assets/models/{fn}": (models_dir / fn).read_bytes() for fn in xml_filenames}
        self.create_and_load(asset_paths, xml_map)
        # Collect node and edge address maps
        n_begin, n_end = struct.unpack("<2I", self.uc.mem_read(self.SCENE_ADDR + 0x1c, 8))
        n_count = (n_end - n_begin) // 4
        self.model_node_addrs = list(struct.unpack(f"<{n_count}I", self.uc.mem_read(n_begin, n_count * 4)))
        self.skeleton_node_count = self.read32(self.SCENE_ADDR + 0xe0)

        e_begin, e_end = struct.unpack("<2I", self.uc.mem_read(self.SCENE_ADDR + 0x58, 8))
        e_count = (e_end - e_begin) // 4
        edge_addrs = struct.unpack(f"<{e_count}I", self.uc.mem_read(e_begin, e_count * 4))
        self.edge_addr_to_idx = {addr: i for i, addr in enumerate(edge_addrs)}

        primary_ptr = self.read32(self.SCENE_ADDR + 0x00)
        primary_idx = self.read32(primary_ptr + 0x2c) if primary_ptr else 0
        return n_count, self.skeleton_node_count, e_count, primary_idx

    def _parse_intervals_real(self, iv_elements):
        """Construct genuine IntervalAnimation / Attack guest objects via pugixml + ARM ctors."""
        addrs = []
        self.interval_addr_to_idx = {}
        for idx, elem in enumerate(iv_elements):
            wrapper = ET.Element("Intervals")
            wrapper.append(copy.deepcopy(elem))
            xml_bytes = ET.tostring(wrapper, encoding="utf-8")
            self.uc.mem_write(self.INPUT_ADDRESS, xml_bytes)
            self.call(0x4a239ad8, self.XML_DOC_ADDR)
            self.call(0x4a23a0cc, self.XML_RES_ADDR, self.XML_DOC_ADDR,
                      self.INPUT_ADDRESS, len(xml_bytes), 0x74, 0)
            if self.read32(self.XML_RES_ADDR):
                raise RuntimeError("interval XML parse failed")
            self.uc.mem_write(self.XML_STR_ADDR, b"Intervals\0Type\0\0")
            root = self.call(0x4a2387a4, self.XML_DOC_ADDR, self.XML_STR_ADDR)
            self.uc.mem_write(self.XML_HOLD_ADDR, struct.pack("<I", root))
            child_ptr = self.call(0x4a238970, self.XML_HOLD_ADDR)
            self.uc.mem_write(self.XML_CHILD_ADDR, struct.pack("<I", child_ptr))
            attr = self.call(0x4a238800, self.XML_CHILD_ADDR, self.XML_STR_ADDR + 10)
            self.uc.mem_write(self.XML_ATTR_ADDR, struct.pack("<I", attr))
            tname_ptr = self.call(0x4a238138, self.XML_ATTR_ADDR, self.XML_STR_ADDR + 15)
            tlen = len(self._read_cstr(tname_ptr).encode("utf-8"))
            self.uc.mem_write(self.XML_PAIR_ADDR, struct.pack("<3I", tname_ptr, tname_ptr + tlen, tname_ptr + tlen + 1))
            kind = self.call(0x4a47010c, self.XML_PAIR_ADDR)
            if kind == 4:  # Attack subclass (size 0xd4, real RTTI for __dynamic_cast in 0x4a44e17c)
                obj = self._alloc_guest(0xd4)
                self.call(0x4a47042c, obj)
                self.call(0x4a46fc3c, obj, self.XML_CHILD_ADDR)
                self.call(0x4a46fc80, obj)
            else:
                obj = self._alloc_guest(0x28)
                self.call(0x4a47005c, obj, kind)
                self.call(0x4a46fc3c, obj, self.XML_CHILD_ADDR)
                self.call(0x4a46fc80, obj)
            addrs.append(obj)
            self.interval_addr_to_idx[obj] = idx
        return addrs

    def _parse_actions_real(self, act_elements):
        """Construct genuine Action base objects via 0x4a452608 + 0x4a452464 with vtable+8 thunk."""
        self.uc.mem_write(self.ACT_VTABLE_ADDR, struct.pack("<3I", 0, 0, self.STUB_ACT_EXEC))
        addrs = []
        self.action_addr_to_idx = {}
        for idx, elem in enumerate(act_elements):
            wrapper = ET.Element("Actions")
            wrapper.append(copy.deepcopy(elem))
            xml_bytes = ET.tostring(wrapper, encoding="utf-8")
            self.uc.mem_write(self.INPUT_ADDRESS, xml_bytes)
            self.call(0x4a239ad8, self.XML_DOC_ADDR)
            self.call(0x4a23a0cc, self.XML_RES_ADDR, self.XML_DOC_ADDR,
                      self.INPUT_ADDRESS, len(xml_bytes), 0x74, 0)
            if self.read32(self.XML_RES_ADDR):
                raise RuntimeError("action XML parse failed")
            self.uc.mem_write(self.XML_STR_ADDR, b"Actions\0")
            root = self.call(0x4a2387a4, self.XML_DOC_ADDR, self.XML_STR_ADDR)
            self.uc.mem_write(self.XML_HOLD_ADDR, struct.pack("<I", root))
            child_ptr = self.call(0x4a238970, self.XML_HOLD_ADDR)
            self.uc.mem_write(self.XML_CHILD_ADDR, struct.pack("<I", child_ptr))
            obj = self._alloc_guest(0x28)
            self.call(0x4a452608, obj, 0)
            self.call(0x4a452464, obj, self.XML_CHILD_ADDR)
            # Install test vtable so 0x4a49446c executes real vtable+8 call
            self.uc.mem_write(obj, struct.pack("<I", self.ACT_VTABLE_ADDR))
            addrs.append(obj)
            self.action_addr_to_idx[obj] = idx
        return addrs

    def _build_suppressed_tree(self, suppressed):
        if not suppressed:
            return 0
        ordered = sorted(set(suppressed))
        header = self.SUPP_SET_ADDR + 0x10
        self.uc.mem_write(self.SUPP_SET_ADDR, struct.pack("<I", header))
        self.uc.mem_write(header, struct.pack("<5I", 0, self.SUPP_SET_ADDR + 0x100, 0, 0, 0))
        for i, kind in enumerate(ordered):
            addr = self.SUPP_SET_ADDR + 0x100 + i * 32
            self.uc.mem_write(addr, struct.pack(
                "<5I", 1,
                header if i == 0 else addr - 32,
                0,
                addr + 32 if i + 1 < len(ordered) else 0,
                kind,
            ))
        return self.SUPP_SET_ADDR

    def _prepare_working_in_place(self, data, first, last):
        """Run genuine 0x4a46ab60 + 0x4a46f764 without rewinding the monotonic heap."""
        self.uc.mem_write(self.OBJECT, bytes(0x170))
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        self.call(0x4a46ab60, self.OBJECT, self.INPUT_ADDRESS, len(data))
        self.uc.mem_write(self.OBJECT + 0x74, struct.pack("<I", first))
        self.uc.mem_write(self.OBJECT + 0x78, bytes([last]))
        working = 0x10008000
        self.uc.mem_write(working, struct.pack(
            "<12I", 0x4a8d0a80, 0, 0, 0, 0, 0,
            0x4a8d0ab0, 0, 0, 0, 0, 0,
        ))
        self.call(0x4a46f764, self.OBJECT, working, first)
        point_begin, point_end = self.read32(working + 28), self.read32(working + 32)
        return bytes(self.uc.mem_read(point_begin, point_end - point_begin))

    def begin_pose_loop(
        self,
        anim_bytes,
        first_frame,
        last_frame,
        mid_frames,
        looped,
        physics,
        mode,
        mirrored,
        wall_cfg,
        iv_elements,
        act_elements,
        suppressed=(),
        move_first_frame=None,
        move_last_frame=None,
        velocity_accel=None,
    ):
        """Prepare genuine playback + Move + ModelScene + Intervals + Actions + Subject."""
        if move_first_frame is None:
            move_first_frame = first_frame
        if move_last_frame is None:
            move_last_frame = last_frame

        # 1. Decode animation into working frames (0x4a46ab60 + 0x4a46f764)
        working_raw = self._prepare_working_in_place(anim_bytes, first_frame, last_frame)
        anim_nodes = struct.unpack_from("<I", anim_bytes, 5)[0]
        if anim_nodes > self.skeleton_node_count:
            raise RuntimeError("animation exceeds skeleton nodes")

        # Seed ModelScene's first anim_nodes positions from frame 2 (matching working pose)
        frame2 = working_raw[anim_nodes * 24:anim_nodes * 36]
        for i in range(anim_nodes):
            pt = frame2[i * 12:(i + 1) * 12]
            node_addr = self.model_node_addrs[i]
            self.uc.mem_write(node_addr + 0x0c, pt + pt)
            self.uc.mem_write(node_addr + 0x43, b"\x00")

        # 2. Seed history frames 0..1 using REAL 0x4a44de08 on our real ModelScene
        self.uc.mem_write(self.PB_ADDR, bytes(0x130))
        self.uc.mem_write(self.PB_ADDR + 0x20, struct.pack("<I", self.OBJECT))
        self.uc.mem_write(self.PB_ADDR + 0xdc, struct.pack("<I", self.SCENE_ADDR))
        self.uc.mem_write(self.PB_ADDR + 0xe8, bytes(self.uc.mem_read(0x10008000, 48)))
        self.uc.mem_write(self.OBJECT + 0x64, struct.pack("<H", mid_frames))
        self.call(0x4a44de08, self.PB_ADDR)
        point_begin = self.read32(self.PB_ADDR + 0x104)
        seeded_working = bytes(self.uc.mem_read(point_begin, len(working_raw)))

        # 3. Parse real IntervalAnimation / Attack and Action objects
        iv_addrs = self._parse_intervals_real(iv_elements)
        act_addrs = self._parse_actions_real(act_elements)
        supp_ptr = self._build_suppressed_tree(suppressed)

        # 4. Initialize MoveInfo (+0x94 of Move)
        self.uc.mem_write(self.MOVE_INFO_ADDR, bytes(0xc0))
        if iv_addrs:
            self.uc.mem_write(self.IV_PTRS_ADDR, struct.pack(f"<{len(iv_addrs)}I", *iv_addrs))
            self.uc.mem_write(self.MOVE_INFO_ADDR + 0x28, struct.pack(
                "<3I", self.IV_PTRS_ADDR,
                self.IV_PTRS_ADDR + len(iv_addrs) * 4,
                self.IV_PTRS_ADDR + len(iv_addrs) * 4,
            ))
        if act_addrs:
            self.uc.mem_write(self.ACT_PTRS_ADDR, struct.pack(f"<{len(act_addrs) + 1}I", *act_addrs, 0))
            self.uc.mem_write(self.MOVE_INFO_ADDR + 0x4c, struct.pack(
                "<3I", self.ACT_PTRS_ADDR,
                self.ACT_PTRS_ADDR + len(act_addrs) * 4,
                self.ACT_PTRS_ADDR + len(act_addrs) * 4,
            ))

        # 5. Populate Move fields (self.OBJECT)
        self.uc.mem_write(self.OBJECT + 0x64, struct.pack("<H", mid_frames))
        self.uc.mem_write(self.OBJECT + 0x74, struct.pack("<I", move_first_frame))
        self.uc.mem_write(self.OBJECT + 0x78, bytes([move_last_frame & 0xff]))
        self.uc.mem_write(self.OBJECT + 0x94, struct.pack("<I", self.MOVE_INFO_ADDR))
        self.uc.mem_write(self.OBJECT + 0x98, bytes([wall_cfg["no_wall_repulsion"] & 1, physics & 1]))
        self.uc.mem_write(self.OBJECT + 0xa4, bytes([wall_cfg["inherit_parent"] & 1]))
        self.uc.mem_write(self.OBJECT + 0x144, bytes(4))  # Rotation = 0

        # 6. Populate ModelAnimation playback (PB_ADDR) + REAL Subject (0x4a2024c4 / 0x4a2025c4)
        self.uc.mem_write(self.PB_ADDR, bytes(0x130))
        self.call(0x4a2024c4, self.PB_ADDR)
        # Register channels 1, 2, 3 (thunks) and 4 (REAL 0x4a49446c)
        for ch, fn in ((1, self.STUB_CH1), (2, self.STUB_CH2), (3, self.STUB_CH3), (4, 0x4a49446c)):
            self.uc.mem_write(self.MEMBER_ADDR, struct.pack("<3I", self.CONTEXT_ADDR + 0x114, fn, 0xfffffdd8))
            self.call(0x4a2025c4, self.PB_ADDR, ch, self.MEMBER_ADDR)

        self.uc.mem_write(self.PB_ADDR + 0x20, struct.pack("<I", self.OBJECT))
        if wall_cfg["inherit_parent"]:
            self.uc.mem_write(self.PARENT_PB_ADDR, bytes(0x130))
            self.uc.mem_write(self.PARENT_PB_ADDR + 0x94, struct.pack("<f", wall_cfg["parent_shift"]))
            self.uc.mem_write(self.PB_ADDR + 0x44, struct.pack("<I", self.PARENT_PB_ADDR))
        self.uc.mem_write(self.PB_ADDR + 0x4c, struct.pack("<I", supp_ptr))

        facing_byte = 0xff if wall_cfg["facing"] < 0 else (1 if wall_cfg["facing"] > 0 else 0)
        self.uc.mem_write(self.PB_ADDR + 0x50, bytes([1, 0, 0, 0, facing_byte]))
        self.uc.mem_write(self.PB_ADDR + 0x60, struct.pack(
            "<7I", first_frame, last_frame, 0, 0, 0xfffffffd, 0, 2000000000))
        self.uc.mem_write(self.PB_ADDR + 0x7c, bytes([mirrored & 1, looped & 1, 0, mode & 1]))
        if velocity_accel is not None:
            self.uc.mem_write(self.PB_ADDR + 0xb0, velocity_accel)
        self.uc.mem_write(self.PB_ADDR + 0xc8, struct.pack("<f", 1.0))
        self.uc.mem_write(self.PB_ADDR + 0xd0, struct.pack(
            "<2i", wall_cfg["margin_at_d0"], wall_cfg["margin_at_d4"]))
        self.uc.mem_write(self.PB_ADDR + 0xdc, struct.pack("<I", self.SCENE_ADDR))
        self.uc.mem_write(self.PB_ADDR + 0xe0, struct.pack(
            "<2f", wall_cfg["wall_at_e0"], wall_cfg["wall_at_e4"]))
        self.uc.mem_write(self.PB_ADDR + 0xe8, bytes(self.uc.mem_read(0x10008000, 48)))

        self.uc.mem_write(self.CURVE_SPANS_ADDR, bytes(anim_nodes * 12))
        self.uc.mem_write(self.PB_ADDR + 0x118, struct.pack(
            "<3I", self.CURVE_SPANS_ADDR,
            self.CURVE_SPANS_ADDR + anim_nodes * 12,
            self.CURVE_SPANS_ADDR + anim_nodes * 12,
        ))
        self.uc.mem_write(self.PB_ADDR + 0x124, struct.pack("<I", 2000000000))
        self.anim_nodes = anim_nodes
        self.rearm_remaining = 0
        return seeded_working, frame2, anim_nodes

    def _snapshot(self, wall_cfg, suppressed):
        pb = self.PB_ADDR
        step = (
            bytes(self.uc.mem_read(pb + 0xa4, 40)) +
            bytes(self.uc.mem_read(pb + 0x124, 8)) +
            bytes(self.uc.mem_read(pb + 0x53, 1)) + bytes(3)
        )
        fields = [self.read32(pb + off) for off in (0x60, 0x64, 0x68, 0x6c, 0x70, 0x74, 0x78, 0x8c)]
        spans = self.read32(pb + 0x118)
        fields.append((self.read32(spans + 4) - self.read32(spans)) // 12)
        fields += [
            struct.unpack("<H", self.uc.mem_read(self.OBJECT + 0x64, 2))[0],
            self.uc.mem_read(pb + 0x7d, 1)[0],
            self.uc.mem_read(self.OBJECT + 0x99, 1)[0],
            self.uc.mem_read(pb + 0x7f, 1)[0],
            self.uc.mem_read(pb + 0x50, 1)[0],
            self.uc.mem_read(pb + 0x51, 1)[0],
            self.uc.mem_read(pb + 0x52, 1)[0],
            int(any(e[0] == 1 for e in self.events)),
        ]
        player_bytes = step + struct.pack("<17I", *fields)

        wall_shift = struct.unpack("<f", self.uc.mem_read(pb + 0x94, 4))[0]
        wall_bytes = struct.pack(
            "<3i2I4f",
            wall_cfg["facing"], wall_cfg["margin_at_d0"], wall_cfg["margin_at_d4"],
            wall_cfg["no_wall_repulsion"], wall_cfg["inherit_parent"],
            wall_cfg["wall_at_e0"], wall_cfg["wall_at_e4"], wall_cfg["parent_shift"],
            wall_shift,
        )

        # Read live active intervals (+0x08..+0x0c), ending (+0x14..+0x18), attacking edges (+0x28..+0x2c)
        def read_vec(off, mapper):
            b, e = struct.unpack("<2I", self.uc.mem_read(pb + off, 8))
            if b == e:
                return []
            return [mapper[self.read32(p)] for p in range(b, e, 4)]

        active = read_vec(0x08, self.interval_addr_to_idx)
        ending = read_vec(0x14, self.interval_addr_to_idx)
        attacking = read_vec(0x28, self.edge_addr_to_idx)

        mirrored = self.uc.mem_read(pb + 0x7c, 1)[0]
        supp_padded = list(suppressed) + [0] * (8 - len(suppressed))
        tail_bytes = struct.pack(
            "<5I8I",
            mirrored, len(active), len(ending), len(attacking), len(suppressed),
            *supp_padded,
        )
        loop_bytes = player_bytes + wall_bytes + tail_bytes

        pose = b"".join(
            bytes(self.uc.mem_read(self.model_node_addrs[i] + 0x0c, 24))
            for i in range(self.anim_nodes)
        )
        active_frames = (self.read32(pb + 0xf0) - self.read32(pb + 0xec)) // 12
        return {
            "loop_bytes": loop_bytes,
            "pose": pose,
            "working_frames": active_frames,
            "active": active,
            "ending": ending,
            "attacking": attacking,
            "events": list(self.events),
            "action_executions": list(self.action_executions),
        }

    def step_pose_loop(self, factor, wall_cfg, suppressed, rearm_count=0):
        self.events.clear()
        self.action_executions.clear()
        self.rearm_remaining = rearm_count
        self.uc.mem_write(0x4a8f414c, struct.pack("<I", factor))
        self.call(0x4a44f800, self.PB_ADDR)
        return self._snapshot(wall_cfg, suppressed)

    def step_physics_frame(self, wall_cfg, suppressed, rearm_count=0):
        self.events.clear()
        self.action_executions.clear()
        self.rearm_remaining = rearm_count
        self.call(0x4a44f1cc, self.PB_ADDR)
        return self._snapshot(wall_cfg, suppressed)
