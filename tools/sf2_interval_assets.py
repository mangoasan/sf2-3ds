"""Base interval fields, grounded in original XML and original ARM parsing."""
import struct
import xml.etree.ElementTree as ET

from sf2_recovery import INPUT, OriginalLoader
from unicorn import UC_HOOK_CODE

TYPE_CODES = {"Attack": 4, "Block": 5, "Invulnerable": 6, "Invisible": 7}
NAME_CODES = {"Unstable": 1, "Uninterrupt": 2, "SelfUninterrupt": 3}


def definitions(block):
    result = []
    for node in block:
        # Original 4a47ab64 visits every child without checking its tag.
        # The corpus includes one misplaced IgnoresBlock child here.
        kind = NAME_CODES.get(node.get("Name"), TYPE_CODES.get(node.get("Type"), 0))
        start, end = int(node.get("Start", "0")), int(node.get("End", "2000000002"))
        if start > end: raise ValueError("reversed interval")
        result.append({"start": start, "end": end, "type": kind,
                       "id": int(node.get("ID", "-1")) & 0xffffffff, "name": node.get("Name", "")})
    return result


class OriginalIntervals(OriginalLoader):
    """Original pugixml and base IntervalAnimation parsing. Attack bodies
    use the base class view intentionally; damage payload is not loaded.
    No XML, interval classification or interval selection mocks are used.
    """
    def __init__(self):
        super().__init__(INPUT / "ShadowFight2.elf")
        self.uc.hook_add(UC_HOOK_CODE, self.free, begin=0x4a78ac98, end=0x4a78ac98)

    def text(self, pointer):
        data = bytearray()
        while True:
            value = self.uc.mem_read(pointer + len(data), 1)[0]
            if not value: return bytes(data)
            data.append(value)
            if len(data) > 4096: raise RuntimeError("unterminated XML text")

    def load(self, block):
        self.heap = 0x20000000
        self.allocations = []
        data = ET.tostring(block, encoding="utf-8")
        document, parsed, holder, child, string = 0x10003000, 0x10004000, 0x10005000, 0x10005100, 0x10007000
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        self.call(0x4a239ad8, document)
        self.call(0x4a23a0cc, parsed, document, self.INPUT_ADDRESS, len(data), 0x74, 0)
        if self.read32(parsed): raise RuntimeError("original XML parse failed")
        self.uc.mem_write(string, b"Intervals\0Type\0\0")
        root = self.call(0x4a2387a4, document, string)
        self.uc.mem_write(holder, struct.pack("<I", root))
        pointer = self.call(0x4a238970, holder)
        result = []
        while pointer:
            self.uc.mem_write(child, struct.pack("<I", pointer))
            attribute = self.call(0x4a238800, child, string + 10)
            self.uc.mem_write(0x10005200, struct.pack("<I", attribute))
            name = self.call(0x4a238138, 0x10005200, string + 15)
            length = len(self.text(name))
            self.uc.mem_write(0x10006000, struct.pack("<3I", name, name + length, name + length + 1))
            kind = self.call(0x4a47010c, 0x10006000)
            self.uc.mem_write(self.OBJECT, bytes([self.allocation_fill]) * 0x28)
            self.call(0x4a47005c, self.OBJECT, kind)
            self.call(0x4a46fc3c, self.OBJECT, child)
            self.call(0x4a46fc80, self.OBJECT)
            start, end = struct.unpack("<2i", self.uc.mem_read(self.OBJECT + 4, 8))
            name_begin, name_end = self.read32(self.OBJECT + 12), self.read32(self.OBJECT + 16)
            result.append({"start": start, "end": end, "type": self.read32(self.OBJECT + 24),
                "id": self.read32(self.OBJECT + 36),
                "name": bytes(self.uc.mem_read(name_begin, name_end - name_begin)).decode()})
            pointer = self.call(0x4a2388b8, child)
        return result

    def prepare_selection(self, records, first, last, suppressed):
        info, pointers, base = 0x10002000, 0x10008000, 0x10010000
        self.uc.mem_write(self.OBJECT, bytes(0x170))
        self.uc.mem_write(info, bytes(0xc0))
        self.uc.mem_write(self.OBJECT + 0x94, struct.pack("<I", info))
        self.uc.mem_write(self.OBJECT + 0x74, struct.pack("<I", first))
        self.uc.mem_write(self.OBJECT + 0x78, bytes([last]))
        addresses = [base + i * 0x28 for i in range(len(records))]
        for address, row in zip(addresses, records):
            raw = bytearray(0x28)
            struct.pack_into("<2i", raw, 4, row["start"], row["end"])
            struct.pack_into("<I", raw, 24, row["type"])
            self.uc.mem_write(address, bytes(raw))
        if addresses: self.uc.mem_write(pointers, struct.pack(f"<{len(addresses)}I", *addresses))
        self.uc.mem_write(info + 0x28, struct.pack("<2I", pointers, pointers + len(addresses) * 4))
        for vector, storage in ((0x10003000, 0x10020000), (0x10003010, 0x10021000)):
            self.uc.mem_write(vector, struct.pack("<3I", storage, storage, storage + len(records) * 4))
        self.suppressed = 0
        if suppressed:
            self.suppressed = 0x10004000
            header = 0x10004010
            self.uc.mem_write(self.suppressed, struct.pack("<I", header))
            self.uc.mem_write(header, struct.pack("<5I", 0, 0x10004100, 0, 0, 0))
            ordered = sorted(set(suppressed))
            for i, kind in enumerate(ordered):
                address = 0x10004100 + i * 32
                self.uc.mem_write(address, struct.pack("<5I", 1, header if i == 0 else address - 32,
                    0, address + 32 if i + 1 < len(ordered) else 0, kind))
        self.interval_addresses = addresses

    def select(self, frame):
        self.call(0x4a46a290, self.OBJECT, frame, 0x10003000, 0x10003010, self.suppressed)
        results = []
        for vector in (0x10003000, 0x10003010):
            begin, end = self.read32(vector), self.read32(vector + 4)
            results.append([self.interval_addresses.index(self.read32(p)) for p in range(begin, end, 4)])
        return results
