"""Genuine ARM oracle for a fighter that throws: OriginalFightWeapons with the Action CreatePlayer.

On top of it, unchanged and whole, inside the same 0x4a4165f4:
  0x4a49a410  CreatePlayer: the ModelInfo 0x4a4989a0 with its constructor 0x4a702be8 and its file names 0x4a6d8310, the
              ModelObject 0x4a4a0f98 / 0x4a49b8d8, parent and enemy 0x4a49b61c, the scene from its XML files 0x4a497d80 /
              0x4a493134, Moves and Triggers 0x4a498c58 / 0x4a4991c8, 0x4a49a1c4
  0x4a40dec0, 0x4a40a448, 0x4a6fc1fc, 0x4a4869f8   the newborn in the Fight, the PerkManager and the MoveManager, Birth
  0x4a4a1138, 0x4a495f14   its first Move
  0x4a40d458, 0x4a40b43c, 0x4a40b2c4, 0x4a4848d0, 0x4a40c948   its end

Adapters: 0x4a495e28 puts a fixture record of the item (Model, Name, Type, SubType) into the place of the ModelInfo: the catalogue
of the game is not loaded here, and the copy of an item has nothing else a child reads; the preloading of pictures and sounds
0x4a496330 / 0x4a4963a0, the pictures of the location 0x4a3f0e4c, 0x4a3f05ac, 0x4a4ab314, 0x4a4a8b0c and the picture of a scene
0x4a19013c do nothing; the destructor 0x4a4a0f4c returns at once, the memory of a child is never used again in a fight.
A ModelObject and its members get fixed places (obj(4) .. obj(7)), so that they are read like those of the fighters.
"""
import os
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2

from sf2_fight_round_oracle import FILES_AREA, LEAVE, MODELS_DIR, UI_AREA
from sf2_fight_weapons_oracle import OriginalFightWeapons, game_file
from sf2_move_manager_update_oracle import CHANNELS

SLOTS = int(os.environ.get('SF2_CHILD_SLOTS', '2'))        # six for the rifle, whose Move makes three
FIRST, COUNT = 4, 2 * SLOTS               # obj(FIRST + fighter * SLOTS + slot), as Sf2FightChild of the port
RING_EDGES = 0x4a90c9dc                     # 0x4a6ad320, 0x4a6ad334
SPRITE = UI_AREA + 0x2000
INFO_SIZE, MODEL_SIZE = 0x1f0, 0x77c
# size of an operator new during the birth -> place behind the ModelObject (None: the arena)
PLACES = {MODEL_SIZE: 0, INFO_SIZE: 0x1000, 0x130: 0x2000, 0x38: 0x3000, 4: 0x3040, 0x30: 0x3080}
MEMBERS = 0x4a497d80, 0x4a497e74
CHILD_BOUNDARIES = dict(create=0x4a49a410, info=0x4a4989a0, info_ctor=0x4a702be8, files=0x4a6d8310, child_ctor=0x4a4a0f98,
                        parent=0x4a49b61c, members=0x4a497d80, scene=0x4a493134, moves=0x4a498c58, triggers=0x4a4991c8, link=0x4a49a1c4,
                        newborn=0x4a40dec0, fight_listeners=0x4a40a448, perk_actor=0x4a6fc1fc, manager_newborn=0x4a4869f8,
                        first_play=0x4a4a1138, throw_started=0x4a495f14, doomed=0x4a40d458, sweep=0x4a40b43c, remove=0x4a40b2c4,
                        forget_events=0x4a4848d0, children_frame=0x4a441e1c, hit=0x4a499d68,
                        threat=0x4a442960, missile_dodges=0x4a447ac0, answers_in_both=0x4a444010)
DODGES = 0x4a447ac0, 0x4a4488a4             # its log goes on, as that of the other decisions
QUIET = dict(load_pictures=0x4a496330, load_trigger_pictures=0x4a4963a0, location_add=0x4a3f0e4c, location_remove=0x4a3f05ac,
             location_figures=0x4a4ab314, location_show=0x4a4a8b0c)


class OriginalFightChildren(OriginalFightWeapons):
    """missiles: for both fighters None or (Skeleton item, weapon item[, armour, helm]), each (Type, SubType, Name, Model); a skeleton alone is a child too."""
    missiles = (None, None)
    # Whose child stands in each pair of places, and the Name of the CreatePlayer that makes it (None: any). A thrower of two things at once
    # (CircularSaw: the saw and its picture) has both pairs, and missiles then has one row for each of them.
    columns = ((0, None), (1, None))

    def __init__(self):
        self.birth, self.alive, self.births, self.deaths, self.records = None, set(), [], [], {}
        super().__init__()
        uc = self.uc
        room, whole = self.obj(8), self.obj(FIRST + COUNT)          # the objects 0..7 have their pages from sf2_move_context_animation_oracle
        if whole > room:
            uc.mem_map(room, whole - room)
        self.child_hits = dict.fromkeys(CHILD_BOUNDARIES, 0)
        hook = lambda address, body: uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: body(uc), begin=address, end=address)
        for name, address in CHILD_BOUNDARIES.items():
            uc.hook_add(UC_HOOK_CODE, self._count_child, user_data=name, begin=address, end=address)
        for address in QUIET.values():
            hook(address, self._quiet)
        hook(0x4a495e28, self._give_item)
        hook(0x4a202560, self._notified)
        hook(0x4a4a0f4c, self._destroyed)
        hook(0x4a19013c, self._sprite)
        hook(0x4a4869f8, self._born)
        uc.mem_write(SPRITE, struct.pack('<4I', SPRITE + 0x20, 0, 0, 1) + bytes(16) + struct.pack('<I', LEAVE) * 0x50)

    def add_files(self, names):
        """Models of the packs of the zones (magic_fire_pillar.xml of ZONE_4) beside those of the program, which stay with the inherited one."""
        for name in names:
            path, source = f'assets/models/{name}', game_file(f'assets/models/{name}')
            if path in self.files or source is None or source.parent == MODELS_DIR:
                super().add_files([name])
                continue
            data = source.read_bytes()
            if self.file_cursor + len(data) + 64 > FILES_AREA + 0x200000:
                raise RuntimeError('model files do not fit')
            self.uc.mem_write(self.file_cursor, data)
            self.files[path] = self.file_cursor, len(data)
            self.file_cursor += len(data) + 64 & ~63

    def _count_child(self, uc, address, size, name):
        self.child_hits[name] += 1

    def error(self, uc, address, size, context):
        """"null dodge table" and, when a missile flies longer than its table, the index behind the end: the first one is taken."""
        if address in (0x4a1d54f4, 0x4a1d5570) and DODGES[0] <= uc.reg_read(UC_ARM_REG_LR) < DODGES[1]:
            self.decision_logs[uc.reg_read(UC_ARM_REG_LR)] += 1
            return self._return(uc, 0)
        if address == 0x4a1d5570 and uc.reg_read(UC_ARM_REG_LR) == 0x4a44d99c:        # align: a node the animation has no curve for; the first one is taken
            self.child_hits['align_first'] = self.child_hits.get('align_first', 0) + 1
            return self._return(uc, 0)
        super().error(uc, address, size, context)

    # ------------------------------------------------------------ adapters
    def _quiet(self, uc):
        if self.round_on:
            self._return(uc, 0)

    def _sprite(self, uc):
        if self.round_on:
            self._return(uc, SPRITE)

    def _refused(self, uc, address, size, name):
        """The entry of 0x4a49a410: which place the new child gets. 0x4a4970fc, AddBullets, is whole in the port: the original goes on."""
        if name == 'AddBullets' and self.round_on:
            return
        if name != 'CreatePlayer' or not self.round_on:
            return super()._refused(uc, address, size, name)
        parent = uc.reg_read(UC_ARM_REG_R0)
        i = next((k for k in range(2) if self.obj(k) == parent), None)
        if self.columns != ((0, None), (1, None)):
            begin, end = struct.unpack('<2I', uc.mem_read(uc.reg_read(UC_ARM_REG_R2), 8))
            called = bytes(uc.mem_read(begin, end - begin))
            i = next((n for n, (who, what) in enumerate(self.columns) if who == i and what == called), None)
        if i is None or self.missiles[i] is None:
            return super()._refused(uc, address, size, name)
        free = [c for c in range(FIRST + i * SLOTS, FIRST + (i + 1) * SLOTS) if c not in self.alive]
        if not free:
            raise RuntimeError('a third child of one fighter')
        self.birth, self.parent = free[0], i

    def allocate(self, uc, address, size, context):
        count = uc.reg_read(UC_ARM_REG_R0)
        # The four small ones only for 0x4a497d80: the name of a helmet's file makes a string of 0x30 bytes before it.
        if self.birth is not None and count in self.child_places and (count in (MODEL_SIZE, INFO_SIZE) or MEMBERS[0] <= uc.reg_read(UC_ARM_REG_LR) < MEMBERS[1]):
            at = self.obj(self.birth) + self.child_places.pop(count)
            uc.mem_write(at, b'\xa5' * count)
            uc.reg_write(UC_ARM_REG_R0, at)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        super().allocate(uc, address, size, context)

    @property
    def birth(self):
        return self._birth

    @birth.setter
    def birth(self, c):
        self._birth, self.child_places = c, dict(PLACES)

    def _give_item(self, uc):
        """(parent, <Item> of the Action, ModelInfo)."""
        item, info = uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2)
        kind = self.text(item + 0x70)                                       # 0x4a6d3b88: the places +0xd4 .. +0xe0 of Skeleton, Weapon, Armor, Helm
        if not kind:                                                        # <Item Name="SkeletonMagic"/> of FireBatons: 0x4a495e28 takes the Type of the catalogue
            kind = next(row[0] for row in self.missiles[self.parent] if row[2] == self.text(item + 0x4c))
        kind = kind if kind in (b'Skeleton', b'Armor', b'Helm') else b'Weapon'
        n = next(n for n, row in enumerate(self.missiles[self.parent]) if row[0] == kind)
        self.put32(info + 0xd4 + 4 * (b'Skeleton', b'Weapon', b'Armor', b'Helm').index(kind), self.records[self.parent][n])
        self._return(uc)

    def _born(self, uc):
        """0x4a4869f8 behind the Fight's own listener: the child is complete but for its registration."""
        c = self.birth
        if c is None or uc.reg_read(UC_ARM_REG_R1) != self.obj(c):
            raise RuntimeError('a newborn without 0x4a49a410')
        self.alive.add(c)
        self.births.append(c)
        self.adopt(c)
        self.birth = None

    def _destroyed(self, uc):
        c = next(c for c in range(FIRST, FIRST + COUNT) if self.obj(c) == uc.reg_read(UC_ARM_REG_R0))
        self.alive.discard(c)
        self.deaths.append(c)
        self._return(uc)

    def _notified(self, uc):
        """The final notifications of a child, whose channels have the real listeners of the Fight only."""
        subject, channel = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)
        if self.round_on and channel in CHANNELS and any(self.obj(c) == subject for c in self.alive):
            self.notes.append((channel, subject, uc.reg_read(UC_ARM_REG_R2) if channel != 14 else 0))

    def scene_of(self, address):
        return next(i for i in range(FIRST + COUNT) if self.obj(i) + 0x3f8 == address)

    def adopt(self, c):
        """The scene of a child for the readers of the fighters."""
        scene = self.obj(c) + 0x3f8
        self.nodes += [[] for _ in range(len(self.nodes), FIRST + COUNT)]
        self.scenes += [None] * (FIRST + COUNT - len(self.scenes))
        self.nodes[c] = self.words(scene + 0x1c)
        self.node_index.update({p: (c, k) for k, p in enumerate(self.nodes[c])})
        self.scenes[c] = dict(nodes=[dict(type=self.read32(p + 0x28)) for p in self.nodes[c]])

    # ------------------------------------------------------------ fixtures
    def register_fight(self, i):
        super().register_fight(i)
        self.listen(self.obj(i), 5, self.fight, 0x4a40d458)
        self.listen(self.obj(i), 6, self.fight, 0x4a40dec0)

    def missile_record(self, kind, sub, name, model):
        record = self.item(kind, sub, name, 0)
        self.uc.mem_write(record + 0x40, self.fixture_string(model))
        return record

    def arm_children(self, ring):
        """After arm_round: the edges 0x4a40a448 gives a child, and the records of what can be thrown."""
        self.uc.mem_write(RING_EDGES, struct.pack('<2f', *ring))
        self.alive, self.births, self.deaths, self.birth = set(), [], [], None
        self.records = {i: [self.missile_record(*item) for item in pair] for i, pair in enumerate(self.missiles) if pair}

    def begin_frame(self):
        super().begin_frame()
        self.births, self.deaths = [], []

    # ------------------------------------------------------------ state
    def hit_state(self, i):
        """The record of a child that was never hit, and the word +0x18 of its effect, stay as the heap gave them (0xa5)."""
        out = super().hit_state(i) if i < FIRST or self.read32(self.obj(i) + 0x1cc) != 0xa5a5a5a5 else self._unhit(i)
        if i >= FIRST and out['effect'][24:28] == b'\xa5' * 4:
            out['effect'] = out['effect'][:24] + bytes(4) + out['effect'][28:]
        return out

    def _unhit(self, i):
        self.put32(self.obj(i) + 0x1cc, 0)
        try:
            return super().hit_state(i)
        finally:
            self.put32(self.obj(i) + 0x1cc, 0xa5a5a5a5)

    def fight_children(self):
        """The children among the models of the Fight (+0x234) and of the MoveManager."""
        number = {self.obj(c): c for c in range(FIRST, FIRST + COUNT)}
        return [number[p] for p in self.words(self.fight + 0x234)[2:]]

    def child_state(self, c):
        """Fields of a child beside live_state and hit_state."""
        obj = self.obj(c)
        back = {self.obj(i): i for i in range(FIRST + COUNT)}
        return dict(parent=back[self.read32(obj + 0x620)], enemy=back[self.read32(obj + 0x1e4)], other=back[self.read32(obj + 0x150)],
                    stage=self.read32(obj + 0x210), started=self.uc.mem_read(obj + 0x779, 1)[0], kind=self.uc.mem_read(obj + 0x2a4 + 0xab, 1)[0],
                    name=self.text(obj + 0x2a4 + 0x5c), impulse=bytes(self.uc.mem_read(obj + 0x764, 12)), rating=self.read32(obj + 0x6ac),
                    pending=struct.unpack('<3I', self.uc.mem_read(obj + 0x708, 12))[:2])
