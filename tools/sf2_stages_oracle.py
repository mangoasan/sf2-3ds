"""The opponents of a fight of stages.xml as the original builds them, groups included.

Unchanged and whole: 0x4a26cab8 reads <Warriors> (the Templates through 0x4a26babc and 0x4a26b9f0, the WarriorGroups through
0x4a26c610), 0x4a26a1a0 a <Warrior> of a fight over the ModelInfo of its Template (as 0x4a2709ec does it), 0x4a26bd10 the list of its
opponents: for opponent k of Number each Group gives a row (number k, or a drawn one with Random, without repeats with NoDoubles),
every row is laid over the one before it and the Warrior itself over all of them; 0x4a6d559c the totals.

Adapter: the draws 0x4a2628e8 / 0x4a20ef80 inside 0x4a26bd10 answer the row the caller asks for, so that every row can be prepared;
new, delete, calloc and realloc take memory from an arena.
Fixtures: those of sf2_battles.OriginalWarriors; the document holds the Attributes, the items and the fights that are asked for.
"""
import copy
import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

import sf2_battles as B
from sf2_item_data_assets import OriginalItemData

ARENA, ARENA_SIZE, XML, XML_SIZE, RECORDS = 0x30000000, 0x8000000, 0x38000000, 0x800000, 0x39000000
STORAGE, WORK, DOC, RESULT = 0x10040000, 0x10050000, 0x10052000, 0x10053000
LIST_BUILDER = (0x4a26bd10, 0x4a26c340)
SLOTS = dict(Skeleton=0xd4, Weapon=0xd8, Armor=0xdc, Helm=0xe0, Ranged=0xe4, Magic=0xe8)
require = B.require


class OriginalStages(B.OriginalWarriors):
    def __init__(self, fights):
        """fights: [(zone, battle, fight)]."""
        super().__init__()
        self.uc.mem_map(ARENA, ARENA_SIZE)
        self.uc.mem_map(XML, XML_SIZE)
        self.uc.mem_map(RECORDS, 0x200000)
        self.top, self.row, self.drawn = ARENA, None, 0
        self.uc.hook_add(UC_HOOK_CODE, self._draw_row, begin=0x4a2628e8, end=0x4a2628e8)
        self.uc.hook_add(UC_HOOK_CODE, self._draw_number, begin=0x4a20ef80, end=0x4a20ef80)
        self.uc.hook_add(UC_HOOK_CODE, self._realloc, begin=0x4a78c88c, end=0x4a78c88c)
        self.uc.hook_add(UC_HOOK_CODE, self.free, begin=0x4a78f404, end=0x4a78f404)         # another operator delete
        self.load(fights)

    # ------------------------------------------------------------ services
    def allocate(self, uc, address, size, context):
        count = max(uc.reg_read(UC_ARM_REG_R0), 1)
        at, self.top = self.top, (self.top + count + 15) & ~15
        require(self.top <= ARENA + ARENA_SIZE, 'arena of the stages')
        uc.mem_write(at, b'\xa5' * count)
        uc.reg_write(UC_ARM_REG_R0, at)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _realloc(self, uc, address, size, context):
        """realloc of the C library in the same arena, as in the hit oracle: the old bytes, then whatever was there."""
        old, count = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)
        data = bytes(uc.mem_read(old, count)) if old else b''
        uc.reg_write(UC_ARM_REG_R0, count)
        self.allocate(uc, address, size, context)
        if data:
            uc.mem_write(uc.reg_read(UC_ARM_REG_R0), data)

    def call(self, address, *args):
        try:
            return super().call(address, *args)
        except RuntimeError as error:
            if 'budget' not in str(error):
                raise
        for _ in range(400):
            self.uc.emu_start(self.uc.reg_read(UC_ARM_REG_PC), self.STOP, count=50_000_000)
            if self.uc.reg_read(UC_ARM_REG_PC) == self.STOP:
                return self.uc.reg_read(UC_ARM_REG_R0)
        raise RuntimeError(f'{address:#x} does not return')

    def _draw_row(self, uc, address, size, _):
        """(group, the rows drawn before) -> a ModelInfo of the group. A fight whose Random groups differ in size (ZONE_3 Survival_INTERMISSION:
        13, 14 and 4 rows) is walked by the rows of the largest one; a smaller group starts again at its first row, as _draw_number does."""
        if self.row is None:
            return
        group = uc.reg_read(UC_ARM_REG_R0)
        begin, end = self.o32(group), self.o32(group + 4)
        require(end > begin, 'a row of a group')
        self.drawn += 1
        uc.reg_write(UC_ARM_REG_R0, self.o32(begin + 4 * (self.row % ((end - begin) // 4))))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _draw_number(self, uc, address, size, _):
        """(generator, count) -> a number, where the list builder itself draws."""
        if self.row is not None and LIST_BUILDER[0] <= uc.reg_read(UC_ARM_REG_LR) < LIST_BUILDER[1]:
            self.drawn += 1
            uc.reg_write(UC_ARM_REG_R0, self.row % max(uc.reg_read(UC_ARM_REG_R1), 1))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def string(self, address):
        begin, end = self.o32(address), self.o32(address + 4)
        return bytes(self.uc.mem_read(begin, end - begin)).decode() if end > begin else ''

    def child(self, holder, name):
        self.uc.mem_write(WORK + 0x100, name.encode() + b'\0')
        self.put(WORK + 0x80, holder)
        return self.call(0x4a2387a4, WORK + 0x80, WORK + 0x100)

    def children(self, node):
        self.put(WORK + 0x90, node)
        at, out = self.call(0x4a238970, WORK + 0x90), []
        while at:
            out.append(at)
            self.put(WORK + 0x90, at)
            at = self.call(0x4a2388b8, WORK + 0x90)
        return out

    # ------------------------------------------------------------ the file
    @staticmethod
    def stripped(warrior, rules):
        """The Warrior with the things of <EquipItem ApplyTo="Bot"> of his fight (ZONE_2 Challenge 15: no armor and no helm). Only with that word: the
        rule reads ApplyTo by itself (0x4a4b5fdc), and without it the thing is for the player alone."""
        given = [r for r in (rules.findall('EquipItem') if rules is not None else ()) if r.get('ApplyTo') == 'Bot' and r.get('Eclipse') is None]
        if given:
            kinds = {i.get('Name'): i.get('Type') for i in ET.parse(B.ITEMS).getroot().iter('Item')}
            worn = warrior.find('Items')
            worn = ET.SubElement(warrior, 'Items') if worn is None else worn
            for rule in given:
                for old in [i for i in worn if kinds.get(i.get('Name')) == kinds[rule.get('Name')]]:
                    worn.remove(old)
                ET.SubElement(worn, 'Item', Name=rule.get('Name'))
        return warrior

    def load(self, fights):
        stages = ET.parse(B.STAGES).getroot()
        warriors = next(stages.iter('WarriorGroup'), None)
        holder = next(e for e in stages.iter('Warriors') if e.find('WarriorGroups') is not None)
        require(warriors is not None, 'no groups in stages.xml')
        document = ET.Element('Research')
        document.append(copy.deepcopy(self.definitions))
        wanted = ET.Element('Fights')
        self.warriors = {}
        for where in fights:
            zone, battle, fight = where[:3]
            own = stages.find(f"./Zones/Zone[@Name='{zone}']/Battle[@Name='{battle}']")
            row = own.find(f"Fight[@Name='{fight}']/Warriors")
            if row is None:                                     # the Ascension: 0x4a2a02c8 draws the opponents of all its fights from the Battle
                row = own.find('Warriors')
            for n, w in enumerate(row.findall('Warrior') if row is not None else []):
                self.warriors[(zone, battle, fight, n)] = len(wanted)
                wanted.append(self.stripped(copy.deepcopy(w), own.find(f"Fight[@Name='{fight}']/Rules")))
        names = list(dict.fromkeys(i.get('Name') for part in (holder, wanted) for e in part.iter('Items') for i in e))
        catalogue = {i.get('Name'): i for i in ET.parse(B.ITEMS).getroot().iter('Item')}
        items = ET.SubElement(document, 'Items')
        self.unknown = [n for n in names if n not in catalogue]         # 0x4a26a1a0 looks the name up and finds nothing
        for n in names:
            if n in catalogue:
                items.append(copy.deepcopy(catalogue[n]))
        ET.SubElement(document, 'Stages').append(copy.deepcopy(holder))
        document.append(wanted)

        data = ET.tostring(document, encoding='utf-8')
        self.uc.mem_write(XML, data)
        self.environment('android', 0, (0x13579bdf, 0x2468ace0), 0x10203040)
        self.put(0x4a8f02a4, 0)                                 # no pthread: one thread
        self.call(0x4a77537c)                                   # locale
        self.call(0x4a239ad8, DOC)
        self.call(0x4a23a0cc, RESULT, DOC, XML, len(data), 0x74, 0)
        require(not self.o32(RESULT), 'stages.xml failed')
        root = self.child(self.o32(DOC), 'Research')
        parts = self.children(root)
        self.setup_metadata(parts[0])
        records = []
        for node in self.children(parts[1]):
            records.append(RECORDS + 0x400 * len(records))
            self.uc.mem_write(records[-1], b'\xa5' * 0x400)
            self.put(WORK, node)
            self.call(0x4a258770, records[-1], node, 0x10009080, 0x10009080)
        self.uc.mem_write(STORAGE, bytes(0xca8))
        self.put(0x4a8fbd9c, STORAGE)
        table = RECORDS + 0x400 * len(records)
        self.put(table, *records)
        self.put(STORAGE + 0x1c4, table, table + 4 * len(records), table + 4 * len(records))
        targets = [(r.get('Name').encode(), int(r.get('Value'))) for r in ET.parse(B.SETTINGS).getroot().find('.//AlignTargetAttributes')]
        row, text = 0x10021000, 0x10021400
        for i, (name, value) in enumerate(targets):
            self.uc.mem_write(text, name + b'\0')
            self.put(row + 16 * i, text, text + len(name), text + len(name) + 1, value)
            text += len(name) + 1
        self.put(0x4a90cee4, row, row + 16 * len(targets), row + 16 * len(targets))
        self.put(STORAGE + 0x734, root)                         # its child Stages
        self.call(0x4a239ad8, STORAGE + 0x7fc)
        self.put(0x4a8f0300, self.o32(0x4a8f0300))
        require(self.call(0x4a26cab8, STORAGE) == 1, '0x4a26cab8')
        self.nodes = self.children(parts[3])
        require(len(self.nodes) == len(wanted), 'the Warriors of the fights')
        self.keys = attribute_keys = B.attribute_names(self)
        require(len(attribute_keys) == len(self.names), 'definitions')
        self.elements = list(wanted)

    # ------------------------------------------------------------ the opponents
    def groups_of(self, where):
        return [dict(g.attrib) for g in self.elements[self.warriors[where]].findall('Groups/Group')]

    def opponents(self, where, row=None):
        """Addresses of the ModelInfo of every opponent this Warrior stands for; row: what a Random group gives."""
        node, element = self.nodes[self.warriors[where]], self.elements[self.warriors[where]]
        base = 0
        if element.get('Template'):
            name = element.get('Template').encode()
            self.uc.mem_write(WORK + 0x200, name + b'\0')
            self.put(WORK + 0x1f0, WORK + 0x200, WORK + 0x200 + len(name), WORK + 0x201 + len(name))
            found = self.call(0x4a25df0c, STORAGE, WORK + 0x1f0)
            require(found, f'no Template {element.get("Template")}')
            base = self.o32(found)
        self.put(WORK + 0x10, node)
        info = self.call(0x4a26a1a0, STORAGE, WORK + 0x10, base)
        self.put(info + 0xcc, node)                             # 4a2709ec
        self.row = row
        try:
            self.call(0x4a26bd10, WORK + 0x20, STORAGE, info, self.o32(info + 0x84))
        finally:
            self.row = None
        out = [self.o32(p) for p in range(self.o32(WORK + 0x20), self.o32(WORK + 0x24), 4)]
        for p in out:
            self.call(0x4a6d559c, p)
        return out

    def read(self, info):
        """Worn items, totals, AttributesAlign and the words the panel shows."""
        value, attributes = WORK + 0x300, []
        for key, name in self.keys:
            self.put(value, 0)
            require(self.call(0x4a251bd8, info + 0x1d8, key, value, 1, 0), f'no number of {name}')
            attributes.append((name.encode(), struct.unpack('<i', self.uc.mem_read(value, 4))[0]))
        items = {slot: self.string(self.o32(info + at) + 0x4c) for slot, at in SLOTS.items() if self.o32(info + at)}
        align = [struct.unpack('<2I2i', self.uc.mem_read(p, 16)) for p in range(self.o32(info + 0x30), self.o32(info + 0x34), 16)]
        return dict(items=items, attributes=attributes, align=align, first_name=self.string(info + 0x130), avatar=self.string(info + 0x148),
                    cheat=self.uc.mem_read(info + 0x109, 1)[0])


if __name__ == '__main__':
    import sys
    import time
    started = time.time()
    o = OriginalStages([tuple(a.split('/')) for a in sys.argv[1:]] or list(B.BATTLES.values()))
    print(f'loaded {time.time() - started:.1f} s, {(o.top - ARENA) >> 10} KB', flush=True)
    for where in o.warriors:
        for row in ((0, 3) if any(g.get('Random') for g in o.groups_of(where)) else (None,)):
            infos = o.opponents(where, row)
            got = [o.read(p) for p in infos]
            print('/'.join(map(str, where)), 'row', row, 'opponents', len(got))
            for n, g in enumerate(got[:2] if len(got) > 1 else got):
                print('  ', n, g['items'], g['first_name'], g['avatar'], 'align', len(g['align']), {k.decode(): v for k, v in g['attributes'] if v})
            if where[:3] in B.BATTLES.values():
                old, align, _ = B.opponent(where[:3])
                print('   same as sf2_battles.opponent:', old == got[0]['attributes'], align == got[0]['align'], len(align))
