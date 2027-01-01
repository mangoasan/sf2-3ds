"""Local evidence helpers. Never execute the complete game or modify inputs."""

import ctypes
import hashlib
import os
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import (Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE,
                     UC_HOOK_BLOCK, UC_ERR_INSN_INVALID)
from unicorn.unicorn_py3.unicorn import uclib
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR,
                               UC_ARM_REG_PC, UC_ARM_REG_C1_C0_2,
                               UC_ARM_REG_FPEXC, UC_CPU_ARM_11MPCORE)

ROOT = Path(__file__).resolve().parents[1]
INPUT = Path(os.environ.get("SF2_INPUT_DIR") or (ROOT / "input/marmalade-1.9.38"))
ANIMATIONS = INPUT / "unpacked/animations/assets/animations/binary"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def temp_path(name):
    """Per-job temporary build path when SF2_CHECK_TEMP_TAG is set."""
    tag = os.environ.get("SF2_CHECK_TEMP_TAG")
    base = ROOT / "build/recovery"
    if tag:
        base = base / "tmp" / tag
        base.mkdir(parents=True, exist_ok=True)
    return base / name


def read_skeleton(path):
    """Offline subset of 4a49238c/4a491234; not the physics/model loader.

    Keeps accepted nodes in XML order as the original +0x1c vector does.
    Coordinate conversion here is the XML reader's conversion, not a pose
    solver. MacroNode gets an additional X negation at 4a491234.
    """
    data = path.read_bytes()
    root = ET.fromstring(data)
    if root.tag != "Scene" or root.find("Nodes") is None:
        raise ValueError(f"{path}: expected Scene/Nodes")
    nodes = []
    names = set()
    for element in root.find("Nodes"):
        kind = element.get("Type")
        if kind not in ("Node", "CenterOfMass", "MacroNode"):
            raise ValueError(f"{path}: unimplemented node type {kind}")
        if element.tag in names:
            raise ValueError(f"{path}: duplicate node {element.tag}")
        names.add(element.tag)
        position = [float(element.get(axis, "0")) for axis in ("X", "Y", "Z")]
        position = list(struct.unpack("<3f", struct.pack("<3f", *position)))
        position[1] = -position[1]
        if kind == "MacroNode":
            position[0] = -position[0]
        count = int(element.get("NodesCount", "0"))
        children = [element.attrib[f"ChildNode{i}"] for i in range(1, count + 1)]
        nodes.append({"index": len(nodes), "name": element.tag, "type": kind,
                      "reader_position": position, "children": children,
                      "attributes": dict(element.attrib)})
    for node in nodes:
        missing = set(node["children"]) - names
        if missing:
            raise ValueError(f"{path}: unknown children {sorted(missing)}")
    edges = []
    for element in root.findall("Edges/*"):
        for end in ("End1", "End2"):
            if element.get(end) not in names:
                raise ValueError(f"{path}: unknown endpoint in {element.tag}")
        edges.append({"name": element.tag, "attributes": dict(element.attrib)})
    return {"source": path.relative_to(ROOT).as_posix(), "sha256": sha256(data),
            "nodes": nodes, "edges": edges}


class ArmMachine:
    INPUT_ADDRESS = 0x10100000
    OBJECT = 0x10000000
    OUTPUT = 0x10200000
    STOP = 0x10001000
    STACK = 0x100ff000

    def __init__(self, path, arm11=False):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        if arm11:
            self.uc.ctl_set_cpu_model(UC_CPU_ARM_11MPCORE)
        self.uc.reg_write(UC_ARM_REG_C1_C0_2, 0xf00000)
        self.uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        with path.open("rb") as stream:
            elf = ELFFile(stream)
            segments = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
            pages = set()
            for segment in segments:
                start = segment["p_vaddr"] & ~4095
                end = (segment["p_vaddr"] + segment["p_memsz"] + 4095) & ~4095
                pages.update(range(start, end, 4096))
            sorted_pages = sorted(pages)
            if sorted_pages:
                run_start = prev = sorted_pages[0]
                for page in sorted_pages[1:]:
                    if page != prev + 4096:
                        self.uc.mem_map(run_start, prev - run_start + 4096)
                        run_start = page
                    prev = page
                self.uc.mem_map(run_start, prev - run_start + 4096)
            for segment in segments:
                self.uc.mem_write(segment["p_vaddr"], segment.data())
            table = elf.get_section_by_name(".symtab")
            self.symbols = {s.name: s["st_value"] for s in table.iter_symbols()} if table else {}
        self.uc.mem_map(0x10000000, 0x800000)
        self._uch = self.uc._uch
        self._r4 = ctypes.create_string_buffer(4)
        self._reg_buf = ctypes.c_uint32(0)
        self._reg_ptr = ctypes.byref(self._reg_buf)

    def read32(self, address):
        rc = uclib.uc_mem_read(self._uch, address, self._r4, 4)
        if rc:
            raise UcError(rc)
        return int.from_bytes(self._r4.raw, "little")

    def reg32_read(self, reg):
        rc = uclib.uc_reg_read(self._uch, reg, self._reg_ptr)
        if rc:
            raise UcError(rc)
        return self._reg_buf.value

    def reg32_write(self, reg, value):
        self._reg_buf.value = value & 0xffffffff
        rc = uclib.uc_reg_write(self._uch, reg, self._reg_ptr)
        if rc:
            raise UcError(rc)

    def call(self, address, *args):
        for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1,
                                    UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.reg32_write(register, value)
        if len(args) > 4:
            self.uc.mem_write(self.STACK, struct.pack(f"<{len(args) - 4}I", *(v & 0xffffffff for v in args[4:])))
        self.reg32_write(UC_ARM_REG_SP, self.STACK)
        self.reg32_write(UC_ARM_REG_LR, self.STOP)
        self.uc.emu_start(address, self.STOP, count=20_000_000)
        if self.reg32_read(UC_ARM_REG_PC) != self.STOP:
            raise RuntimeError("instruction budget exhausted")
        return self.reg32_read(UC_ARM_REG_R0)

    def lerp(self, address, a, b, t_bits, alias=0):
        first, second, output = 0x10002000, 0x10002010, 0x10002020
        if alias:
            output = first if alias == 1 else second
        self.uc.mem_write(first, a)
        self.uc.mem_write(second, b)
        result = self.call(address, output, first, second, t_bits)
        if result != output:
            raise RuntimeError("Vec3 interpolation did not return the output pointer")
        return bytes(self.uc.mem_read(output, 12))


class OriginalLoader(ArmMachine):
    """Runs the original ARM instructions, containers, copies and VNEG.

    Only new/delete are replaced with a deterministic bounded arena. Error
    paths fail instead of calling Marmalade. No file/GLES/s3e hooks are used.
    Image constructors are NOT run. The tested closure uses static vtables
    already at the ELF's original base and requires no initialized globals.
    """
    def __init__(self, path):
        super().__init__(path)
        self.uc.mem_map(0x20000000, 0x400000)
        self._heap = 0x20000000
        self._dirty_hi = 0x20000000
        self.allocations = []
        self.allocation_fill = 0
        for address in (0x4a78ac9c, 0x4a78c7c8, 0x4a78f3e8):
            self.uc.hook_add(UC_HOOK_CODE, self.allocate, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_CODE, self.free, begin=0x4a78c7cc, end=0x4a78c7cc)
        for address in (0x4a1d5570, 0x4a1d54f4, 0x4a76ea74, 0x4a76ea24):
            self.uc.hook_add(UC_HOOK_CODE, self.error, begin=address, end=address)

    @property
    def heap(self):
        return self._heap

    @heap.setter
    def heap(self, value):
        if value < self._dirty_hi:
            self.uc.mem_write(value, bytes(self._dirty_hi - value))
            self._dirty_hi = value
        self._heap = value

    def allocate(self, uc, address, size, context):
        count = self.reg32_read(UC_ARM_REG_R0)
        result = self._heap
        new_heap = (result + (count if count > 1 else 1) + 15) & ~15
        if new_heap > 0x20400000:
            raise RuntimeError("original-loader arena exhausted")
        self._heap = new_heap
        if self.allocation_fill:
            uc.mem_write(result, bytes([self.allocation_fill]) * count)
        if new_heap > self._dirty_hi:
            self._dirty_hi = new_heap
        self.allocations.append(count)
        self.reg32_write(UC_ARM_REG_R0, result)
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def free(self, uc, address, size, context):
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    @staticmethod
    def error(uc, address, size, context):
        raise RuntimeError(f"original error path {address:#x}, LR={uc.reg_read(UC_ARM_REG_LR):#x}")

    def decode(self, data, end_frame=0, reuse_points=False):
        self.heap = 0x20000000
        self.allocations = []
        self.uc.mem_write(self.OBJECT, bytes(0x170))
        self.uc.mem_write(self.OBJECT + 0x78, bytes([end_frame]))
        if reuse_points:
            # An existing empty point container exercises the other branch.
            pointer = 0x10002000
            self.uc.mem_write(pointer, struct.pack("<6I", 0x4a8d0ab0, 0, 0, 0, 0, 0))
            self.uc.mem_write(self.OBJECT + 0xc0, struct.pack("<I", pointer))
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        self.call(0x4a46ab60, self.OBJECT, self.INPUT_ADDRESS, len(data))
        frames = self.read32(self.OBJECT + 0x16c)
        points = self.read32(self.OBJECT + 0xc0)
        frame_start, frame_end = self.read32(frames + 4), self.read32(frames + 8)
        point_start, point_end = self.read32(points + 4), self.read32(points + 8)
        descriptors = []
        for address in range(frame_start, frame_end, 12):
            begin, end = self.read32(address + 4), self.read32(address + 8)
            descriptors.append(((begin - point_start) if begin else None, (end - begin) // 12))
        return {"points": bytes(self.uc.mem_read(point_start, point_end - point_start))
                if point_end != point_start else b"", "frames": descriptors,
                "end_frame": self.uc.mem_read(self.OBJECT + 0x78, 1)[0],
                "allocation_bytes": sum(self.allocations)}

    def trace(self, data):
        visited = set()
        hook = self.uc.hook_add(UC_HOOK_BLOCK,
                               lambda uc, address, size, context: visited.add(address))
        try:
            self.decode(data)
        finally:
            self.uc.hook_del(hook)
        return sorted(visited)

    def prepare_working(self, data, first, last, use_default_first=False):
        self.decode(data)
        self.uc.mem_write(self.OBJECT + 0x74, struct.pack("<I", first))
        self.uc.mem_write(self.OBJECT + 0x78, bytes([last]))
        working = 0x10008000
        self.uc.mem_write(working, struct.pack("<12I", 0x4a8d0a80, 0, 0, 0, 0, 0,
                                             0x4a8d0ab0, 0, 0, 0, 0, 0))
        self.call(0x4a46f764, self.OBJECT, working, 0xffffffff if use_default_first else first)
        frame_begin, frame_end = self.read32(working + 4), self.read32(working + 8)
        point_begin, point_end = self.read32(working + 28), self.read32(working + 32)
        spans = []
        for address in range(frame_begin, frame_end, 12):
            begin, end = self.read32(address + 4), self.read32(address + 8)
            spans.append(((begin - point_begin) if begin else None, (end - begin) // 12))
        return bytes(self.uc.mem_read(point_begin, point_end - point_begin)), spans

    def curve(self, a, b, c, samples):
        coefficients, first, second, third, vector = (0x10009000, 0x10009100,
                                                     0x10009110, 0x10009120, 0x10009200)
        self.uc.mem_write(first, a)
        self.uc.mem_write(second, b)
        self.uc.mem_write(third, c)
        self.uc.mem_write(vector, bytes(12))
        self.call(0x4a202b7c, coefficients, samples)
        self.call(0x4a202f00, coefficients, first, second, third, vector)
        begin, end = self.read32(vector), self.read32(vector + 4)
        return bytes(self.uc.mem_read(begin, end - begin))

    def install_pose_nodes(self, current, previous, flags=None, slot=0):
        count = len(current) // 12
        if len(current) != len(previous) or len(current) % 12:
            raise ValueError("pose byte counts")
        model, pointers, nodes = 0x1000d000 + slot * 0x30000, 0x10020000 + slot * 0x30000, []
        self.uc.mem_write(model, bytes(0x100))
        for i in range(count):
            node = 0x10010000 + slot * 0x30000 + i * 0x44
            block = bytearray(0x44)
            block[0xc:0x18] = current[i * 12:(i + 1) * 12]
            block[0x18:0x24] = previous[i * 12:(i + 1) * 12]
            struct.pack_into("<I", block, 0x2c, i)
            if flags is not None:
                block[0x38:0x44] = flags[i]
            self.uc.mem_write(node, bytes(block))
            nodes.append(node)
        self.uc.mem_write(pointers, struct.pack(f"<{count}I", *nodes))
        self.uc.mem_write(model + 0x1c, struct.pack("<3I", pointers, pointers + count * 4, pointers + count * 4))
        return model, nodes

    def seed_history(self, current, previous, mid_frames):
        model, _ = self.install_pose_nodes(current, previous)
        playback = 0x1000b000
        self.uc.mem_write(playback, bytes(0x130))
        self.uc.mem_write(playback + 0x20, struct.pack("<I", self.OBJECT))
        self.uc.mem_write(playback + 0xdc, struct.pack("<I", model))
        self.uc.mem_write(playback + 0xe8, bytes(self.uc.mem_read(0x10008000, 48)))
        self.uc.mem_write(self.OBJECT + 0x64, struct.pack("<H", mid_frames))
        self.call(0x4a44de08, playback)
        begin = self.read32(0x10008000 + 28)
        return bytes(self.uc.mem_read(begin, len(current) * 2))

    def apply_step(self, node_records, curves, samples, state, current_factor, skip_shocked):
        count = len(node_records) // 64
        current = b"".join(node_records[i * 64 + 8:i * 64 + 20] for i in range(count))
        previous = b"".join(node_records[i * 64 + 20:i * 64 + 32] for i in range(count))
        flags = [node_records[i * 64 + 52:i * 64 + 64] for i in range(count)]
        model, nodes = self.install_pose_nodes(current, previous, flags)
        self.uc.mem_write(model + 0xe4, bytes([skip_shocked]))
        playback, spans, data = 0x1000b000, 0x10030000, 0x10500000
        self.uc.mem_write(playback, bytes(0x130))
        self.uc.mem_write(playback + 0x20, struct.pack("<I", self.OBJECT))
        self.uc.mem_write(self.OBJECT + 0x144, bytes(4)) # Verified translation-only path.
        self.uc.mem_write(playback + 0xdc, struct.pack("<I", model))
        self.uc.mem_write(data, curves)
        descriptors = b"".join(struct.pack("<3I", data + i * samples * 12,
                                             data + (i + 1) * samples * 12,
                                             data + (i + 1) * samples * 12) for i in range(count))
        self.uc.mem_write(spans, descriptors)
        self.uc.mem_write(playback + 0x118, struct.pack("<3I", spans, spans + count * 12, spans + count * 12))
        self.uc.mem_write(playback + 0xa4, state[:40])
        self.uc.mem_write(playback + 0x124, state[40:48])
        self.uc.mem_write(playback + 0x53, state[48:49])
        self.uc.mem_write(0x4a8f414c, struct.pack("<I", current_factor))
        self.call(0x4a44f5a0, playback)
        result = bytearray(node_records)
        for i, node in enumerate(nodes):
            result[i * 64 + 8:i * 64 + 32] = self.uc.mem_read(node + 0xc, 24)
            result[i * 64 + 63] = self.uc.mem_read(node + 0x43, 1)[0]
        result_state = (bytes(self.uc.mem_read(playback + 0xa4, 40)) +
                        bytes(self.uc.mem_read(playback + 0x124, 8)) +
                        bytes(self.uc.mem_read(playback + 0x53, 1)) + state[49:52])
        return bytes(result), result_state

    def begin_pose_player(self, data, first, last, mid, looped=0, physics=0, mode=0):
        """Full original f800 execution with empty interval/trigger/observer
        vectors, Rotation=0, NoWallRepulsion=1 and no parent. No update,
        curve, step or event-dispatch functions are replaced by hooks.
        Pose starts at the first two decoded source frames, explicitly a
        typed fixture rather than an initialized complete game actor.
        """
        working, _ = self.prepare_working(data, first, last)
        count = struct.unpack_from("<I", data, 5)[0]
        current = working[count * 24:count * 36]
        previous = working[count * 24:count * 36]
        model, nodes = self.install_pose_nodes(current, previous)
        self.seed_history(current, previous, mid)
        playback = 0x1000b000
        self.uc.mem_write(playback, bytes(0x130))
        self.uc.mem_write(playback + 4, struct.pack("<I", 0x10090000))
        self.uc.mem_write(0x10090000, bytes(12))
        self.uc.mem_write(playback + 0x20, struct.pack("<I", self.OBJECT))
        self.uc.mem_write(playback + 0x50, b"\1\0\0\0\1")
        self.uc.mem_write(playback + 0x60, struct.pack("<7I", first, last, 0, 0, 0xfffffffd, 0, 2000000000))
        self.uc.mem_write(playback + 0x7d, bytes([looped]))
        self.uc.mem_write(playback + 0x7f, bytes([mode]))
        self.uc.mem_write(playback + 0xc8, struct.pack("<f", 1))
        self.uc.mem_write(playback + 0xdc, struct.pack("<I", model))
        self.uc.mem_write(playback + 0xe8, bytes(self.uc.mem_read(0x10008000, 48)))
        spans = 0x10030000
        self.uc.mem_write(spans, bytes(count * 12))
        self.uc.mem_write(playback + 0x118, struct.pack("<3I", spans, spans + count * 12, spans + count * 12))
        self.uc.mem_write(playback + 0x124, struct.pack("<I", 2000000000))
        self.uc.mem_write(self.OBJECT + 0x64, struct.pack("<H", mid))
        self.uc.mem_write(self.OBJECT + 0x94, struct.pack("<I", 0x10091000))
        self.uc.mem_write(0x10091000, bytes(0xc0))
        self.uc.mem_write(self.OBJECT + 0x98, bytes([1, physics]))
        self.uc.mem_write(self.OBJECT + 0x144, bytes(4))
        self.player_nodes = nodes
        self.player_ended = []
        self.player_event_hook = self.uc.hook_add(UC_HOOK_CODE,
            lambda uc, address, size, context: self.player_ended.append(uc.reg_read(UC_ARM_REG_R1)),
            begin=0x4a202560, end=0x4a202560)
        # The original seed method wrote history into the same shared arena.
        point_begin = self.read32(playback + 0x104)
        return bytes(self.uc.mem_read(point_begin, len(working))), current, previous

    def update_pose_player(self, factor):
        playback = 0x1000b000
        self.player_ended.clear()
        self.uc.mem_write(0x4a8f414c, struct.pack("<I", factor))
        self.call(0x4a44f800, playback)
        step = (bytes(self.uc.mem_read(playback + 0xa4, 40)) +
                bytes(self.uc.mem_read(playback + 0x124, 8)) +
                bytes(self.uc.mem_read(playback + 0x53, 1)) + bytes(3))
        fields = [self.read32(playback + offset) for offset in (0x60, 0x64, 0x68, 0x6c, 0x70, 0x74, 0x78, 0x8c)]
        spans = self.read32(playback + 0x118)
        fields += [(self.read32(spans + 4) - self.read32(spans)) // 12]
        fields += [struct.unpack("<H", self.uc.mem_read(self.OBJECT + 0x64, 2))[0], self.uc.mem_read(playback + 0x7d, 1)[0],
                   self.uc.mem_read(self.OBJECT + 0x99, 1)[0], self.uc.mem_read(playback + 0x7f, 1)[0]]
        fields += [self.uc.mem_read(playback + offset, 1)[0] for offset in (0x50, 0x51, 0x52)]
        fields += [int(1 in self.player_ended)]
        pose = b"".join(bytes(self.uc.mem_read(node + 0xc, 24)) for node in self.player_nodes)
        active_frames = (self.read32(playback + 0xf0) - self.read32(playback + 0xec)) // 12
        return step + struct.pack("<17I", *fields), pose, active_frames

    def end_pose_player(self):
        self.uc.hook_del(self.player_event_hook)

    def correct_walls(self, data, index, pivot, state):
        frame_count = struct.unpack_from("<I", data)[0]
        working, _ = self.prepare_working(data, 0, frame_count - 1)
        count = struct.unpack_from("<I", data, 5)[0]
        model, nodes = self.install_pose_nodes(working[count * 24:count * 36], working[count * 24:count * 36])
        # Explicit pivot branch, independently of the fixture's vtable field.
        self.uc.mem_write(model, struct.pack("<I", nodes[pivot]))
        playback, parent = 0x1000b000, 0x10090000
        self.uc.mem_write(playback, bytes(0x130))
        self.uc.mem_write(parent, bytes(0x130))
        facing, margin0, margin1, no_wall, inherit, wall0, wall1, parent_shift, shift = struct.unpack("<3i2I4f", state)
        self.uc.mem_write(parent + 0x94, struct.pack("<f", parent_shift))
        self.uc.mem_write(playback + 0x20, struct.pack("<I", self.OBJECT))
        self.uc.mem_write(playback + 0x44, struct.pack("<I", parent if inherit else 0))
        self.uc.mem_write(playback + 0x54, bytes([facing & 255]))
        self.uc.mem_write(playback + 0x6c, struct.pack("<I", index))
        self.uc.mem_write(playback + 0x94, struct.pack("<f", shift))
        self.uc.mem_write(playback + 0xd0, struct.pack("<2i", margin0, margin1))
        self.uc.mem_write(playback + 0xdc, struct.pack("<I", model))
        self.uc.mem_write(playback + 0xe0, struct.pack("<2f", wall0, wall1))
        self.uc.mem_write(playback + 0xe8, bytes(self.uc.mem_read(0x10008000, 48)))
        self.uc.mem_write(self.OBJECT + 0x98, bytes([no_wall]))
        self.uc.mem_write(self.OBJECT + 0xa4, bytes([inherit]))
        self.call(0x4a44e874, playback)
        begin = self.read32(playback + 0x104)
        return bytes(self.uc.mem_read(begin, len(working))), bytes(self.uc.mem_read(playback + 0x94, 4))

    def mirror_working(self, data, model_positions, names, pairs, anchor, facing, state, service=None):
        frame_count = struct.unpack_from("<I", data)[0]
        self.prepare_working(data, 0, frame_count - 1)
        if service is not None:
            self.uc.mem_write(self.read32(0x10008000 + 28), service)
        model, nodes = self.install_pose_nodes(model_positions, model_positions)
        string_pointer = 0x10050000
        for i, name in enumerate(names):
            encoded = name.encode() + b"\0"
            header = 0x10040000 + i * 12
            self.uc.mem_write(string_pointer, encoded)
            self.uc.mem_write(header, struct.pack("<3I", string_pointer, string_pointer + len(encoded) - 1,
                                                  string_pointer + len(encoded)))
            self.uc.mem_write(nodes[i] + 0x24, struct.pack("<I", header))
            string_pointer += len(encoded)
        pair_pointer = 0x10060000
        self.uc.mem_write(pair_pointer, b"".join(struct.pack("<2I", *pair) for pair in pairs))
        self.uc.mem_write(model + 0x7c, struct.pack("<3I", pair_pointer, pair_pointer + len(pairs) * 8,
                                                   pair_pointer + len(pairs) * 8))
        for a, b in pairs:
            self.uc.mem_write(nodes[a] + 8, struct.pack("<I", nodes[b]))
            self.uc.mem_write(nodes[b] + 8, struct.pack("<I", nodes[a]))
        if anchor != 0xffffffff:
            name = names[anchor].encode() + b"\0"
            self.uc.mem_write(0x10061000, name)
            self.uc.mem_write(self.OBJECT + 0x150, struct.pack("<3I", 0x10061000, 0x10061000 + len(name) - 1,
                                                              0x10061000 + len(name)))
        self.uc.mem_write(self.OBJECT + 0x168, bytes([int(anchor == 0xffffffff)]))
        playback = 0x1000b000
        self.uc.mem_write(playback, bytes(0x130))
        self.uc.mem_write(playback + 0x20, struct.pack("<I", self.OBJECT))
        self.uc.mem_write(playback + 0x54, bytes([facing & 255]))
        self.uc.mem_write(playback + 0x58, struct.pack("<I", state[0]))
        self.uc.mem_write(playback + 0x5c, struct.pack("<I", nodes[state[0]]))
        self.uc.mem_write(playback + 0x7c, bytes([state[1]]))
        self.uc.mem_write(playback + 0xdc, struct.pack("<I", model))
        self.call(0x4a44d258, playback, 0x10008000)
        begin, end = self.read32(0x10008000 + 28), self.read32(0x10008000 + 32)
        return bytes(self.uc.mem_read(begin, end - begin)), (self.read32(playback + 0x58),
                                                           self.uc.mem_read(playback + 0x7c, 1)[0])

    def align_working(self, data, actors, facing, spec):
        frame_count = struct.unpack_from("<I", data)[0]
        self.prepare_working(data, 0, frame_count - 1)
        playbacks = (0x1000b000, 0x10091000, 0x10092000)
        models, node_lists = [], []
        for slot, value in enumerate(actors):
            model, nodes = self.install_pose_nodes(value["current"], value["previous"], slot=slot)
            models.append(model)
            node_lists.append(nodes)
            playback = playbacks[slot]
            self.uc.mem_write(playback, bytes(0x130))
            self.uc.mem_write(playback + 0xdc, struct.pack("<I", model))
            self.uc.mem_write(playback + 0x58, struct.pack("<I", value["pivot"]))
            pivot = nodes[value["pivot"]] if value["pivot"] != 0xffffffff else 0
            self.uc.mem_write(playback + 0x5c, struct.pack("<I", pivot))
            self.uc.mem_write(playback + 0x7c, bytes([value["mirrored"]]))
            self.uc.mem_write(playback + 0x98, struct.pack("<3f", *value["alignment"]))
            self.uc.mem_write(playback + 0xe0, struct.pack("<2f", *value["walls"]))
        playback = playbacks[0]
        self.uc.mem_write(playback + 0x20, struct.pack("<I", self.OBJECT))
        self.uc.mem_write(playback + 0x44, struct.pack("<I", playbacks[2] if actors[2]["present"] else 0))
        self.uc.mem_write(playback + 0x48, struct.pack("<I", playbacks[1] if actors[1]["present"] else 0))
        self.uc.mem_write(playback + 0x54, bytes([facing & 255]))
        self.uc.mem_write(playback + 0xe8, bytes(self.uc.mem_read(0x10008000, 48)))
        info, raw = 0x1000e000, bytearray(0xc0)
        fields = ((0x68, "source_type"), (0x6c, "target_type"), (0x70, "source_node"),
                  (0x74, "source_mirror_node"), (0x78, "target_node"), (0x7c, "target_mirror_node"),
                  (0xac, "source_player"), (0xb0, "target_player"))
        for offset, key in fields:
            struct.pack_into("<I", raw, offset, spec[key])
        raw[0x84:0x87] = bytes(int(bool(spec["axis_mask"] & bit)) for bit in (1, 2, 4))
        struct.pack_into("<2f", raw, 0xb4, spec["shift_x"], spec["shift_y"])
        for offset, key, pointer in ((0x88, "source_wall_back", 0x100c0000),
                                      (0x94, "target_wall_back", 0x100c0010)):
            name = b"Back\0" if spec[key] else b"Front\0"
            self.uc.mem_write(pointer, name)
            struct.pack_into("<3I", raw, offset, pointer, pointer + len(name) - 1, pointer + len(name))
        if spec["shift_model_node"] != 0xffffffff:
            string_pointer = 0x100b0000
            for i, node in enumerate(node_lists[0]):
                name = f"Node{i}".encode() + b"\0"
                header = 0x100a0000 + i * 12
                self.uc.mem_write(string_pointer, name)
                self.uc.mem_write(header, struct.pack("<3I", string_pointer, string_pointer + len(name) - 1,
                                                      string_pointer + len(name)))
                self.uc.mem_write(node + 0x24, struct.pack("<I", header))
                if i == spec["shift_model_node"]:
                    struct.pack_into("<3I", raw, 0xa0, string_pointer, string_pointer + len(name) - 1,
                                     string_pointer + len(name))
                string_pointer += len(name)
        self.uc.mem_write(info, bytes(raw))
        self.uc.mem_write(self.OBJECT + 0x94, struct.pack("<I", info))
        self.call(0x4a44d520, playback)
        begin, end = self.read32(0x10008000 + 28), self.read32(0x10008000 + 32)
        model_state = b"".join(bytes(self.uc.mem_read(node + 0xc, 24)) for node in node_lists[0])
        return (bytes(self.uc.mem_read(begin, end - begin)), model_state,
                bytes(self.uc.mem_read(playback + 0x98, 12)), bytes(self.uc.mem_read(playback + 0x80, 4)))


class Arm11Reader(ArmMachine):
    INPUT_ADDRESS = ArmMachine.INPUT_ADDRESS + 1

    def __init__(self, path):
        super().__init__(path, arm11=True)
        # Negative control: this ARMv7 MOVW must fail on the selected CPU.
        self.uc.mem_write(self.STOP + 4, bytes.fromhex("010000e3"))
        try:
            self.uc.emu_start(self.STOP + 4, self.STOP + 8)
        except UcError as error:
            if error.errno != UC_ERR_INSN_INVALID:
                raise
        else:
            raise RuntimeError("ARM11 CPU model unexpectedly accepted MOVW")

    def decode(self, data, expected_points):
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        result = self.call(self.symbols["sf2_anim_open"], self.OBJECT,
                           self.INPUT_ADDRESS, len(data))
        if result:
            raise RuntimeError(f"ARM11 open returned {result}")
        # 32-bit native view: pointer, size_t, frame_count, point_count.
        view = struct.unpack("<4I", self.uc.mem_read(self.OBJECT, 16))
        if view[3] != expected_points:
            raise RuntimeError("ARM11 point count mismatch")
        result = self.call(self.symbols["sf2_anim_decode"], self.OBJECT,
                           self.OUTPUT, expected_points)
        if result:
            raise RuntimeError(f"ARM11 decode returned {result}")
        end = self.call(self.symbols["sf2_anim_end_frame"], self.OBJECT, 0)
        return bytes(self.uc.mem_read(self.OUTPUT, expected_points * 12)), view[2], end
