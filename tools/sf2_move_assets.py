"""Offline restoration of original 4743c8/4727a4 XML template expansion.

This is the XML preprocessing path, not the complete C++ Move interpreter.
No original resource is modified. Oracle helpers execute the original code.
"""
import copy
import struct
import xml.etree.ElementTree as ET

from sf2_interval_assets import OriginalIntervals

LISTS = ("Events", "Conditions", "Locks", "Intervals", "Actions")
SINGLETONS = ("SetDirection", "Align", "Velocity", "Tactics")


def canonical(node):
    children = []
    if node.text and node.text.strip(): children.append(["#text", [["value", node.text]], []])
    for child in node:
        children.append(canonical(child))
        if child.tail and child.tail.strip(): children.append(["#text", [["value", child.tail]], []])
    return [node.tag, sorted(map(list, node.attrib.items())), children]


def clone_node(node):
    result = copy.deepcopy(node)
    result.tail = None # pugi append_copy(element) excludes its sibling PCDATA.
    return result


def truth(value):
    return bool(value) and value[0] in "1yYtT"


def merge_list(target, source, name):
    inherited = source.find(name) if source is not None else None
    current = target.find(name) if target is not None else None
    if inherited is None or current is not None and truth(current.get("RewriteTemplates", "")):
        return
    if current is None:
        target.append(clone_node(inherited))
    else:
        current.extend(copy.deepcopy(list(inherited)))


def expand_move(move, templates):
    # Missing references are skipped by original template lookup. Cycles
    # would grow its BFS forever, so reject them before doing any work.
    by_name = {node.get("Name"): node for node in templates if node.tag == "Template"}
    if len(by_name) != sum(node.tag == "Template" for node in templates):
        raise ValueError("duplicate template names require pointer-level identity")

    def visit(name, trail):
        if name in trail: raise ValueError("template cycle")
        node = by_name.get(name)
        if node is not None:
            for parent in node.get("Template", "").split("|"):
                if parent: visit(parent, trail + (name,))

    direct = [name for name in move.get("Template", "").split("|") if name]
    for name in direct: visit(name, ())
    pending = [name for name in direct if name in by_name]
    index = 0
    while index < len(pending):
        node = by_name[pending[index]]
        pending.extend(name for name in node.get("Template", "").split("|") if name in by_name)
        index += 1
        if len(pending) > 10000: raise ValueError("unreasonable template expansion")
    ordered = list(dict.fromkeys(pending))
    result = copy.deepcopy(move)
    for name in ordered:
        template = by_name[name]
        for key, value in template.attrib.items():
            if key not in result.attrib: result.set(key, value)
        for group in LISTS: merge_list(result, template, group)
        for group in SINGLETONS:
            inherited = template.find(group)
            if result.find(group) is None and inherited is not None:
                result.append(clone_node(inherited))
        # Original appends these even immediately after copying Tactics.
        merge_list(result.find("Tactics"), template.find("Tactics"), "Conditions")
    if ordered: result.set("Template", "|".join(ordered))
    return result, ordered


class OriginalMoveXML(OriginalIntervals):
    def expand(self, move, templates):
        self.heap = 0x20000000
        self.allocations = []
        wrapper = ET.Element("Research")
        wrapper.append(copy.deepcopy(templates))
        wrapper.append(copy.deepcopy(move))
        data = ET.tostring(wrapper, encoding="utf-8")
        document, parsed = 0x10003000, 0x10004000
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        self.call(0x4a239ad8, document)
        self.call(0x4a23a0cc, parsed, document, self.INPUT_ADDRESS, len(data), 0x74, 0)
        if self.read32(parsed): raise RuntimeError("original Move XML parse failed")
        strings = 0x10007000
        labels = {}
        for name in ("Research", "Templates", "Move", ""):
            labels[name] = strings
            self.uc.mem_write(strings, name.encode() + b"\0")
            strings += len(name) + 1
        self.empty_string = labels[""]
        root = self.call(0x4a2387a4, document, labels["Research"])
        self.uc.mem_write(0x10005000, struct.pack("<I", root))
        parents = self.call(0x4a2387a4, 0x10005000, labels["Templates"])
        selected = self.call(0x4a2387a4, 0x10005000, labels["Move"])
        self.uc.mem_write(0x10005000, struct.pack("<2I", parents, selected))
        self.uc.mem_write(0x10006000, bytes(32))
        self.call(0x4a4743c8, 0x10005004, 0x10005000, 0x10006000, 0x10006010)
        return self.node(selected)

    def node(self, pointer, depth=0):
        if depth > 128: raise RuntimeError("original XML recursion")
        holder = 0x100a0000 + depth * 0x100
        self.uc.mem_write(holder, struct.pack("<I", pointer))
        name = self.text(self.call(0x4a23876c, holder)).decode()
        if not name:
            # pugixml node_struct value +0xc, independently checked by the
            # explicit PCDATA fixture and the original MagicSawStart tail.
            value = self.read32(pointer + 12)
            if not value: raise RuntimeError("unnamed XML node without text")
            return ["#text", [["value", self.text(value).decode()]], []]
        attributes = []
        attribute = self.call(0x4a238944, holder)
        while attribute:
            self.uc.mem_write(holder + 8, struct.pack("<I", attribute))
            key = self.text(self.call(0x4a238434, holder + 8)).decode()
            value = self.text(self.call(0x4a238138, holder + 8, self.empty_string)).decode()
            attributes.append([key, value])
            attribute = self.call(0x4a238128, holder + 8)
        children = []
        child = self.call(0x4a238970, holder)
        while child:
            children.append(self.node(child, depth + 1))
            self.uc.mem_write(holder + 4, struct.pack("<I", child))
            child = self.call(0x4a2388b8, holder + 4)
        return [name, sorted(attributes), children]
