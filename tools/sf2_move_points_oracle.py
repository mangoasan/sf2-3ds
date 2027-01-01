"""Genuine ARM oracle for DistancePoint caches, Distance and Direction.

Everything of sf2_move_registration_oracle (the whole moves.xml loaded by the
original loader, real sets, registration, observers and updates) plus the real
ModelScene of each model: the original constructor 0x4a49ecd0 and file loader
0x4a493134 build the scene at ModelObject +0x3f8 from the original model XML,
so every Node, its mirror link +0x8, the lists +0x4/+0x1c and _CenterOfMass_
+0x94 are real objects.

Then, unchanged:
  0x4a49505c -> 0x4a494f10 -> 0x4a46afb0 / 0x4a4802d4 -> 0x4a48281c  caches
  0x4a45a83c Distance, 0x4a459cdc Direction, 0x4a482df8 resolver, inside
  0x4a46a62c, whole updates 0x4a489fa0, and called directly

Adapters: those of the two imported oracles. Fixtures: node positions, the
wall words +0x260/+0x264, the impulse +0x188 and the live pivot
ModelAnimation +0x5c (a real Node pointer) of each scenario.
"""
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ_UNMAPPED, UcError
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP)

from sf2_recovery import INPUT
from sf2_model_scene_oracle import OriginalModelSceneOracle
from sf2_move_registration_oracle import (OriginalMoveRegistration, OriginalMoveCorpus, ALL_MOVES, ALL_TRIGGERS,
                                          CORPUS)

SCENES, SCENES_SIZE = 0x60000000, 0x1000000
SCENE_SIZE = 0x104                      # ModelObject +0x3f8 .. +0x4fc
MODELS_DIR = INPUT / 'unpacked/files/assets/models'
VT_DISTANCE, VT_DIRECTION, VT_POINT = 0x4a8d0e60, 0x4a8d0e28, 0x4a8d14a8
VT_FOLLOW_POINT = 0x4a8d14d0             # some Effect points: the same fields, then Follow +0x50
POINT_OFFSETS = {VT_DISTANCE: (0x20, 0x70, 0x1c), VT_DIRECTION: (0x18, 0x68, 0xb8)}

LOADER_POINTS = dict(point_ctor=0x4a482400, point_parse=0x4a482044, object_enum=0x4a477498,
                     distance_ctor=0x4a45ab08, direction_ctor=0x4a45a138, direction_parse=0x4a47aeec,
                     impulse_parse=0x4a46b690)
POINT_BOUNDARIES = dict(
    LOADER_POINTS,
    point_bind=0x4a48281c, node_by_name=0x4a49c3f0, distance_bind=0x4a45ac84, direction_bind=0x4a459ec4,
    conditions_bind=0x4a46adf8, move_bind=0x4a46afb0, trigger_bind=0x4a4802d4, effect_bind=0x4a453754,
    effect_pair_bind=0x4a483768, pivot_list=0x4a49d7e0, pair_bind=0x4a494f10, model_bind=0x4a49505c,
    distance_unbind=0x4a45acd8, point_unbind=0x4a48312c,
    point_resolve=0x4a482df8, named_link=0x4a482ca4, pivot_node=0x4a482a80, point_x=0x4a481fbc, point_y=0x4a481fe8,
    distance=0x4a45a83c, direction=0x4a459cdc, direction_value=0x4a46b7bc, node_position=0x4a48c3b4,
    node_previous=0x4a48c3c4, mass_center=0x4a49c6a4, conditions_direct=0x4a46a5c4,
    direction_model=0x4a459cd0, direction_keep_player=0x4a459cd8,
    scene_ctor=0x4a49ecd0, scene_load=0x4a493134, scene_mirror_pairs=0x4a49d344,
)
POINT_RANGES = ((0x4a48281c, 0x4a482a7c), (0x4a49c3f0, 0x4a49c47c), (0x4a45ac84, 0x4a45acf4), (0x4a459ec4, 0x4a459f20),
                (0x4a46adf8, 0x4a46b190), (0x4a4802d4, 0x4a48038c), (0x4a453754, 0x4a4537a8), (0x4a483768, 0x4a4837bc),
                (0x4a482a80, 0x4a483110), (0x4a481fbc, 0x4a482018), (0x4a45a83c, 0x4a45a998), (0x4a459cd0, 0x4a459d54),
                (0x4a46b7bc, 0x4a46b830), (0x4a48312c, 0x4a483140), (0x4a48c3b4, 0x4a48c3cc), (0x4a49c6a4, 0x4a49c6ac))
# Return addresses of the log calls 0x4a1d5570 / 0x4a1d54f4.
POINT_LOGS = {0x4a482e38: 'model', 0x4a482fd4: 'frame', 0x4a4830f8: 'frame', 0x4a48304c: 'frame', 0x4a483108: 'wall_model',
              0x4a483018: 'object', 0x4a483024: 'object', 0x4a459d20: 'direction_player'}
# The original dereferences NULL right after these.
FATAL_LOGS = {0x4a482bc8: 'parent_of_base', 0x4a482bd8: 'base_player', 0x4a482bec: 'child_player',
              0x4a482c60: 'unbound_child', 0x4a482c8c: 'pivot_player', 0x4a482d30: 'parent_of_base',
              0x4a482d44: 'base_player', 0x4a482d5c: 'child_player', 0x4a482ddc: 'unbound_child'}


class NullDereference(Exception):
    """The genuine code faulted on a NULL link or scene."""


class PointCorpus(OriginalMoveCorpus):
    def __init__(self):
        super().__init__()
        self.point_hits = dict.fromkeys(LOADER_POINTS, 0)
        for name, address in LOADER_POINTS.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_point, user_data=name, begin=address, end=address)

    def _count_point(self, uc, address, size, name):
        self.point_hits[name] += 1


class SceneBuilder(OriginalModelSceneOracle):
    """The genuine ModelScene loader writing into its own arena at SCENES and
    into the ModelObject addresses of the update oracle."""

    def __init__(self, base, size):
        super().__init__()
        self.uc.mem_map(SCENES, SCENES_SIZE)
        self.uc.mem_map(base, size)
        self._heap, self._arena_limit = SCENES, SCENES + SCENES_SIZE
        self.allocation_fill = 0xa5
        # _calloc_r(reent, count, size): strtod asks it for its large numbers ("1.11758708953857E-6" of weapon_katana.xml).
        self.uc.hook_add(UC_HOOK_CODE, self._calloc, begin=0x4a7910ac, end=0x4a7910ac)

    def _calloc(self, uc, address, size, context):
        count = self.reg32_read(UC_ARM_REG_R1) * self.reg32_read(UC_ARM_REG_R2)
        at = self._alloc_guest(max(count, 4))
        uc.mem_write(at, bytes(count))
        self.reg32_write(UC_ARM_REG_R0, at)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def build(self, address, files):
        self.SCENE_ADDR = address
        paths = [f'assets/models/{f}' for f in files]
        snap = self.create_and_load(paths, {p: (MODELS_DIR / f).read_bytes() for p, f in zip(paths, files)})
        return snap, bytes(self.uc.mem_read(address, SCENE_SIZE))


class OriginalMovePoints(OriginalMoveRegistration):
    def __init__(self):
        self.point_logs, self.fatal_logs = [], []
        super().__init__()
        self.point_hits = dict.fromkeys(POINT_BOUNDARIES, 0)
        for name, address in POINT_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_point, user_data=name, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_MEM_READ_UNMAPPED, self._unmapped)
        self.fault = None
        self.point_code = self.point_bytes()

    def point_bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in POINT_RANGES)

    def _count_point(self, uc, address, size, name):
        self.point_hits[name] += 1

    def error(self, uc, address, size, context):
        lr = uc.reg_read(UC_ARM_REG_LR)
        if address in (0x4a1d5570, 0x4a1d54f4) and (lr in POINT_LOGS or lr in FATAL_LOGS):
            (self.point_logs if lr in POINT_LOGS else self.fatal_logs).append({**POINT_LOGS, **FATAL_LOGS}[lr])
            uc.reg_write(UC_ARM_REG_PC, lr)
            return
        super().error(uc, address, size, context)

    # ------------------------------------------------------------ corpus
    def load_corpus(self, raw):
        loader = PointCorpus()
        loader.load(raw)
        self.corpus_bytes = loader.arena_end - CORPUS
        self.file_names = loader.file_names
        self.uc.mem_write(CORPUS, bytes(loader.uc.mem_read(CORPUS, self.corpus_bytes)))
        for vector in (ALL_MOVES, ALL_TRIGGERS):
            self.uc.mem_write(vector, bytes(loader.uc.mem_read(vector, 12)))
        for name, hits in loader.loader_hits.items():
            self.registration_hits[name] += hits
        for name, hits in loader.point_hits.items():
            self.point_hits[name] += hits
        return self.words(ALL_MOVES), self.words(ALL_TRIGGERS)

    # ------------------------------------------------------------ scenes
    def build_scenes(self, files):
        """One genuine ModelScene per model, built in place."""
        base = self.obj(0)
        builder = SceneBuilder(base, 0x20000)
        self.scenes, self.scene_bytes = [], []
        for i, names in enumerate(files):
            snap, raw = builder.build(self.obj(i) + 0x3f8, names)
            self.scenes.append(snap)
            self.scene_bytes.append(raw)
        self.uc.mem_map(SCENES, SCENES_SIZE)
        used = (builder._heap - SCENES + 0xfff) & ~0xfff
        self.uc.mem_write(SCENES, bytes(builder.uc.mem_read(SCENES, used)))
        for name in ('scene_ctor', 'scene_load', 'scene_mirror_pairs'):
            self.point_hits[name] += builder.hit_counts[dict(scene_ctor='model_scene_ctor', scene_load='model_scene_load_files',
                                                             scene_mirror_pairs='model_scene_mirror_pairs')[name]]
        self.nodes = [list(struct.unpack(f'<{(e - b) // 4}I', self.uc.mem_read(b, e - b)))
                      for b, e in (struct.unpack_from('<2I', raw, 0x1c) for raw in self.scene_bytes)]
        self.node_index = {p: (i, k) for i, row in enumerate(self.nodes) for k, p in enumerate(row)}
        if len(self.node_index) != sum(map(len, self.nodes)):
            raise RuntimeError('scenes share nodes')
        for i, raw in enumerate(self.scene_bytes):
            pairs = {a: b for x, y in self.scenes[i]['mirror_pairs'] for a, b in ((x, y), (y, x))}
            plain = [k for k, n in enumerate(self.scenes[i]['nodes']) if n['type'] != 1]     # Node +0x28: 1 MacroNode
            begin, end = struct.unpack_from('<2I', raw, 4)
            if [self.node_index[p][1] for p in struct.unpack(f'<{(end - begin) // 4}I', self.uc.mem_read(begin, end - begin))] != plain:
                raise RuntimeError('list +0x4 is not the nodes without MacroNodes')
            for k, p in enumerate(self.nodes[i]):
                link = self.read32(p + 8)
                if (self.node_index[link][1] if link else None) != pairs.get(k):
                    raise RuntimeError('Node +0x8 is not the mirror pair')

    def put_set_model(self, i, screen, excluded, nodes):
        """The inherited empty sets around the genuine scene."""
        obj = self.obj(i)
        info = obj + 0x1000
        self.uc.mem_write(obj + 8, bytes(0x150 - 8))
        self.uc.mem_write(obj + 0x6d4, bytes(0x18))
        self.uc.mem_write(obj + 0x20d, b'\0')
        self.put32(obj + 0x1f4, info)
        self.put32(info + 0x2c, screen)
        self.uc.mem_write(info + 0x6c, self.fixture_vector(b''.join(self.fixture_string(t) for t in excluded)))
        self.uc.mem_write(info + 0x10b, b'\0')
        self.uc.mem_write(obj + 0x3f8, self.scene_bytes[i])
        return self.scenes[i]['mirror_pairs']

    def put_positions(self, i, rows, com):
        """rows: 24 bytes (position, previous) per node; com the same."""
        for p, raw in zip(self.nodes[i], rows):
            self.uc.mem_write(p + 0xc, raw)
        self.uc.mem_write(self.obj(i) + 0x3f8 + 0x94 + 0xc, com)

    # ------------------------------------------------------------ views
    def read_point(self, p, effect=False):
        if self.read32(p) not in ((VT_POINT, VT_FOLLOW_POINT) if effect else (VT_POINT,)):
            raise RuntimeError(f'unexpected point vtable {self.read32(p):#x}')
        raw = bytes(self.uc.mem_read(p, 0x28))
        return dict(address=p, player=self.read32(p + 4), object=self.read32(p + 8), frame=self.read32(p + 0xc),
                    part=self.text(p + 0x10), back=raw[0x1c], shift_bits=struct.unpack_from('<2I', raw, 0x20))

    def read_condition(self, pointer):
        vt = self.read32(pointer)
        if vt not in POINT_OFFSETS:
            return super().read_condition(pointer)
        a, b, mode = POINT_OFFSETS[vt]
        raw = bytes(self.uc.mem_read(pointer, 0x1c))
        out = dict(kind=self.read32(pointer + 8), negate=raw[0xc], player=self.read32(pointer + 0x10), type=0, name=b'',
                   has_name=0, no_animation=0, physics=0, children=[], address=pointer,
                   points=dict(a=self.read_point(pointer + a), b=self.read_point(pointer + b), mode=self.read32(pointer + mode)))
        if vt == VT_DISTANCE:
            out['min_bits'], out['max_bits'] = struct.unpack_from('<2I', raw, 0x14)
        return out

    def align_points(self, move):
        """Align and weapon points of 0x4a46afb0."""
        info = self.read32(move + 0x94)
        out = [info + 0xc4, info + 0x114]
        if struct.unpack('<f', self.uc.mem_read(move + 0x144, 4))[0] != 0.0:
            out.append(move + 0xf4)
        return out

    def effect_points(self, vector):
        return [p + k for p in self.words(vector) if self.read32(p + 0xc) == 5 for k in (0x40, 0x9c, 0xf8)]

    def read_cache(self, p):
        """(two base links, two child lists [side 0, side 1]) with node identities."""
        node = lambda q: self.node_index[q] if q else None
        base = [tuple(node(self.read32(p + off + k)) for k in (0, 4)) for off in (0x40, 0x48)]
        lists = []
        for off in (0x34, 0x28):
            begin, end = self.read32(p + off), self.read32(p + off + 4)
            lists.append([(node(a), node(b), self.scene_of(key)) for a, b, key in
                          (struct.unpack('<3I', self.uc.mem_read(q, 12)) for q in range(begin, end, 12))])
        return base, lists

    def scene_of(self, address):
        return next(i for i in range(8) if self.obj(i) + 0x3f8 == address)

    def clear_cache(self, p):
        self.uc.mem_write(p + 0x28, bytes(0x28))

    # ------------------------------------------------------------ runs
    def call(self, address, *args):
        """The inherited call with room for one bind of the whole corpus."""
        for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.reg32_write(register, value)
        if len(args) > 4:
            self.uc.mem_write(self.STACK, struct.pack(f'<{len(args) - 4}I', *(v & 0xffffffff for v in args[4:])))
        self.reg32_write(UC_ARM_REG_SP, self.STACK)
        self.reg32_write(UC_ARM_REG_LR, self.STOP)
        self.uc.emu_start(address, self.STOP, count=2_000_000_000)
        if self.reg32_read(UC_ARM_REG_PC) != self.STOP:
            raise RuntimeError('instruction budget exhausted')
        return self.reg32_read(UC_ARM_REG_R0)

    def in_run_arena(self, address, *args):
        if self.point_bytes() != self.point_code:
            raise RuntimeError('point code modified')
        return super().in_run_arena(address, *args)

    def faulting(self, address, *args):
        """_run that reports the original's own NULL access."""
        self.point_logs, self.fatal_logs, self.fault = [], [], None
        try:
            return self._run(address, *args)
        except UcError as error:
            if self.fault is not None and self.fault < 0x1000:
                raise NullDereference(self.fatal_logs[0] if self.fatal_logs else 'scene') from error
            raise

    def _unmapped(self, uc, access, address, size, value, _):
        self.fault = address
        return False
