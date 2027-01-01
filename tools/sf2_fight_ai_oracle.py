"""Genuine ARM oracle for the fighter that decides by itself.

Everything of sf2_fight_round_oracle, and on top of it, unchanged and whole:
  0x4a440fe4, 0x4a42fbec   tacticSettings.xml: the templates of the Tactics
              filled in, then every Tactic (0x4a43760c) and the name lists
  0x4a441894, 0x4a4430ac, 0x4a4971f4   the brain +0x634 and its Tactic
  0x4a4954dc  the AI of each model inside the Fight update: delay +0x664,
              event KeyPressed with the chained byte
  0x4a488984  a beginner spares a weak player
  0x4a4872c0  the inner selector from entry to return: exclusions, Tactics
              conditions, 0x4a485b80 -> 0x4a442298 -> 0x4a44218c -> 0x4a435a14,
              Keys, priorities, draw, 0x4a483b00
  0x4a4422f0, 0x4a442580, 0x4a442428   what a brain remembers when a Move of its
              own or of the enemy begins, with the draws of both
  0x4a4399d8, 0x4a4a067c, 0x4a4a0284, 0x4a4420a0   numbers of a Tactic, the
              damage memory read with its ageing, the distance

Adapter: the log 0x4a1d5660 ("Delay: %d") returns at once, as it does in the
round oracle. Fixtures: the bytes +0x8e (AI) and +0x109 (BeginnerCheat) of the
attributes, which 0x4a268e70 reads from the Warrior of stages.xml.
"""
import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R3

from sf2_fight_cycle_oracle import TACTICS
from sf2_fight_round_oracle import LEAVE, OriginalFightRound, bits, f32  # noqa: F401

TACTIC_XML, TACTIC_SIZE = 0x72000000, 0x40000
AI_STATE_SIZE = 0x38
CHEAT = 0x4a90cb54 + 0x18               # 0x4a6aef10 +0x18: <BeginnerCheat Treshold>
RANDOM_TYPE, TABULAR_TYPE = 1, 2
VALUE_SIZE, WEIGHT_SIZE = 0x60, 0x6c
TACTIC_VALUES = {'distance_error': (0x330, 0x390), 'frame_error': (0x3f0, 0x450), 'response_delay': (0x4b0, 0x510)}
EVENT_LISTS = {'ignored_enemy': 0x4a902bac, 'unexpected': 0x4a902b40}
AI_BOUNDARIES = dict(
    think=0x4a4954dc, cheat=0x4a488984, inner=0x4a4872c0, tactics_conditions=0x4a46a5c4, pick=0x4a485b80, decide=0x4a442298,
    state=0x4a44218c, weighted=0x4a435a14, value=0x4a4399d8, weight_name=0x4a46bc84, random_float=0x4a20ee98, random_unit=0x4a20ee30,
    memory_read=0x4a4a067c, memory_record=0x4a4a0284, distance=0x4a4420a0, side=0x4a441f5c, distance_node=0x4a44ed90,
    child_frames=0x4a441e1c, ranged=0x4a497390, own_move=0x4a4422f0, enemy_move=0x4a442580, enemy_chances=0x4a442428,
    distance_error=0x4a435cac, frame_error=0x4a435d10, response_delay=0x4a435d78, keys_of=0x4a46ba58, keys_compare=0x4a45c494,
    tactic_set=0x4a4971f4, brain_ctor=0x4a441894, half_life=0x4a4430a4, power=0x4a79ec00,
)
AI_RANGES = (
    (0x4a4954dc, 0x4a4955b8), (0x4a488368, 0x4a488a00), (0x4a4872c0, 0x4a487ac0), (0x4a485b80, 0x4a485d74), (0x4a435a14, 0x4a435de0),
    (0x4a4399d8, 0x4a439e48), (0x4a441e1c, 0x4a4427ec), (0x4a4a0284, 0x4a4a0844), (0x4a46bc84, 0x4a46bd00), (0x4a20ee30, 0x4a20ef08),
    (0x4a497390, 0x4a4973f8), (0x4a44ed90, 0x4a44eea0),
)


class OriginalFightAi(OriginalFightRound):
    def __init__(self):
        self.states, self.seen_states, self.cheats, self.bots, self.owner = [], [], 0, {}, None
        super().__init__()
        self.ai_hits = dict.fromkeys(AI_BOUNDARIES, 0)
        hook = lambda address, body: self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: body(uc, a), begin=address, end=address)
        for name, address in AI_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_ai, user_data=name, begin=address, end=address)
        for address in (0x4a442298, 0x4a442428):
            hook(address, self._owned)
        hook(0x4a435a14, self._weighing)
        hook(0x4a435cac, lambda uc, a: self.seen_states.append((self.owner, self.state_bytes(uc, UC_ARM_REG_R1))))
        hook(0x4a4889e4, self._cheating)
        self.ai_code = self.ai_bytes()

    def ai_bytes(self):
        return b''.join(bytes(self.uc.mem_read(a, b - a)) for a, b in AI_RANGES)

    def _count_ai(self, uc, address, size, name):
        self.ai_hits[name] += 1

    def _owned(self, uc, address):
        self.owner = uc.reg_read(UC_ARM_REG_R0)

    def state_bytes(self, uc, register):
        return bytes(uc.mem_read(uc.reg_read(register), AI_STATE_SIZE))

    def _weighing(self, uc, address):
        """The Moves offered to the Tactic and the state they are weighed with."""
        raw = self.state_bytes(uc, UC_ARM_REG_R3)
        self.states.append((self.words(uc.reg_read(UC_ARM_REG_R1)), raw))
        self.seen_states.append((self.owner, raw))

    def _cheating(self, uc, address):
        """vcmpe health / maximum against the threshold is done; bls spares."""
        cpsr = self.reg32_read(UC_ARM_REG_CPSR)
        self.cheats += bool(not cpsr >> 29 & 1 or cpsr >> 30 & 1)

    # ------------------------------------------------------------ settings
    def load_tactics(self):
        """tacticSettings.xml through 0x4a440fe4 and 0x4a42fbec, after the static
        objects; {name: address}."""
        uc = self.uc
        uc.mem_map(TACTIC_XML, TACTIC_SIZE)
        data = ET.tostring(ET.fromstring(TACTICS.read_bytes()), encoding='utf-8')
        uc.mem_write(TACTIC_XML, data + b'\0')
        self.call(0x4a239ad8, self.DOC)
        self.call(0x4a23a0cc, self.RESULT, self.DOC, TACTIC_XML, len(data), 0x74, 0)
        if self.read32(self.RESULT):
            raise RuntimeError('tacticSettings.xml failed')

        def run():
            uc.mem_write(0x4a902b18, bytes(0x4a902c4c - 0x4a902b18))
            self.call(0x4a00425c, 0x4a902c24)
            for function in (0x4a440fe4, 0x4a42fbec):
                self.call(function, self.DOC)
        self.persistent(run)
        self.tactics = {self.text(p + 8).decode(): p for p in self.words(0x4a902b18)}
        return self.tactics

    def value(self, address):
        """One number of a Tactic: 15 words, and what hangs on it."""
        words = list(struct.unpack('<15I', self.uc.mem_read(address, 60)))
        lists = [self.read32(address + at + 4) - self.read32(address + at) for at in (0x3c, 0x48, 0x54)]
        return words, lists

    def read_tactic(self, name):
        at = self.tactics[name]
        begin, end = self.read32(at + 0x630), self.read32(at + 0x634)
        return dict(name=name, type=self.read32(at + 0x14), half_life=f32(self.read32(at)), memory=f32(self.read32(at + 4)),
                    weights=[(self.text(p), *self.value(p + 0xc)) for p in range(begin, end, WEIGHT_SIZE)],
                    **{k: [self.value(at + p) for p in pair] for k, pair in TACTIC_VALUES.items()},
                    node=self.text(0x4a902c24), threshold=f32(self.read32(CHEAT)),
                    lists={k: self.texts(a) for k, a in EVENT_LISTS.items()})

    # ------------------------------------------------------------ fixtures
    def arm_ai(self, i, tactic, cheat):
        """0x4a497d80 builds the brain, 0x4a4138cc gives it the Tactic."""
        obj, info = self.obj(i), self.obj(i) + 0x1000
        self.uc.mem_write(info + 0x8e, b'\1')
        self.uc.mem_write(info + 0x109, bytes([cheat]))
        for offset in (0x19c, 0xe4):
            self.put32(info + offset, 0)
        brain, weapon = self.fixture(bytes(0xf4)), self.fixture(bytes(16))
        self.in_cycle_arena(0x4a00425c, weapon)
        self.in_cycle_arena(0x4a441894, brain, self.read32(obj + 0x630), self.read32(obj + 0x628), weapon, info)
        self.put32(obj + 0x634, brain)
        self.in_cycle_arena(0x4a4430ac, brain, obj)
        self.in_cycle_arena(0x4a4971f4, obj, self.tactics[tactic])
        self.bots[i] = brain

    # ------------------------------------------------------------ runs
    def begin_frame(self):
        super().begin_frame()
        self.states, self.seen_states, self.cheats = [], [], 0

    def fight_frame(self):
        if self.ai_bytes() != self.ai_code:
            raise RuntimeError('original code modified')
        super().fight_frame()

    def mind(self, i):
        """What the ported part of a brain holds; Moves are guest addresses."""
        b = self.bots[i]
        raw = bytes(self.uc.mem_read(b, 0xf4))
        word = lambda at: struct.unpack_from('<I', raw, at)[0]
        return dict(enemy_move=word(0x54), own_move=word(0x58), chances=raw[0xa8:0xc0], distance_error=word(0x5c), frame_error=word(0x60),
                    response=word(0x4c), wait=word(0x48))
