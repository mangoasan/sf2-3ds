"""Genuine ARM fight of OriginalFightAi whose fighters own real Perks.

The definitions are whole <Perk> elements of perks.xml: the named ones and the Templates they need. The
original preparation 0x4a6fa328 fills the Templates in, the original loader 0x4a6b9500 builds the Perk
objects with their Triggers, 0x4a6fc1fc registers a ModelObject with the perks of its ModelInfo (+0x160) in the
PerkManager of the fight. The events of a hit (codes 5..8 of 0x4a700814), their Conditions, the string interpreter and
the Actions then run inside the whole frames 0x4a4165f4.

Left out: the other definitions of perks.xml (nobody here owns them).
"""
import copy
import struct
import xml.etree.ElementTree as ET

from sf2_fight_ai_oracle import OriginalFightAi
from sf2_recovery import INPUT

PERKS = INPUT / 'unpacked/files/assets/perks.xml'
PERK_XML, PERK_SIZE = 0x13800000, 0x100000
PERK_BOUNDARIES = dict(prepare=0x4a6fa328, load=0x4a6b9500, add_actor=0x4a6fc1fc, pre_crit=0x4a40efd8, post_crit=0x4a40efe8, hit_events=0x4a40ed54,
                       deliver=0x4a700814, set_hit=0x4a6fca30, compare=0x4a6e0360)


def definitions(names):
    """The <Perk> elements with these names and everything they inherit, in the order of the file."""
    rows = {p.get('Name'): p for p in ET.parse(PERKS).getroot().findall('Perk')}
    wanted, todo = set(), list(names)
    while todo:
        name = todo.pop()
        if name not in wanted:
            wanted.add(name)
            todo += (rows[name].get('Template') or '').split('|') if rows[name].get('Template') else []
    root = ET.Element('Perks')
    for name, p in rows.items():
        if name in wanted:
            root.append(copy.deepcopy(p))
    return root


class OriginalFightPerks(OriginalFightAi):
    perk_hits = None

    def load_perks(self, names):
        """{name: Perk object}."""
        from unicorn import UC_HOOK_CODE
        uc = self.uc
        uc.mem_map(PERK_XML, PERK_SIZE)
        data = ET.tostring(definitions(names), encoding='utf-8')
        uc.mem_write(PERK_XML, data + b'\0')
        self.call(0x4a239ad8, self.DOC)
        self.call(0x4a23a0cc, self.RESULT, self.DOC, PERK_XML, len(data), 0x74, 0)
        if self.read32(self.RESULT):
            raise RuntimeError('perks.xml failed')
        self.perk_hits = {k: 0 for k in PERK_BOUNDARIES}
        for k, at in PERK_BOUNDARIES.items():
            uc.hook_add(UC_HOOK_CODE, lambda u, a, s, key: self.perk_hits.__setitem__(key, self.perk_hits[key] + 1), k, begin=at, end=at)
        uc.hook_add(UC_HOOK_CODE, self._calloc, begin=0x4a78c4ac, end=0x4a78c4ac)
        cache = PERK_XML + PERK_SIZE - 0x100

        def run():
            uc.mem_write(0x4a8f02a4, bytes(4))          # no weak pthread hook, as in OriginalPerks.load_cache
            self.call(0x4a77537c)                       # the C++ locale
            uc.mem_write(0x4a90d294, bytes(12))
            if self.call(0x4a6fa328, self.DOC) != 1:
                raise RuntimeError('the preparation of the perks failed')
            holder = self.perk_child()
            self.call(0x4a6b9500, cache, holder)
        self.persistent(run)
        self.perks = {self.text(p + 0x60).decode(): p for p in self.words(cache)}
        return self.perks

    def _calloc(self, uc, address, size, context):
        """Heap service: calloc of the C library (strtod and printf of doubles ask it), in the arena of malloc."""
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
        count = self.reg32_read(UC_ARM_REG_R0) * self.reg32_read(UC_ARM_REG_R1)
        self.reg32_write(UC_ARM_REG_R0, count)
        self.allocate(uc, address, size, context)
        uc.mem_write(self.reg32_read(UC_ARM_REG_R0), bytes(count))

    def perk_child(self):
        """pugi: the node Perks of the document, as a one-word holder."""
        scratch = PERK_XML + PERK_SIZE - 0x80
        self.uc.mem_write(scratch, b'Perks\0')
        self.put32(scratch + 0x20, self.call(0x4a2387a4, self.DOC, scratch))
        return scratch + 0x20

    def arm_perks(self, names):
        """After arm_round: names of the Perks of both fighters."""
        self.uc.mem_write(0x4a8f02a4, bytes(4))
        self.in_cycle_arena(0x4a77537c)                 # every fight starts from restored memory: the locale again
        self.uc.mem_write(self.manager + 0x1c, bytes(12))
        for i, mine in enumerate(names):
            info = self.read32(self.obj(i) + 0x1f4)
            rows = [self.perks[n] for n in mine]
            at = self.fixture(struct.pack(f'<{len(rows) or 1}I', *rows or [0]))
            self.uc.mem_write(info + 0x160, struct.pack('<3I', at, at + 4 * len(rows), at + 4 * len(rows)) if rows else bytes(12))
            self.in_cycle_arena(0x4a6fc1fc, self.manager, self.obj(i))
