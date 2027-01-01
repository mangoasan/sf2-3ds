"""Genuine ARM fight of OriginalFightPerks whose fighters own Perks that change the fight.

On top of it, unchanged and whole, inside the Fight update 0x4a4165f4 and its rounds:
  0x4a700814  codes 1 (0x4a409e4c), 2 (0x4a40eff8), 5, 6, 7 (0x4a40ed54) and 11 (0x4a6fd0a8) for real Perk objects
  0x4a7011a0, 0x4a6fd048, 0x4a701338   modifiers of a frame, the end of a frame, the next round
  0x4a6fcc1c ModAttributes, 0x4a6fca30 SetHit, 0x4a6fd790 ModIcon, 0x4a6fee54 ClearMods, 0x4a6fefe4 SetModFrames,
  0x4a6fed54 ApplyModEffect, 0x4a7013e4 Provoke, 0x4a407634 the listener of the Fight: event 15 of the MoveManager
  0x4a6e1a84  a Perk with the <Set> of a step of CharacterProgress.xml: a private object

Boundary: 0x4a3f7a20 makes the picture of an icon (Cocos2d); here it leaves a record in the panel of the fighter, which
0x4a3f681c (pulse) and 0x4a3f6888 (remove) then read and write. 0x4a3fe61c (the health bars of both panels after a hit) returns
at once: without the panels the other oracles have it did nothing.
Fixtures: an account without saved counters of Perks (0x4a5b9710 +0x8, 0x4a90d6e8), two empty icon panels, the Perk list of the
ModelInfo (+0x160); an attribute container of its own for every fighter, because ModAttributes writes into it.
"""
import struct
from collections import Counter

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R3

from sf2_fight_perks_oracle import PERK_SIZE, PERK_XML, OriginalFightPerks
from sf2_fight_round_oracle import PANEL

ICON, HIT_BARS = 0x4a3f7a20, 0x4a3fe61c
FRAMES, FRAMES_SIZE = 0xa0000000, 0x38000000     # what the frames of all the fights of one run allocate
START_CACHE, ACCOUNT_GUARD, ACCOUNT_TABLE = 0x4a90d6e8, 0x4a909978, 0x4a909984
NUMBERS_OF_LIBC = 0x4a8f4818 + 0x40             # _reent: _result, _result_k, _p5s, _freelist, empty as at the start of the game
TRIGGER_BOUNDARIES = dict(
    update=0x4a7011a0, tick=0x4a7010d8, end_frame=0x4a6fd048, reset=0x4a701338, remove=0x4a700c34, queue=0x4a6ff9f0, flush=0x4a700238,
    execute=0x4a6ff11c, forced=0x4a700298, events=0x4a6f8f60, conditions=0x4a6f8fd4, mod_attributes=0x4a6fcc1c, set_hit=0x4a6fca30,
    mod_icon=0x4a6fd790, clear_mods=0x4a6fee54, set_frames=0x4a6fefe4, mod_effect=0x4a6fed54, provoke=0x4a7013e4, perk_start=0x4a6fd408,
    expired=0x4a407634, icon_added=ICON, icon_pulse=0x4a3f681c, icon_removed=0x4a3f6888, stage=0x4a409e4c, every_frame=0x4a40eff8,
    pre_crit=0x4a40efd8, post_crit=0x4a40efe8, hit_events=0x4a40ed54, uniform=0x4a20ee98, specialize=0x4a6e1a84)


class OriginalFightTriggers(OriginalFightPerks):
    icon_room = 48
    info_tables = {}
    bare_magic = None                                           # the Name of the magic both hold (NoMagic: without one); then no place of the items is empty

    def __init__(self):
        super().__init__()
        self.uc.mem_map(FRAMES, FRAMES_SIZE)

    def initialize(self, initial, key, reserve):
        """As OriginalFightTables: what the C library and the Moves keep outlives a fight, so no memory of a frame is given out again
        (the expressions of the enchantments ask strtod so often that a name of the next fight was written over)."""
        used = self.cycle_arena[0]
        super().initialize(initial, key, reserve)
        self.cycle_arena = (max(used, FRAMES), FRAMES + FRAMES_SIZE)

    def bare_item(self, kind, name):
        record = self.fixture(bytes(0x280))                     # as sf2_fight_weapons_oracle.py
        for offset, text in ((0x4c, name), (0x70, kind), (0x7c, b'')):
            self.uc.mem_write(record + offset, self.fixture_string(text))
        return record

    def load_perks(self, names, steps=()):
        """{name or (name, step): Perk object}; steps: {(name, step): values of its <Set>}."""
        begin = self.run_arena[0]
        perks = super().load_perks(names)
        self.owned_maps, self.places = {}, 0
        self.trigger_hits = dict.fromkeys(TRIGGER_BOUNDARIES, 0)
        for key, at in TRIGGER_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, k: self.trigger_hits.__setitem__(k, self.trigger_hits[k] + 1), key, begin=at, end=at)
        self.uc.hook_add(UC_HOOK_CODE, self._icon, begin=ICON, end=ICON)
        self.uc.hook_add(UC_HOOK_CODE, lambda u, a, size, _: self._return(u), begin=HIT_BARS, end=HIT_BARS)
        for at in (0x4a6ff9f0, 0x4a700298):             # a Trigger whose Events and Conditions were true: queued or at once
            self.uc.hook_add(UC_HOOK_CODE, self._fire, begin=at, end=at)

        def run():
            # 0x4a6e1a84 looks the definition up again, by its name, in the cache of the game.
            self.uc.mem_write(0x4a8fbbc8, bytes(self.uc.mem_read(PERK_XML + PERK_SIZE - 0x100, 12)) + bytes(24))
            self.put32(0x4a8fbbfc, 1)
            empty = self.read32(0x4a8efe94)                         # the key of an empty place in an attribute container, a static string
            if not self.read32(empty):
                self.call(0x4a00425c, empty)                        # its genuine constructor: 0x4a251d8c reads its letters
            for key, values in dict(steps).items():
                # 0x4a256af0: each fighter's specialized Perk (<Set>) is a private 0x4a6e1a84 object, never shared across fighters.
                for side in (0, 1) if key[1] == 'set' else (0,):
                    slot = (key, side) if side else key
                    perks[slot] = made = self.specialized(perks[key[0]], values)
                    got = {self.text(q): self.text(q + 12) for q in range(self.read32(made + 0xf8), self.read32(made + 0xfc), 24)}
                    count = lambda p: self.read32(p + 0xd0) - self.read32(p + 0xcc)
                    if made == perks[key[0]] or any(got.get(k.encode()) != v.encode() for k, v in values.items()) or count(made) != count(perks[key[0]]):
                        raise RuntimeError(f'{key}: the private Perk is {got}')
        self.persistent(run)
        base = lambda k: k[0] if isinstance(k, tuple) and len(k) == 2 and isinstance(k[0], tuple) else k
        self.perk_keys, self.fired = {p: base(k) for k, p in perks.items()}, Counter()
        self.trigger_places = {self.read32(q): (base(k), n) for k, p in perks.items()
                               for n, q in enumerate(range(self.read32(p + 0xcc), self.read32(p + 0xd0), 4))}
        self.perk_names = {p: (base(k) if isinstance(base(k), str) else base(k)[0]) for k, p in perks.items()}
        self.perk_bytes = begin, bytes(self.uc.mem_read(begin, self.run_arena[0] - begin))
        return perks

    def specialized(self, source, values):
        """0x4a6e1a84 with a genuine std::map of the <Set> of a step, as 0x4a258fac makes one."""
        header = self.call(0x4a78f3e8, 0x28)
        self.uc.mem_write(header, struct.pack('<4I', 0, 0, header, header))
        place = self.call(0x4a78f3e8, 0x400)
        self.uc.mem_write(place, struct.pack('<3I', header, 0, header))
        for key, value in values.items():
            self.uc.mem_write(place + 0x100, key.encode() + b'\0')
            self.uc.mem_write(place + 0x200, value.encode() + b'\0')
            self.call(0x4a003a98, place + 0x40, place + 0x100, 0)
            self.call(0x4a003a98, place + 0x4c, place + 0x200, 0)
            self.call(0x4a19debc, place + 0x80, place, place + 8, place + 0x40)
        if self.read32(place + 4) != len(values):
            raise RuntimeError('the map of a step')
        return self.call(0x4a6e1a84, source, place, 0)

    # ------------------------------------------------------------ fighters
    def attributes(self, values):
        """As OriginalFightWeapons: a container of its own for every fighter, the same numbers again for every fight."""
        self.places = getattr(self, 'places', 0) + 1
        key = (self.places % 2, *values)
        if key not in self.owned_maps:
            kept, self.maps = self.maps, {}
            begin = self.run_arena[0]
            raw = super().attributes(values)
            self.maps = kept
            self.owned_maps[key] = raw, begin, bytes(self.uc.mem_read(begin, self.run_arena[0] - begin))
        raw, at, data = self.owned_maps[key]
        self.uc.mem_write(at, data)
        return raw

    def arm_triggers(self, owned):
        """After arm_round: keys of load_perks() for both fighters."""
        uc = self.uc
        at, data = self.perk_bytes
        uc.mem_write(at, data)                          # the trees of the expressions as they were loaded
        uc.mem_write(NUMBERS_OF_LIBC, bytes(16))        # its big numbers of the last fight lay in memory that is used again
        bucket = self.fixture(bytes(4))
        self.put32(ACCOUNT_GUARD, 1)
        uc.mem_write(ACCOUNT_TABLE, struct.pack('<5I', 0, bucket, bucket + 4, bucket + 4, 0))
        bucket = self.fixture(bytes(4))
        uc.mem_write(START_CACHE, struct.pack('<5I', 0, bucket, bucket + 4, bucket + 4, 0))
        sentinel = self.fixture(bytes(32))
        self.put32(sentinel + 8, sentinel)
        self.put32(sentinel + 12, sentinel)
        self.put32(0x4a90d6fc, sentinel)
        self.put32(0x4a90d700, 0)
        self.panels, self.icon_places, self.icon_rows = [], [], [[], []]
        # 0x4a3f68e4 clears a panel at the next round: it takes every icon off the screen by +0xe8 of its methods, here a lone bx lr.
        self.icon_methods = self.fixture(bytes(0x100))
        self.put32(self.icon_methods + 0xe8, 0x4a3f68e0)
        for offset in (0x140, 0x144):
            holder, panel = self.fixture(bytes(0x180)), self.fixture(bytes(0x180))
            self.put32(PANEL + offset, holder)
            self.put32(holder + 0x174, panel)
            vector = self.fixture(bytes(4 * self.icon_room))
            uc.mem_write(panel + 0x134, struct.pack('<3I', vector, vector, vector + 4 * self.icon_room))
            self.panels.append(panel)
            self.icon_places.append([self.fixture(bytes(0x170)) for _ in range(self.icon_room)])
        # PerkStart (0x4a6e9a9c) asks the genuine RTTI whether the ModelInfo is a RaidModelParameters (0x4a702be8). 0x4a6c3dc0 makes one only
        # for a fight of type 0x15, a raid; both fighters of every other fight are ModelParameters (0x4a6d7548). Keep the genuine RTTI prefix
        # (-8..-4) and keep slot +0x24 (recompute attributes, 0x4a6d559c) returning at once as sf2_fight_round_oracle.py's INFO_VTABLE does.
        for i, constructor in enumerate((0x4a6d7548, 0x4a6d7548)):
            if constructor not in self.info_tables:
                def run():
                    place = self.call(0x4a78f3e8, 0x400)
                    self.uc.mem_write(place, bytes(0x400))
                    self.call(constructor, place)
                    vt = self.read32(place)
                    copy = self.call(0x4a78f3e8, 0x68)
                    self.uc.mem_write(copy, bytes(self.uc.mem_read(vt - 8, 0x68)))
                    self.put32(copy + 8 + 0x24, 0x4a3f68e0)
                    return copy + 8
                self.info_tables[constructor] = self.persistent(run)
            info = self.read32(self.obj(i) + 0x1f4)
            self.put32(info, self.info_tables[constructor])
            for off in (0xd4, 0xdc, 0xe0, 0xe4, 0xe8):
                if self.read32(info + off) == 0x5a5a5a5a:
                    self.put32(info + off, 0)
            # <DefaultItems>: no place is ever empty, and 0x4a6ea0ac goes through all of them.
            for off, kind, name in ((0xd4, b'Skeleton', b'Skeleton'), (0xdc, b'Armor', b'Body'), (0xe0, b'Helm', b'Head'), (0xe4, b'Ranged', b'NoRanged'), (0xe8, b'Magic', self.bare_magic)):
                if self.bare_magic and not self.read32(info + off):
                    self.put32(info + off, self.bare_item(kind, name))
        self.listen(self.manager, 0xb, self.fight, 0x4a407634)
        self.arm_perks([[(k, i) if i and (k, i) in self.perks else k for k in mine] for i, mine in enumerate(owned)])

    def _fire(self, uc, address, size, _):
        """(manager, entry, emitter, Trigger) for the owner of the entry."""
        entry, trigger = uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R3)
        self.fired[(*self.trigger_places[trigger], int(self.read32(entry) != self.obj(0)))] += 1

    def _icon(self, uc, address, size, _):
        """(panel, record): what 0x4a3f5e90 keeps and 0x4a3f77e8 counts, without its pictures."""
        panel, record = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)
        side = self.panels.index(panel)
        rows = self.icon_rows[side]
        if len(rows) == self.icon_room:
            raise RuntimeError('icon fixture is full')
        place = self.icon_places[side][len(rows)]
        uc.mem_write(place, bytes(0x170))
        self.put32(place, self.icon_methods)
        self.put32(place + 0x128, record)
        uc.mem_write(place + 0x140, b'\1\0')
        self.put32(place + 0x160, 1)
        end = self.read32(panel + 0x138)
        self.put32(end, place)
        self.put32(panel + 0x138, end + 4)
        data = self.read32(record + 0xc)
        rows.append((place, self.text(data + 0x1c), self.text(record + 0x18), self.text(record + 0x24), uc.mem_read(record + 0x30, 1)[0],
                     self.read32(record + 0x34)))
        self._return(uc)

    # ------------------------------------------------------------ state
    def record_row(self, record):
        data = self.read32(record + 0xc)
        who = {self.obj(i): i for i in range(2)}
        return (self.read32(data + 0x10), self.text(data + 0x1c), self.uc.mem_read(record, 1)[0], who.get(self.read32(record + 4), -1),
                who.get(self.read32(record + 8), -1), self.read32(record + 0x10), self.read32(record + 0x14))

    def perk_state(self):
        """Modifiers of both fighters in their order, the icons, what has ended in this frame, the counters of the starts."""
        vector = lambda at: range(self.read32(at), self.read32(at + 4), 4)
        fighters = []
        for p in vector(self.manager + 0x1c):
            entry = self.read32(p)
            owned = [(self.perk_names[self.read32(self.read32(q))], self.uc.mem_read(self.read32(q) + 4, 1)[0]) for q in vector(entry + 0x10)]
            states = []
            for q in vector(entry + 4):
                state = self.read32(q)
                states.append((self.perk_names[self.read32(self.read32(state))],
                               [self.record_row(self.read32(r)) for r in vector(state + 0x10)]))
            fighters.append((owned, states))
        retired = [self.record_row(self.read32(r)) for r in vector(self.manager + 0x28)]
        # An icon stands until 0x4a3f6888 takes it away (+0x140 = 0) or 0x4a3f68e4 clears the whole panel (+0x168 = 1).
        byte = lambda at: self.uc.mem_read(at, 1)[0]
        icons = [[(*row[1:], self.read32(row[0] + 0x160), int(byte(row[0] + 0x140) and not byte(row[0] + 0x168)), byte(row[0] + 0x141)) for row in rows]
                 for rows in self.icon_rows]
        starts = []
        for p in vector(START_CACHE + 4):
            node = self.read32(p)
            while node:
                starts.append((self.text(node + 4), self.read32(node + 16)))
                node = self.read32(node)
        done = [tuple(self.read32(p) for p in vector(self.obj(i) + 0x1d0)) for i in range(2)]
        return dict(fighters=fighters, retired=retired, icons=icons, starts=sorted(starts), credited=done)

    def variables(self, i):
        """The std::map of ModVariable and SetVariable, 0x4a495f80(model) + 0x50, read as sf2_modvariable_oracle.py does: {name: float bits}."""
        place, out = self.obj(i) + 0x2a4 + 0x50, {}
        todo = [self.read32(self.read32(place) + 4)]
        while todo:
            node = todo.pop()
            if node:
                out[self.text(node + 0x10)] = self.read32(node + 0x1c)
                todo += [self.read32(node + 8), self.read32(node + 12)]
        if len(out) != self.read32(place + 4):
            raise RuntimeError('the map of the variables')
        return out

    def attribute_values(self, i, names):
        """The numbers of some attributes as 0x4a251f5c finds them in the blocks of the totals, 0 without one."""
        table, empty, out = self.obj(i) + 0x1000 + 0x1d8, self.read32(0x4a8efe94), dict.fromkeys(names, 0)
        for block in self.words(table + 4):
            for p in range(block, block + 0x80, 8):
                key = self.read32(p)
                if key != empty and self.text(key) in out:
                    out[self.text(key)] = struct.unpack('<i', self.uc.mem_read(p + 4, 4))[0]
        return out
