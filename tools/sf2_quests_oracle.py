"""Genuine ARM runtime for the quests: values, conditions, queue, variables, experience.

Runs from entry to return, with the original XML parser, strings, vectors, map, number
formatting and parsing of the ELF:
  0x4a2f469c  quest manager constructor       0x4a30bcac  <Quest> constructor (Events, Conditions, Actions)
  0x4a2f874c  quest into the lists of events  0x4a2f82fc  event        0x4a30b160  conditions of a quest
  0x4a304980 / 0x4a3048d0 / 0x4a304670        0x4a208318  value        0x4a207bb4  value as text
  0x4a2f499c  duplicate rule                  0x4a2f4a9c  order        0x4a25ecf8  ClearQuestQueue
  0x4a2f32f0  SetVariable                     0x4a286320 / 0x4a291808  variables of the save
  0x4a706130 / 0x4a28b070  thresholds         0x4a2901c8 / 0x4a28fe44  experience

Fixtures: the memory of the game object (only +0x248 manager, +0xb1c record are filled), the
record of the player (empty variable map of 0x4a292230, a <Warrior> node of the original parser,
an object with the level at +0x1a0), the scene 3 (map), obfuscation keys, MaximumExperience; the look for a fight in the
stages 0x4a26e9c0 finds a record with the three words of the context.
A quest is "running" by its own word +0x1c = 1, as 0x4a30a430 leaves it; no Action is run here
except SetVariable and the body of ClearQuestQueue.

Service boundary: heap with calloc 0x4a78c4ac (strtod and printf ask it); __cxa_guard, atexit; the crash journal 0x4a677470 / 0x4a6784b0; the log
0x4a1d5570 / 0x4a1d54f4 (counted, then it goes on, as in the game); after a new level everything
that only tells others about it (items, shop, statistics, achievements: LEVEL_SERVICES), and the
writer 0x4a1aec4c of one attribute of the save, whose arguments are recorded.
"""
import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_FPSCR

from sf2_fight_hud_oracle import INT_KEY, LOCALE_INIT, OriginalFightHud

GAME_GLOBAL = 0x4a8fbd9c        # 0x4a266ed4 returns it
SCENE_GLOBAL_LOADER = 0x4a51c080
GAME, RECORD, PLAYER, DIRECTOR, VTABLE = 0x10310000, 0x10312000, 0x10313000, 0x10314000, 0x10314400
DOC, RESULT, HOLDER, NAME, VALUE, WORDS = 0x10320000, 0x10320400, 0x10320500, 0x10320600, 0x10320700, 0x10320800
STAGE = 0x10315000
LIBRARY = 0x10400000            # calloc: strtod keeps its free blocks, they must outlive rewind
MANAGER, CONTEXT = GAME + 0x248, GAME + 0x250
QUEUE = MANAGER + 0x15c
LOGS = (0x4a1d5570, 0x4a1d54f4)
LEVEL_SERVICES = (0x4a285318, 0x4a6ae0a0, 0x4a25ee14, 0x4a66bf48, 0x4a676210, 0x4a66c65c, 0x4a6b130c, 0x4a248384, 0x4a248430)
CLASSES = {'SetVariable': 0x4a8b6e28, 'ClearQuestQueue': 0x4a8b5950}
EVENTS = {'FightEnter': 1, 'FightEnd': 2, 'Activate': 9}


class OriginalQuests(OriginalFightHud):
    RANGES = ((0x4a203a90, 0x4a208700), (0x4a286320, 0x4a2863dc), (0x4a28fe44, 0x4a290180), (0x4a291808, 0x4a291b10),
              (0x4a2f32f0, 0x4a2f33c8), (0x4a2f3fb4, 0x4a2f52a0), (0x4a2f82fc, 0x4a2f8680), (0x4a304670, 0x4a3051a0), (0x4a309aa0, 0x4a309c38))

    def __init__(self):
        super().__init__()
        self.logs, self.saved, self.services, self.entered = 0, [], 0, {}
        self.hook(0x4a78c4ac, self._calloc)
        self.hook(0x4a677470, lambda: self.leave(DIRECTOR))
        self.hook(0x4a6784b0, lambda: self.leave())
        self.hook(SCENE_GLOBAL_LOADER, lambda: self.leave(DIRECTOR))
        self.hook(0x4a1aec4c, self._save)
        self.hook(0x4a26e9c0, lambda: self.leave(STAGE))
        self.saves = []
        self.hook(0x4a291808, lambda: self.saves.append((self.string_value(self.reg(1)), self.string_value(self.reg(2)))))
        for address in LEVEL_SERVICES:
            self.hook(address, self._service)
        self.hook(VTABLE + 0x100, self._service)
        for address in (0x4a304980, 0x4a3048d0, 0x4a304670, 0x4a208318, 0x4a207bb4, 0x4a207cf0, 0x4a203fb8, 0x4a2048c8, 0x4a2f499c, 0x4a2f4a9c,
                        0x4a2f3fb4, 0x4a25ecf8, 0x4a2f4f34, 0x4a309aa0, 0x4a28fe44, 0x4a2f32f0, 0x4a291808, 0x4a286320, 0x4a30bcac, 0x4a2f82fc,
                        0x4a30b160, 0x4a706130, 0x4a28b070):
            self.entered[address] = 0
            self.uc.hook_add(UC_HOOK_CODE, self._enter, begin=address, end=address)

    def error(self, uc, address, size, context):
        if address in LOGS:
            self.logs += 1
            self.leave()
            return
        raise RuntimeError(f'original error path {address:#x}')

    def _enter(self, uc, address, size, context):
        self.entered[address] += 1

    def _calloc(self):
        size = self.reg(0) * self.reg(1)
        at, self.library = self.library, (self.library + size + 15) & ~15
        if self.library > LIBRARY + 0x200000:
            raise RuntimeError('the arena of the C library is full')
        self.uc.mem_write(at, bytes(size))
        self.leave(at)

    def _service(self):
        self.services += 1
        self.leave(DIRECTOR + 0x200)

    def _save(self):
        self.saved.append((self.text(self.reg(1)), struct.unpack('<i', struct.pack('<I', self.reg(2)))[0]))
        self.leave()

    # ------------------------------------------------------------ start
    def begin(self, maximum=30000000):
        self.heap, self.library = 0x20000000, LIBRARY
        self.uc.mem_write(0x4a8ee000, self.data)
        self.reg32_write(UC_ARM_REG_FPSCR, 0)
        self.put(INT_KEY, 0x2c9d5a10, 0)
        self.put(INT_KEY + 8, 1)
        self.run(LOCALE_INIT, WORDS + 0x400)
        for at, size in ((GAME, 0x1000), (RECORD, 0x1000), (PLAYER, 0x400), (DIRECTOR, 0x800)):
            self.uc.mem_write(at, bytes(size))
        self.put(GAME_GLOBAL, GAME)
        self.put(GAME + 0xb1c, RECORD)
        self.put(DIRECTOR + 0x128, DIRECTOR + 0x180)
        self.put(DIRECTOR + 0x184, 3)
        self.put(DIRECTOR + 0x200, VTABLE)
        self.put(VTABLE + 0x60, VTABLE + 0x100)
        self.run(0x4a2f469c, MANAGER)
        header = self.arena(0x20)                   # 0x4a292230: an empty map
        self.put(header, 0, 0, header, header)
        self.put(RECORD + 0xd0, header, 0)
        self.put(RECORD + 8, self.parse(ET.fromstring('<Warrior><Quests><Variables/></Quests></Warrior>')))
        self.put(RECORD + 0x170, PLAYER)
        self.put(self.run(0x4a6ad838), maximum)
        self.evaluator = self.arena(0x3c)
        self.run(0x4a300248, self.evaluator)
        self.run(0x4a30037c, self.evaluator, CONTEXT)
        self.mark = self.heap

    def rewind(self):
        """Temporary strings go; nothing that stays may be made after the mark."""
        self.heap = self.mark

    def keep(self):
        self.mark = self.heap

    def parse(self, element, document=None):
        """The node of element in a document of the original parser."""
        data = ET.tostring(element, encoding='utf-8')
        document = document or self.arena(0x200)
        at = self.arena(len(data) + 1)
        self.uc.mem_write(at, data + b'\0')
        self.run(0x4a239ad8, document)
        self.run(0x4a23a0cc, RESULT, document, at, len(data), 0x74, 0)
        if self.read32(RESULT):
            raise RuntimeError('the original parser refused the XML')
        self.uc.mem_write(NAME, element.tag.encode() + b'\0')
        return self.run(0x4a2387a4, document, NAME)

    def first_child(self, node):
        self.put(HOLDER, node)
        return self.run(0x4a238970, HOLDER)

    def next_sibling(self, node):
        self.put(HOLDER, node)
        return self.run(0x4a2388b8, HOLDER)

    # ------------------------------------------------------------ values
    def value(self, text):
        """(text of the result, bits of its number, the result as text 0x4a207bb4)."""
        self.string(WORDS, text.encode('latin1'))
        self.run(0x4a2046ec, VALUE)
        self.run(0x4a208318, self.evaluator, WORDS, VALUE)
        words = self.words(VALUE + 0x10, 2)
        self.run(0x4a207bb4, WORDS + 0x20, VALUE)
        return self.string_value(VALUE), words[0] | words[1] << 32, self.string_value(WORDS + 0x20)

    def condition(self, element):
        """0x4a300248 and the loader of the class; as 0x4a309e90 makes one condition."""
        quest = self.quest(ET.fromstring('<Quest Name="C"><Events/><Conditions>' + ET.tostring(element, encoding='unicode') + '</Conditions><Actions/></Quest>'))
        return quest

    def holds(self, quest):
        return self.run(0x4a30b160, quest, CONTEXT)

    # ------------------------------------------------------------ quests
    def quest(self, element):
        """0x4a30bcac as 0x4a270420 calls it, without the file around it."""
        node = self.parse(element)
        self.string(WORDS + 0x40, b'fixture.xml')
        quest = self.arena(0x1f0)
        self.run(0x4a30bcac, quest, node, WORDS + 0x40)
        return quest

    def add(self, element):
        quest = self.quest(element)
        self.run(0x4a2f874c, MANAGER, quest)
        return quest

    def event(self, name):
        return self.run(0x4a2f82fc, MANAGER, EVENTS[name])

    def queue(self):
        begin, end = self.words(QUEUE, 2)
        return self.words(begin, (end - begin) // 4) if end > begin else []

    def set_running(self, quest, on):
        self.put(quest + 0x1c, 1 if on else 0)
        self.uc.mem_write(MANAGER + 0x40c, bytes([1 if on else 0]))

    def empty_queue(self):
        self.put(QUEUE + 4, self.read32(QUEUE))

    def action(self, element):
        """The Action the original factory made of element, in a quest of its own: found by its class."""
        start = self.heap
        self.quest(ET.fromstring('<Quest Name="~"><Events/><Conditions/><Actions>' + ET.tostring(element, encoding='unicode') + '</Actions></Quest>'))
        words = struct.unpack(f'<{(self.heap - start) // 4}I', self.uc.mem_read(start, (self.heap - start) // 4 * 4))
        found = [start + 4 * i for i, word in enumerate(words) if word == CLASSES[element.tag] and not (start + 4 * i) & 15]
        if len(found) != 1:
            raise RuntimeError(f'{len(found)} objects of {element.tag}')
        return found[0]

    def set_variable(self, element):
        self.run(0x4a2f32f0, self.action(element), CONTEXT)

    def clear_queue(self, element):
        """0x4a25ecf8 with the names 0x4a2acd68 read (+0x50), as 0x4a2ace8c calls it."""
        self.run(0x4a25ecf8, GAME, self.action(element) + 0x50)

    def store(self, name, value):
        """0x4a291808 with a name without its _, as SetVariable calls it."""
        self.string(WORDS, name.encode())
        self.string(WORDS + 0x20, value.encode())
        self.run(0x4a291808, RECORD, WORDS, WORDS + 0x20)

    def context(self, fight, result, action):
        """What the events leave in the common context: _$Fight (three words at +0), _$FightResult +0x28, _$ActionID (+0xac, its word at +0xc)."""
        for k, text in enumerate(fight.split('|')):
            self.string(CONTEXT + 12 * k, text.encode())
            self.string(STAGE + 8 + 12 * k, text.encode())
        self.string(CONTEXT + 0x28, result.encode())
        self.put(CONTEXT + 0xac, STAGE + 0x80)
        self.string(STAGE + 0x80 + 0xc, action.encode())

    def variable(self, name):
        """The stored value, or None."""
        self.string(WORDS, b'_' + name.encode())
        record = self.run(0x4a286320, RECORD, WORDS)
        return self.string_value(record + 0xc) if record else None

    # ------------------------------------------------------------ experience
    def load_progress(self, root):
        self.put(HOLDER + 8, self.parse_child(root, 'Thresholds'))
        self.run(0x4a706130, self.run(0x4a6ae64c), HOLDER + 8)
        self.run(0x4a28b070, RECORD)
        return (self.read32(RECORD + 0x3a0) - self.read32(RECORD + 0x39c)) // 16

    def parse_child(self, root, tag):
        self.put(HOLDER, self.parse(root))
        self.uc.mem_write(NAME, tag.encode() + b'\0')
        return self.run(0x4a2387a4, HOLDER, NAME)

    def set_player(self, level, experience):
        self.run(0x4a6d51ec, PLAYER, level)
        self.run(0x4a254224, RECORD + 0x280, experience)

    def gain(self, amount):
        """0x4a2901c8: (return, level, experience)."""
        self.saved = []
        code = self.run(0x4a2901c8, RECORD, amount)
        return code, self.run(0x4a6d555c, PLAYER), self.run(0x4a2547c0, RECORD + 0x280)
