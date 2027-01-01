"""Genuine ConditionKeys XML constructor and predicates; no predicate stubs.

Empty STL map headers are a constructor-state fixture. 477940 fills them with
the original enum initializer; 477498 performs actual tree lookup/insertion.
Only allocator/delete services use OriginalLoader's bounded arena.
"""
import struct
import xml.etree.ElementTree as ET
from unicorn import UC_HOOK_CODE
from sf2_recovery import INPUT, OriginalLoader

BOUNDARIES = {
    0x4a477940: 'enum_initialize', 0x4a477498: 'key_enum',
    0x4a45c628: 'keys_xml_constructor', 0x4a458b44: 'condition_base',
    0x4a44c448: 'finalize', 0x4a44c258: 'mirror',
    0x4a44c4fc: 'list_match', 0x4a44c658: 'info_match',
    0x4a45c438: 'condition_eval',
}


class OriginalInputKeys(OriginalLoader):
    CONDITION = 0x10020000
    KEYS = 0x10020400
    CONTEXT = 0x10020800
    DATA = 0x10021000

    def __init__(self):
        super().__init__(INPUT/'ShadowFight2.elf')
        self.allocation_fill = 0xa5
        self.hits = dict.fromkeys(BOUNDARIES.values(), 0)
        for address, name in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self.observe, user_data=name, begin=address, end=address)
        # Four real std::map headers, empty and self-linked. No enum replies.
        for i, address in enumerate((0x4a904d68, 0x4a904d74, 0x4a904e0c, 0x4a904d80)):
            sentinel = 0x10030000 + i*0x40
            self.uc.mem_write(sentinel, struct.pack('<4I', 0, 0, sentinel, sentinel))
            self.uc.mem_write(address, struct.pack('<2I', sentinel, 0))
        self.call(0x4a477940)
        self.base_heap = self.heap

    def observe(self, uc, address, size, name):
        self.hits[name] += 1

    def load(self, node):
        self.heap = self.base_heap
        self.allocations = []
        data = ET.tostring(node, encoding='utf-8')
        doc, result, holder = 0x10003000, 0x10004000, 0x10005000
        name = 0x10007000
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        self.call(0x4a239ad8, doc)
        self.call(0x4a23a0cc, result, doc, self.INPUT_ADDRESS, len(data), 0x74, 0)
        if self.read32(result): raise RuntimeError('ConditionKeys XML failed')
        self.uc.mem_write(name, node.tag.encode()+b'\0')
        root = self.call(0x4a2387a4, doc, name)
        self.uc.mem_write(holder, struct.pack('<I', root))
        self.uc.mem_write(self.CONDITION, b'\xa5'*0xa0)
        self.call(0x4a45c628, self.CONDITION, holder)
        self.runtime_heap = self.heap
        return [self.read_info(self.CONDITION+offset) for offset in (0x14, 0x58)]

    def read_info(self, address):
        lists = []
        for off in (0, 12, 24):
            begin, end = self.read32(address+off), self.read32(address+off+4)
            if end < begin or (end-begin)%4: raise RuntimeError('Invalid original key vector')
            lists.append(list(struct.unpack('<'+'I'*((end-begin)//4), self.uc.mem_read(begin,end-begin))) if begin!=end else [])
        return lists + [self.read32(address+0x3c)]

    def put_info(self, address, lists):
        self.uc.mem_write(address, b'\xa5'*0x44)
        for index, values in enumerate(lists[:3]):
            ptr = self.DATA+(address-self.KEYS)*4+index*0x100
            if values: self.uc.mem_write(ptr, struct.pack('<'+'I'*len(values), *values))
            self.uc.mem_write(address+index*12, struct.pack('<3I', ptr, ptr+len(values)*4, ptr+len(values)*4))
        self.uc.mem_write(address+0x3c, struct.pack('<I', lists[3]))

    def evaluate(self, available, direction, orientation, enabled, negate):
        self.heap = self.runtime_heap
        self.put_info(self.KEYS, available)
        self.uc.mem_write(self.KEYS+0x40, bytes([orientation]))
        self.uc.mem_write(self.CONTEXT, b'\xa5'*0xac)
        self.uc.mem_write(self.CONTEXT, struct.pack('<I', self.KEYS))
        self.uc.mem_write(self.CONTEXT+0x84, struct.pack('<I', direction & 0xffffffff))
        self.uc.mem_write(self.CONTEXT+0xa8, bytes([enabled]))
        self.uc.mem_write(self.CONDITION+0xc, bytes([negate]))
        before = bytes(self.uc.mem_read(self.CONDITION,0x8c))
        context = bytes(self.uc.mem_read(self.CONTEXT,0xac))
        keys = bytes(self.uc.mem_read(self.KEYS,0x44))
        result = self.call(0x4a45c438, self.CONDITION, self.CONTEXT)
        if (bytes(self.uc.mem_read(self.CONDITION,0x8c))!=before or
            bytes(self.uc.mem_read(self.CONTEXT,0xac))!=context or
            bytes(self.uc.mem_read(self.KEYS,0x44))!=keys):
            raise RuntimeError('Original key predicate mutated inputs')
        return result
