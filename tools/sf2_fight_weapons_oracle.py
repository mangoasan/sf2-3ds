"""Genuine ARM oracle for fighters with weapons: OriginalFightTables with two items in the hands.

On top of it, unchanged and whole:
  0x4a49aff0  the loss of a weapon, from the countdown +0x65c of 0x4a49b21c: 0x4a49adcc puts the weapon <Shock Weapon>
              on, 0x4a49ac08 chooses the Moves again, the attribute <SetAttribute> is written, the nodes with the byte
              +0x40 get <Impulse> / mass, both brains learn the name (0x4a442b3c, 0x4a442df0), event 16 goes out
  0x4a49b424  the next round puts the old weapon on again
  0x4a6d66c4, 0x4a6d3a98, 0x4a6d6adc  items and perks of the ModelInfo those functions ask for

Adapters: files of the game are looked for in the packs of the zones too (every pack counts as downloaded).
Fixtures: the records of the items (Name +0x4c, Type +0x70, SubType +0x7c, their attributes +0x214 through the original
setter, no perks of their own, the byte Shock +0x40 of every MacroNode, which no code of the original writes although 0x4a44f5a0 and
0x4a49aff0 read it (heap garbage in the game, 0 here and in the port), the byte +0x1ba, which keeps the account of the player out) in the places +0xd4 / +0xd8 of
the ModelInfo; the rest of 0x4a414e54 (the attributes computed again for the next round) is its result: the totals
the fight began with.
"""
import struct

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

from sf2_fight_hit_oracle import CATALOGUE, GAME, ITEM
from sf2_fight_round_oracle import INFO_VTABLE
from sf2_fight_tactic_table_oracle import GROUPS, TACTIC_GLOBALS, OriginalFightTables, TacticLoader
from sf2_move_registration_oracle import ALL_MOVES, ALL_TRIGGERS, CORPUS, CORPUS_SIZE, c_string
from sf2_recovery import INPUT

ITEM_LIST, ITEM_SLOT = 0x4a6d66c4, 0x4a6d3a98
WEAPON_BOUNDARIES = dict(lose=0x4a49aff0, put_on=0x4a49adcc, choose=0x4a49ac08, items=ITEM_LIST, slot=ITEM_SLOT, perks=0x4a6d6adc, find=0x4a267390,
                         enemy_learns=0x4a442b3c, brain_learns=0x4a442df0, told=0x4a4076a4)
SHOCK = 0x4a90cde0                          # 0x4a6b1db0: +0x2c Weapon, +0x38 / +0x44 SetAttribute, +0x48 Impulse
ITEM_SIZE = 0x280
PACKS = sorted(p for p in (INPUT / 'unpacked').iterdir() if p.is_dir() and p.name not in ('files', 'animations'))


def game_file(name):
    """A file assets/... of the APK, or of the first downloaded pack that has it; None without one."""
    name = name.lower()
    for root in (INPUT, INPUT / 'unpacked/files', *PACKS):
        if (root / name).is_file():
            return root / name
    return None


class WeaponLoader(TacticLoader):
    def call(self, address, *args):
        """The inherited call with a limit of time. With a limit of instructions Unicorn counts every one of them, which made
        these loaders dozens of times slower."""
        for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.uc.reg_write(register, value & 0xffffffff)
        if len(args) > 4:
            self.uc.mem_write(self.STACK, struct.pack(f'<{len(args) - 4}I', *(v & 0xffffffff for v in args[4:])))
        self.uc.reg_write(UC_ARM_REG_SP, self.STACK)
        self.uc.reg_write(UC_ARM_REG_LR, self.STOP)
        self.uc.emu_start(address, self.STOP, timeout=900 * 1000000)
        if self.uc.reg_read(UC_ARM_REG_PC) != self.STOP:
            raise RuntimeError(f'the loader {address:#x} does not return')
        return self.uc.reg_read(UC_ARM_REG_R0)

    long_call = call

    def load_tables(self, weapons, single=()):
        """0x4a4317e4 adds the weapon of <Shock> (0x4a6b1db0 +0x2c) to the weapons of the fighters. The game has read
        internalSettings.xml by then; this machine has not, so the word is set here."""
        name = b'Fists'
        self.uc.mem_write(0x10005c00, name + b'\0')
        self.uc.mem_write(SHOCK - 4, struct.pack('<I', 1))
        self.uc.mem_write(SHOCK + 0x2c, struct.pack('<3I', 0x10005c00, 0x10005c00 + len(name), 0x10005c01 + len(name)))
        super().load_tables(weapons, single)

    def _c_file(self, uc, address, size, what):
        if what != 'open':
            return super()._c_file(uc, address, size, what)
        name = c_string(uc, uc.reg_read(UC_ARM_REG_R0))
        path = game_file(name)
        self.paths.append(name)
        if path:
            self.stream[len(self.paths)] = [path.read_bytes(), 0]
        self._answer(uc, len(self.paths) if path else 0)


class OriginalFightWeapons(OriginalFightTables):
    """held: (SubType, Name, WeaponDamage) of both fighters."""
    held = ((b'Fists', b'Fists', 0),) * 2

    def __init__(self):
        self.totals, self.owned_maps = {}, {}
        super().__init__()
        from unicorn import UC_HOOK_CODE
        self.weapon_hits = dict.fromkeys(WEAPON_BOUNDARIES, 0)
        for name, address in WEAPON_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_weapon, user_data=name, begin=address, end=address)

    def _count_weapon(self, uc, address, size, name):
        self.weapon_hits[name] += 1

    def load_corpus(self, raw):
        """As OriginalFightTables.load_corpus; the loader stays with a copy of its memory behind the Moves, so that
        retable() can load the tables of another pair without reading moves.xml again."""
        loader = self.loader = WeaponLoader()
        loader.load(raw)
        self.moves_bytes = loader.arena_end - CORPUS
        self.clean = []
        for begin, end, _ in loader.uc.mem_regions():
            size = min(end + 1 - begin, loader.arena_end - begin) if begin == CORPUS else end + 1 - begin
            if begin != CORPUS + CORPUS_SIZE:           # the room behind the Moves is filled by every allocation
                self.clean.append((begin, bytes(loader.uc.mem_read(begin, size))))
        self.file_names = loader.file_names
        for name, hits in loader.loader_hits.items():
            self.registration_hits[name] += hits
        self.load_pair()
        return self.words(ALL_MOVES), self.words(ALL_TRIGGERS)

    def load_pair(self):
        """0x4a4106d8: each weapon once; the second vector keeps those only one fighter has."""
        loader, names = self.loader, [h[0] for h in self.held]
        loader.load_tables(tuple(dict.fromkeys(names)), () if names[0] == names[1] else tuple(names))
        self.corpus_bytes = loader.arena_end - CORPUS
        self.table_paths, self.table_logs, self.loading_hits = list(loader.paths), list(loader.logs), dict(loader.table_hits)
        self.uc.mem_write(CORPUS, bytes(loader.uc.mem_read(CORPUS, self.corpus_bytes)))
        for begin, end in (GROUPS, TACTIC_GLOBALS):
            self.uc.mem_write(begin, bytes(loader.uc.mem_read(begin, end - begin)))
        self.loaded = tuple(names)

    def retable(self, held):
        """The tables of the weapons of another pair, on the Moves as the loader 0x4a44a248 left them."""
        self.held = tuple(held)
        if self.loaded == tuple(h[0] for h in self.held):
            return
        loader = self.loader
        for begin, data in self.clean:
            loader.uc.mem_write(begin, data)
        loader.uc.ctl_flush_tb()
        loader.arena_end = CORPUS + self.moves_bytes
        loader.paths, loader.logs, loader.stream = [], [], {}
        self.load_pair()
        self.load_tactics()

    # ------------------------------------------------------------ fighters
    def item(self, kind, sub, name, damage):
        """One record of an item for the places of the ModelInfo and the catalogue."""
        record = self.fixture(bytes(ITEM_SIZE))
        for offset, text in ((0x4c, name), (0x70, kind), (0x7c, sub)):
            self.uc.mem_write(record + offset, self.fixture_string(text))
        self.uc.mem_write(record + 0x1ba, b'\1')
        self.uc.mem_write(record + 0x214, OriginalFightTables.attributes(self, ((b'WeaponDamage', damage),)))
        return record

    def attributes(self, values):
        """A container of its own for every fighter: the loss of a weapon writes into it."""
        self.places = getattr(self, 'places', 0) + 1
        key = (self.places % 2, *values)
        if key not in self.owned_maps:
            kept, self.maps = self.maps, {}
            begin = self.run_arena
            raw = OriginalFightTables.attributes(self, values)
            self.maps = kept
            self.owned_maps[key] = raw, begin[0], bytes(self.uc.mem_read(begin[0], self.run_arena[0] - begin[0]))
        raw, at, data = self.owned_maps[key]
        self.uc.mem_write(at, data)
        return raw

    def arm_fighter(self, i, attributes, rules, health=1.0):
        super().arm_fighter(i, attributes, rules, health)
        info = self.obj(i) + 0x1000
        self.totals[i] = self.owned_maps[(self.places % 2, *attributes)][1:]
        if not i:       # 0x4a267390 looks the name of the shock weapon up
            self.put32(CATALOGUE, self.item(b'Weapon', b'Fists', b'Fists', 0))
            self.uc.mem_write(GAME + 0x1c4, struct.pack('<3I', CATALOGUE, CATALOGUE + 4, CATALOGUE + 4))
        self.uc.mem_write(info + 0xd4, bytes(0x18))
        self.put32(info + 0xd4, self.item(b'Skeleton', b'Skeleton', b'SKELETON', 0))
        self.put32(info + 0xd8, self.read32(CATALOGUE) if self.held[i][1] == b'Fists' else self.item(b'Weapon', *self.held[i]))
        for offset in (0x160, 0x16c, 0x178):
            self.uc.mem_write(info + offset, bytes(12))

    def arm_round(self, *args):
        super().arm_round(*args)
        self.value_at = self.fixture(bytes(8))
        self.macro_bytes = set()
        for i in range(2):              # the byte +0x40 of a MacroNode, which nothing writes: heap garbage in the game, 0 here
            for p, node in zip(self.nodes[i], self.scenes[i]['nodes']):
                if node['type'] == 1:
                    self.macro_bytes.add(self.uc.mem_read(p + 0x40, 1)[0])
                    self.uc.mem_write(p + 0x40, b'\0')
        self.put32(INFO_VTABLE + 0xc, ITEM_LIST)
        self.put32(INFO_VTABLE + 0x14, ITEM_SLOT)
        for i in range(2):
            self.listen(self.obj(i), 0x10, self.fight, WEAPON_BOUNDARIES['told'])

    def arm_weapons(self):
        """After the brains: the names 0x4a441894 and 0x4a49a1c4 give them."""
        for i in range(2):
            brain = self.read32(self.obj(i) + 0x634)
            for offset, name in ((0x30, self.held[i][0]), (0x3c, self.held[i ^ 1][0])):
                at = self.fixture(name + bytes(0x20))
                self.uc.mem_write(brain + offset, struct.pack('<3I', at, at + len(name), at + 0x20))

    def _screen(self, uc, address, size, name):
        super()._screen(uc, address, size, name)
        if name == 'equipment' and self.round_on:       # 0x4a414e54: the totals of the next round
            for at, data in self.totals.values():
                uc.mem_write(at, data)

    # ------------------------------------------------------------ state
    def weapon_state(self, i):
        obj, info = self.obj(i), self.obj(i) + 0x1000
        name = self.read32(info + 0xd8)
        value = self.value_at
        self.put32(value, 0)
        self.in_cycle_arena(0x4a251f5c, info + 0x1d8, SHOCK + 0x38, value, 1, 0)
        return dict(lost=self.uc.mem_read(obj + 0x4dc, 1)[0], worn=self.text(name + 0x7c), damage=struct.unpack('<i', self.uc.mem_read(value, 4))[0],
                    tables=self.text(self.read32(obj + 0x634) + 0x30))
