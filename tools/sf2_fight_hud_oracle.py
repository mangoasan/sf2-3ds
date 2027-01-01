"""Genuine ARM runtime for the nodes of the fight HUD.

Runs the original constructors, setters, text layout, number formatting and
node code from entry to return, with the original vtables and C++ library.

Service boundary (hooked, nothing else is):
  heap        new / malloc / free / realloc (bounded arena, OriginalLoader)
  C++ runtime __cxa_guard_acquire / release, atexit (single thread)
  files       CCFileUtils fullPath 4a05c730 and getFileData 4a05e650 get the genuine
              bytes of assets/768; the path search 4a1ff2a4 returns its argument
  textures    textureForKey 4a11a834 / addImage 4a11aef8 return a texture object with the
              original vtable and the real pixel size of that PNG; no pixel is decoded
  GL          shader programs 4a100590 and vertex buffers 4a721844 / 4a7215d8 /
              4a721600 (with 4a1013d8) do nothing
  device      s3eDeviceRegister 4a000fc8 does nothing
  words       4a2242bc (localization) returns the title itself or the given word

Fixtures: the font record of 4a21dfc0 is the row of localization.xml; the styles of
4a6b0e30 are the rows of internalSettings.xml; the fighter records hold only what the
panel reads (see fighter); the pack in use is the 768 one (folder +0x18 is '1536/');
the screen is 1280 x 768 units; combo and message times are those of internalSettings.xml.
"""
import struct
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from elftools.elf.elffile import ELFFile
from PIL import Image
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

from sf2_recovery import INPUT, OriginalLoader

ASSETS = INPUT / 'assets/768'
LOCALIZATION = INPUT / 'unpacked/files/assets/localization.xml'
SETTINGS = INPUT / 'unpacked/files/assets/internalSettings.xml'
STYLES, STYLES_GUARD = 0x4a90cc50, 0x4a90cc4c       # list of internalSettings Style rows
TEXTURE_VTABLE = 0x4a8a9818
FLOAT_KEY, FLOAT_GUARD, INT_KEY = 0x4a8fbe30, 0x4a8fbe38, 0x4a8fbbf0
SET_FLOAT, SET_INT, GET_INT = 0x4a27ca8c, 0x4a254224, 0x4a2547c0
LOCALE_INIT = 0x4a77537c
FOLDER_LARGE = 0x4a8f9ec8
SETTING_TIMES, SCREEN_SIZE = 0x4a90cb00, 0x4a8fa4e8
DATA = 0x4a8ee000               # writable globals from here to the end of the segment
SCRATCH = 0x10300000            # strings and small arguments
OBJECTS = 0x10310000            # fixtures of the callers
TEXTURES = 0x10340000
LAST_FLOAT = 0xbf800000         # -1.0: "keep the size of the font"
# Node fields: scale, position, anchor, content size, visible flag, children.
SCALE, POSITION, ANCHOR, SIZE, CHILDREN, PARENT, TAG, VISIBLE = 0x1c, 0x28, 0x40, 0x48, 0xa4, 0xa8, 0xac, 0xdc


def bits(value):
    return struct.unpack('<I', struct.pack('<f', value))[0]


def f32(word):
    return struct.unpack('<f', struct.pack('<I', word & 0xffffffff))[0]


def font_records():
    """name -> (file, scale, custom height scale, shift Y, shift X) of the common fonts."""
    result = {}
    for row in ElementTree.parse(LOCALIZATION).getroot().iter('Font'):
        result.setdefault(row.get('Name'), (row.get('File'), float(row.get('Scale', '1')), float(row.get('CustomHeightScale', '1')),
                                            float(row.get('ShiftY', '0')), float(row.get('ShiftX', '0'))))
    return result


def styles():
    return [dict(row.attrib) for row in ElementTree.parse(SETTINGS).getroot().iter('Style') if 'BarImage' in row.attrib]


class OriginalFightHud(OriginalLoader):
    RANGES = ()
    BUDGET = 2_000_000_000

    def __init__(self):
        super().__init__(INPUT / 'ShadowFight2.elf')
        hook = lambda address, body: self.uc.hook_add(
            UC_HOOK_CODE, lambda uc, a, s, c: body(), begin=address, end=address)
        self.hook = hook
        self.fonts = font_records()
        self.files, self.images, self.textures = [], [], {}
        self.next_texture = TEXTURES
        for address in (0x4a78ac98, 0x4a78f404):
            hook(address, lambda: self.leave())
        hook(0x4a78c88c, self._realloc)
        hook(0x4a79343c, self._guard)
        hook(0x4a793744, lambda: self.leave())
        hook(0x4a791698, lambda: self.leave(0))
        hook(0x4a000fc8, lambda: self.leave(0))
        for address in (0x4a100590, 0x4a721844, 0x4a7215d8, 0x4a721600, 0x4a1013d8):
            hook(address, lambda: self.leave(0))
        hook(0x4a11a834, lambda: self.leave(self.texture(self.text(self.reg(1)))))
        hook(0x4a11aef8, lambda: self.leave(self.texture(self.text(self.reg(1)))))
        hook(0x4a1ff2a4, self._resolve)
        hook(0x4a05c730, self._full_path)
        hook(0x4a05e650, self._file_data)
        hook(0x4a21dfc0, self._font_record)
        hook(0x4a2242bc, self._localize)
        self.words_of, self.asked = {}, []
        self.code = self.ranges()
        with (INPUT / 'ShadowFight2.elf').open('rb') as stream:
            segment = next(s for s in ELFFile(stream).iter_segments() if s['p_type'] == 'PT_LOAD')
            self.data = segment.data().ljust(segment['p_memsz'], b'\0')[DATA - segment['p_vaddr']:]

    # ------------------------------------------------------------ plumbing
    def ranges(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in self.RANGES)

    def reg(self, index):
        return self.reg32_read((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)[index])

    def leave(self, value=None):
        if value is not None:
            self.reg32_write(UC_ARM_REG_R0, value)
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def put(self, address, *words):
        self.uc.mem_write(address, struct.pack(f'<{len(words)}I', *(w & 0xffffffff for w in words)))

    def words(self, address, count):
        return list(struct.unpack(f'<{count}I', self.uc.mem_read(address, 4 * count)))

    def text(self, address):
        data = b''
        while not data.endswith(b'\0'):
            data += bytes(self.uc.mem_read(address + len(data), 1))
        return data[:-1].decode('latin1')

    def arena(self, size):
        address = self.heap
        self.heap = (address + max(size, 1) + 15) & ~15
        return address

    def string(self, at, data):
        """A string object of the original library: begin, end, end of storage."""
        address = self.arena(len(data) + 1)
        self.uc.mem_write(address, data + b'\0')
        self.put(at, address, address + len(data), address + len(data) + 1)

    def string_value(self, at):
        begin, end = self.words(at, 2)
        return bytes(self.uc.mem_read(begin, end - begin)).decode('latin1')

    def call(self, address, *args):
        """As ArmMachine.call, with room for the original .fnt parser (it erases
        the text line by line, hundreds of millions of instructions)."""
        for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.reg32_write(register, value)
        if len(args) > 4:
            self.put(self.STACK, *args[4:])
        self.reg32_write(UC_ARM_REG_SP, self.STACK)
        self.reg32_write(UC_ARM_REG_LR, self.STOP)
        self.uc.emu_start(address, self.STOP, count=self.BUDGET)
        if self.reg32_read(UC_ARM_REG_PC) != self.STOP:
            raise RuntimeError('instruction budget exhausted')
        return self.reg32_read(UC_ARM_REG_R0)

    def run(self, address, *args):
        result = self.call(address, *args)
        if self.ranges() != self.code:
            raise RuntimeError('original code changed')
        return result

    def slot(self, node, offset, *args):
        return self.run(self.read32(self.read32(node) + offset), node, *args)

    # ------------------------------------------------------------ services
    def _realloc(self):
        old, size = self.reg(0), self.reg(1)
        new = self.arena(size)
        if old:
            self.uc.mem_write(new, bytes(self.uc.mem_read(old, size)))
        self.leave(new)

    def _guard(self):
        guard = self.reg(0)
        done = self.read32(guard) & 1
        self.uc.mem_write(guard, b'\1')
        self.leave(0 if done else 1)

    def _resolve(self):
        self.string(self.reg(0), self.string_value(self.reg(1)).encode('latin1'))
        self.leave()

    def _full_path(self):
        self.string(self.reg(0), self.text(self.reg(2)).encode('latin1'))
        self.leave()

    def _file_data(self):
        name = self.text(self.reg(1))
        data = (ASSETS / name).read_bytes()
        self.files.append(name)
        address = self.arena(len(data) + 1)
        self.uc.mem_write(address, data + b'\0')
        self.put(self.reg(3), len(data))
        self.leave(address)

    def _font_record(self):
        file, scale, height, shift_y, shift_x = self.fonts[self.text(self.reg(1))]
        at = self.reg(0)
        self.string(at, file.encode())
        self.put(at + 12, bits(scale), bits(height), bits(shift_y), bits(shift_x), 0)
        self.leave()

    def _localize(self):
        title = self.string_value(self.reg(1))
        self.asked.append(title)
        self.string(self.reg(0), self.words_of.get(title, title).encode('latin1'))
        self.leave()

    def texture(self, name):
        """A texture object of the original class with the size of the real PNG."""
        if name not in self.textures:
            path = ASSETS / name
            if name != 'cc_2x2_white_image' and not path.is_file():
                return 0
            width, height = (2, 2) if name == 'cc_2x2_white_image' else Image.open(path).size
            at = self.next_texture
            self.next_texture += 0x80
            self.put(at, TEXTURE_VTABLE, 1, 0, 0x100000, 0)
            self.put(at + 0x20, width, height, 1, bits(1.0), bits(1.0), bits(1.0), bits(width), bits(height))
            self.textures[name] = at
        self.images.append(name)
        return self.textures[name]

    # ------------------------------------------------------------ start
    def begin(self):
        """A fresh process: heap, obfuscation keys, C++ locale."""
        self.heap = 0x20000000
        self.uc.mem_write(DATA, self.data)
        self.textures, self.next_texture = {}, TEXTURES
        self.put(FLOAT_GUARD, 1)
        self.put(FLOAT_KEY, 0x12345678, 0)
        self.put(INT_KEY, 0x2c9d5a10, 0)
        self.put(INT_KEY + 8, 1)
        self.run(LOCALE_INIT, SCRATCH + 0x800)
        self.string(FOLDER_LARGE, b'1536/')     # 4a18d3b0: the pack in use is not the large one
        self.put(SETTING_TIMES, 90, 3, 60, 200)  # Combo Time, MinHits, Announcements, HotGroundTimer
        self.put(SCREEN_SIZE, bits(1280.0), bits(768.0))
        rows = styles()
        at = OBJECTS + 0x8000
        self.put(STYLES_GUARD, 1)
        self.put(STYLES, 0, 0, 0, at, at + 4 * len(rows), at + 4 * len(rows))
        for i, row in enumerate(rows):
            record = at + 0x100 + 0x40 * i
            self.put(at + 4 * i, record)
            self.string(record + 0x10, row['TextImage'].encode())
            self.string(record + 0x1c, row['BarImage'].encode())

    # ------------------------------------------------------------ HUD objects
    def fighter(self, index, rounds=2, health=1.0, name='SHADOW', avatar='avatar_hero'):
        """A fighter record holding what the panel reads: health +0x1a8, raid counts 0
        +0x1b0/+0x1b8, won rounds +0x110, rounds to win +0x114, name, picture."""
        at = OBJECTS + 0x1000 * index
        self.run(SET_INT, at + 0x1b0, 0)
        self.run(SET_INT, at + 0x1b8, 0)
        self.run(SET_FLOAT, at + 0x1a8, bits(health))
        self.put(at + 0x110, 0, rounds)
        for offset, value in ((0x130, name), (0x148, avatar), (0x154, name)):
            self.string(at + offset, value.encode())
        return at

    def screen(self, seconds=99, rounds=2, fighters=None, marks=1):
        """The whole HUD: constructor 4a4060f4, then 4a406ad4 from entry to return."""
        fighters = fighters or [self.fighter(0, rounds), self.fighter(1, rounds, name='KENJI', avatar='man_kungfu')]
        rules = OBJECTS + 0x4000
        self.put(rules, 0, seconds, 0, rounds, 0x100)
        self.uc.mem_write(SCRATCH, b'textures/buttons/fight/batchButtonsFight.plist\0')
        self.run(0x4a1082c8, self.run(0x4a1058d0), SCRATCH)     # loaded by the game before the fight
        hud = self.arena(0x15c)
        self.run(0x4a4060f4, hud, 0, 0, 0)
        self.run(0x4a406ad4, hud, rules, fighters[0], fighters[1], marks)
        return hud

    def transform(self, node):
        """The original node-to-parent transform, slot 0x17c (4a02855c)."""
        self.run(self.read32(self.read32(node) + 0x17c), SCRATCH + 0x400, node)
        return [f32(w) for w in self.words(SCRATCH + 0x400, 6)]

    def place(self, node, root):
        """(centre x, centre y, scale x, scale y) of the content of node in the space of
        root: the original transforms of the chain, multiplied in double precision."""
        width, height = (f32(w) for w in self.words(node + SIZE, 2))
        x, y, a, b, c, d = width / 2, height / 2, 1.0, 0.0, 0.0, 1.0
        while node != root:
            A, B, C, D, X, Y = self.transform(node)
            x, y = x * A + y * C + X, x * B + y * D + Y
            a, b, c, d = a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D
            node = self.read32(node + PARENT)
        if b or c:
            raise RuntimeError('a HUD node is rotated')
        return x, y, a, d

    # ------------------------------------------------------------ nodes
    def children(self, node):
        array = self.read32(node + CHILDREN)
        if not array:
            return []
        data = self.read32(array + 0x14)
        count, _, items = self.words(data, 3)
        return self.words(items, count) if count else []

    def visible(self, node):
        return self.uc.mem_read(node + VISIBLE, 1)[0]
