"""Genuine ARM oracle for the Move event matcher 0x4a488368 (the event test of
the candidate producer 0x4a4884f0) and the Move <Events> parser 0x4a47a2ac.

Unchanged original code, no callee stubs:

  0x4a47a2ac  <Events> -> vector of event specs (factory 0x4a4693f4, base
              parse 0x4a46608c: Name +0x10, Type +0x1c, Stage +0x28, Not byte
              +0x34, Player +0x38, then vtable +0xc; RoundStageStart
              0x4a469afc: +0x3c = 0x4a4c562c(Name))
  0x4a488368  (manager, spec, ctx, event): spec +8 against event +0x10, then
              by type: RoundStage 0x4a469bb4 (+0x3c) against event +8;
              KeyPressed / EveryFrame / Birth: Not ^ 1; IntervalStart /
              IntervalEnd 0x4a4843ac(spec, event +8 interval) (Type
              Attack/Block/Invulnerable -> interval +0x18 4/5/6, Name against
              interval +0xc..+0x10, memcmp 0x4a7a8dc0) then Not; RoundStart,
              RoundEnd, WallHit: 0.

KeyReleased / AnimationStart / AnimationEnd (0x4a487fcc -> 0x4a484ab0), Hit /
Strike (0x4a48449c) and ModExpires (0x4a484604) are not run here: the port
refuses them. Fixtures: the event object (+0 model, +8 payload, +0xc chained
byte, +0x10 type) and the interval object (+0xc..+0x10 name, +0x18 type); the
manager and ctx arguments are poison values that the run paths never read.
"""
import struct
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE

import sf2_move_transition_oracle as MTO
from sf2_move_transition_oracle import OriginalMoveTransition

MTO.DIAGNOSTIC_RETURNS.setdefault(0x4a4c567c, 'stage_unknown')   # 0x4a4c562c: unknown name -> log, 0

EVENT_BOUNDARIES = {
    'events_parse': 0x4a47a2ac, 'event_factory': 0x4a4693f4, 'event_base_parse': 0x4a46608c,
    'round_stage_post': 0x4a469afc, 'stage_by_name': 0x4a4c562c, 'event_matcher': 0x4a488368,
    'stage_getter': 0x4a469bb4, 'interval_matcher': 0x4a4843ac, 'memcmp': 0x4a7a8dc0,
}
MATCHER_ONLY = ('event_matcher', 'stage_getter', 'interval_matcher')
REGION = 0x32000000
EVENT, INTERVAL, TEXT = REGION, REGION + 0x100, REGION + 0x1000
UNPORTED_TYPES = (3, 6, 7, 9, 10, 15)


class OriginalMoveEvents(OriginalMoveTransition):
    def __init__(self):
        super().__init__()
        self.uc.mem_map(REGION, 0x10000)
        self.event_hits = dict.fromkeys(EVENT_BOUNDARIES, 0)
        for name, address in EVENT_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_event, user_data=name, begin=address, end=address)
        self.event_code = self._event_code()
        self.parsing = False

    def _event_code(self):
        ranges = ((0x4a488368, 0x4a4884f0), (0x4a4843ac, 0x4a48449c), (0x4a469bb4, 0x4a469bbc))
        return b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in ranges)

    def _count_event(self, uc, address, size, name):
        if self.tracing or (self.parsing and name not in MATCHER_ONLY):
            self.event_hits[name] += 1

    def parse_events(self, elements):
        """Genuine 0x4a47a2ac on every <Events> element (children of one <Set>
        document). Returns [(spec pointers, diagnostics)] in input order."""
        root_element = ET.Element('Set')
        root_element.extend(elements)
        data = ET.tostring(root_element, encoding='utf-8')
        if len(data) > 0x700000:
            raise RuntimeError('Events XML too large for the input window')
        self.uc.mem_write(self.INPUT_ADDRESS, data)
        self.call(0x4a239ad8, self.DOC)
        self.call(0x4a23a0cc, self.RESULT, self.DOC, self.INPUT_ADDRESS, len(data), 0x74, 0)
        if self.read32(self.RESULT):
            raise RuntimeError('Events XML failed')
        self.uc.mem_write(self.NAME, b'Set\0')
        root = self.call(0x4a2387a4, self.DOC, self.NAME)
        self.uc.mem_write(self.HOLDER, struct.pack('<I', root))
        node = self.call(0x4a238970, self.HOLDER)
        out = []
        self.parsing = True
        try:
            for element in elements:
                if not node:
                    raise RuntimeError('pugixml child walk ended early')
                self.uc.mem_write(self.HOLDER + 4, struct.pack('<I', node))
                self.uc.mem_write(self.RECORDS_VEC, b'\xa5' * 12)
                self.diagnostics = []
                if self.call(0x4a47a2ac, self.RECORDS_VEC, self.HOLDER + 4) != self.RECORDS_VEC:
                    raise RuntimeError('0x4a47a2ac did not return its vector')
                begin, end = struct.unpack('<2I', self.uc.mem_read(self.RECORDS_VEC, 8))
                pointers = list(struct.unpack(f'<{(end - begin) // 4}I', self.uc.mem_read(begin, end - begin)))
                out.append((pointers, list(self.diagnostics)))
                node = self.call(0x4a2388b8, self.HOLDER + 4)
        finally:
            self.parsing = False
        if node:
            raise RuntimeError('pugixml child walk has extra nodes')
        return out

    def read_spec(self, pointer):
        raw = bytes(self.uc.mem_read(pointer, 0x40))
        word = lambda off: struct.unpack_from('<I', raw, off)[0]
        text = lambda off: self.cpp_string(word(off), word(off + 4))
        return dict(address=pointer, vtable=word(0), type=word(8), name=text(0x10), type_name=text(0x1c),
                    stage_text=text(0x28), negate=raw[0x34], player=word(0x38), stage=word(0x3c))

    def match_event(self, spec, event):
        """0x4a488368(poison manager, spec, poison ctx, event) for a supported
        event type (or any type different from the spec's)."""
        if event['type'] == spec['type'] and spec['type'] in UNPORTED_TYPES:
            raise RuntimeError('unported matcher requested')
        payload = event.get('stage', 0) & 0xffffffff
        if 'interval' in event:
            name, kind = event['interval']
            self.uc.mem_write(TEXT, name + b'\0')
            self.uc.mem_write(INTERVAL, b'\x5a' * 0x20)
            self.uc.mem_write(INTERVAL + 0xc, struct.pack('<2I', TEXT, TEXT + len(name)))
            self.uc.mem_write(INTERVAL + 0x18, struct.pack('<I', kind & 0xffffffff))
            payload = INTERVAL
        self.uc.mem_write(EVENT, b'\x5a' * 0x20)
        self.uc.mem_write(EVENT, struct.pack('<I', 0x5a5a5a50))
        self.uc.mem_write(EVENT + 8, struct.pack('<IB', payload, event.get('chained', 0) & 0xff))
        self.uc.mem_write(EVENT + 0x10, struct.pack('<I', event['type'] & 0xffffffff))
        guard = [bytes(self.uc.mem_read(spec['address'], 0x40)), bytes(self.uc.mem_read(EVENT, 0x20)),
                 bytes(self.uc.mem_read(INTERVAL, 0x20)), bytes(self.uc.mem_read(TEXT, 0x100))]
        if self._event_code() != self.event_code:
            raise RuntimeError('original matcher code modified')
        value = self._run(0x4a488368, 0x5a5a5a58, spec['address'], 0x5a5a5a5c, EVENT)
        after = [bytes(self.uc.mem_read(spec['address'], 0x40)), bytes(self.uc.mem_read(EVENT, 0x20)),
                 bytes(self.uc.mem_read(INTERVAL, 0x20)), bytes(self.uc.mem_read(TEXT, 0x100))]
        if after != guard:
            raise RuntimeError('0x4a488368 modified the spec, the event or the interval')
        if value > 0xff:
            raise RuntimeError(f'0x4a488368 returned {value:#x}')
        return value
