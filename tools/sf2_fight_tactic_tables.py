#!/usr/bin/env python3
"""SFTT: what a Tactic of Type Tabular (Standard) reads, for the Moves of one SFMV pack, as a file for the 3DS.

Nothing is parsed here a second time. The tables are the objects the original loaders 0x4a431524 / 0x4a4317e4 leave in
memory (sf2_fight_tactic_table_oracle.py); lengths of a Move are the answers of the original 0x4a46b948, 0x4a46b964,
0x4a46bffc and 0x4a46b3c8; groups of Moves are the lists of 0x4a44a834. Numbers of Moves are those of the pack, from 1.

Left out, because it cannot change a decision of a fighter with this pack: tables of Moves outside of the pack, and
rows of such Moves in the attack and dodge tables (a Move the fighter does not own is refused by 0x4a444f44). In the
movement tables every row stays, a foreign Move as number 0: 0x4a4463b0 counts them. Moves outside of the pack whose
damage memory the numbers read (RangedMissile, MagicPlayer...) get the numbers behind the pack: their records exist in
the original and decide when its list grows.

A fighter reads the tables of the weapon it holds (attacks and movements; the dodges of a Move are one table for all). The
file keeps them for every weapon of the pair and for the Fists of a fighter that has lost his.

In a pack with missiles their Moves are marked, and one more list holds the dodges 0x4a447ac0 chooses from.

Refused: the lists +0x48 / +0x54 of a number, a group of
dodges outside of the pack.
Reader: engine/src/fight_tactic_table.c.
"""
import struct
import zlib

from sf2_fight_tactic_table_oracle import GROUP_LISTS, KINDS, LISTS, STEP

MAGIC, VERSION, HEADER = 0x54544653, 1, 128
VALUE_AT = dict(counter=0x18, dodge=0x78, block=0xd8, safe=0x138, table=0x198, cautious=0x210, missile=0x270, magic=0x2d0, answer_min=0x570,
                answer_max=0x5d0)
ROW_VECTORS = dict(quick=0x1f8, evade=0x204, wait=0x63c)
FACTOR = 0x6c
NO_DECISION, SAFE_DODGE, RANDOMIZING, WAITS, UNEXPECTED, MISSILE, MAGIC_MOVE, WAITS_MISSILE = 1, 2, 4, 8, 16, 32, 64, 128
SECTIONS = ('moves', 'spans', 'shifts', 'sets', 'parts', 'frames', 'rows', 'pairs', 'values', 'factors', 'lists', 'ranges', 'texts')


def require(ok, what):
    if not ok:
        raise RuntimeError(what)


def signed(value):
    return value - (1 << 32) if value >> 31 else value


class Tables:
    def __init__(self, o, arms, tactic, weapons=(b'Fists',), loadouts=(), bare_from=0):
        """arms: guest addresses of the Moves of the pack in its order. weapons: every SubType whose tables a fighter may
        read, loadouts: the number of the weapon of each loadout of the pack. bare_from instead of loadouts, for a pack of many:
        from that number on a loadout has the second weapon."""
        self.bare_from = bare_from
        require(not bare_from or len(weapons) <= 2, 'two weapons at most')
        self.o, self.arms, self.weapons, self.loadouts = o, arms, weapons, loadouts
        require(0 < len(weapons) <= 16 and len(loadouts) <= 8, 'weapons of the tables')
        self.number = {arm: n + 1 for n, arm in enumerate(arms)}
        self.foreign, self.out = [], {k: bytearray() for k in SECTIONS}
        self.pairs_at, self.text_at = {}, {}
        self.labels, self.at = [], o.tactics[tactic]
        self.answers = self.asked = None        # sets of Moves (addresses): what the fighters play, what their enemies play; None for all
        self.given = None                       # {(Move, kind, weapon): number of the set} read from several loads before build()
        self.step = o.read32(STEP)
        self.tactic = tactic

    # ------------------------------------------------------------ small parts
    def text(self, address):
        return self.o.text(address)

    def name(self, arm):
        return self.text(arm + 0x7c)

    def is_called(self, arm, name):
        return name in self.o.texts(arm + 0xa8)

    def key(self, arm):
        """Number of a Move; behind the pack for a foreign one."""
        if arm in self.number:
            return self.number[arm]
        self.foreign.append(arm)
        self.number[arm] = len(self.arms) + len(self.foreign)
        return self.number[arm]

    def own(self, arm):
        n = self.number.get(arm, 0)
        return n if n <= len(self.arms) else 0

    def label(self, name):
        if name not in self.labels:
            self.labels.append(name)
        return self.labels.index(name)

    def count(self, section, size):
        require(len(self.out[section]) % size == 0, section)
        return len(self.out[section]) // size

    def listed(self, numbers):
        first = self.count('lists', 2)
        self.out['lists'] += struct.pack(f'<{len(numbers)}H', *numbers)
        return first, len(numbers)

    def value(self, address):
        """60 bytes of the number and its AnimationFactors."""
        o = self.o
        words, lists = o.value(address)
        require(not lists[1] and not lists[2], 'the lists +0x48 / +0x54 of a number')
        first, rows = self.count('factors', 16), o.read32(address + 0x3c)
        require(lists[0] % FACTOR == 0, 'AnimationFactors')
        for at in range(rows, rows + lists[0], FACTOR):
            moves = self.listed([self.key(m) for m in o.group(self.text(at))])
            counter, hit, damage = (o.read32(at + 0xc + k) for k in (4, 8, 0x20))
            self.out['factors'] += struct.pack('<3I2H', counter, hit, damage, *moves)
        self.out['values'] += struct.pack('<15I2H', *words, first, lists[0] // FACTOR)

    def vector(self, offset):
        begin, end = self.o.read32(self.at + offset), self.o.read32(self.at + offset + 4)
        return list(range(begin, end, FACTOR))

    def group_moves(self, kind):
        return {m for g in self.o.words(GROUP_LISTS[kind]) for m in self.o.words(g + 0xc)}

    # ------------------------------------------------------------ tables
    def table_of(self, arm, kind, weapon):
        """Number + 1 of the set of the table a fighter with this weapon (brain +0x30) uses, 0 for none."""
        if self.asked is not None and arm not in self.asked:
            return 0
        if self.given is not None:
            return self.given.get((arm, kind, weapon), 0)
        groups = self.groups_of(arm, kind, weapon)
        return self.write_set(groups[0], kind) if groups else 0

    def groups_of(self, arm, kind, weapon):
        """[the group of the table the original reads], [] for none."""
        o, vector = self.o, arm + 0x10 + 12 * KINDS[kind]
        rows = [(o.read32(p), self.text(p + 4)) for p in range(o.read32(vector), o.read32(vector + 4), 16)]
        if kind == 'dodge':
            # 4a446d88: the only one, with one group; "null dodge table" otherwise.
            rows = rows if len(rows) == 1 else []
            groups = [p for t, _ in rows for p in range(o.read32(t + 4), o.read32(t + 8), 0x18)]
            groups = groups if len(groups) == 1 else []
        else:
            first = next((t for t, name in rows if name == weapon), None)
            groups = [] if first is None else [p for p in range(o.read32(first + 4), o.read32(first + 8), 0x18) if self.text(p) == weapon][:1]
        return groups

    def write_set(self, group, kind):
        o = self.o
        parts = list(range(o.read32(group + 0x10), o.read32(group + 0x14), 0x1c))
        self.out['sets'] += struct.pack('<2H', self.count('parts', 12), len(parts))
        mine = self.count('sets', 4)
        for p in parts:
            frames = list(range(o.read32(p + 4), o.read32(p + 8), 12))
            first = self.count('frames', 4)
            self.out['parts'] += struct.pack('<2HhH', self.label(self.text(p + 0xc)), len(frames), signed(o.read32(p + 0x18) << 16 & 0xffffffff) >> 16, 0) + \
                struct.pack('<I', first)
            for f in frames:
                self.out['frames'] += struct.pack('<I', self.count('rows', 8))
                for r in range(o.read32(f + 4), o.read32(f + 8), 0x1c):
                    self.row(r, kind)
            self.out['frames'] += struct.pack('<I', self.count('rows', 8))
        return mine

    def content(self, group):
        """Everything a group of a table says: equal ones are the same table read from two files or in two loads."""
        o, out = self.o, []
        for p in range(o.read32(group + 0x10), o.read32(group + 0x14), 0x1c):
            out += [self.text(p + 0xc), o.read32(p + 0x18) & 0xffff]
            for f in range(o.read32(p + 4), o.read32(p + 8), 12):
                begin, end = o.read32(f + 4), o.read32(f + 8)
                rows = struct.unpack(f'<{(end - begin) // 4}I', o.uc.mem_read(begin, end - begin)) if end > begin else ()
                out.append(len(rows))
                for r in range(0, len(rows), 7):
                    out.append(rows[r])
                    out += [bytes(o.uc.mem_read(a, b - a)) if b > a else b'' for a, b in ((rows[r + 2], rows[r + 3]), (rows[r + 5], rows[r + 6]))]
        return hash(tuple(out))

    def row(self, r, kind):
        o = self.o
        move = self.own(o.read32(r)) if self.answers is None or o.read32(r) in self.answers else 0
        if not move and kind != 'movement':
            return
        begin, end, values, stop = (o.read32(r + k) for k in (8, 0xc, 0x14, 0x18))
        n = (end - begin) // 4
        require(n >= 1 and (stop - values) // 4 == n - 1, 'a row of a table')
        distances = struct.unpack(f'<{n}f', o.uc.mem_read(begin, 4 * n))
        numbers = struct.unpack(f'<{n - 1}i', o.uc.mem_read(values, 4 * (n - 1))) if n > 1 else ()
        tens = [int(d) // 10 for d in distances]
        require(all(float(10 * t) == d for t, d in zip(tens, distances)), 'a distance that is no multiple of 10')
        raw = b''.join(struct.pack('<2h', t, v) for t, v in zip(tens, (*numbers, 0)))
        if raw not in self.pairs_at:
            self.pairs_at[raw] = self.count('pairs', 4)
            self.out['pairs'] += raw
        self.out['rows'] += struct.pack('<2HI', move, n, self.pairs_at[raw])

    # ------------------------------------------------------------ Moves
    def length(self, function, arm, *args):
        value = signed(self.o.call(function, arm, *args))
        require(-32768 <= value < 32768, 'a length')
        return value

    def shift(self, arm):
        """Places of the labels along X by frame (+0x34): (first float, frames), and NPivot at 0x4a4430b4's frame."""
        o = self.o
        frames = list(range(o.read32(arm + 0x34), o.read32(arm + 0x38), 12))
        names = [o.call(0x4a1f5ba0, p) for p in range(o.read32(arm + 0x40), o.read32(arm + 0x44), 4)]
        names = [bytes(o.uc.mem_read(p, 64)).split(b'\0')[0] for p in names]
        column = lambda name, at: o.read32(o.read32(at + 4) + 4 * names.index(name)) if name in names else 0
        frame = max(0, self.length(0x4a46bffc, arm, 1))
        pivot = column(b'NPivot', frames[frame]) if frame < len(frames) else 0
        first = self.count('shifts', 4)
        for at in frames:
            self.out['shifts'] += struct.pack(f'<{len(self.labels)}I', *[column(n, at) for n in self.labels])
        return first, len(frames), pivot

    def moves(self):
        o = self.o
        fixed = {k: o.texts(a) for k, a in LISTS.items()}
        randomizing = {m for g in o.words(GROUP_LISTS['randomizing']) for m in o.words(g + 0xc)}
        flying = {k: self.group_moves(k) for k in ('missiles', 'magic')}
        waits = [self.text(p) for p in self.vector(ROW_VECTORS['wait'])]
        rows, sets = [], []
        for arm in self.arms:
            sets.append([self.table_of(arm, k, self.weapons[0]) for k in KINDS])
        # The dodges do not ask for the weapon (0x4a446d88).
        dodge = list(KINDS).index('dodge')
        self.weapon_sets = b''.join(struct.pack('<3H', *[row[n] if n == dodge else self.table_of(arm, k, weapon) for n, k in enumerate(KINDS)])
                                    for weapon in self.weapons[1:] for arm, row in zip(self.arms, sets))
        for arm, tables in zip(self.arms, sets):
            info = o.read32(arm + 0x94)
            names = o.texts(arm + 0xa8)
            spans = [(signed(o.read32(p + 4)), signed(o.read32(p + 8))) for p in o.words(info + 0x28) if self.text(p + 0xc) == b'Uninterrupt']
            first = self.count('spans', 4)
            self.out['spans'] += b''.join(struct.pack('<2h', *s) for s in spans)
            flags = NO_DECISION * any(n in names for n in fixed['no_decision_moves']) | SAFE_DODGE * any(n in names for n in fixed['safe_dodges']) | \
                RANDOMIZING * (arm in randomizing) | WAITS * any(n in names for n in fixed['waits']) | \
                UNEXPECTED * any(n in names for n in fixed['unexpected'])
            if self.missiles:
                flags |= MISSILE * (arm in flying['missiles']) | MAGIC_MOVE * (arm in flying['magic']) | WAITS_MISSILE * any(n in names for n in fixed['missile_waits'])
            mine = self.text(info + 0x88)
            shift, frames, pivot = self.shift(arm)
            wait = next((n + 1 for n, name in enumerate(waits) if not name or name in names), 0)
            half = struct.unpack('<H', o.uc.mem_read(arm + 0x64, 2))[0]
            rows.append(struct.pack(
                '<6h2HhH4BI2HI4H', self.length(0x4a46b948, arm), self.length(0x4a46b964, arm), self.length(0x4a46bffc, arm, 1),
                self.length(0x4a46bffc, arm, 0), self.length(0x4a46b3c8, arm, 1), self.length(0x4a46b3c8, arm, 0), first, len(spans),
                signed(o.read32(arm + 0x74)), half, self.labels.index(mine) + 1 if mine in self.labels else 0, flags, wait, 0, shift, frames, 0, pivot,
                *tables, 0))
        self.out['moves'] += b''.join(rows)
        self.wait_of_none = next((n + 1 for n, name in enumerate(waits) if not name), 0)

    def keys(self):
        """The words +0x24..+0x38 of the KeyInfo that 0x4a495218 copies into the controller."""
        o, seen = self.o, set()
        for arm in self.arms:
            keys = o.call(0x4a46ba58, arm)
            if keys:
                seen.add(bytes(o.uc.mem_read(keys + 0x38, 24)))
        require(len(seen) == 1, f'{len(seen)} kinds of KeyInfo')
        return seen.pop()

    # ------------------------------------------------------------ the file
    def build(self, pack_checksum):
        o = self.o
        require(o.read32(self.at + 0x14) == 2, f'{self.tactic} is not Tabular')
        for at in VALUE_AT.values():
            self.value(self.at + at)
        rows = {k: self.vector(v) for k, v in ROW_VECTORS.items()}
        for k in ('wait', 'quick', 'evade'):
            for at in rows[k]:
                self.value(at + 0xc)
        # Weights with AnimationFactors that a Move of the pack can take (RangedPlayer): behind all the others, found by their 60 bytes.
        for at in range(o.read32(self.at + 0x630), o.read32(self.at + 0x634), FACTOR):
            if any(o.value(at + 0xc)[1]) and any(self.is_called(m, self.text(at)) for m in self.arms):
                self.value(at + 0xc)
        groups = [[m for m in o.group(self.text(at))] for k in ('quick', 'evade') for at in rows[k]]
        for k in ('cautious', 'emergency', 'evade_throw'):
            groups.append([m for g in o.words(GROUP_LISTS[k]) for m in o.words(g + 0xc)])
        dodges = []
        for name in o.texts(LISTS['dodges']):               # 0x4a44a8b8 -> 0x4a44a690: each Move once
            dodges += [m for m in o.group(name) if m not in dodges]
        require(all(self.own(m) for m in dodges), 'a dodge outside of the pack')
        self.missiles = any(m in self.arms for k in ('missiles', 'magic') for m in self.group_moves(k))
        away = list(dict.fromkeys(m for name in o.texts(LISTS['missile_dodges']) for m in o.group(name))) if self.missiles else []
        for g in (*groups, dodges, *([away] if self.missiles else ())):
            self.out['ranges'] += struct.pack('<2H', *self.listed([self.own(m) for m in g if self.own(m)]))
        self.moves()
        require(len(self.labels) <= 4, 'labels')
        for name in (*self.labels, *[b''] * (4 - len(self.labels)), *o.texts(LISTS['no_decision_intervals'])):
            require(len(name) < 32, 'a text')
            self.out['texts'] += name.ljust(32, b'\0')
        opaque = self.keys()
        offsets, body = [], b''
        for s in SECTIONS:
            body += bytes(-len(body) % 4)
            offsets.append(HEADER + len(body))
            body += bytes(self.out[s])
        body += bytes(-len(body) % 4)
        more = (0, 0, 0)
        if len(self.weapons) > 1:
            more = len(self.weapons), HEADER + len(body), 0x80000000 | self.bare_from if self.bare_from else sum(n << 4 * k for k, n in enumerate(self.loadouts))
            body += self.weapon_sets + bytes(-len(self.weapon_sets) % 4)
        counts = (len(self.arms), len(self.foreign), self.step, len(self.labels), len(rows['quick']), len(rows['evade']), len(rows['wait']),
                  self.wait_of_none, len(o.texts(LISTS['no_decision_intervals'])))
        header = struct.pack('<5I', MAGIC, VERSION, HEADER + len(body), zlib.crc32(body), pack_checksum) + struct.pack('<9H', *counts) + \
            struct.pack('<H', 10) + struct.pack(f'<{len(offsets)}I', *offsets) + opaque + struct.pack('<3I', *more)
        require(len(header) == HEADER, f'header {len(header)}')
        self.sizes = {k: len(v) for k, v in self.out.items()}
        return header.ljust(HEADER, b'\0') + body


def compile_tables(world, pack, tactic, weapons=(b'Fists',), loadouts=(), bare_from=0):
    """(file, builder) for the fighters of a SFMV pack."""
    builder = Tables(world.o, [world.moves[k]['arm'] for k in pack.chosen[0]], tactic, weapons, loadouts, bare_from)
    return builder.build(struct.unpack_from('<I', pack.data, 28)[0]), builder
