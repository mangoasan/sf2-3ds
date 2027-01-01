"""Original ARM oracle for ModelScene lifecycle, multi-file load, physics, and visuals."""

import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_SP, UC_ARM_REG_PC, UC_ARM_REG_LR,
)
from sf2_recovery import OriginalLoader, INPUT


BOUNDARIES = {
    "model_scene_ctor": 0x4a49ecd0,
    "model_scene_load_files": 0x4a493134,
    "model_scene_nodes": 0x4a49238c,
    "model_scene_macro_finalize": 0x4a49ca24,
    "model_scene_edges": 0x4a4924c8,
    "model_scene_capsule": 0x4a48e0dc,
    "model_scene_triangle": 0x4a48e660,
    "model_scene_primary_node": 0x4a49c99c,
    "model_scene_total_mass": 0x4a49c6ac,
    "model_scene_mirror_pairs": 0x4a49d344,
    "model_scene_shift": 0x4a49c81c,
    "model_scene_sync_prev": 0x4a49d5dc,
    "physics_ctor": 0x4a49f374,
    "physics_update": 0x4a49f8e8,
    "physics_verlet": 0x4a49f410,
    "node_integrate": 0x4a48c510,
    "physics_constraints": 0x4a49f6b0,
    "physics_floor_wall": 0x4a49f578,
    "edge_relax": 0x4a48aaf8,
    "model_scene_update_com": 0x4a49c714,
    "model_scene_update_macros": 0x4a49d624,
    "capsule_endpoints": 0x4a48b04c,
    "segment_midpoint": 0x4a21ba30,
    "segment_length": 0x4a21b9a0,
    "segment_vector": 0x4a21b9f4,
    "vector_angle_deg": 0x4a21bdc4,
    "renderer_pack_triangles": 0x4a4a8ee4,
    "model_scene_dtor": 0x4a49f134,
    "model_scene_clear": 0x4a49d350,
    "ccobject_retain": 0x4a032ddc,
    "ccobject_release": 0x4a032db4,
}


def f32_bits(value):
    return struct.unpack("<I", struct.pack("<f", value))[0]


class OriginalModelSceneOracle(OriginalLoader):
    """Executes genuine SF2 1.9.38 ARM ModelScene, Physics, and Renderer geometry.

    Explicitly documented boundaries:
      - Heap new/delete arena (never hooks realloc 0x4a78c88c / 0x4a78f420)
      - 0x4a48fcf8 decimal index -> C++ string (iostream locale not initialized)
      - 0x4a19013c CCSprite::create('textures/misc/pixel.png', -1) explicit
        graphics adapter returning a guest sprite with vtable slots +0x08/+0x40/+0xe4
      - 0x4a905564 XML cache pre-populated via genuine pugixml 0x4a239ad8/0x4a23a0cc
        so 0x4a48e810 executes unhooked during 0x4a493134
    """

    SPRITE_VTABLE = 0x10002400
    SPRITE_OBJ = 0x10002600
    STUB_DELETE = 0x10002800
    STUB_SET_SCALE = 0x10002810
    STUB_IS_RUNNING = 0x10002820
    SCENE_ADDR = 0x10006000
    PHYSICS_ADDR = 0x10006400
    RENDERER_ADDR = 0x10006800
    ENTRY_ADDR = 0x10006c00
    SEG_ADDR = 0x10007000
    SCRATCH_ADDR = 0x10007400
    XML_BUF_ADDR = 0x10300000

    def __init__(self):
        super().__init__(INPUT / "ShadowFight2.elf")
        # Expand arena to 16 MB for repeated multi-file XML parses without reclaiming
        self.uc.mem_map(0x20400000, 0x00c00000)
        self._arena_limit = 0x21000000

        # Hook delete/free (NEVER realloc 0x4a78c88c / 0x4a78f420)
        for addr in (0x4a78ac98, 0x4a78f404):
            self.uc.hook_add(UC_HOOK_CODE, self.free, begin=addr, end=addr)

        # Documented adapters
        self.uc.hook_add(UC_HOOK_CODE, self._number_string, begin=0x4a48fcf8, end=0x4a48fcf8)
        self.uc.hook_add(UC_HOOK_CODE, self._create_sprite, begin=0x4a19013c, end=0x4a19013c)

        # Mock CCSprite vtable hooks
        self.uc.mem_write(self.STUB_DELETE, b"\x1e\xff\x2f\xe1" * 16)
        self.uc.hook_add(UC_HOOK_CODE, self._sprite_delete, begin=self.STUB_DELETE, end=self.STUB_DELETE)
        self.uc.hook_add(UC_HOOK_CODE, self._sprite_set_scale, begin=self.STUB_SET_SCALE, end=self.STUB_SET_SCALE)
        self.uc.hook_add(UC_HOOK_CODE, self._sprite_is_running, begin=self.STUB_IS_RUNNING, end=self.STUB_IS_RUNNING)

        # Track executed original boundaries
        self.hit_counts = {name: 0 for name in BOUNDARIES}
        for name, addr in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._record_hit, user_data=name, begin=addr, end=addr)

        self.xml_files = {}
        self.sprite_events = []
        self.sprite_is_running = 0
        self.formatted_indices = 0
        self.xml_loads = 0
        self._xml_cursor = self.XML_BUF_ADDR

    def call(self, address, *args):
        for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1,
                                    UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.reg32_write(register, value)
        if len(args) > 4:
            self.uc.mem_write(self.STACK, struct.pack(f"<{len(args) - 4}I", *(v & 0xffffffff for v in args[4:])))
        self.reg32_write(UC_ARM_REG_SP, self.STACK)
        self.reg32_write(UC_ARM_REG_LR, self.STOP)
        self.uc.emu_start(address, self.STOP, count=1_000_000_000)
        if self.reg32_read(UC_ARM_REG_PC) != self.STOP:
            raise RuntimeError("instruction budget exhausted")
        return self.reg32_read(UC_ARM_REG_R0)

    def _record_hit(self, uc, address, size, name):
        self.hit_counts[name] += 1

    def allocate(self, uc, address, size, context):
        count = self.reg32_read(UC_ARM_REG_R0)
        result = self._heap
        new_heap = (result + (count if count > 1 else 1) + 15) & ~15
        if new_heap > self._arena_limit:
            raise RuntimeError("model-scene arena exhausted")
        self._heap = new_heap
        if self.allocation_fill:
            uc.mem_write(result, bytes([self.allocation_fill]) * count)
        if new_heap > self._dirty_hi:
            self._dirty_hi = new_heap
        self.allocations.append(count)
        self.reg32_write(UC_ARM_REG_R0, result)
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def _alloc_guest(self, size):
        ptr = self._heap
        new_heap = (ptr + max(size, 1) + 15) & ~15
        if new_heap > self._arena_limit:
            raise RuntimeError("model-scene guest alloc exhausted")
        self._heap = new_heap
        if new_heap > self._dirty_hi:
            self._dirty_hi = new_heap
        return ptr

    def _write_cpp_string(self, addr, text):
        raw = text.encode("utf-8") + b"\0"
        buf = self._alloc_guest(len(raw))
        self.uc.mem_write(buf, raw)
        self.uc.mem_write(addr, struct.pack("<3I", buf, buf + len(raw) - 1, buf + len(raw)))

    def _read_cstr(self, addr):
        out = bytearray()
        while True:
            b = bytes(self.uc.mem_read(addr + len(out), 1))[0]
            if b == 0:
                break
            out.append(b)
        return out.decode("utf-8")

    def _read_cpp_string(self, addr):
        begin, end = struct.unpack("<2I", self.uc.mem_read(addr, 8))
        return bytes(self.uc.mem_read(begin, end - begin)).decode("utf-8") if begin != end else ""

    def _read_vector(self, addr):
        begin, end = struct.unpack("<2I", self.uc.mem_read(addr, 8))
        return [self.read32(p) for p in range(begin, end, 4)]

    def _number_string(self, uc, address, size, context):
        output = self.reg32_read(UC_ARM_REG_R0)
        value = self.reg32_read(UC_ARM_REG_R1)
        signed = value if value < 0x80000000 else value - 0x100000000
        self._write_cpp_string(output, str(signed))
        self.formatted_indices += 1
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def _create_sprite(self, uc, address, size, context):
        path = self._read_cstr(self.reg32_read(UC_ARM_REG_R0))
        arg1 = self.reg32_read(UC_ARM_REG_R1)
        # Set up mock CCSprite vtable and object (refcount at +0x0c starts at 1)
        vt = bytearray(0x100)
        struct.pack_into("<I", vt, 0x08, self.STUB_DELETE)
        struct.pack_into("<I", vt, 0x40, self.STUB_SET_SCALE)
        struct.pack_into("<I", vt, 0xe4, self.STUB_IS_RUNNING)
        uc.mem_write(self.SPRITE_VTABLE, bytes(vt))
        uc.mem_write(self.SPRITE_OBJ, struct.pack("<4I", self.SPRITE_VTABLE, 0, 0, 1))
        self.sprite_events.append(("create", path, arg1))
        self.reg32_write(UC_ARM_REG_R0, self.SPRITE_OBJ)
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def _sprite_set_scale(self, uc, address, size, context):
        obj = self.reg32_read(UC_ARM_REG_R0)
        scale_bits = self.reg32_read(UC_ARM_REG_R1)
        self.sprite_events.append(("set_scale", obj, scale_bits))
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def _sprite_is_running(self, uc, address, size, context):
        self.sprite_events.append(("is_running", self.sprite_is_running))
        self.reg32_write(UC_ARM_REG_R0, self.sprite_is_running)
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def _sprite_delete(self, uc, address, size, context):
        obj = self.reg32_read(UC_ARM_REG_R0)
        self.sprite_events.append(("delete", obj))
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def _populate_xml_cache(self, xml_map):
        """Parse every original XML with genuine pugixml (0x4a239ad8 + 0x4a23a0cc)
        and populate the original cache vector at 0x4a905564 so 0x4a48e810 runs
        unhooked during 0x4a493134."""
        doc_ptrs = []
        parse_res = self.SCRATCH_ADDR
        for path, data in xml_map.items():
            doc = self._alloc_guest(0xdc)
            self.uc.mem_write(doc, bytes(0xdc))
            self.call(0x4a239ad8, doc)
            buf = self._xml_cursor
            self._xml_cursor = (buf + len(data) + 15) & ~15
            if self._xml_cursor > 0x107f0000:
                raise RuntimeError("XML staging buffer exhausted")
            self.uc.mem_write(buf, data)
            self.uc.mem_write(parse_res, bytes(16))
            self.call(0x4a23a0cc, parse_res, doc, buf, len(data), 0x74, 0)
            if self.read32(parse_res) != 0:
                raise RuntimeError(f"original pugixml rejected {path}")
            self._write_cpp_string(doc + 0xc8, path)
            self.uc.mem_write(doc + 0xd4, struct.pack("<2I", 1, 0))
            doc_ptrs.append(doc)
            self.xml_loads += 1
        vec_buf = self._alloc_guest(max(len(doc_ptrs) * 4, 4))
        for i, dp in enumerate(doc_ptrs):
            self.uc.mem_write(vec_buf + i * 4, struct.pack("<I", dp))
        end_ptr = vec_buf + len(doc_ptrs) * 4
        self.uc.mem_write(0x4a905564, struct.pack("<3I", vec_buf, end_ptr, end_ptr))

    def reset_env(self, primary_name="NPivot", gravitation=0.4, friction=0.2,
                  iterations=2, left_wall=-400.0, right_wall=400.0, time_scale=1):
        self.allocations = []
        self.sprite_events = []
        self._xml_cursor = self.XML_BUF_ADDR
        # Clear global XML cache vector at 0x4a905564
        self.uc.mem_write(0x4a905564, bytes(12))
        # Initialize static guard & PivotNode string returned by 0x4a6b2764
        self.uc.mem_write(0x4a90ce94, struct.pack("<I", 1))
        self._write_cpp_string(0x4a90ce98, primary_name)
        # Initialize 0x4a8f96ec = (1.0f, 0.0f) used by 0x4a15c780 -> 0x4a21bdc4
        self.uc.mem_write(0x4a8f96ec, struct.pack("<2f", 1.0, 0.0))
        # Initialize _CenterOfMass_ zero vector 0x4a9056d0
        self.uc.mem_write(0x4a9056d0, struct.pack("<3f", 0.0, 0.0, 0.0))
        # Initialize physics settings globals
        self.uc.mem_write(0x4a90c1a0, struct.pack("<f", gravitation))
        self.uc.mem_write(0x4a90c1a4, struct.pack("<i", iterations))
        self.uc.mem_write(0x4a90c1a8, struct.pack("<f", friction))
        self.uc.mem_write(0x4a8f414c, struct.pack("<I", time_scale))
        self.uc.mem_write(0x4a90c9dc, struct.pack("<f", left_wall))
        self.uc.mem_write(0x4a90c9e0, struct.pack("<f", right_wall))

    def create_and_load(self, asset_paths, xml_map, primary_name="NPivot",
                        gravitation=0.4, friction=0.2, iterations=2,
                        left_wall=-400.0, right_wall=400.0, time_scale=1):
        self.xml_files = dict(xml_map)
        self.reset_env(primary_name, gravitation, friction, iterations,
                       left_wall, right_wall, time_scale)
        # Populate genuine pugixml cache at 0x4a905564 for requested XML files
        needed = {p: xml_map[p] for p in asset_paths if p in xml_map}
        self._populate_xml_cache(needed)
        # 1. Construct ModelScene (0x4a49ecd0)
        self.uc.mem_write(self.SCENE_ADDR, bytes(0x110))
        self.call(0x4a49ecd0, self.SCENE_ADDR)
        # 2. Build std::vector<std::string> of asset_paths
        n = len(asset_paths)
        vec_buf = self._alloc_guest(max(n * 12, 12))
        for i, p in enumerate(asset_paths):
            self._write_cpp_string(vec_buf + i * 12, p)
        vec_hdr = self.SCRATCH_ADDR + 0x100
        self.uc.mem_write(vec_hdr, struct.pack("<3I", vec_buf, vec_buf + n * 12, vec_buf + n * 12))
        # 3. Call genuine 0x4a493134(scene, &vec_hdr)
        self.call(0x4a493134, self.SCENE_ADDR, vec_hdr)
        # 4. Construct genuine Physics (0x4a49f374) and bind walls/ragdoll
        self.uc.mem_write(self.PHYSICS_ADDR, bytes(0x40))
        self.call(0x4a49f374, self.PHYSICS_ADDR, self.SCENE_ADDR)
        # In 0x4a49f374, +0x10/+0x14 are initialized to 0 and set separately by Fight;
        # set explicit walls so both wall-enabled and wall-disabled paths are tested.
        self.uc.mem_write(self.PHYSICS_ADDR + 0x10, struct.pack("<2f", left_wall, right_wall))
        return self.snapshot_scene()

    def set_physics_params(self, gravitation, friction, iterations, left_wall,
                           right_wall, time_scale, ragdoll_active, shock_mode):
        self.uc.mem_write(0x4a90c1a0, struct.pack("<f", gravitation))
        self.uc.mem_write(0x4a8f414c, struct.pack("<I", time_scale))
        self.uc.mem_write(self.PHYSICS_ADDR + 0x08, struct.pack("<f", friction))
        self.uc.mem_write(self.PHYSICS_ADDR + 0x0c, struct.pack("<i", iterations))
        self.uc.mem_write(self.PHYSICS_ADDR + 0x10, struct.pack("<2f", left_wall, right_wall))
        self.uc.mem_write(self.PHYSICS_ADDR + 0x24, bytes([ragdoll_active & 0xff]))
        self.uc.mem_write(self.SCENE_ADDR + 0xe4, bytes([shock_mode & 0xff]))

    def write_node_poses(self, poses, set_animated_flag=True):
        """Write (pos_xyz, prev_xyz) for the first len(poses) nodes in guest scene."""
        node_ptrs = self._read_vector(self.SCENE_ADDR + 0x1c)
        for i, (pos, prev) in enumerate(poses):
            p = node_ptrs[i]
            self.uc.mem_write(p + 0x0c, struct.pack("<3f3f", *pos, *prev))
            if set_animated_flag:
                self.uc.mem_write(p + 0x43, b"\x01")

    def shift(self, target_xyz, ref_node_index=None):
        tgt = self.SCRATCH_ADDR + 0x200
        self.uc.mem_write(tgt, struct.pack("<3f", *target_xyz))
        ref_ptr = 0
        if ref_node_index is not None:
            ref_ptr = self._read_vector(self.SCENE_ADDR + 0x1c)[ref_node_index]
        self.call(0x4a49c81c, self.SCENE_ADDR, tgt, ref_ptr)

    def sync_previous(self):
        self.call(0x4a49d5dc, self.SCENE_ADDR)

    def physics_step(self):
        self.call(0x4a49f8e8, self.PHYSICS_ADDR)

    def update_com(self):
        self.call(0x4a49c714, self.SCENE_ADDR)

    def update_macros(self):
        self.call(0x4a49d624, self.SCENE_ADDR)

    def build_visuals(self):
        """Execute genuine 0x4a48b04c + 0x4a21ba30 + 0x4a21b9a0 + 0x4a21b9f4 + 0x4a21bdc4
        for every Capsule, and genuine 0x4a4a8ee4 for all Triangles."""
        caps_out = []
        cap_ptrs = self._read_vector(self.SCENE_ADDR + 0x64)
        # Segment storage: +0x00 vtable, +0x04 ptr p1, +0x08 ptr p2
        seg_p1 = self.SEG_ADDR + 0x20
        seg_p2 = self.SEG_ADDR + 0x30
        mid_addr = self.SEG_ADDR + 0x40
        vec_addr = self.SEG_ADDR + 0x50
        self.uc.mem_write(self.SEG_ADDR, struct.pack("<3I", 0, seg_p1, seg_p2))
        for cp in cap_ptrs:
            self.call(0x4a48b04c, cp, self.SEG_ADDR)
            self.call(0x4a21ba30, mid_addr, self.SEG_ADDR)
            len_bits = self.call(0x4a21b9a0, self.SEG_ADDR)
            self.call(0x4a21b9f4, vec_addr, self.SEG_ADDR)
            ang_bits = self.call(0x4a21bdc4, 0x4a8f96ec, vec_addr) ^ 0x80000000
            diam_bits = self.read32(cp + 0x2c)
            p1 = bytes(self.uc.mem_read(seg_p1, 12))
            p2 = bytes(self.uc.mem_read(seg_p2, 12))
            mid = bytes(self.uc.mem_read(mid_addr, 12))
            caps_out.append(p1 + p2 + mid + struct.pack("<3I", len_bits, ang_bits, diam_bits))

        # Execute genuine 0x4a4a8ee4(renderer, entry)
        self.uc.mem_write(self.RENDERER_ADDR, bytes(0x180))
        self.uc.mem_write(self.ENTRY_ADDR, struct.pack("<I", self.SCENE_ADDR))
        self.call(0x4a4a8ee4, self.RENDERER_ADDR, self.ENTRY_ADDR)
        tri_vert_count = self.read32(self.RENDERER_ADDR + 0x148)
        tri_buf = self.read32(self.RENDERER_ADDR + 0x14c)
        tri_bytes = bytes(self.uc.mem_read(tri_buf, tri_vert_count * 8)) if tri_vert_count else b""
        return b"".join(caps_out), tri_bytes

    def destroy_scene(self, is_running=0):
        self.sprite_is_running = is_running
        ref_before = self.read32(self.SPRITE_OBJ + 0x0c)
        doc_ptrs = self._read_vector(self.SCENE_ADDR + 0xf8)
        doc_refs_before = [self.read32(d + 0xd8) for d in doc_ptrs]
        self.call(0x4a49f134, self.SCENE_ADDR)
        ref_after = self.read32(self.SPRITE_OBJ + 0x0c)
        doc_refs_after = [self.read32(d + 0xd8) for d in doc_ptrs]
        return {
            "ref_before": ref_before,
            "ref_after": ref_after,
            "doc_refs_before": doc_refs_before,
            "doc_refs_after": doc_refs_after,
        }

    def snapshot_scene(self):
        node_ptrs = self._read_vector(self.SCENE_ADDR + 0x1c)
        node_idx = {p: i for i, p in enumerate(node_ptrs)}
        nodes = []
        for p in node_ptrs:
            interned = self.read32(p + 0x24)
            node = {
                "name": self._read_cpp_string(interned),
                "state": bytes(self.uc.mem_read(p + 0x0c, 24)),
                "mass_attenuation": bytes(self.uc.mem_read(p + 0x30, 8)),
                "flags": bytes(self.uc.mem_read(p + 0x38, 12)),
                "type": self.read32(p + 0x28),
            }
            nodes.append(node)
        edge_ptrs = self._read_vector(self.SCENE_ADDR + 0x58)
        edges = []
        for p in edge_ptrs:
            edges.append({
                "name": self._read_cpp_string(p + 0x1c),
                "ends": (node_idx[self.read32(p + 0x48)], node_idx[self.read32(p + 0x4c)]),
                "length_bits": self.read32(p + 0x50),
                "flags": bytes(self.uc.mem_read(p + 0x64, 2)),
            })
        cap_ptrs = self._read_vector(self.SCENE_ADDR + 0x64)
        # Map (end1_pos_ptr, end2_pos_ptr) -> edge matching
        capsules = []
        for p in cap_ptrs:
            capsules.append({
                "name": self._read_cpp_string(p + 0x10),
                "end1_node": node_idx[self.read32(p + 0x04) - 0x0c],
                "end2_node": node_idx[self.read32(p + 0x08) - 0x0c],
                "params": bytes(self.uc.mem_read(p + 0x1c, 20)),  # r1, r2, m1, m2, diam
            })
        tri_ptrs = self._read_vector(self.SCENE_ADDR + 0x70)
        triangles = []
        for p in tri_ptrs:
            triangles.append({
                "name": self._read_cpp_string(p + 0x24),
                "nodes": (
                    node_idx[self.read32(p + 0x00) - 0x0c],
                    node_idx[self.read32(p + 0x04) - 0x0c],
                    node_idx[self.read32(p + 0x08) - 0x0c],
                ),
            })
        pair_begin, pair_end = self.read32(self.SCENE_ADDR + 0x7c), self.read32(self.SCENE_ADDR + 0x80)
        mirror_pairs = [
            struct.unpack("<2I", self.uc.mem_read(a, 8))
            for a in range(pair_begin, pair_end, 8)
        ]
        primary_ptr = self.read32(self.SCENE_ADDR + 0x00)
        primary_node = node_idx[primary_ptr] if primary_ptr else 0xffffffff
        return {
            "nodes": nodes,
            "edges": edges,
            "capsules": capsules,
            "triangles": triangles,
            "mirror_pairs": mirror_pairs,
            "skeleton_node_count": self.read32(self.SCENE_ADDR + 0xe0),
            "primary_node": primary_node,
            "total_mass_bits": self.read32(self.SCENE_ADDR + 0xdc),
            "com_state": bytes(self.uc.mem_read(self.SCENE_ADDR + 0x94 + 0x0c, 24)),
            "physics_frames": self.read32(self.PHYSICS_ADDR + 0x34),
            "sprite_refcount": self.read32(self.SPRITE_OBJ + 0x0c),
        }
