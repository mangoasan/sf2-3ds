"""Battles of stages.xml that the application offers: the opponent, the place, the rules, the rewards.

The ModelInfo of a Warrior is built here as 0x4a5977a4 does it: the original 0x4a267410(storage, element, info, 1) is
called for its farthest Template without an info, then for every nearer one and for the Warrior itself with the info
before it, which it copies and changes. Its items of list.xml are loaded by the original 0x4a258770 into the item storage
(0x4a266ed4, vector +0x1c4) and <AlignTargetAttributes> of internalSettings.xml in the vector 0x4a90cee4, the fixture
of this module. With the last argument 1 the number of every attribute is the one of the element, the one of the info if there is none, plus
WarriorPower for the attributes of that list: 0x4a6d559c then prefers it to the sum of the items and the level.
"""
import copy
import struct
import xml.etree.ElementTree as ET

from sf2_item_data_assets import OriginalItemData
from sf2_recovery import INPUT
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1



def require(ok, what):
    if not ok:
        raise RuntimeError(what)


ASSETS = INPUT / 'unpacked/files/assets'
STAGES, ITEMS, SETTINGS = ASSETS / 'stages.xml', ASSETS / 'list.xml', ASSETS / 'internalSettings.xml'
# id -> zone, battle, fight
BATTLES = {'kenji': ('Punchbag', 'Bosses', '1'), 'monkey': ('ZONE_1', 'Tournament', '1'), 'iron': ('ZONE_1', 'Tournament', '4')}
SLOTS = {0x35: 'skeleton', 0x36: 'weapon', 0x37: 'armor', 0x38: 'helm', 0x39: 'ranged', 0x3a: 'magic'}


_STAGES_CACHE = {}


def elements(where):
    zone, battle, fight = where[:3]
    key = str(STAGES)
    root = _STAGES_CACHE.get(key)
    if root is None:
        root = ET.parse(STAGES).getroot()
        _STAGES_CACHE[key] = root
    b = root.find(f"./Zones/Zone[@Name='{zone}']/Battle[@Name='{battle}']")
    return root, b, b.find(f"Fight[@Name='{fight}']")


def lineage(where):
    """A Warrior of a fight after its Templates, the farthest one first; a fourth word of where is its number (0)."""
    root, _, fight = elements(where)
    templates = {t.get('Name'): t for t in root.iter('Template')}
    rows, row = [], fight.findall('Warriors/Warrior')[where[3] if len(where) > 3 else 0]
    while row is not None:
        rows.insert(0, row)
        row = templates.get(row.get('Template'))
    return rows


class OriginalWarriors(OriginalItemData):
    """One call of build() per object."""
    def __init__(self):
        super().__init__()
        self.uc.hook_add(UC_HOOK_CODE, self.calloc, begin=0x4a78c4ac, end=0x4a78c4ac)
        self.uc.hook_add(UC_HOOK_CODE, self.free, begin=0x4a78ac90, end=0x4a78ac90)         # operator delete[]

    def calloc(self, uc, address, size, context):
        count = uc.reg_read(UC_ARM_REG_R0) * uc.reg_read(UC_ARM_REG_R1)
        uc.reg_write(UC_ARM_REG_R0, count)
        self.allocate(uc, address, size, context)
        uc.mem_write(uc.reg_read(UC_ARM_REG_R0), bytes(count))

    def put(self, address, *values):
        self.uc.mem_write(address, struct.pack(f'<{len(values)}I', *values))

    def build(self, where, align=True):
        rows = lineage(where)
        names = list(dict.fromkeys(i.get('Name') for row in rows for i in row.findall('Items/*')))
        catalogue = {i.get('Name'): i for i in ET.parse(ITEMS).getroot().iter('Item')}
        document = ET.Element('Research')
        document.append(copy.deepcopy(self.definitions))
        items = ET.SubElement(document, 'Items')
        for n in names:
            items.append(copy.deepcopy(catalogue[n]))
        document.extend(copy.deepcopy(rows))
        root = self.parse_action(document)
        self.environment('android', 0, (0x13579bdf, 0x2468ace0), 0x10203040)
        cursor, scratch = 0x10008200, 0x10008400
        self.put(cursor, self.call(0x4a238970, root))
        self.setup_metadata(struct.unpack('<I', self.uc.mem_read(cursor, 4))[0])
        self.put(cursor, self.call(0x4a2388b8, cursor))
        self.put(cursor + 4, self.call(0x4a238970, cursor))
        objects = []
        while self.o32(cursor + 4):
            objects.append(0x10030000 + 0x400 * len(objects))
            self.uc.mem_write(objects[-1], bytes([0xa5]) * 0x400)
            self.call(0x4a258770, objects[-1], self.o32(cursor + 4), 0x10009080, 0x10009080)
            self.put(cursor + 4, self.call(0x4a2388b8, cursor + 4))
        require(len(objects) == len(names), 'items of the Warrior')
        self.put(0x4a8f02a4, 0)                                 # no pthread: one thread
        self.call(0x4a77537c)                                   # locale
        storage, table = 0x10040000, 0x10020000
        self.uc.mem_write(storage, bytes(0xca8))
        self.put(0x4a8fbd9c, storage)
        self.put(table, *objects)
        self.put(storage + 0x1c4, table, table + 4 * len(objects), table + 4 * len(objects))
        targets = [(r.get('Name').encode(), int(r.get('Value'))) for r in ET.parse(SETTINGS).getroot().find('.//AlignTargetAttributes')] if align else []
        row, text = 0x10021000, 0x10021400
        for i, (name, value) in enumerate(targets):
            self.uc.mem_write(text, name + b'\0')
            self.put(row + 16 * i, text, text + len(name), text + len(name) + 1, value)
            text += len(name) + 1
        self.put(0x4a90cee4, row, row + 16 * len(targets), row + 16 * len(targets))
        info = 0
        for _ in rows:
            self.put(cursor, self.call(0x4a2388b8, cursor))
            info = self.call(0x4a267410, storage, cursor, info, 1)
        return info, dict(zip(objects, names)), rows

    def o32(self, address):
        return struct.unpack('<I', self.uc.mem_read(address, 4))[0]


def attribute_names(o):
    """Definitions of 0x4a6bb4d0 in their order: the address of the key and its name."""
    table = o.call(0x4a6bb4d0)
    rows = []
    for at in range(o.o32(table), o.o32(table + 4), 4):
        key = o.call(0x4a6af6d0, o.o32(at))
        name = o.call(0x4a1f5ba0, key)
        rows.append((key, bytes(o.uc.mem_read(name, 64)).split(b'\0')[0].decode()))
    return rows


def opponent(where, additions=((), ())):
    """(attributes, AttributesAlign) of the opponent as the original builds it, and the DamageFactor of the player:
    additions (player, opponent) of the Rules go through the original AttributesRule::initRule 0x4a4ad378."""
    o = OriginalWarriors()
    info, _, _ = o.build(where)
    value = 0x10008500
    o.call(0x4a6d559c, info)                                    # the totals +0x1d8 a fight reads
    names = attribute_names(o)
    key = {n: k for k, n in names}
    player = o.call(0x4a6d8cdc, info)       # a copy (copy constructor); of the player only DamageFactor is read, 0 at the start
    o.put(value, 0)
    o.call(0x4a252938, player + 0x1d8, key['DamageFactor'], value, 0)
    for side, rows in enumerate(additions):
        for name, number in rows:
            o.call(0x4a4ad378, rule(o, side + 1, name, number), fight(o, player, info))
    out = []
    for k, name in names:
        o.put(value, 0)
        require(o.call(0x4a251bd8, info + 0x1d8, k, value, 1, 0), f'no number of {name}')
        out.append((name.encode(), struct.unpack('<i', o.uc.mem_read(value, 4))[0]))
    o.put(value, 0)
    require(o.call(0x4a251bd8, player + 0x1d8, key['DamageFactor'], value, 1, 0), 'DamageFactor of the player')
    mine = struct.unpack('<i', o.uc.mem_read(value, 4))[0]
    align = [struct.unpack('<2I2i', o.uc.mem_read(p, 16)) for p in range(o.o32(info + 0x30), o.o32(info + 0x34), 16)]
    return out, align, mine


def rule(o, apply, name, number):
    """An AttributesRule with one row: +0x44 ApplyTo, +0x58 the header of its map (left +8), the node: key +0x10, value +0x1c."""
    at, text = 0x10060000, 0x10060400
    o.uc.mem_write(at, bytes(0x400))
    o.uc.mem_write(text, name + b'\0')
    header, node = at + 0x100, at + 0x200
    o.put(at + 0x44, apply)
    o.put(at + 0x58, header)
    o.put(header, 0, node, node, node)                          # colour, parent, left, right
    o.put(node, 1, header, 0, 0, text, text + len(name), text + len(name) + 1)
    o.uc.mem_write(node + 0x1c, struct.pack('<f', number))
    return at


def fight(o, player, opponent):
    """The fight 0x4a4ad378 reads: +8 the ModelInfo of the player, +0xc the one of the opponent."""
    at = 0x10060800
    o.put(at, 0, 0, player, opponent)
    return at


def warrior_value(where, name, default=None):
    return next((r.get(name) for r in reversed(lineage(where)) if r.get(name) is not None), default)


def perks(where):
    """The Perks with Triggers of the opponent that the port runs; the others of its Templates only open Moves."""
    _, _, fight = elements(where)
    names = {p.get('Name') for row in lineage(where) for p in row.iter('Perk')}
    from sf2_fight_pack import MOVE_PERKS
    strange = names - {'PERK_BEGINNER'} - {p.decode() for p in MOVE_PERKS}
    require(not strange, f'{where}: perks that are not ported: {strange}')
    return ['PERK_BEGINNER'] if 'PERK_BEGINNER' in names else []


def items(where):
    """{slot: Item} of the opponent: the item that is nearest to the Warrior wins, the last one of its list. A name list.xml does not have gives
    nothing, as in the original code (tools/sf2_stages_oracle.py: RANGED_ASSASINS_DAGGER, so that the Widow throws only in her first form)."""
    catalogue = {i.get('Name'): i for i in ET.parse(ITEMS).getroot().iter('Item')}
    worn = {}
    for row in lineage(where):
        for i in row.findall('Items/*'):
            item = catalogue.get(i.get('Name'))
            if item is not None:
                worn[item.get('Type')] = item
    require('Weapon' in worn and 'Skeleton' in worn, f'{where}: no weapon (a Warrior of a Group or a Random one)')
    return worn


def models(where):
    """Model files of the opponent in the order of 0x4a6d8310."""
    worn = items(where)
    return [worn[k].get('Model') + '.xml' for k in ('Skeleton', 'Weapon', 'Armor', 'Helm') if k in worn and worn[k].get('Model')]


def rules(where):
    """DamageFactor that <Attributes> of the Rules adds, of the player and of the opponent. Rules with Eclipse="1" belong to the mode
    of the eclipse, which the port does not have."""
    _, battle, fight = elements(where)
    out = {'Player': [], 'Bot': []}
    for source in (battle, fight):
        for r in source.findall('Rules/*'):
            if r.get('Eclipse') == '1':
                continue
            require(r.tag == 'Attributes' and set(r.attrib) == {'ApplyTo', 'DamageFactor'}, f'{r.tag} is not ported')
            out[r.get('ApplyTo')].append((b'DamageFactor', float(r.get('DamageFactor'))))
    return out['Player'], out['Bot']


def team(where, start):
    """The fighters of sf2_fight_hits.compile_hits; start: the attributes of the player."""
    player, bot = rules(where)
    attributes, align, factor = opponent(where, (player, bot))
    mine = dict(start)
    if player:
        mine[b'DamageFactor'] = factor
    return [(1, list(mine.items()), []), (0, attributes, align)]


if __name__ == '__main__':
    from sf2_fight_hits import starting_attributes
    for name, where in BATTLES.items():
        print(name, team(where, starting_attributes()), models(where))
