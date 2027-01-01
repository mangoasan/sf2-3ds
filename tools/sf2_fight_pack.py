#!/usr/bin/env python3
"""SFMV: the Moves of one loadout as a relocatable image for the 3DS.

The source is not a second XML reader. moves.xml goes through the original
loader 0x4a44a248, the loadout through the original selection 0x4a49ac08 /
0x4a44acec, and the objects found there are written with the writers that the
fight-cycle verifier compares with the running original. Intervals, names,
Attacks and animation files are checked against the XML on the way
(CycleWorld.full_move).

A pointer is an offset from the start of the file plus an entry of the
relocation table. The table is not bookkept by hand: the image is built twice
at two addresses and every word that moved with the address is a pointer.
Reader: engine/src/fight_pack.c.
"""
import argparse
import ctypes as C
import functools
import importlib.util
import json
import struct
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from sf2_attack_assets import compile_attacks
from sf2_recovery import ROOT, INPUT, sha256

SOURCE = INPUT / 'unpacked/files/assets/animations/moves.xml'
FISTS = (((b'Skeleton', b'Skeleton', b'SKELETON'), (b'Weapon', b'Fists', b'WEAPON')), 10, (), None)
MAGIC, VERSION, HEADER = 0x564d4653, 1, 64
BASES = (0x10000000, 0x20000000)
ADD_BULLETS = 7                         # SF2_MOVE_ACTION_ADD_BULLETS
CREATE_PLAYER = 8                       # SF2_MOVE_ACTION_CREATE_PLAYER
DIRECTIONS_MAGIC = 0x52444653           # SFDR, read by sf2_fight_pack_directions
NONE = 0xffffffff


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


K = load('cycle', 'verify-fight-cycle.py')
S, V, R, U, F, T, require, alloc = K.S, K.V, K.R, K.U, K.F, K.T, K.require, K.alloc
P, A = U.P, U.A


def load_world(oracle=None):
    """The corpus of the original loader as the cycle verifier sees it."""
    o = (oracle or K.OriginalFightCycle)()
    raw = SOURCE.read_bytes()
    moves, triggers = o.load_corpus(raw)
    o.build_scenes(V.SCENE_FILES)
    moves = [o.read_registry_move(p) for p in moves]
    triggers = [o.read_registry_trigger(p) for p in triggers]
    document = list(K.preprocess(ET.fromstring(raw))[0].find('Moves'))
    require(len(moves) == len(document) == 903, 'corpus size')
    o.reset_fixtures()
    return K.CycleWorld(o, [], [], moves, triggers, document)


# The Locks of a Move set that CharacterProgress.xml gives level by level (levels 2, 4, 8, 11, 14, 17).
MOVE_PERKS = tuple(b'PERK_' + p for p in (b'DOUBLE_SWEEP', b'DOUBLE_JUMP_KICK', b'ELBOW_STRIKE', b'TWO_FOOT_JUMP_KICK', b'BACK_FLIP_KICK', b'SUPLEX'))

# Every Warrior of stages.xml has all of them but the suplex through its base Template.
OPPONENT_PERKS = MOVE_PERKS[:-1]


def with_perks(mine, theirs=()):
    return FISTS[0], FISTS[1], mine, theirs


# The file of the application: its loadouts by number (Sf2FightSessionAi.loadout).
PLAYER, OPPONENT, TAUGHT = 0, 1, 2
LOADOUTS = (with_perks(()), with_perks(OPPONENT_PERKS), with_perks(MOVE_PERKS))


def select(world, loadout):
    """Corpus numbers of the Moves and Triggers the original gives a model."""
    o = world.o
    items, screen, mine, theirs = loadout
    o.put_set_model(0, screen, [], None)
    vectors = [o.put_items(items), o.put_perks(mine), o.put_perks(theirs)]
    o.reload(0, *vectors)
    o.load_triggers(0, *vectors)
    chosen = o.read_set(0)
    arms = [d['arm'] for d in world.triggers]
    moves, triggers = [world.index_of[p] for p in chosen['moves']], [arms.index(p) for p in chosen['triggers']]
    require(moves == sorted(set(moves)) and triggers == sorted(set(triggers)), 'the selection keeps the corpus order')
    for d in world.moves:                       # 0x4a4948f8 has resolved nodes of no scene
        o.uc.mem_write(d['info'] + 0x70, struct.pack('<4i', -1, -1, -1, -1))
    return moves, triggers


def trace_events(writer, m, c):
    """The shared writer; an Image also remembers where Event conditions went."""
    address = writer(m, c)
    if c['kind'] == 0x15 and isinstance(m, Image):
        m.nested.append((address, c))
    return address


for _module in (T, A.P.T):
    _module.put_condition = functools.partial(trace_events, _module.put_condition)


class Image:
    """The machine interface of the portable writers over one growing buffer."""
    name = 'image'

    def __init__(self, ptr, base):
        self.ptr, self.base, self.data = ptr, base, bytearray(HEADER)
        self.points, self.conditions, self.plain = {}, {}, {}
        self.nested = []                    # (address, condition) of kind 0x15, for tools/sf2_fight_hits.py

    @property
    def cursor(self):
        return self.base + len(self.data)

    def alloc(self, size):
        self.data += bytes(-len(self.data) % 8)
        address = self.base + len(self.data)
        self.data += bytes(max(size, 4))
        return address

    def write(self, address, data):
        at = address - self.base
        require(HEADER <= at and at + len(data) <= len(self.data), 'write outside the image')
        self.data[at:at + len(data)] = bytes(data)

    def read(self, address, size):
        at = address - self.base
        require(0 <= at and at + size <= len(self.data), 'read outside the image')
        return bytes(self.data[at:at + size])


def layouts(ptr):
    ty = K.layouts(ptr)
    W, V_ = C.c_uint32, ty['P']
    Z = C.c_uint64 if ptr == 8 else W
    ty['AttackSet'] = type('AttackSet', (C.Structure,), {'_fields_': [('data', V_), ('size', Z), ('words', W * 10)]})
    ty['Pack'] = type('Pack', (C.Structure,), {'_fields_': [
        ('moves', V_), ('move_count', W), ('registry', V_), ('triggers', V_), ('trigger_count', W), ('actions', V_),
        ('action_count', W), ('clips', V_), ('clip_count', W), ('attacks', V_), ('attack_count', W), ('delays', V_),
        ('loadout', V_), ('stance', W), ('working_frames', W), ('curve_samples', W), ('list_capacity', W), ('max_nodes', W),
        ('loadout_count', W), ('reserved', W)]})
    if ptr == 4:
        require((C.sizeof(ty['Pack']), C.sizeof(ty['AttackSet'])) == (80, 48), 'pack ARM32 layouts')
    return ty


def child_names(o, action):
    """(Name, what the child carries) of a CreatePlayer: the CopyParentType of its item, else the Name of its weapon or only item."""
    items = [dict(name=o.text(p + 0x4c), type=o.text(p + 0x70), copied=o.text(p + 0x23c)) for p in o.words(action + 0x1c)]
    require(items, 'a CreatePlayer without items')
    carried = next((i for i in items if i['type'] != b'Skeleton'), items[-1])
    return o.text(action + 0x28), carried['copied'] or carried['name']


ROTATION_NODE = 'Ranged-Node2_1'          # SF2_FIGHT_ROTATION_NODE


def rotation(world, k, d):
    """The byte Sf2FightMove.rotation: Move +0x144, read by 0x4a44f5a0, the degrees of <Rotation>. The engine knows whole degrees around one node."""
    degrees, = struct.unpack('<f', world.o.uc.mem_read(d['arm'] + 0x144, 4))
    if degrees:
        places = [p.attrib for p in world.document[k].findall('Rotation/*')]
        require(degrees == int(degrees) and -128 <= degrees <= 127, f'{d["name"]}: an angle of {degrees}')
        require(places == [{'Player': 'Me', 'Object': 'Nodes', 'Part': ROTATION_NODE}], f'{d["name"]}: turns around {places}')
    return int(degrees) & 0xff


def child_links(world, owners):
    """Room for the scenes of children at a point, for one side: two throws (SF2_FIGHT_CHILD_SLOTS) of everything one fighter can make. That is
    what he throws, as many at once as a Move makes, his magic and one thing of a perk (a time bomb, the earthquake)."""
    most, kinds = 1, set()
    for d in owners:
        made = [child_names(world.o, world.actions[a]['address'])[1] for a in d['action_ids'] if d['locks'] and world.actions[a]['method'] == CREATE_PLAYER]
        kinds.update(made)
        most = max([most, *map(made.count, made)])
    return max(4, 2 * (most + min(2, len(kinds) - 1)))


class Writer:
    """One build of the image at one base address."""

    def __init__(self, world, chosen, loadouts, ptr, base, ty, unarmed=0):
        self.world, self.ty, self.m = world, ty, Image(ptr, base)
        m, self.move_ids, self.trigger_ids = self.m, *chosen
        m.ty = ty
        place = {k: n for n, k in enumerate(self.move_ids)}
        moves = [world.full_move(k) for k in self.move_ids]
        moves = [dict(d, nodes=(-1,) * 4, excludes=[place[world.index_of[p]] for p in d['others'] if world.index_of[p] in place])
                 for d in moves]
        triggers = [world.triggers[k] for k in self.trigger_ids]
        for module in (P, A.P):
            module.CHILD_LINKS = child_links(world, moves + triggers)
        root = m.alloc(C.sizeof(ty['Pack']))
        self.put_actions(moves + triggers)
        clips, attacks = self.put_files(moves)

        st = dict(m=m, ty=ty)
        array, _, _ = P.write_portable_moves(st, moves)
        self.array, size = array, C.sizeof(ty['ProdMove'])
        updates = [m.alloc(C.sizeof(ty['UMove'])) for _ in moves]
        for n in range(len(moves)):
            row = self.get('ProdMove', array + n * size)
            row.select = updates[n]
            self.put(array + n * size, row)
        pointers, _ = A.write_triggers(st, triggers)
        pointers = [alloc(m, bytes(ty['UTrigger'](self.get('Trigger', p), self.links(d), len(d['action_ids']))))
                    for p, d in zip(pointers, triggers)]
        self.registry = R.Registry(m, ty, moves, triggers, array, pointers)
        table = b''.join(self.move(n, d, updates, size) for n, d in enumerate(moves))
        self.updates, self.trigger_pointers = updates, pointers

        names = [d['name'] for d in moves]
        self.root = ty['Pack'](
            moves=alloc(m, table), move_count=len(moves), registry=self.registry.all_moves, triggers=self.registry.all_triggers,
            trigger_count=len(triggers), actions=self.actions, action_count=len(self.action_ids), clips=clips[0],
            clip_count=clips[1], attacks=attacks[0], attack_count=attacks[1], delays=self.delays(), stance=names.index(b'StanceIdle') + 1,
            loadout=self.contexts(loadouts), loadout_count=len(loadouts) if len(loadouts) > 1 else 0, reserved=unarmed)
        self.put(root, self.root)
        self.root_offset = root - base
        for at, data in self.tail:                  # animation bytes last, behind the structures
            address = alloc(m, data)
            m.write(at, address.to_bytes(ptr, 'little'))
        m.alloc(4)

    def get(self, name, address):
        return self.ty[name].from_buffer_copy(self.m.read(address, C.sizeof(self.ty[name])))

    def put(self, address, value):
        self.m.write(address, bytes(value))

    def text(self, value):
        return F.text(self.m, self.ty['Text'], value) if value else self.ty['Text'](0, 0)

    def pointers(self, values):
        return alloc(self.m, b''.join(v.to_bytes(self.m.ptr, 'little') for v in values)) if values else 0

    def contexts(self, loadouts):
        """One context, as before, or several side by side."""
        places = [self.registry.context(*l) for l in loadouts]
        if len(places) == 1:
            return places[0]
        return alloc(self.m, b''.join(self.m.read(at, C.sizeof(self.ty['LockCtx'])) for at in places))

    # -------------------------------------------------------- shared parts
    def put_actions(self, owners):
        """Every Action once, in the order of its owners; id = place in the pack."""
        world, ty = self.world, self.ty
        self.action_ids = list(dict.fromkeys(a for d in owners for a in d['action_ids']))
        self.action_place = {a: n for n, a in enumerate(self.action_ids)}
        size = C.sizeof(ty['SoundAction'])
        self.actions = self.m.alloc(size * len(self.action_ids))
        # What a fighter makes (Sf2FightChildSpec.item) or spends (MagicBullet AddBullets). A Trigger without Locks is in every file and is never played: it stays as it was.
        makers = {a for d in owners if d['locks'] for a in d['action_ids'] if world.actions[a]['method'] == CREATE_PLAYER}
        spenders = {a for d in owners if d['locks'] for a in d['action_ids'] if world.actions[a]['method'] == ADD_BULLETS}
        for n, (k, a) in enumerate((a, world.actions[a]) for a in self.action_ids):
            row = ty['SoundAction'](a['player'], a['kind'], a['value'], a['method'], n, 0)
            if 'sound' in a:
                s = a['sound']
                row.voice, row.any_voice, row.looped, row.volume = self.text(s['voice']), s['any_voice'], s['looped'], s['volume']
                row.names = alloc(self.m, b''.join(bytes(self.text(name)) for name in s['names'])) if s['names'] else 0
                row.name_count = len(s['names'])
            elif k in makers:
                row.names = alloc(self.m, b''.join(bytes(self.text(t)) for t in child_names(world.o, a['address'])))
                row.name_count = 2
            elif k in spenders and world.o.read32(a['address'] + 0x1c) == 0:
                row.looped = 1
                row.name_count = world.o.read32(a['address'] + 0x20)
            self.put(self.actions + n * size, row)

    def links(self, d):
        size = C.sizeof(self.ty['SoundAction'])
        return self.pointers([self.actions + self.action_place[a] * size for a in d['action_ids']])

    def put_files(self, moves):
        """Tables of animations (one per file content) and of Attack sets."""
        ty, m, self.tail = self.ty, self.m, []
        files = list(dict.fromkeys(d['animation'] for d in moves))
        size = C.sizeof(ty['Anim'])
        base = m.alloc(size * len(files))
        self.clip_of = {data: base + n * size for n, data in enumerate(files)}
        for data, at in self.clip_of.items():
            self.put(at, ty['Anim'](0, len(data), 0, 0))
            self.tail.append((at, data))
        sets = [(n, compile_attacks(d['attacks'])) for n, d in enumerate(moves) if d['attacks']]
        size = C.sizeof(ty['AttackSet'])
        attacks = m.alloc(size * len(sets))
        self.attacks_of = {n: attacks + k * size for k, (n, _) in enumerate(sets)}
        for n, image in sets:
            self.put(self.attacks_of[n], ty['AttackSet'](alloc(m, image), len(image)))
        return (base, len(files)), (attacks, len(sets))

    def delays(self):
        ty = self.ty
        intervals, rows = self.world.delays
        raw = b''.join(bytes(ty['FightDelay'](self.text(name), low, high)) for name, low, high in rows)
        return alloc(self.m, bytes(ty['FightDelays'](alloc(self.m, b''.join(bytes(self.text(t)) for t in intervals)),
                                                     len(intervals), alloc(self.m, raw), len(rows))))

    # -------------------------------------------------------- one Move
    def move(self, n, d, updates, size):
        m, ty = self.m, self.ty
        producer = self.get('ProdMove', self.array + n * size)
        fields = ty['AMove'](self.clip_of[d['animation']], alloc(m, struct.pack('<14I', *d['align'])), n + 1, 0, *d['play'], NONE)
        fields.velocity[:], fields.acceleration[:] = d['vectors'][:3], d['vectors'][3:]
        tactics = self.get('PMove', self.registry.moves[n])
        u = ty['UMove']()
        u.select.play = alloc(m, bytes(ty['PlayMove'](alloc(m, bytes(fields)), d['byte_9c'])))
        u.select.transitions, u.select.transition_count = T.put_transitions(m, d['records']), len(d['records'])
        u.select.ref, u.select.priority = d['arm'] + 0xa8, d['priority']
        u.select.word_5c, u.select.physical = d['word_5c'], d['physical']
        u.inner.exclusions = ty['Excl'](self.pointers([updates[j] for j in d['excludes']]), len(d['excludes']))
        u.inner.conditions, u.inner.condition_count = producer.conditions, producer.condition_count
        u.inner.tactics, u.inner.tactic_count = tactics.tactics, tactics.tactic_count
        u.actions, u.action_count = self.links(d), len(d['action_ids'])
        self.put(updates[n], u)
        rows = d['interval_rows']
        base = b''.join(struct.pack('<3I', a['player'], a['kind'], a['value']) for a in d['action_rows'])
        pose = alloc(m, bytes(ty['PoseMove'](
            d['play'][0], d['play'][1], alloc(m, b''.join(struct.pack('<2i2I', *r[:4]) for r in rows)) if rows else 0, len(rows),
            self.attacks_of.get(n, 0), alloc(m, struct.pack(f'<{len(rows)}I', *d['attack_index'])) if d['attacks'] else 0,
            alloc(m, base) if base else 0, len(d['action_rows']))))
        live = alloc(m, b''.join(bytes(ty['Live'](self.text(r[4]), r[2])) for r in rows)) if rows else 0
        return bytes(ty['FightMove'](updates[n], pose, live, self.registry.nodes[n], F.names(m, ty, d['names']),
                                     self.text(d['mirror_node']), self.text(d['shift_node']), d['round_stage'], d['byte_9b'],
                                     int(d['mirror_node'] is None), (C.c_uint8 * 2)(rotation(self.world, self.move_ids[n], d), 0)))


class Pack:
    """bytes of the file; writer keeps the addresses (minus BASES[0] = offsets). more: further loadouts
    of the same file, for fighters that differ; it holds the Moves of all of them. unarmed: loadout n is loadout
    n + unarmed after the loss of its weapon (Sf2FightPack.unarmed), 0 without such loadouts."""

    def __init__(self, world, loadout=FISTS, ptr=4, more=(), unarmed=0):
        ty = layouts(ptr)
        self.loadouts = (loadout, *more)
        self.chosen = tuple(sorted(set().union(*rows)) for rows in zip(*(select(world, l) for l in self.loadouts)))
        self.writer, other = (Writer(world, self.chosen, self.loadouts, ptr, base, ty, unarmed) for base in BASES)
        self.ptr = ptr
        self.data = self.link(bytes(self.writer.m.data), bytes(other.m.data), ty)

    def link(self, one, two, ty):
        require(len(one) == len(two), 'the builds differ in size')
        ptr, size = self.ptr, len(one) + -len(one) % 8
        one, two = one.ljust(size, b'\0'), two.ljust(size, b'\0')
        code = f'<{size // ptr}{"Q" if ptr == 8 else "I"}'
        out, table = [], []
        for n, (a, b) in enumerate(zip(struct.unpack(code, one), struct.unpack(code, two))):
            if a != b:
                require(b - a == BASES[1] - BASES[0] and HEADER <= a - BASES[0] < size, f'word {n * ptr:#x}: {a:#x} {b:#x}')
                table.append(n * ptr)
                a -= BASES[0]
            out.append(a)
        self.relocations = len(table)
        body = struct.pack(code, *out)[HEADER:] + struct.pack(f'<{len(table)}I', *table)
        kinds = ('Pack', 'FightMove', 'UMove', 'SoundAction', 'PMove', 'Pair', 'Condition', 'ProdMove')
        ty['Condition'] = C.c_char * self.condition_size()
        return struct.pack('<16I', MAGIC, VERSION, ptr, HEADER + len(body), size, len(table), self.writer.root_offset,
                           zlib.crc32(body), *[C.sizeof(ty[k]) for k in kinds]) + body

    def condition_size(self):
        """The shared writer has no ctypes record: measure one Condition."""
        m = Image(self.ptr, 0)
        m.ty = self.writer.ty
        at = T.put_condition(m, dict(address=1, children=[], name=b'', has_name=0, kind=0, player=0, type=0, negate=0,
                                     no_animation=0, physics=0))
        return len(m.data) - at

    def manifest(self, world):
        moves = [world.moves[k] for k in self.chosen[0]]
        return dict(
            bytes=len(self.data), sha256=sha256(self.data), pointer_size=self.ptr, relocations=self.relocations,
            source={'path': SOURCE.relative_to(ROOT).as_posix(), 'sha256': sha256(SOURCE.read_bytes())},
            loader='original 0x4a44a248, selection 0x4a49ac08 / 0x4a44acec',
            moves=[d['name'].decode() for d in moves],
            triggers=[world.triggers[k]['name'].decode() for k in self.chosen[1]],
            animation_files=len(self.writer.clip_of), animation_bytes=sum(map(len, self.writer.clip_of)),
            attack_sets=len(self.writer.attacks_of), actions=len(self.writer.action_ids))


def directions(world, pack):
    """SFDR: how every Move of the pack turns (MoveInfo +0xc0 and +0x164). The
    points +0xc4/+0x114 are the first two of each Move in the pack itself."""
    o, kinds = world.o, bytearray()
    for k in pack.chosen[0]:
        d = world.full_move(k)
        info = d['info']
        require([p['address'] for p in d['extra'][:2]] == [info + 0xc4, info + 0x114], f'{d["name"]}: direction points')
        mode = o.read32(info + 0x164)
        kinds.append(1 + min(mode, 2) if o.uc.mem_read(info + 0xc0, 1)[0] else 0)
    return struct.pack('<4I', DIRECTIONS_MAGIC, 1, len(kinds), struct.unpack_from('<I', pack.data, 28)[0]) + kinds


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output', type=Path)
    args = ap.parse_args()
    world = load_world()
    world.delays = world.o.load_settings()
    pack = Pack(world)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(pack.data)
    info = pack.manifest(world)
    args.output.with_suffix('.json').write_text(json.dumps(info, indent=2) + '\n')
    print(f'{args.output}: {len(info["moves"])} Moves, {len(info["triggers"])} Triggers, {info["bytes"]} bytes, '
          f'{info["relocations"]} pointers')


if __name__ == '__main__':
    main()
