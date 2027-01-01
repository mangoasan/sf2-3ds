"""Genuine ARM oracle for a fighter whose Tactic is of Type Tabular (Standard).

On top of OriginalFightPerks, unchanged and whole:
  0x4a431524  tacticSettings.xml (0x4a440fe4, 0x4a42fbec) and ComputerSettings.xml, after the Moves of 0x4a44a248,
              so that the lists of Animations hold the real groups of Moves 0x4a902ffc
  0x4a4317e4  the tables assets/tactics/*.atf of the weapons of both fighters: paths 0x4a43f750 / 0x4a43efb0,
              readers 0x4a43fcf0 / 0x4a440238, the original inflate 0x4a1b1bc8, the parser 0x4a43ec68 and the
              links of the tables to the Moves 0x4a43c960
  0x4a449898  the decision of a Tabular Tactic inside 0x4a4954dc of every Fight update, from entry to return

The loaders run on a machine of their own without trace hooks; its allocations (the arena of the corpus) and the two
blocks of globals they fill are copied, every pointer keeps its address.

Adapters: fopen, fread, ferror and fclose of the C library read the files of the game; the path 0x4a1fc730 answers
its argument; the copy of the settings that 0x4a1e582c writes to the disk is dropped; the log 0x4a1d54f4 returns.
Fixture: the name of the weapon in the brain +0x30, which 0x4a441894 copies from the weapon of the ModelInfo.
"""
import struct
import xml.etree.ElementTree as ET
from collections import Counter

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3

from sf2_fight_cycle_oracle import CYCLE, CYCLE_SIZE
from sf2_fight_perks_oracle import OriginalFightPerks
from sf2_move_registration_oracle import ALL_MOVES, ALL_TRIGGERS, CORPUS, CORPUS_SIZE, OriginalMoveCorpus, c_string
from sf2_recovery import INPUT

TACTIC_GLOBALS = (0x4a902af4, 0x4a902c74)   # tables by kind, Tactics, every list of both files, the frame step
GROUPS = (0x4a902ff0, 0x4a903020)           # every Move, every name with its Moves, every Trigger
TABLES_ENABLED = 0x4a8efa64                 # -> byte: <Tactics Value> of internalSettings.xml
SETTINGS = INPUT / 'unpacked/files/assets/internalSettings.xml'
EXTRA = 0x3000000                           # behind the arena of the corpus
MORE_CYCLE = 0x2000000                      # behind the arena of the frames
FILES = {0x4a7a7450: 'open', 0x4a7a7824: 'read', 0x4a7a6b34: 'error', 0x4a7a69e4: 'close'}
XML = 0x4a1e5d10
SCRATCH = 0x10006000
KINDS = {'attack': 0, 'movement': 1, 'dodge': 2}
LISTS = dict(no_decision_intervals=0x4a902b28, no_decision_moves=0x4a902b34, unexpected=0x4a902b40, dodges=0x4a902b4c, waits=0x4a902b58, strict=0x4a902b7c,
             extended=0x4a902b88, safe_dodges=0x4a902bb8, unsafe_evades=0x4a902bd0,
             missile_dodges=0x4a902b64, missile_waits=0x4a902b70)
GROUP_LISTS = dict(emergency=0x4a902bc4, cautious=0x4a902be8, evade_throw=0x4a902bf4, randomizing=0x4a902c00, missiles=0x4a902c0c, magic=0x4a902c18)
STEP = 0x4a902c50
TABLE_BOUNDARIES = dict(
    settings=0x4a431524, load=0x4a4317e4, one_weapon=0x4a43fcf0, two_weapons=0x4a440238, path_one=0x4a43f750, path_two=0x4a43efb0,
    unpack=0x4a1b1bc8, parse=0x4a43ec68, fill=0x4a43d814, shift_table=0x4a435288, link=0x4a43c960)
DECISION_BOUNDARIES = dict(
    tabular=0x4a495218, decide=0x4a449898, no_decision=0x4a441c88, defense=0x4a4427f4, quick_random=0x4a449680, evade_random=0x4a44978c,
    quick=0x4a4432cc, choose=0x4a4488a4, possible=0x4a444f44, dodge_possible=0x4a445248, attack_table=0x4a445720, safe_attack=0x4a446b58,
    movement_table=0x4a4463b0, dodge_table=0x4a446d18, inside=0x4a4430b4, label_place=0x4a441fe8, filter=0x4a445140, split=0x4a443e40,
    expected_wait=0x4a4358f8, response=0x4a435de0, frame_error=0x4a435d10, random_tactic=0x4a4951a8, factors=0x4a4a0844,
    strict_length=0x4a46b948, extended_length=0x4a46b964, uninterrupt=0x4a46bffc, attack_end=0x4a46b3c8, keys=0x4a48d644, press=0x4a48c910,
    enemy_draws=0x4a442428)
DECISION_RANGES = (
    (0x4a495218, 0x4a4954dc), (0x4a449898, 0x4a449e20), (0x4a441c88, 0x4a441f5c), (0x4a4427f4, 0x4a4428c4), (0x4a449680, 0x4a449890),
    (0x4a4432cc, 0x4a44336c), (0x4a4488a4, 0x4a4492f0), (0x4a444f44, 0x4a445358), (0x4a445358, 0x4a445720), (0x4a445720, 0x4a445fc4),
    (0x4a445fec, 0x4a447a84), (0x4a4430b4, 0x4a4432cc), (0x4a441670, 0x4a4418a0), (0x4a441fe8, 0x4a442184), (0x4a443e40, 0x4a444010),
    (0x4a4358f8, 0x4a435a14), (0x4a4a0844, 0x4a4a0a00), (0x4a46b948, 0x4a46ba58), (0x4a46bffc, 0x4a46c1b4), (0x4a48d644, 0x4a48d800),
)


class TacticLoader(OriginalMoveCorpus):
    """The loaders alone, as OriginalMoveCorpus runs the one of the Moves."""
    def __init__(self):
        self.stream, self.paths, self.logs, self.reading = {}, [], [], False
        super().__init__()
        self.uc.mem_map(CORPUS + CORPUS_SIZE, EXTRA)
        hook = lambda address, body, name: self.uc.hook_add(UC_HOOK_CODE, body, user_data=name, begin=address, end=address)
        self.table_hits = dict.fromkeys(TABLE_BOUNDARIES, 0)
        for name, address in TABLE_BOUNDARIES.items():
            hook(address, self._count_table, name)
        for address, name in FILES.items():
            hook(address, self._c_file, name)
        hook(0x4a1fc730, self._same_path, None)
        hook(0x4a1e582c, lambda uc, a, s, _: self._answer(uc, 1) if self.reading else None, None)
        hook(XML, self._document, None)
        hook(0x4a78c4ac, self._calloc, None)
        hook(0x4a1d54f4, self._log, None)
        # push {r4, lr}; sub sp, #8; [sp] = 0x74, [sp, #4] = 0; blx 0x4a23a0cc; add sp, #8; mov r0, #1; pop {r4, pc}
        self.uc.mem_write(SCRATCH, struct.pack('<12I', 0xe92d4010, 0xe24dd008, 0xe3a04074, 0xe58d4000, 0xe3a04000, 0xe58d4004, 0xe59fc00c,
                                               0xe12fff3c, 0xe28dd008, 0xe3a00001, 0xe8bd8010, 0x4a23a0cc))

    def _count_table(self, uc, address, size, name):
        self.table_hits[name] += 1

    def allocate(self, uc, address, size, context):
        if not self.reading:
            return super().allocate(uc, address, size, context)
        count = self.reg32_read(UC_ARM_REG_R0)
        result, self.arena_end = self.arena_end, (self.arena_end + max(count, 1) + 15) & ~15
        if self.arena_end > CORPUS + CORPUS_SIZE + EXTRA:
            raise RuntimeError('table arena exhausted')
        uc.mem_write(result, b'\xa5' * count)
        self._answer(uc, result)

    def error(self, uc, address, size, context):
        if address == 0x4a1d54f4 and self.reading:
            return                                          # _log answers
        self._strict(uc, address, size, context)

    def _strict(self, uc, address, size, context):
        raise RuntimeError(f'original error {address:#x} from {uc.reg_read(UC_ARM_REG_LR):#x}')

    def _log(self, uc, address, size, _):
        if self.reading:
            text = c_string(uc, uc.reg_read(UC_ARM_REG_R0))
            for register in (UC_ARM_REG_R1, UC_ARM_REG_R2)[:text.count('%s')]:
                text = text.replace('%s', c_string(uc, uc.reg_read(register)), 1)
            self.logs.append(text)
            self._answer(uc, 0)

    def _calloc(self, uc, address, size, context):
        count = uc.reg_read(UC_ARM_REG_R0) * uc.reg_read(UC_ARM_REG_R1)
        uc.reg_write(UC_ARM_REG_R0, count)
        self.allocate(uc, address, size, context)
        uc.mem_write(uc.reg_read(UC_ARM_REG_R0), bytes(count))

    def _same_path(self, uc, address, size, _):
        """(result string, path string) -> a copy made by the original constructor 0x4a004084."""
        if self.reading:
            uc.reg_write(UC_ARM_REG_PC, 0x4a004084)

    def _document(self, uc, address, size, _):
        if not self.reading:
            return
        name = c_string(uc, uc.reg_read(UC_ARM_REG_R1))
        data = (INPUT / 'unpacked/files' / name).read_bytes()
        self.paths.append(name)
        uc.mem_write(self.INPUT_ADDRESS, data + b'\0')
        for register, value in ((UC_ARM_REG_R1, uc.reg_read(UC_ARM_REG_R0)), (UC_ARM_REG_R0, 0x10004000), (UC_ARM_REG_R2, self.INPUT_ADDRESS),
                                (UC_ARM_REG_R3, len(data)), (UC_ARM_REG_PC, SCRATCH)):
            uc.reg_write(register, value)

    def _c_file(self, uc, address, size, what):
        a, b, c, d = (uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
        if what == 'open':
            path = INPUT / c_string(uc, a).lower()          # 0x4a440238 writes the weapons as the settings spell them
            self.paths.append(c_string(uc, a))
            if path.is_file():
                self.stream[len(self.paths)] = [path.read_bytes(), 0]
            self._answer(uc, len(self.paths) if path.is_file() else 0)
        elif what == 'read':
            row = self.stream[d]
            data = row[0][row[1]:row[1] + b * c]
            row[1] += len(data)
            uc.mem_write(a, data)
            self._answer(uc, len(data) // b)
        elif what == 'close':
            del self.stream[a]
            self._answer(uc, 0)
        else:
            self._answer(uc, 0)

    def string_vector(self, at, texts):
        rows = at + 0x40
        data = rows + 12 * len(texts)
        for k, text in enumerate(texts):
            # The loader edits these strings in memory; each needs a heap block of its own only when it grows.
            self.uc.mem_write(data, text + b'\0')
            self.uc.mem_write(rows + 12 * k, struct.pack('<3I', data, data + len(text), data + len(text) + 1))
            data += len(text) + 16
        self.uc.mem_write(at, struct.pack('<3I', rows, rows + 12 * len(texts), rows + 12 * len(texts)))
        return at

    def load_tables(self, weapons, single=()):
        """weapons and single are the two vectors 0x4a4106d8 makes: every weapon once, and those only one fighter has."""
        self.reading = True
        self.uc.mem_write(0x4a8f02a4, bytes(4))
        self.call(0x4a77537c)                           # the C++ locale
        enabled = ET.parse(SETTINGS).getroot().find('.//Tactics').get('Value')
        self.uc.mem_write(self.read32(TABLES_ENABLED), bytes([int(enabled)]))       # 0x4a67ae5c
        begin, end = TACTIC_GLOBALS
        self.uc.mem_write(begin, bytes(end - begin))    # the static objects, empty
        self.call(0x4a00425c, 0x4a902c24)
        self.long_call(0x4a431524)
        # The vector grows by the two default weapons: it must not have to free a fixture.
        self.long_call(0x4a4317e4, self.string_vector(0x10005000, weapons), self.string_vector(0x10005400, single))
        self.reading = False
        if self.stream:
            raise RuntimeError('a table was left open')


class OriginalFightTables(OriginalFightPerks):
    weapons = (b'Fists',)

    def __init__(self):
        self.decision_logs = Counter()
        super().__init__()
        self.uc.mem_map(CORPUS + CORPUS_SIZE, EXTRA)
        self.uc.mem_map(CYCLE + CYCLE_SIZE, MORE_CYCLE)
        hook = lambda address, name: self.uc.hook_add(UC_HOOK_CODE, self._count_decision, user_data=name, begin=address, end=address)
        self.table_hits = dict.fromkeys(DECISION_BOUNDARIES, 0)
        for name, address in DECISION_BOUNDARIES.items():
            hook(address, name)
        self.decision_code, self.decision_logs = self.decision_bytes(), Counter()

    def initialize(self, initial, key, reserve):
        """The C library keeps the freed numbers of strtod and dtoa in a list of its own (0x4a7ba564, the state 0x4a8f4818),
        and the Moves of the corpus keep their DistancePoint caches (0x4a48281c / 0x4a49505c): both outlive a world. So
        nothing a frame allocated is given out again in the next one: the arena goes on where it stopped."""
        used = self.cycle_arena[0]
        super().initialize(initial, key, reserve)
        self.cycle_arena = (max(used, CYCLE), CYCLE + CYCLE_SIZE + MORE_CYCLE)

    def decision_bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in DECISION_RANGES)

    def _count_decision(self, uc, address, size, name):
        self.table_hits[name] += 1

    def load_corpus(self, raw):
        """As OriginalMoveRegistration.load_corpus, with the tables and Tactics behind the Moves in the same arena."""
        loader = TacticLoader()
        loader.load(raw)
        self.moves_bytes = loader.arena_end - CORPUS
        loader.load_tables(self.weapons)
        self.corpus_bytes, self.file_names = loader.arena_end - CORPUS, loader.file_names
        self.table_paths, self.table_logs = loader.paths, loader.logs
        self.uc.mem_write(CORPUS, bytes(loader.uc.mem_read(CORPUS, self.corpus_bytes)))
        for begin, end in (GROUPS, TACTIC_GLOBALS):
            self.uc.mem_write(begin, bytes(loader.uc.mem_read(begin, end - begin)))
        for name, hits in loader.loader_hits.items():
            self.registration_hits[name] += hits
        self.loading_hits = loader.table_hits
        return self.words(ALL_MOVES), self.words(ALL_TRIGGERS)

    def load_tactics(self):
        """Loaded with the corpus, its names resolved to the groups of Moves."""
        self.tactics = {self.text(p + 8).decode(): p for p in self.words(0x4a902b18)}
        return self.tactics

    def group(self, name):
        """The Moves 0x4a44a834 gives for a name."""
        for g in self.words(GROUPS[0] + 0xc):
            if self.text(g) == name:
                return self.words(g + 0xc)
        return []

    # ------------------------------------------------------------ fights
    def error(self, uc, address, size, context):
        """The log of the decision: "enemy no play animation", "null dodge table", "big frame %d" and others go on."""
        if address == 0x4a1d54f4 and any(a <= uc.reg_read(UC_ARM_REG_LR) < b for a, b in DECISION_RANGES):
            self.decision_logs[uc.reg_read(UC_ARM_REG_LR)] += 1
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        super().error(uc, address, size, context)

    def arm_human(self, i):
        """0x4a497d80 builds a brain for every ModelObject: without a Tactic and the attribute +0x8e it only answers
        what its fighter could start (0x4a4488a4 asks it for a Throw)."""
        obj = self.obj(i)
        brain, weapon = self.fixture(bytes(0xf4)), self.fixture(bytes(16))
        self.in_cycle_arena(0x4a00425c, weapon)
        self.put32(obj + 0x1000 + 0x19c, 0)
        self.in_cycle_arena(0x4a441894, brain, self.read32(obj + 0x630), self.read32(obj + 0x628), weapon, obj + 0x1000)
        self.put32(obj + 0x634, brain)
        self.in_cycle_arena(0x4a4430ac, brain, obj)

    def arm_weapon(self, i, name):
        """The weapon 0x4a441894 takes from the items of the ModelInfo (+0xd8 -> +0x7c) as the name of the tables."""
        at = self.fixture(name + b'\0')
        self.uc.mem_write(self.bots[i] + 0x30, struct.pack('<3I', at, at + len(name), at + len(name) + 1))

    def fight_frame(self):
        if self.decision_bytes() != self.decision_code:
            raise RuntimeError('original code modified')
        super().fight_frame()

    def mind(self, i):
        out = super().mind(i)
        return dict(out, wait=1)                                # compared by table_mind

    def table_mind(self, i):
        b = self.bots[i]
        raw = bytes(self.uc.mem_read(b, 0xf4))
        word = lambda at: struct.unpack_from('<I', raw, at)[0]
        rows = {k: [(word_at, flag) for word_at, flag in self._chances(word(at), word(at + 4))] for k, at in (('quick', 0x8c), ('evade', 0x98))}
        return dict(left_to_chance=word(0), enemy_frame=word(0xc), own_frame=word(0x10), wait=word(0x48), answering=raw[0x50], chance=raw[0x51],
                    off_step=raw[0x88], evading=raw[0xc0], safe=raw[0x89], attack=raw[0x8a], cautious=raw[0xa4], missile=raw[0x74], magic=raw[0x7c],
                    decision=word(0x68), defense=word(0x70), **rows)

    def _chances(self, begin, end):
        for at in range(begin, end, 12):
            yield self.read32(at + 4), self.uc.mem_read(at + 8, 1)[0]
