"""Original Perk XML preparation and definition-cache oracle.

This module prepares source definitions; it does not implement combat effects.
"""
import copy
import struct
import xml.etree.ElementTree as ET

from sf2_item_data_assets import OriginalItemData
from sf2_move_assets import OriginalMoveXML, clone_node
from sf2_move_document import OriginalMoveDocument
from sf2_attack_assets import guest_string


def preprocess(root):
    """4a6fa328/4a6f9abc/4a6f9884; preserve the in-place source order."""
    if root.tag != 'Perks':
        raise ValueError('expected Perks')
    result = copy.deepcopy(root)
    definitions = [n for n in result if n.tag == 'Perk']
    if any('ID' in n.attrib for n in definitions):
        # Original appends another ID attribute. ElementTree cannot represent
        # duplicate attributes; do not silently overwrite an existing one.
        raise ValueError('pre-existing Perk ID requires duplicate XML attributes')
    names = [n.get('Name', '') for n in definitions]
    if len(set(names)) != len(names):
        raise ValueError('duplicate Perk names')
    by_name = dict(zip(names, definitions))

    def expand(node, trail, order):
        direct = list(dict.fromkeys(n for n in node.get('Template', '').split('|') if n))
        for name in reversed(direct):
            if name in trail:
                raise ValueError('Perk template cycle')
            parent = by_name.get(name)
            if parent is None:
                # The original logs this error; never silently invent a perk.
                raise ValueError(f'missing Perk template: {name!r}')
            parent = clone_node(parent)
            expand(parent, trail + (name,), order)
            for key, value in parent.attrib.items():
                if key not in node.attrib:
                    node.set(key, value)
            for child in parent:
                if child.tag == 'Trigger':
                    node.append(clone_node(child))
                elif child.tag == 'Set':
                    current = node.find('Set')
                    if current is None:
                        node.append(clone_node(child))
                    else:
                        for key, value in child.attrib.items():
                            if key not in current.attrib:
                                current.set(key, value)
            order.append(name)

    for node in definitions:
        order = []
        expand(node, (node.get('Name', ''),), order)
        if 'Template' in node.attrib and order:
            node.set('Template', '|'.join(reversed(order)))
    for index, node in enumerate(definitions):
        node.set('ID', str(index))
    return result


def specialize(definition, request):
    """XML stage of 4a256af0 -> 4a6e16fc, before expression parsing."""
    result = clone_node(definition)
    modified = request.find('Set') is not None or request.find('RatingEvaluation') is not None
    if not modified:
        return result, False
    incoming = request.find('Set')
    if incoming is not None:
        current = result.find('Set')
        if current is None:
            current = ET.SubElement(result, 'Set')
        for key, value in incoming.attrib.items():
            current.set(key, value)
    incoming = request.find('RatingEvaluation')
    if incoming is not None and result.find('RatingEvaluation') is None:
        result.append(clone_node(incoming))
    return result, True


class OriginalPerks(OriginalItemData):
    """Larger bounded host arena; actual XML preparation and Perk loader.

    Source documents and the cache stay alive during instance specialization.
    No Perk constructor, trigger factory or definition lookup is intercepted.
    """
    allocate = OriginalMoveDocument.allocate
    node = OriginalMoveXML.node

    def __init__(self):
        super().__init__()
        self.uc.mem_map(0x20400000, 0x1c00000)
        from unicorn import UC_HOOK_CODE
        for address in (0x4a78ac98, 0x4a78f404):
            self.uc.hook_add(UC_HOOK_CODE, self.free, begin=address, end=address)
        self.loaded_xml = {}
        self.loaded_triggers = {}
        self.uc.hook_add(UC_HOOK_CODE, self.observe_load, begin=0x4a6e0f48, end=0x4a6e0f48)
        self.uc.hook_add(UC_HOOK_CODE, self.observe_trigger, begin=0x4a6db8ac, end=0x4a6db8ac)
        self.empty_string = 0x10007000
        self.uc.mem_write(self.empty_string, b'\0')

    def raw_node(self, pointer, depth=0):
        """Read the same pugi layout as node(), without nested emulation."""
        if depth > 128:
            raise RuntimeError('Perk XML depth exceeded')
        name = self.read32(pointer + 8)
        name = self.text(name).decode() if name else ''
        if not name:
            value = self.read32(pointer + 12)
            return ['#text', [['value', self.text(value).decode()]], []]
        attributes = []
        attribute = self.read32(pointer + 0x1c)
        while attribute:
            key, value = self.read32(attribute + 4), self.read32(attribute + 8)
            attributes.append([self.text(key).decode() if key else '',
                               self.text(value).decode() if value else ''])
            attribute = self.read32(attribute + 0x10)
        children = []
        child = self.read32(pointer + 0x10)
        while child:
            children.append(self.raw_node(child, depth + 1))
            child = self.read32(child + 0x18)
        return [name, sorted(attributes), children]

    def observe_load(self, uc, address, size, context):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
        obj = uc.reg_read(UC_ARM_REG_R0)
        self.loaded_xml[obj] = self.raw_node(uc.reg_read(UC_ARM_REG_R1))
        self.loaded_triggers[obj] = []

    def observe_trigger(self, uc, address, size, context):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
        obj = uc.reg_read(UC_ARM_REG_R0)
        self.loaded_triggers[obj].append(self.raw_node(self.read32(uc.reg_read(UC_ARM_REG_R1))))

    def pairs(self, obj):
        return [[guest_string(self, p), guest_string(self, p + 12)] for p in range(
            self.read32(obj + 0xf8), self.read32(obj + 0xfc), 24)]

    def request(self, node):
        document = self.parse_document(ET.tostring(node), 0x10022000)
        holder = self.child(document, node.tag, 0x10006030)
        return self.call(0x4a256af0, holder)

    def checkpoint(self):
        """Snapshot live cache/registries for isolated requests, not game saves."""
        from elftools.elf.elffile import ELFFile
        from sf2_recovery import INPUT
        with (INPUT / 'ShadowFight2.elf').open('rb') as stream:
            segments = [(s['p_vaddr'], s['p_memsz']) for s in ELFFile(stream).iter_segments()
                        if s['p_type'] == 'PT_LOAD' and s['p_flags'] & 2]
        self.saved_heap = self.heap
        self.saved_memory = [(a, bytes(self.uc.mem_read(a, n))) for a, n in segments]
        self.saved_memory.append((0x20000000, bytes(self.uc.mem_read(0x20000000, self.heap - 0x20000000))))
        self.saved_xml = dict(self.loaded_xml)
        self.saved_triggers = dict(self.loaded_triggers)

    def rewind(self):
        for address, data in self.saved_memory:
            self.uc.mem_write(address, data)
        self.heap = self.saved_heap
        self.loaded_xml = dict(self.saved_xml)
        self.loaded_triggers = dict(self.saved_triggers)

    def call(self, address, *args):
        from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0
        try:
            return super().call(address, *args)
        except RuntimeError as error:
            if str(error) != 'instruction budget exhausted':
                raise
        self.uc.emu_start(self.uc.reg_read(UC_ARM_REG_PC), self.STOP, count=200_000_000)
        if self.uc.reg_read(UC_ARM_REG_PC) != self.STOP:
            raise RuntimeError('Perk instruction budget exhausted')
        return self.uc.reg_read(UC_ARM_REG_R0)

    def parse_document(self, raw, document=0x10020000):
        self.uc.mem_write(self.INPUT_ADDRESS, raw)
        self.call(0x4a239ad8, document)
        self.call(0x4a23a0cc, 0x10005000, document, self.INPUT_ADDRESS, len(raw), 0x74, 0)
        if self.read32(0x10005000):
            raise RuntimeError('original Perk XML parse failed')
        return document

    def child(self, holder, name, output=0x10006000):
        self.uc.mem_write(0x10007100, name.encode() + b'\0')
        pointer = self.call(0x4a2387a4, holder, 0x10007100)
        self.uc.mem_write(output, struct.pack('<I', pointer))
        return output

    def prepare(self, raw):
        self.heap = 0x20000000
        self.allocations = []
        self.uc.mem_write(0x4a90d294, bytes(12))
        document = self.parse_document(raw)
        # Original only writes debug XML when this existing global is nonempty.
        # It is empty in the ELF; fail if this environmental assumption changes.
        if self.text(self.call(0x4a1c805c)):
            raise RuntimeError('original debug output unexpectedly enabled')
        if self.call(0x4a6fa328, document) != 1:
            raise RuntimeError('original Perk preparation failed')
        self.perks_holder = self.child(document, 'Perks', 0x10006010)
        return self.node(self.read32(self.perks_holder))

    def load_cache(self):
        self.environment()
        # No Marmalade thread extension in this isolated single-thread oracle.
        # Execute the real local-static initializers without the optional
        # weak pthread hook, then initialize the real C locale facets.
        self.uc.mem_write(0x4a8f02a4, bytes(4))
        self.call(0x4a77537c)
        wrapper = ET.Element('Research')
        wrapper.append(copy.deepcopy(self.definitions))
        document = self.parse_document(ET.tostring(wrapper), 0x10021000)
        research = self.child(document, 'Research')
        self.setup_metadata(self.read32(self.child(research, 'Attributes', 0x10006020)))
        self.call(0x4a6b9500, 0x4a8fbbc8, self.perks_holder)
        return [self.read32(p) for p in range(self.read32(0x4a8fbbc8), self.read32(0x4a8fbbcc), 4)]
