"""Genuine ARM oracle for Move/Trigger sets, buckets and model registration.

The whole moves.xml is loaded by the original loader 0x4a44a248: every Move,
MoveInfo, Trigger, Event, Condition, Lock, Transition and Action is a real
object built by its real constructor, in the real global vectors 0x4a902ff0
(Moves) and 0x4a903014 (Triggers). No Move or Trigger shell is made here.

Then, unchanged:
  0x4a49ac08  reload: 0x4a44b4d4 (Locks, exclusions), 0x4a495be8, 0x4a49a8c4,
              0x4a4948f8, and with a Fight 0x4a408db0 -> 0x4a49505c
  0x4a44acec / 0x4a49a5e8  Trigger selection and buckets
  0x4a485848  registration: vector +0x24, eight observers, 0x4a49505c
  0x4a202560  model Subject notification into the eight MoveManager listeners

The loader runs on its own machine (OriginalMoveCorpus); its arena and the two
global vectors are then imported at the same addresses.

Adapters: the inherited bounded operator new/delete; s3eFileOpen/GetSize/
Read/Close read the original animation files; s3eConfigGetString answers
Device=android; the C++ runtime's own thread gate word 0x4a8f02a4 is 0, so its
genuine single-threaded static guards run. Item catalogue guards of CreatePlayer
are those of sf2_item_assets. Fixtures: ModelObject memory, its ItemInfo
(+0x2c screen, +0x6c exclusions), item/perk records holding only the strings
Locks read, scene nodes holding only name and index.
"""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R3

from sf2_input_keys_oracle import OriginalInputKeys
from sf2_recovery import INPUT
from sf2_move_context_manager_oracle import MANAGER
from sf2_move_manager_update_oracle import OriginalMoveManagerUpdate

ALL_MOVES, ALL_TRIGGERS = 0x4a902ff0, 0x4a903014
CORPUS, CORPUS_SIZE = 0x40000000, 0x5000000
RUN, RUN_SIZE = 0x50000000, 0x2000000
FIXTURE, FIXTURE_SIZE = 0x49000000, 0x200000
FIGHT = FIXTURE

VT_ITEM, VT_SCREEN, VT_PERK, VT_OPERATOR = 0x4a8d0f40, 0x4a8d11a8, 0x4a8d1090, 0x4a8d0fb0
LOCK_KINDS = {VT_ITEM: 0, VT_SCREEN: 1, VT_PERK: 2, VT_OPERATOR: 3}
CHANNEL_LISTENERS = {2: 0x4a486910, 3: 0x4a486658, 0: 0x4a486740, 1: 0x4a4862d0, 4: 0x4a486828, 6: 0x4a4869f8,
                     10: 0x4a4860cc, 11: 0x4a486570}

LOADER = dict(corpus_loader=0x4a44a248, document_loader=0x4a47f418, moves_loader=0x4a47e258,
              triggers_loader=0x4a47cb98, move_ctor=0x4a46dd94, trigger_ctor=0x4a481004, keys_exclusions=0x4a44a010,
              lock_item_ctor=0x4a45bacc, lock_screen_ctor=0x4a4642b8, lock_screen_enum=0x4a4640b8,
              lock_perk_ctor=0x4a462adc)
BOUNDARIES = dict(
    LOADER,
    reload=0x4a49ac08, select_moves=0x4a44b4d4, select_triggers=0x4a44acec, move_locks=0x4a46a5c4,
    trigger_locks=0x4a4801b0, exclusion_names=0x4a46bda8, lock_item=0x4a45b974, lock_screen=0x4a463fb8,
    lock_perk=0x4a462968, lock_operator=0x4a45cfb4, clear_move_buckets=0x4a495be8, build_move_buckets=0x4a49a8c4,
    build_trigger_buckets=0x4a49a5e8, resolve_nodes=0x4a4948f8, align_scene=0x4a494890, node_index=0x4a49c5b4,
    node_mirror=0x4a49d868, mirror_pairs=0x4a49d344, fight_rebind=0x4a408db0, register_model=0x4a485848,
    observer_add=0x4a2025c4, points_all=0x4a49505c, points_pair=0x4a494f10, points_move=0x4a46afb0,
    points_trigger=0x4a4802d4, observer_notify=0x4a202560,
    listen_interval_start=0x4a486740, listen_interval_end=0x4a4862d0, listen_animation_start=0x4a486910,
    listen_animation_end=0x4a486658, listen_every_frame=0x4a486828, listen_key_pressed=0x4a4860cc,
    listen_key_released=0x4a486570,
)
NODE_DIAGNOSTICS = {0x4a494a74: 'position_scene_missing', 0x4a494aa8: 'pivot_node_missing',
                    0x4a494a60: 'aligned_to_self'}
CODE_RANGES = (
    (0x4a44acec, 0x4a44b3f0), (0x4a44b4d4, 0x4a44bcbc), (0x4a46a5c4, 0x4a46a62c), (0x4a4801b0, 0x4a480218),
    (0x4a46bda8, 0x4a46be88), (0x4a45b974, 0x4a45ba68), (0x4a463fb8, 0x4a463fdc), (0x4a462968, 0x4a462a98),
    (0x4a45cfb4, 0x4a45d044), (0x4a495be8, 0x4a495c5c), (0x4a49a5e8, 0x4a49aca0), (0x4a4948f8, 0x4a494ab4),
    (0x4a494890, 0x4a4948f8), (0x4a49c5b4, 0x4a49c6ac), (0x4a49d868, 0x4a49d8ec), (0x4a408db0, 0x4a408dd8),
    (0x4a485848, 0x4a485a98), (0x4a49505c, 0x4a4950d4), (0x4a494f10, 0x4a49505c), (0x4a4862d0, 0x4a4863b8),
    (0x4a486570, 0x4a4869f8), (0x4a4860cc, 0x4a4861b4))


def c_string(uc, pointer):
    data = bytearray()
    while (byte := uc.mem_read(pointer + len(data), 1)[0]):
        data.append(byte)
    return bytes(data).decode()


class OriginalMoveCorpus(OriginalInputKeys):
    """Only the original loader, on a machine without the trace hooks of the
    fight oracles (they make the full document many times slower)."""

    def __init__(self):
        self.arena_end = None
        super().__init__()
        self.uc.mem_map(CORPUS, CORPUS_SIZE)
        self.loader_hits = dict.fromkeys(LOADER, 0)
        for name, address in LOADER.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_loader, user_data=name, begin=address, end=address)
        self.files, self.file_names = {}, []
        for address, handler in ((0x4a000f80, self._file_open), (0x4a000cbc, self._file_size),
                                 (0x4a000500, self._file_read), (0x4a000104, self._file_close),
                                 (0x4a000614, self._config), (0x4a78ac98, self.free)):
            self.uc.hook_add(UC_HOOK_CODE, handler, begin=address, end=address)

    def _count_loader(self, uc, address, size, name):
        self.loader_hits[name] += 1

    def allocate(self, uc, address, size, context):
        if self.arena_end is None:
            return super().allocate(uc, address, size, context)
        count = self.reg32_read(UC_ARM_REG_R0)
        result = self.arena_end
        self.arena_end = (result + max(count, 1) + 15) & ~15
        if self.arena_end > CORPUS + CORPUS_SIZE:
            raise RuntimeError('corpus arena exhausted')
        uc.mem_write(result, b'\xa5' * count)
        self.reg32_write(UC_ARM_REG_R0, result)
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def _c_string(self, pointer):
        return c_string(self.uc, pointer)

    def _answer(self, uc, value):
        uc.reg_write(UC_ARM_REG_R0, value)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def _file_open(self, uc, address, size, _):
        name = self._c_string(uc.reg_read(UC_ARM_REG_R0))
        path = INPUT / 'unpacked/animations' / name
        if not path.is_file():
            raise RuntimeError(f'original loader opened unknown file {name}')
        self.file_names.append(name)
        handle = len(self.file_names)
        self.files[handle] = path.read_bytes()
        self._answer(uc, handle)

    def _file_size(self, uc, address, size, _):
        self._answer(uc, len(self.files[uc.reg_read(UC_ARM_REG_R0)]))

    def _file_read(self, uc, address, size, _):
        data = self.files[uc.reg_read(UC_ARM_REG_R3)]
        if uc.reg_read(UC_ARM_REG_R2) != len(data):
            raise RuntimeError('partial animation read')
        uc.mem_write(uc.reg_read(UC_ARM_REG_R0), data)
        self._answer(uc, len(data))

    def _file_close(self, uc, address, size, _):
        del self.files[uc.reg_read(UC_ARM_REG_R0)]
        self._answer(uc, 0)

    def _config(self, uc, address, size, _):
        if self._c_string(uc.reg_read(UC_ARM_REG_R0)) != 'MYSETTINGS':
            raise RuntimeError('unexpected s3eConfigGetString')
        uc.mem_write(uc.reg_read(UC_ARM_REG_R2), b'android\0')
        self._answer(uc, 0)

    # ------------------------------------------------------------ loading
    def load(self, raw):
        """0x4a44a248 over the parsed document."""
        for guard in (0x4a90bd8c, 0x4a90cef0, 0x4a8fa840, 0x4a8fbbf8):
            self.uc.mem_write(guard, struct.pack('<I', 1))
        self.uc.mem_write(0x4a90bd90, bytes(8))
        self.uc.mem_write(0x4a90cef4, bytes(12))
        self.uc.mem_write(0x4a8fa838, struct.pack('<2I', 0x13579bdf, 0x2468ace0))
        self.uc.mem_write(0x4a8fbbf0, struct.pack('<2I', 0x10203040, 0))
        self.uc.mem_write(0x4a8f02a4, bytes(4))
        self.arena_end = CORPUS
        self.uc.mem_write(self.INPUT_ADDRESS, raw)
        self.call(0x4a239ad8, 0x10003000)
        self.long_call(0x4a23a0cc, 0x10004000, 0x10003000, self.INPUT_ADDRESS, len(raw), 0x74, 0)
        if self.read32(0x10004000):
            raise RuntimeError('moves.xml parse failed')
        self.long_call(0x4a44a248, 0x10003000, 0)
        if self.files:
            raise RuntimeError('original loader left files open')

    def long_call(self, address, *args):
        try:
            return self.call(address, *args)
        except RuntimeError as error:
            if str(error) != 'instruction budget exhausted':
                raise
        self.uc.emu_start(self.uc.reg_read(UC_ARM_REG_PC), self.STOP, count=2_000_000_000)
        if self.uc.reg_read(UC_ARM_REG_PC) != self.STOP:
            raise RuntimeError('loader instruction budget exhausted')
        return self.uc.reg_read(UC_ARM_REG_R0)


class OriginalMoveRegistration(OriginalMoveManagerUpdate):
    def __init__(self):
        self.arena = None
        self.node_diagnostics = []
        # Never reused: point caches of the shared MoveInfo keep vectors here.
        self.run_arena = (RUN, RUN + RUN_SIZE)
        super().__init__()
        self.uc.mem_map(CORPUS, CORPUS_SIZE)
        self.uc.mem_map(RUN, RUN_SIZE)
        self.uc.mem_map(FIXTURE, FIXTURE_SIZE)
        self.registration_hits = dict.fromkeys(BOUNDARIES, 0)
        for name, address in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_registration, user_data=name, begin=address, end=address)
        self.registration_code = self.registration_bytes()

    def registration_bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in CODE_RANGES)

    # ------------------------------------------------------------ adapters
    def allocate(self, uc, address, size, context):
        if self.arena is None:
            return super().allocate(uc, address, size, context)
        count = self.reg32_read(UC_ARM_REG_R0)
        cursor, limit = self.arena
        end = (cursor + max(count, 1) + 15) & ~15
        if end > limit:
            raise RuntimeError('registration arena exhausted')
        uc.mem_write(cursor, b'\xa5' * count)
        self.arena = (end, limit)
        self.allocations.append(count)
        self.reg32_write(UC_ARM_REG_R0, cursor)
        self.reg32_write(UC_ARM_REG_PC, self.reg32_read(UC_ARM_REG_LR))

    def error(self, uc, address, size, context):
        lr = uc.reg_read(UC_ARM_REG_LR)
        if address in (0x4a1d5570, 0x4a1d54f4) and lr in NODE_DIAGNOSTICS:
            self.node_diagnostics.append(NODE_DIAGNOSTICS[lr])
            uc.reg_write(UC_ARM_REG_PC, lr)
            return
        super().error(uc, address, size, context)

    def _delete(self, uc, address, size, context):
        if self.arena is not None:      # plain operator delete, no queue record
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        super()._delete(uc, address, size, context)

    def _count_registration(self, uc, address, size, name):
        self.registration_hits[name] += 1

    # ------------------------------------------------------------ corpus
    def load_corpus(self, raw):
        """Import the objects built by the real loader: its arena and the two
        global vectors. Every pointer keeps its address."""
        loader = OriginalMoveCorpus()
        loader.load(raw)
        self.corpus_bytes = loader.arena_end - CORPUS
        self.file_names = loader.file_names
        self.uc.mem_write(CORPUS, bytes(loader.uc.mem_read(CORPUS, self.corpus_bytes)))
        for vector in (ALL_MOVES, ALL_TRIGGERS):
            self.uc.mem_write(vector, bytes(loader.uc.mem_read(vector, 12)))
        for name, hits in loader.loader_hits.items():
            self.registration_hits[name] += hits
        return self.words(ALL_MOVES), self.words(ALL_TRIGGERS)

    # ------------------------------------------------------------ views
    def text(self, pointer):
        return self.cpp_string(self.read32(pointer), self.read32(pointer + 4))

    def texts(self, vector):
        begin, end = self.read32(vector), self.read32(vector + 4)
        return [self.text(p) for p in range(begin, end, 12)]

    def read_lock(self, pointer):
        vt = self.read32(pointer)
        if vt not in LOCK_KINDS:
            raise RuntimeError(f'unexpected Lock vtable {vt:#x}')
        negate = self.uc.mem_read(pointer + 0xc, 1)[0]
        out = dict(address=pointer, kind=LOCK_KINDS[vt], player=self.read32(pointer + 0x10), negate=negate,
                   type=b'', sub_type=b'', name=b'', value=0, children=[])
        if vt == VT_ITEM:
            out.update(type=self.text(pointer + 0x14), sub_type=self.text(pointer + 0x20), name=self.text(pointer + 0x2c))
        elif vt == VT_PERK:
            out['name'] = self.text(pointer + 0x14)
        elif vt == VT_SCREEN:
            out.update(value=self.read32(pointer + 0x14), screen_name=self.text(pointer + 0x18))
        else:
            out.update(value=self.read32(pointer + 0x14), children=[self.read_lock(p) for p in self.words(pointer + 0x18)])
        return out

    def node_words(self, info):
        return struct.unpack('<4i', self.uc.mem_read(info + 0x70, 16))

    def c_text(self, pointer):
        p = self.read32(pointer)
        return c_string(self.uc, p).encode() if p else b''

    def read_registry_move(self, move):
        info = self.read32(move + 0x94)
        return dict(
            arm=move, info=info, name=self.text(move + 0x7c), names=self.texts(move + 0xa8),
            locks=[self.read_lock(p) for p in self.words(info + 0x34)], flag_58=self.uc.mem_read(info + 0x58, 1)[0],
            spec_types=[self.read32(p + 8) for p in self.words(info + 4)],
            pivot_name=self.c_text(info + 0x88), position_name=self.c_text(info + 0x94),
            pivot_object=self.read32(info + 0x68), position_object=self.read32(info + 0x6c),
            pivot_player=self.read32(info + 0xac), position_player=self.read32(info + 0xb0),
            nodes=self.node_words(info))

    def read_registry_trigger(self, trigger):
        data = self.read32(trigger + 4)
        return dict(arm=trigger, name=self.text(trigger + 8),
                    locks=[self.read_lock(p) for p in self.words(data + 0x1c)],
                    spec_types=[self.read32(p + 8) for p in self.words(data + 4)])

    # ------------------------------------------------------------ fixtures
    def reset_fixtures(self):
        self.uc.mem_write(FIXTURE, bytes(0x1000))
        self.fixture_cursor = FIXTURE + 0x1000

    def fixture(self, data):
        p = self.fixture_cursor
        self.fixture_cursor = (p + max(len(data), 4) + 3) & ~3
        if self.fixture_cursor > FIXTURE + FIXTURE_SIZE:
            raise RuntimeError('registration fixture arena exhausted')
        self.uc.mem_write(p, bytes(data))
        return p

    def fixture_string(self, text):
        p = self.fixture(text + b'\0')
        return struct.pack('<3I', p, p + len(text), p + len(text) + 1)

    def fixture_vector(self, raw):
        p = self.fixture(raw) if raw else 0
        return struct.pack('<3I', p, p + len(raw), p + len(raw))

    def pointer_vector(self, pointers):
        return self.fixture_vector(struct.pack(f'<{len(pointers)}I', *pointers))

    def put_items(self, items):
        """Vector object of item records (type, sub_type, name)."""
        out = []
        for kind, sub, name in items:
            record = self.fixture(b'\x5a' * 0x100)
            self.uc.mem_write(record + 0x4c, self.fixture_string(name))
            self.uc.mem_write(record + 0x70, self.fixture_string(kind))
            self.uc.mem_write(record + 0x7c, self.fixture_string(sub))
            out.append(record)
        return self.fixture(self.pointer_vector(out))

    def put_perks(self, names):
        """Vector object of perk records; None is an original NULL entry."""
        if names is None:
            return 0
        out = []
        for name in names:
            record = 0
            if name is not None:
                record = self.fixture(b'\x5a' * 0x80)
                self.uc.mem_write(record + 0x60, self.fixture_string(name))
            out.append(record)
        return self.fixture(self.pointer_vector(out))

    def put_set_model(self, i, screen, excluded, nodes):
        """Empty sets, ItemInfo words and named scene nodes of model i.
        Mirror pairs come from the genuine 0x4a49d344."""
        obj = self.obj(i)
        info = obj + 0x1000
        self.uc.mem_write(obj + 8, bytes(0x150 - 8))
        self.uc.mem_write(obj + 0x6d4, bytes(0x18))
        self.uc.mem_write(obj + 0x20d, b'\0')
        self.put32(obj + 0x1f4, info)
        self.put32(info + 0x2c, screen)
        self.uc.mem_write(info + 0x6c, self.fixture_vector(b''.join(self.fixture_string(t) for t in excluded)))
        self.uc.mem_write(info + 0x10b, b'\0')
        scene = obj + 0x3f8
        self.uc.mem_write(scene, bytes(0xf0))
        pointers = []
        for index, name in enumerate(nodes):
            node = self.fixture(bytes(0x60))
            self.put32(node + 0x24, self.fixture(self.fixture_string(name)))
            self.put32(node + 0x2c, index)
            pointers.append(node)
        self.uc.mem_write(scene + 0x1c, self.pointer_vector(pointers))
        self.in_run_arena(0x4a49d344, scene)
        begin, end = self.read32(scene + 0x7c), self.read32(scene + 0x80)
        return [struct.unpack('<2I', self.uc.mem_read(p, 8)) for p in range(begin, end, 8)]

    def in_run_arena(self, address, *args):
        self.arena = self.run_arena
        try:
            return self._run(address, *args)
        finally:
            self.run_arena, self.arena = self.arena, None

    # ------------------------------------------------------------ runs
    def reload(self, i, items, perks, enemy_perks):
        if self.registration_bytes() != self.registration_code:
            raise RuntimeError('registration code modified')
        self.node_diagnostics = []
        self.in_run_arena(0x4a49ac08, self.obj(i), items, perks, enemy_perks)
        return list(self.node_diagnostics)

    def load_triggers(self, i, items, perks, enemy_perks):
        obj = self.obj(i)
        self.in_run_arena(0x4a44acec, obj + 0x6e0, items, 0, self.read32(obj + 0x1000 + 0x2c), perks, enemy_perks)
        self.in_run_arena(0x4a49a5e8, obj + 0xb0, obj + 0x6e0)

    def read_set(self, i):
        obj = self.obj(i)
        return dict(moves=self.words(obj + 0x6d4), triggers=self.words(obj + 0x6e0),
                    move_buckets=[self.words(obj + 8 + 12 * b) for b in range(14)],
                    trigger_buckets=[self.words(obj + 0xb0 + 12 * b) for b in range(13)],
                    flags=(self.uc.mem_read(obj + 0x20d, 1)[0], self.uc.mem_read(obj + 0x110b, 1)[0]))

    def subject(self, i):
        """[(channel, [(object, function, adjustment)])] of a model Subject."""
        channels = self.read32(self.obj(i) + 4)
        out = []
        for p in range(self.read32(channels), self.read32(channels + 4), 16):
            out.append((self.read32(p + 12), [struct.unpack('<3I', self.uc.mem_read(q, 12))
                                              for q in range(self.read32(p), self.read32(p + 4), 12)]))
        return out

    def register(self, i):
        self.in_run_arena(0x4a485848, MANAGER, self.obj(i))

    def notify(self, i, channel, first, second, data):
        payload = self.fixture(struct.pack('<3I', first, second, data))
        self.in_run_arena(0x4a202560, self.obj(i), channel, payload)
