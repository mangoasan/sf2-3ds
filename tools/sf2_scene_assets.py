"""Compile original skeleton XML and execute the original scene loaders."""

import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC, UC_ARM_REG_LR

from sf2_recovery import OriginalLoader, INPUT, sha256


def boolean(value):
    return int(bool(value) and value[0] in "1yYtT")


def compile_scene(path):
    data = path.read_bytes()
    root = ET.fromstring(data)
    if root.tag != "Scene":
        raise ValueError("expected Scene")
    nodes, edges, links, strings, string_ids = [], [], [], bytearray(), {}

    def text(value):
        encoded = value.encode("utf-8")
        if any(b >= 128 for b in encoded):
            raise ValueError("non-ASCII identifiers require original encoding verification")
        if value not in string_ids:
            string_ids[value] = (len(strings), len(encoded))
            strings.extend(encoded)
        return string_ids[value]

    source_nodes = list(root.find("Nodes"))
    names = {node.tag: i for i, node in enumerate(source_nodes)}
    if len(names) != len(source_nodes):
        raise ValueError("duplicate node name")
    for node in source_nodes:
        kind = {"Node": 0, "CenterOfMass": 1, "MacroNode": 2}[node.attrib["Type"]]
        count = int(node.get("NodesCount", "0")) if kind else 0
        first = len(links)
        for i in range(1, count + 1):
            links.append(struct.pack("<If", names[node.attrib[f"ChildNode{i}"]],
                                     float(node.get(f"LCC{i}", "0")) if kind == 2 else 0))
        values = [float(node.get(key, "0")) for key in ("X", "Y", "Z", "Mass", "Attenuation")]
        flags = [boolean(node.get(key, "0")) for key in
                 ("Fixed", "Visible", "Shock", "Collisible", "Weak", "Cloth")]
        nodes.append(struct.pack("<5I5f6B18x", *text(node.tag), kind, first, count, *values, *flags))
    for edge in root.findall("Edges/*"):
        if int(edge.get("Iterations", "1")) != 1:
            raise ValueError("Iterations other than 1 are not yet verified")
        kind = {"Edge": 0, "Muscle": 1}[edge.attrib["Type"]]
        subtype = {"": 0xffffffff, "None": 0, "Blade": 1}[edge.get("SubType", "")]
        values = [float(edge.get(key, "0")) for key in ("Length", "Radius", "Margin1", "Margin2")]
        flags = boolean(edge.get("Blood", "0")) | boolean(edge.get("Shock", "0")) << 1
        edges.append(struct.pack("<8I4f4I", *text(edge.tag), names[edge.attrib["End1"]],
                                 names[edge.attrib["End2"]], kind, subtype,
                                 int(edge.get("Collisible", "0")), flags, *values,
                                 *text(edge.get("BodyPart", "")), *text(edge.get("Defense", ""))))
    node_offset = 80
    edge_offset = node_offset + len(nodes) * 64
    link_offset = edge_offset + len(edges) * 64
    string_offset = link_offset + len(links) * 8
    header = struct.pack("<4s9I32s8x", b"SFS1", string_offset + len(strings),
                         len(nodes), len(edges), len(links), node_offset, edge_offset,
                         link_offset, string_offset, len(strings), bytes.fromhex(sha256(data)))
    return header + b"".join(nodes) + b"".join(edges) + b"".join(links) + strings


class OriginalSceneLoader(OriginalLoader):
    """Actual original pugixml + Node/COM/MacroNode/Edge/Muscle loaders.

    Besides new/delete, one decimal int -> C++ string helper is adapted;
    its iostream locale globals are not initialized in the isolated image.
    The adapter only formats ChildNode/LCC indices, not physics or XML.
    """
    def __init__(self):
        super().__init__(INPUT / "ShadowFight2.elf")
        self.uc.hook_add(UC_HOOK_CODE, self.free, begin=0x4a78ac98, end=0x4a78ac98)
        self.uc.hook_add(UC_HOOK_CODE, self.number_string, begin=0x4a48fcf8, end=0x4a48fcf8)
        self.formatted_indices = []

    def number_string(self, uc, address, size, context):
        output, value = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)
        signed = value if value < 0x80000000 else value - 0x100000000
        data = str(signed).encode() + b"\0"
        pointer = self.heap
        self.heap = (pointer + len(data) + 15) & ~15
        if self.heap > 0x20400000:
            raise RuntimeError("scene arena exhausted")
        uc.mem_write(pointer, data)
        uc.mem_write(output, struct.pack("<3I", pointer, pointer + len(data) - 1, pointer + len(data)))
        self.formatted_indices.append(signed)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def vector(self, address):
        begin, end = struct.unpack("<2I", self.uc.mem_read(address, 8))
        return [self.read32(i) for i in range(begin, end, 4)]

    def string(self, address):
        begin, end = struct.unpack("<2I", self.uc.mem_read(address, 8))
        return bytes(self.uc.mem_read(begin, end - begin)).decode() if begin != end else ""

    def load(self, data):
        document, parsed, scene, model, name = (0x10003000, 0x10004000, 0x10005000,
                                               0x10006000, 0x10007000)
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        self.call(0x4a239ad8, document)
        self.call(0x4a23a0cc, parsed, document, self.INPUT_ADDRESS, len(data), 0x74, 0)
        if self.read32(parsed):
            raise RuntimeError("original XML parser rejected skeleton")
        self.uc.mem_write(name, b"Scene\0")
        scene_pointer = self.call(0x4a2387a4, document, name)
        self.uc.mem_write(scene, struct.pack("<I", scene_pointer))
        self.uc.mem_write(model, bytes(0x100))
        if self.call(0x4a49238c, model, scene) != 1:
            raise RuntimeError("original node loader failed")
        self.call(0x4a4924c8, model, scene)
        self.call(0x4a49d344, model)
        pointers = self.vector(model + 0x1c)
        indices = {pointer: i for i, pointer in enumerate(pointers)}
        nodes, edges = [], []
        for i, pointer in enumerate(pointers):
            interned = self.read32(pointer + 0x24)
            node = {"name": self.string(interned), "state": bytes(self.uc.mem_read(pointer + 0xc, 24)),
                    "mass_attenuation": bytes(self.uc.mem_read(pointer + 0x30, 8)),
                    "flags": bytes(self.uc.mem_read(pointer + 0x38, 12)),
                    "type": self.read32(pointer + 0x28), "index": self.read32(pointer + 0x2c),
                    "links": []}
            if node["type"] == 1:
                begin, end = struct.unpack("<2I", self.uc.mem_read(pointer + 0x44, 8))
                node["links"] = [(indices[self.read32(p)], bytes(self.uc.mem_read(p + 4, 4)))
                                 for p in range(begin, end, 8)]
            nodes.append(node)
        for pointer in self.vector(model + 0x58):
            edges.append({"name": self.string(pointer + 0x1c),
                          "body_part": self.string(pointer + 0x28),
                          "defense": self.string(pointer + 0x34),
                          "ends": (indices[self.read32(pointer + 0x48)], indices[self.read32(pointer + 0x4c)]),
                          "kind_subtype": bytes(self.uc.mem_read(pointer + 0x40, 8)),
                          "values": bytes(self.uc.mem_read(pointer + 0x50, 16)),
                          "collisible": self.read32(pointer + 0x60),
                          "flags": bytes(self.uc.mem_read(pointer + 0x64, 2))})
        pair_begin, pair_end = self.read32(model + 0x7c), self.read32(model + 0x80)
        mirror_pairs = [struct.unpack("<2I", self.uc.mem_read(p, 8)) for p in range(pair_begin, pair_end, 8)]
        return {"nodes": nodes, "edges": edges, "mirror_pairs": mirror_pairs,
                "center_of_mass_nodes": [indices[p] for p in self.vector(model + 0x28)],
                "allocation_bytes": sum(self.allocations), "decimal_index_adapter_calls": len(self.formatted_indices)}
