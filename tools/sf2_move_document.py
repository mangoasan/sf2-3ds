"""Original full XML preprocessing before the C++ Move loaders."""
import struct
import xml.etree.ElementTree as ET

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0
from sf2_move_assets import OriginalMoveXML, clone_node, expand_move


def preprocess(root):
    """FUN_4a474864 + FUN_4a472430, without debug file output."""
    if root.tag != "Movesxml": raise ValueError("expected Movesxml")
    parents, moves, triggers = (root.find(name) for name in ("Templates", "Moves", "Triggers"))
    if parents is None or moves is None: raise ValueError("missing original Move sections")
    result = ET.Element("Movesxml")
    expanded = clone_node(moves)
    expanded[:] = [expand_move(move, parents)[0] for move in moves]
    result.append(expanded)
    names = ET.SubElement(result, "Templates")
    for template in parents: ET.SubElement(names, "Template", Name=template.get("Name", ""))
    output_triggers = ET.SubElement(result, "Triggers")
    if triggers is not None: output_triggers.extend(clone_node(child) for child in triggers)
    attack_id = 0
    for move in expanded:
        intervals = move.find("Intervals")
        if intervals is not None:
            for interval in intervals:
                if interval.get("Type", "") == "Attack":
                    interval.set("ID", str(attack_id))
                    attack_id += 1
    return result, attack_id


class OriginalMoveDocument(OriginalMoveXML):
    """Larger HOST oracle arena, not a proposed 3DS memory budget.
    Runs full original XML preparation with no file/resource/GLES hooks.
    """
    def __init__(self):
        super().__init__()
        self.uc.mem_map(0x20400000, 0x1c00000)

    def allocate(self, uc, address, size, context):
        # Preserve the same bounded allocator adapter as the smaller oracle.
        count = self.reg32_read(UC_ARM_REG_R0)
        result = self._heap
        new_heap = (result + (count if count > 1 else 1) + 15) & ~15
        if new_heap > 0x22000000: raise RuntimeError("full XML oracle arena exhausted")
        self._heap = new_heap
        if self.allocation_fill:
            uc.mem_write(result, bytes([self.allocation_fill]) * count)
        if new_heap > self._dirty_hi:
            self._dirty_hi = new_heap
        self.allocations.append(count)
        self.reg32_write(UC_ARM_REG_R0, result)
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def call(self, address, *args):
        try: return super().call(address, *args)
        except RuntimeError as error:
            if str(error) != "instruction budget exhausted": raise
        # The complete document is larger than the per-function fixtures.
        self.uc.emu_start(self.uc.reg_read(UC_ARM_REG_PC), self.STOP, count=200_000_000)
        if self.uc.reg_read(UC_ARM_REG_PC) != self.STOP: raise RuntimeError("full XML instruction budget exhausted")
        return self.uc.reg_read(UC_ARM_REG_R0)

    def prepare(self, raw):
        self.heap = 0x20000000
        self.allocations = []
        document, parsed, output = 0x10003000, 0x10005000, 0x10004000
        self.uc.mem_write(self.INPUT_ADDRESS, raw)
        self.call(0x4a239ad8, document)
        self.call(0x4a23a0cc, parsed, document, self.INPUT_ADDRESS, len(raw), 0x74, 0)
        if self.read32(parsed): raise RuntimeError("full original XML parse failed")
        self.call(0x4a239ad8, output)
        self.call(0x4a474864, document, output, 0) # debug output disabled
        self.uc.mem_write(0x10007000, b"Movesxml\0\0")
        self.empty_string = 0x10007009
        root = self.call(0x4a2387a4, output, 0x10007000)
        return self.node(root)
