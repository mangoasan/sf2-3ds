#!/usr/bin/env python3
"""The difficulty rating of a fight (0x4a2a7114): the original as an oracle, and game/ratings.sf2 for the console.

OriginalDifficulty runs unchanged and whole, from entry to return:
  0x4a6a8028  internalSettings.xml         0x4a6b9500  perks.xml          0x4a6b3a8c  the attributes of CharacterProgress.xml
  0x4a25a7e4  <UpgradeList>                0x4a258770  an <Item>          0x4a26cab8  Templates and WarriorGroups
  0x4a2709ec  a whole <Fight>: opponents, rules, rewards
  0x4a277c7c  an item given to the account, with its enchantments         0x4a704df0, 0x4a704e70  its upgrade
  0x4a6bd694  the ModelInfo of the player: upgraded items and totals
  0x4a6bdc2c  ?Fight().Difficulty of the quests (the list of the opponents, then 0x4a2a7114)
  0x4a6c2f0c  the number of the panel of the map (the same, after the items of the rules count in the attributes of the player)

Adapters: guards, atexit and ios_base::Init of the library; the sections of internalSettings.xml that configure the device; the arena
of sf2_stages_oracle.py, and its draw of the row of a Group the caller asks for; s3eTimerGetUTC (0x4a000560), an import that nothing fills
here, answers 0: a <RandomArea> rule (from ZONE_3|Challenge_INTERMISSION|3 on) seeds its own random numbers with it when the fight is read
(0x4a4bac90 -> 0x4a20edfc), and no rating asks for them.
Fixtures: the account (no save file: the mode of the eclipse, the resistances, the worn slots, the level), an empty object of the director
0x4a51c080, no raid; the rule a RandomRule has drawn (+0x44) is the one the caller asks for, instead of 0x4a4bb59c.

ratings.sf2 holds what the original loaders left in memory: numbers with a point are the words of their floats, written as integers.
"""
import copy
import json
import multiprocessing
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

import sf2_battles as B
import sf2_data_files as D
import sf2_roots
from sf2_fight_hit_oracle import SETTINGS_LOADER, SETTINGS_STATICS, SKIPPED_SECTIONS
from sf2_perk_assets import OriginalPerks
from sf2_recovery import ROOT, sha256
from sf2_stages_oracle import ARENA, ARENA_SIZE, SLOTS, STORAGE, WORK, OriginalStages

AREA, AREA_SIZE = 0x3a000000, 0x1000000
HOLDER, ACCOUNT, DIRECTOR, TEXTS, DOCUMENTS = AREA, AREA + 0x1000, AREA + 0x8000, AREA + 0x10000, AREA + 0x40000
CALLS = WORK + 0x400                        # arguments of the calls made here
SECOND, SECOND_SIZE = 0x50000000, 0x50000000     # a second arena, after the one of the stages: zones 1-4 take 0x3ca00000 (401 fights)
CONSTRUCTORS, CONSTRUCTOR_COUNT = 0x4a89c000, 911       # static objects; those of the rules are the functions of RULES
RULES = range(0x4a4ad000, 0x4a4c1000)
DATA = 0x4a8ad000, 0x4a918204
EQUIP, ATTRIBUTES, RANDOM, COMPLEX, RATING, RESISTANCE = (0, 1, 2), 10, 0x15, 0x16, 0x21, 0x24      # rule +0x18
ZONES = sf2_roots.PLAYED
PLAYER_SLOTS = ('Armor', 'Helm', 'Weapon', 'Ranged', 'Magic')
NUMBERS = ('WeaponDamage', 'UnarmedDamage', 'RangedDamage', 'MagicDamage', 'BodyDefense', 'HeadDefense', 'DamageFactor')
ORDER = ('Skeleton', 'Armor', 'Helm', 'Weapon', 'Ranged', 'Magic')              # SF2_SLOT_*
NEW_PLAYER = dict(Armor=('Body', 0), Helm=('Head', 0), Weapon=('Fists', 0), Ranged=('NoRanged', 0), Magic=('NoMagic', 0))
BOUNDARIES = dict(rating=0x4a2a7114, body=0x4a2a6898, quest=0x4a6bdc2c, panel=0x4a6c2f0c, opponents=0x4a6bd8b8, equip=0x4a2a5838, deltas=0x4a2a5d30,
                  evaluate=0x4a6d9644, difference=0x4a6b6a5c, scale=0x4a6b7258, perks=0x4a6d70b8, resistance=0x4a287914,
                  add=0x4a6d487c, pow=0x4a79e1e8, powf=0x4a79ec00, totals=0x4a6d559c, refresh=0x4a6bd694)
signed = lambda word: struct.unpack('<i', struct.pack('<I', word & 0xffffffff))[0]
number = lambda word: struct.unpack('<f', struct.pack('<I', word))[0]
bits = lambda value: struct.unpack('<I', struct.pack('<f', value))[0]

word = lambda value: str(signed(value))      # the word of a float as sf2_tree_integer reads it


def zone_fights(zones=ZONES):
    root = ET.parse(B.STAGES).getroot()
    return [(z, b.get('Name'), f.get('Name')) for z in zones for b in root.find(f"./Zones/Zone[@Name='{z}']").findall('Battle') for f in b.findall('Fight')]


def fight_element(stages, where, row=0):
    """The <Fight> as it stands in memory. A Battle with Warriors of its own fills its fights (0x4a2a02c8 -> 0x4a29edd8): an opponent for each and, behind
    the rules of the fight, those of the battle; of a RandomRule the row that was drawn (0x4a4bb59c, 0x4a4bb46c) instead of it. Which row does not
    change the rating: all of them are <ComplexRule>, and 0x4a2a7114, 0x4a2a5d30 and 0x4a2a5838 look at the rules of the fight itself, not inside of
    those (0x4a2a473c takes only a RandomRule out of them). tools/verify-difficulty.py compares every row."""
    battle = stages.find("./Zones/Zone[@Name='{}']/Battle[@Name='{}']".format(*where))
    fight = battle.find(f"Fight[@Name='{where[2]}']")
    if battle.find('Warriors') is None:
        return fight
    B.require(fight.find('Warriors') is None, f'{where}: Warriors of the fight and of the battle')
    fight = copy.deepcopy(fight)
    fight.insert(0, copy.deepcopy(battle.find('Warriors')))
    rules = fight.find('Rules')
    if rules is None:
        rules = ET.SubElement(fight, 'Rules')
    for rule in battle.findall('Rules/*'):
        if rule.tag == 'RandomRule':
            B.require(all(r.tag == 'ComplexRule' for r in rule), f'{where}: a rule that is drawn and stands alone changes the rating')
            rule = list(rule)[row % len(rule)]
        rules.append(copy.deepcopy(rule))
    return fight


class OriginalDifficulty(OriginalStages, OriginalPerks):
    def __init__(self, zones=ZONES, part=(0, 1)):
        """part: (which, of how many) of the fights, one after another in their order: all of them do not fit into the arenas of one machine."""
        self.logs, self.entered, self.document, self.text_at = [], dict.fromkeys(BOUNDARIES, 0), DOCUMENTS, TEXTS
        names, (which, parts) = zone_fights(zones), part
        self.part, self.names_of_fights = which, names[len(names) * which // parts:len(names) * (which + 1) // parts]
        super().__init__(self.names_of_fights)
        self.begin()

    # ------------------------------------------------------------ services
    def error(self, uc, address, size, context):
        """The two log functions are counted and return, as in the game; nothing else may fail."""
        back = uc.reg_read(UC_ARM_REG_LR)
        if address not in (0x4a1d5570, 0x4a1d54f4):
            raise RuntimeError(f'original error path {address:#x} from {back:#x}')
        self.logs.append((back, self.text(uc.reg_read(UC_ARM_REG_R0)).decode()))
        uc.reg_write(UC_ARM_REG_PC, back)

    def node(self, *_):
        """The copies of the Perk XML the perk oracle keeps are not needed here."""

    raw_node = node

    def child(self, holder, name, output=None):
        return OriginalStages.child(self, holder, name) if output is None else OriginalPerks.child(self, holder, name, output)

    def setup_metadata(self, attributes):
        super().setup_metadata(attributes)
        self.prepare((B.ASSETS / 'perks.xml').read_bytes())
        self.call(0x4a6b9500, 0x4a8fbbc8, self.perks_holder)

    def allocate(self, uc, address, size, context):
        if self.top < SECOND:
            return super().allocate(uc, address, size, context)
        count = max(uc.reg_read(UC_ARM_REG_R0), 1)
        at, self.top = self.top, (self.top + count + 15) & ~15
        B.require(self.top <= SECOND + SECOND_SIZE, 'the second arena')
        uc.mem_write(at, b'\xa5' * count)
        self.leave(at)

    def leave(self, value=None):
        if value is not None:
            self.uc.reg_write(UC_ARM_REG_R0, value)
        self.uc.reg_write(UC_ARM_REG_PC, self.uc.reg_read(UC_ARM_REG_LR))

    def vector(self, at, step=4):
        return range(self.o32(at), self.o32(at + 4), step)

    def std(self, at, text):
        raw = text.encode()
        B.require(self.text_at + len(raw) < DOCUMENTS, 'texts')
        self.uc.mem_write(self.text_at, raw + b'\0')
        self.put(at, self.text_at, self.text_at + len(raw), self.text_at + len(raw) + 1)
        self.text_at += len(raw) + 1
        return at

    def new(self, size, fill=0):
        at = (self.top + 15) & ~15
        self.top = at + size
        self.uc.mem_write(at, bytes([fill]) * size)
        return at

    def parse(self, element):
        """The node of element, in a document of the original parser that stays."""
        data = ET.tostring(element, encoding='utf-8')
        at, document = self.document, self.document + ((len(data) + 64) & ~15)
        self.document = document + 0x200
        B.require(self.document < AREA + AREA_SIZE, 'documents')
        self.uc.mem_write(at, data + b'\0')
        self.call(0x4a239ad8, document)
        self.call(0x4a23a0cc, CALLS + 0xf0, document, at, len(data), 0x74, 0)
        B.require(not self.o32(CALLS + 0xf0), f'<{element.tag}>')
        return self.child(self.o32(document), element.tag)

    # ------------------------------------------------------------ the tables of the game
    def begin(self):
        uc = self.uc
        uc.mem_map(AREA, AREA_SIZE)
        uc.mem_map(SECOND, SECOND_SIZE)
        self.top = SECOND
        hook = lambda address, body: uc.hook_add(UC_HOOK_CODE, lambda *_: body(), begin=address, end=address)
        hook(0x4a79343c, lambda: self.leave(uc.mem_read(uc.reg_read(UC_ARM_REG_R0), 1)[0] & 1 ^ 1))
        hook(0x4a793744, lambda: (uc.mem_write(uc.reg_read(UC_ARM_REG_R0), b'\1'), self.leave()))
        hook(0x4a791698, lambda: self.leave(0))
        hook(0x4a000560, lambda: (uc.reg_write(UC_ARM_REG_R1, 0), self.leave(0)))
        for address in (0x4a775590, 0x4a771bb0, *SKIPPED_SECTIONS.values()):
            hook(address, self.leave)
        for name, address in BOUNDARIES.items():
            uc.hook_add(UC_HOOK_CODE, self._enter, user_data=name, begin=address, end=address)
        self.put(STORAGE + 0xb1c, ACCOUNT)
        self.put(0x4a909af4, 1)                                 # no raid: 0x4a909af8 stays zero
        self.put(0x4a907af4, DIRECTOR)
        for guard in (0x4a90cddc, 0x4a90cca0):
            self.put(guard, 0)
        uc.mem_write(0x4a90d1d0, bytes(12))
        self.put(0x4a90cee4, 0, 0, 0)                           # the Warriors are read: now the real loader of these targets
        self.call(0x4a00425c, 0x4a90d1fc)
        self.call(SETTINGS_STATICS)
        for address in struct.unpack(f'<{CONSTRUCTOR_COUNT}I', uc.mem_read(CONSTRUCTORS, 4 * CONSTRUCTOR_COUNT)):
            if address in RULES:
                self.call(address)
        self.std(ACCOUNT + 0x26c, 'Off')
        self.put(HOLDER, self.parse(ET.parse(B.SETTINGS).getroot()))
        self.call(SETTINGS_LOADER, HOLDER)
        progress = ET.parse(B.ASSETS / 'CharacterProgress.xml').getroot()
        for container, tag in ((0x4a6ae350, 'LevelAttributeGain'), (0x4a6ae3e8, 'StartingAttributes')):
            self.call(0x4a6b3a8c, self.call(container), self.parse(progress.find(tag)))
        listed = ET.parse(B.ITEMS).getroot()
        self.call(0x4a25a7e4, self.parse(listed.find('UpgradeList')))
        self.items, records = {}, []
        self.listed = [i for i in listed.find('Items') if i.get('Type')]
        for element in self.listed:
            if element.get('Type') in ('Skeleton', *PLAYER_SLOTS):
                record = self.new(0x240, 0xa5)
                self.call(0x4a258770, record, self.parse(element), 0x10009080, 0x10009080)
                self.items[element.get('Name')] = record
                records.append(record)
        table = self.new(4 * len(records))
        self.put(table, *records)
        self.put(STORAGE + 0x1c4, table, table + 4 * len(records), table + 4 * len(records))
        self.info, stages = {}, ET.parse(B.STAGES).getroot()
        self.group_sizes = {g.get('Name'): g.findall('Warrior') for g in stages.iter('WarriorGroup')}
        self.account({}, 1)                                     # rewards ask for the level
        for where in self.names_of_fights:
            self.info[where] = self.fight(fight_element(stages, where), where)
        self.account({}, 1)
        self.quest(self.names_of_fights[0], 0)                  # the library keeps its own blocks from the first call on
        self.panel(self.names_of_fights[0], 0)
        self.keep()

    def _enter(self, uc, address, size, name):
        self.entered[name] += 1

    def fight(self, element, where):
        """0x4a298bd4 without its battle: the constructor and 0x4a2709ec. What a battle gives its fights is in the element already (fight_element)."""
        self.put(CALLS, self.parse(element))
        fight = self.new(0x238)
        self.call(0x4a2a3dcc, fight)
        self.std(CALLS + 0x10, '')
        self.std(CALLS + 0x20, '')
        self.call(0x4a2709ec, STORAGE, fight, CALLS, 1, CALLS + 0x10, CALLS + 0x20, 0)
        return fight

    def mark(self):
        """A state of the machine to come back to: the globals, the fixtures and the ends of the arenas. A new opponent also writes into
        older objects (its Template keeps a list of observers), so every write below the mark is kept and undone."""
        self.journal = getattr(self, 'journal', [])
        self.guard((self.top, self.document, self.text_at))
        kept = [(a, bytes(self.uc.mem_read(a, n))) for a, n in ((DATA[0], DATA[1] - DATA[0]), (STORAGE, 0xca8), (ACCOUNT, 0x1000))]
        return kept, (self.top, self.document, self.text_at), len(self.journal)

    def guard(self, ends):
        if getattr(self, 'guarded', None) == ends:
            return
        for hook in getattr(self, 'guards', ()):
            self.uc.hook_del(hook)
        self.guarded = ends
        self.guards = [self.uc.hook_add(UC_HOOK_MEM_WRITE, self._written, begin=first, end=last - 1)
                       for first, last in ((ARENA, ARENA + ARENA_SIZE), (SECOND, ends[0]), (DOCUMENTS, ends[1]))]

    def _written(self, uc, access, address, size, value, _):
        at = address & ~15
        self.journal.append((at, bytes(uc.mem_read(at, 32))))

    def back(self, state):
        kept, ends, length = state
        for at, data in reversed(self.journal[length:]):
            self.uc.mem_write(at, data)
        del self.journal[length:]
        for address, data in kept:
            self.uc.mem_write(address, data)
        self.top, self.document, self.text_at = ends
        self.guard(ends)

    def keep(self):
        """Everything after this call goes with rewind()."""
        self.tables = self.mark()

    def rewind(self):
        self.back(self.tables)

    # ------------------------------------------------------------ the player
    def account(self, worn, level, resistance=0):
        """worn: {slot: (item, upgrade)}; what is not there is what a new player wears."""
        worn = {**NEW_PLAYER, **worn}
        for at in (0x170, 0x174, 0x178, 0x17c, 0x100, 0x214, 0x218, 0x21c):
            self.put(ACCOUNT + at, 0)
        info = self.new(0x1e8)
        self.call(0x4a6d7548, info)
        self.put(ACCOUNT + 0x170, info)
        self.call(0x4a6d51ec, info, level)
        self.put(CALLS, self.parse(ET.fromstring('<Warrior><Items/></Warrior>')))
        self.put(ACCOUNT + 0x100, self.child(self.o32(CALLS), 'Items'))
        self.put(info + SLOTS['Skeleton'], self.items['Skeleton'])
        for slot, (name, upgrade) in worn.items():
            record = self.items[name]
            self.put(info + SLOTS[slot], record)
            mine = self.call(0x4a277c7c, record, 1, 0, 1)
            if upgrade:
                self.call(0x4a704df0, mine, upgrade)
                self.call(0x4a704e70, mine, level)
        definition = self.new(0x20)                             # the one row of <Resistances>: +4 the name, the number is masked
        self.std(definition + 4, 'Resistance_2')
        row = self.new(12)
        self.put(row, definition)
        self.call(0x4a254224, row + 4, resistance)
        self.put(ACCOUNT + 0x214, row, row + 12, row + 12)
        self.call(0x4a6bd694)
        return info

    def eclipse(self, mode):
        """The mode of the account (+0x26c), read by 0x4a285a78."""
        self.std(ACCOUNT + 0x26c, mode)

    def totals(self, info):
        out = {}
        for key, name in self.keys:
            self.put(CALLS, 0)
            if self.call(0x4a251bd8, info + 0x1d8, key, CALLS, 1, 0):
                out[name] = signed(self.o32(CALLS))
        return out

    def worn(self, info):
        return {slot: self.string(self.o32(info + at) + 0x4c) for slot, at in SLOTS.items() if self.o32(info + at)}

    # ------------------------------------------------------------ the rating
    def random_rules(self, where):
        """The RandomRules of a fight; each has a list of rules to draw from."""
        return [self.o32(p) for p in self.vector(self.info[where] + 0x1e8)]

    def draw(self, where, choice):
        """choice: the number of the rule every RandomRule has drawn; None: not drawn yet."""
        for rule in self.random_rules(where):
            rows = [self.o32(p) for p in self.vector(rule + 0x54)]
            self.put(rule + 0x44, rows[choice % len(rows)] if choice is not None else 0)

    def given(self, rule):
        """Names of the items a drawn rule gives, as 0x4a2a4ff8 walks it."""
        kind = self.o32(rule + 0x18)
        if kind in EQUIP:
            return [self.string(self.o32(rule + 0x4c) + 4)]
        if kind == RANDOM:
            return self.given(self.o32(rule + 0x44))
        if kind == COMPLEX:
            rows = self.call(0x4a4ae838, rule)
            return [name for p in self.vector(rows) for name in self.given(self.o32(p))]
        return []

    def _row(self, address, where, row):
        self.row = row or 0
        try:
            return self.call(address, self.info[where])
        finally:
            self.row = None

    def quest(self, where, row=0):
        return self._row(0x4a6bdc2c, where, row)

    def panel(self, where, row=0):
        return self._row(0x4a6c2f0c, where, row)

    def opponents(self, where, row=0):
        """0x4a6bd8b8: the ModelInfo of every opponent, as both callers make them."""
        self.row = row or 0
        try:
            self.call(0x4a6bd8b8, CALLS + 0x40, self.info[where] + 0x1b8)
        finally:
            self.row = None
        return [self.o32(p) for p in self.vector(CALLS + 0x40)]

    # ------------------------------------------------------------ what the console needs
    def settings(self):
        """<Settings> from the memory the loaders filled."""
        out = ET.Element('Settings', DamageRange=word(self.o32(0x4a90c9c8)), ResistanceRange=word(self.o32(0x4a90cbc0)), FactorBase=word(self.o32(0x4a90cc10)))
        B.require(self.string(0x4a90cd14) == 'DamageFactor', 'the name of DamageFactor')
        for p in self.vector(0x4a90cee4, 16):
            if self.string(p) in NUMBERS:
                ET.SubElement(out, 'Target', Name=self.string(p), Value=word(self.o32(p + 12)))
        formulas = [self.o32(p) for p in self.vector(self.call(0x4a6b1290))]
        B.require(len(formulas) == 1 and self.string(formulas[0] + 0x18) == 'Player' and number(self.o32(formulas[0] + 12)) > 1, 'one ModifiedAlignFormula, for the player')
        for p in formulas:
            ET.SubElement(out, 'Formula', Name=self.string(p), Multiplier=word(self.o32(p + 0xc)), Net=word(self.o32(p + 0x10)), Minimum=word(self.o32(p + 0x14)))
        self.cancelling = set()
        for p in self.vector(0x4a90d1d0, 0x4c):
            B.require(self.string(p) == 'Damage' and not self.o32(p + 0x3c), 'only <Damage>, without MagicRechargeRate')
            row = ET.SubElement(out, 'Damage', Name=self.string(p + 0xc), Base=word(self.o32(p + 0x34)), Without=self.string(p + 0x18))
            for a in self.vector(p + 0x24, 16):
                ET.SubElement(row, 'Attack', Name=self.string(a), Shift=word(self.o32(a + 12)))
            self.cancelling |= {self.string(p + 0x18)} - {''}
            for q in self.vector(p + 0x40, 0x28):
                held = [self.string(a) for a in self.vector(q + 0x1c, 16)]
                B.require(not self.string(q + 0x10) and held == [self.string(q)], 'a <Defense> with its own attribute and no CancellingItem')
                ET.SubElement(row, 'Defense', Name=held[0], Weight=word(self.o32(q + 0xc)))
        for p in self.vector(0x4a906bec, 16):
            ET.SubElement(out, 'Word', Name=self.string(p), Over=word(self.o32(p + 12)))
        return out

    def unrated(self, perks, what):
        """No <Rating> in these Perk objects (+0xec): the port has no factors of perks."""
        for perk in perks:
            B.require(not perk or self.o32(perk + 0xec) == self.o32(perk + 0xf0), f'a <Rating> of {what}')

    def opponent(self, where, row):
        """<Enemy>: the last opponent of the list 0x4a2a7114 gets, with the items the Rules lend him."""
        infos = self.opponents(where, row)
        if not infos:
            return None
        info = infos[-1]
        numbers = self.totals(info)
        out = ET.Element('Enemy', {name: str(numbers[name]) for name in NUMBERS if numbers[name]})
        B.require(all(name in numbers for name in NUMBERS), 'the attributes of an opponent')
        for name, at in (('PlayerRating', 0x184), ('EnemyRating', 0x188)):
            if number(self.o32(info + at)) != -1:               # -1, what a <Warrior> has without the word: count
                out.set(name, word(self.o32(info + at)))
        if self.o32(info + 0x120):
            out.set('Correction', str(signed(self.o32(info + 0x120))))
        self.draw(where, None)
        self.call(0x4a2a5838, self.info[where], info)
        names = self.worn(info)
        out.attrib.update({slot: name for slot, name in names.items() if name in self.cancelling})
        rules = [struct.unpack('<2I2i', self.uc.mem_read(p, 16)) for p in self.vector(info + 0x30, 16)]
        highest = max([r[2] for r in rules], default=0)         # of all of them, whatever their mode (0x4a6b6a5c)
        numbers_of = []
        for modes in ((1, 2), (0, 2)):                          # 0x4a29d62c: 2 always, 1 Eclipse="0", 0 Eclipse="1"
            leveling = tuple(dict.fromkeys((k, shift) for k, shift, priority, mode in rules if priority == highest and mode in modes))
            if leveling not in self.levelings:
                self.levelings.append(leveling)
                row = ET.SubElement(self.leveling_table, 'Leveling')
                for k, shift in leveling:
                    ET.SubElement(row, 'Align', Factor=word(k), Shift=word(shift))
            numbers_of.append(str(self.levelings.index(leveling)))
        out.set('Leveling', numbers_of[0])
        if numbers_of[1] != numbers_of[0]:
            out.set('LevelingEclipse', numbers_of[1])
        self.call(0x4a6d70b8, CALLS + 0x60, info)
        self.unrated([self.o32(p) for p in self.vector(CALLS + 0x60)], f'the opponent of {where}')
        return out

    def rating_data(self, where):
        """<Fight>: its rules and every opponent that differs from the others a Group can draw."""
        out, fight = ET.Element('Fight', Name='|'.join(where)), self.info[where]
        rules = [self.o32(p) for p in self.vector(fight + 0x1f8)]
        own = [r for r in rules if self.o32(r + 0x18) == RATING]
        for name, at in (('PlayerRating', 0x44), ('EnemyRating', 0x48), ('Correction', 0x5c)):
            if own and self.o32(own[0] + at):
                out.set(name, word(self.o32(own[0] + at)))
        for side in (0, 1):
            both = []
            for mode in ('On', 'Off'):                          # 0x4a285a78: the rules with Eclipse="1" or "0" by the mode of the account
                self.eclipse(mode)
                self.call(0x4a2a5d30, CALLS + 0x70, fight, side + 1)
                changes = {}
                for p in self.vector(CALLS + 0x70, 16):
                    if self.string(p) in NUMBERS:
                        changes.setdefault(self.string(p), []).append(number(self.o32(p + 12)))
                both.append(changes)
            on, off = both
            rows = [(name, values, None) for name, values in off.items() if on.get(name) == values]
            rows += [(name, values, eclipse) for eclipse, one in (('0', off), ('1', on)) for name, values in one.items() if on.get(name) != off.get(name)]
            for name, values, eclipse in rows:
                # The rules of every <Level> are in the list, the original does not look at the level here. Whole numbers add up exactly
                # in any order, so one row is enough for them.
                if all(v == int(v) and abs(v) < 1 << 20 for v in values):
                    B.require(abs(sum(values)) < 1 << 23, 'a sum a float holds')
                    values = [float(sum(values))] if sum(values) else []
                for v in values:
                    ET.SubElement(out, 'Change', Enemy=str(side), Name=name, Value=word(bits(v)), **({} if eclipse is None else dict(Eclipse=eclipse)))
        for r in rules:
            if self.o32(r + 0x18) == RESISTANCE:
                ET.SubElement(out, 'Need', Name=self.string(r + 0x58), Value=str(signed(self.o32(r + 0x64))))
        for r in [self.o32(p) for p in self.vector(fight + 0x1dc)]:
            name = self.string(self.o32(r + 0x4c) + 4)
            if name:                                            # a RequireItem of a Type has none
                B.require(self.uc.mem_read(r + 0x44, 1)[0], f'{name} of a RequireItem')
                kind = next(i.get('Type') for i in self.listed if i.get('Name') == name)
                ET.SubElement(out, 'Equip', Slot=str(ORDER.index(kind)), Name=name, Player=str(int(self.o32(r + 0x48) in (1, 3))),
                              Counts=str(int(not self.uc.mem_read(r + 0x50, 1)[0])))
        seen, self.rows = [], getattr(self, 'rows', {})
        self.rows[where] = []
        for row in range(self.group_rows(where)):
            self.rewind()                                       # an opponent with many perks takes up to 20 MB
            enemy = self.opponent(where, row)
            if enemy is None:
                break
            text = ET.tostring(enemy)
            if text not in seen:
                seen.append(text)
                out.append(enemy)
            self.rows[where].append(seen.index(text))
        return out

    def group_rows(self, where):
        """How many rows the Random groups of the last <Warrior> can draw from; 1 without them."""
        own = [w for w in self.warriors if w[:3] == where[:3]]           # a fourth word is the drawn rule
        if not own:
            return 1
        sizes = [len(self.group_sizes[g['Name']]) for g in self.groups_of(own[-1]) if g.get('Random')]
        return max(sizes, default=1)

    def enchantments(self):
        """Every item of list.xml given as 0x4a277c7c does it, and the perks of the tree: none of them is rated. Returns their number."""
        tree = {p.get('Name') for p in ET.parse(B.ASSETS / 'CharacterProgress.xml').getroot().find('PerkTree').iter('Perk')}
        known = {self.string(self.o32(p) + 0x60): self.o32(p) for p in self.vector(0x4a8fbbc8)}
        self.unrated([known[name] for name in tree], 'the perk tree')
        count = 0
        for element in self.listed:
            if element.get('Name') in self.items and (element.find('Enchantments') is not None or element.find('Perks') is not None):
                self.rewind()
                self.put(ACCOUNT + 0x174, 0, 0, 0)
                self.put(CALLS, self.parse(ET.fromstring('<Warrior><Items/></Warrior>')))
                self.put(ACCOUNT + 0x100, self.child(self.o32(CALLS), 'Items'))
                record = self.items[element.get('Name')]
                mine = self.call(0x4a277c7c, record, 1, 0, 1)
                perks = [self.o32(p) for at in (mine + 0x4c, record + 0x10) for p in self.vector(at)]
                self.unrated(perks, element.get('Name'))
                count += len(perks)
        return count

    def ratings(self):
        root = ET.Element('Ratings')
        root.append(self.settings())
        self.levelings, self.leveling_table = [], ET.SubElement(root, 'Levelings')
        fights = ET.SubElement(root, 'Fights')
        for where in self.names_of_fights:
            self.rewind()
            fights.append(self.rating_data(where))
        self.unrated_perks = self.enchantments() if not self.part else 0
        self.rewind()
        return root


PARTS = 6


def merge(parts):
    """One file from the parts of the fights in their order: the same as from one machine. The rows of <Levelings> are numbered anew."""
    root = ET.Element('Ratings')
    root.append(parts[0].find('Settings'))
    table, fights, known = ET.SubElement(root, 'Levelings'), ET.SubElement(root, 'Fights'), []
    for part in parts:
        B.require(ET.tostring(part.find('Settings')) == ET.tostring(root.find('Settings')), 'one table of settings')
        here = []
        for row in part.find('Levelings'):
            text = ET.tostring(row)
            if text not in known:
                known.append(text)
                table.append(row)
            here.append(str(known.index(text)))
        for enemy in part.iter('Enemy'):
            own = enemy.get('Leveling')
            enemy.set('Leveling', here[int(own)])
            if enemy.get('LevelingEclipse'):
                enemy.set('LevelingEclipse', here[int(enemy.get('LevelingEclipse'))])
        fights.extend(part.find('Fights'))
    return root


def rate_part(which):
    original = OriginalDifficulty(part=(which, PARTS))
    return ET.tostring(original.ratings()), original.unrated_perks


def ratings():
    with multiprocessing.get_context('spawn').Pool(PARTS) as pool:
        made = pool.map(rate_part, range(PARTS), chunksize=1)
    return merge([ET.fromstring(text) for text, _ in made]), sum(count for _, count in made)


def prepare(destination):
    """Writes romfs/game/ratings.sf2 under destination; returns the record for the manifest."""
    root, unrated = ratings()
    data = D.write_tree(Path(destination) / 'romfs/game/ratings.sf2', root)
    fights = root.find('Fights')
    return dict(bytes=len(data), sha256=sha256(data), fights=len(fights), opponents=len(fights.findall('Fight/Enemy')),
                without_opponents=[f.get('Name') for f in fights if f.find('Enemy') is None], perks_of_items_without_rating=unrated)


if __name__ == '__main__':
    print(json.dumps(prepare(sys.argv[1] if len(sys.argv) > 1 else ROOT / 'build/recovery/difficulty'), indent=1))
