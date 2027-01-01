"""Genuine ARM oracle for the animation branch of the Move event matcher:
0x4a488368 -> 0x4a487fcc (KeyReleased 3, AnimationStart 9, AnimationEnd 10).

Unchanged original code, no callee stubs:

  0x4a487fcc  Name +0x10 (copy 0x4a004084; empty -> 1); Player +0x38: 1/5 ->
              names of ctx +0x20, 2 -> 0 when 0x4a495f64(*event) (+0x620) is
              set, else ctx +0x2c, 3 -> +0x38, 4 -> +0x44, other -> none
              (vector copy 0x4a410f08); Name "$Move" -> ctx +0x14 resized to
              one element (0x4a00425c / 0x4a1ac7d8); otherwise a one-name
              vector; 0x4a484ab0 (some equal name), then Not; destructors.

Fixtures: the event (+0 ModelObject whose +0x620 is the only field read, +8,
+0xc, +0x10 type) and the ModelConditions context written by the typed
context writer of the Move-transition oracle (+0x14 Move names, +0x20 /
+0x2c / +0x38 / +0x44 animation names). The manager argument is a poison
value that this branch never reads.
"""
import struct

from unicorn import UC_HOOK_CODE

from sf2_move_event_oracle import OriginalMoveEvents, EVENT, REGION

ANIMATION_BOUNDARIES = {
    'event_matcher': 0x4a488368, 'animation_matcher': 0x4a487fcc, 'names_intersect': 0x4a484ab0,
    'parent_getter': 0x4a495f64, 'names_copy': 0x4a410f08, 'string_copy': 0x4a004084,
    'names_resize': 0x4a1ac7d8, 'memcmp': 0x4a7a8dc0,
}
EVENT_MODEL = REGION + 0x4000
ANIMATION_TYPES = (3, 9, 10)


class OriginalMoveEventAnimation(OriginalMoveEvents):
    def __init__(self):
        super().__init__()
        self.animation_hits = dict.fromkeys(ANIMATION_BOUNDARIES, 0)
        for name, address in ANIMATION_BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self._count_animation, user_data=name, begin=address, end=address)
        self.animation_code = self._animation_code()

    def _animation_code(self):
        ranges = ((0x4a487fcc, 0x4a488368), (0x4a484ab0, 0x4a484ef0), (0x4a495f64, 0x4a495f6c))
        return b''.join(bytes(self.uc.mem_read(lo, hi - lo)) for lo, hi in ranges)

    def _count_animation(self, uc, address, size, name):
        if self.tracing:
            self.animation_hits[name] += 1

    def match_animation(self, spec, event_type, ctx, parent):
        """0x4a488368(poison manager, spec, CTX, event) for an animation-type spec."""
        if spec['type'] not in ANIMATION_TYPES:
            raise RuntimeError('not an animation-type spec')
        self.put_context(ctx)
        self.uc.mem_write(EVENT_MODEL, b'\x5a' * 0x700)
        self.uc.mem_write(EVENT_MODEL + 0x620, struct.pack('<I', parent & 0xffffffff))
        self.uc.mem_write(EVENT, b'\x5a' * 0x20)
        self.uc.mem_write(EVENT, struct.pack('<I', EVENT_MODEL))
        self.uc.mem_write(EVENT + 0x10, struct.pack('<I', event_type & 0xffffffff))
        guard = [bytes(self.uc.mem_read(spec['address'], 0x40)), bytes(self.uc.mem_read(EVENT, 0x20)),
                 bytes(self.uc.mem_read(EVENT_MODEL, 0x700))] + self._guard()
        if self._animation_code() != self.animation_code or self._event_code() != self.event_code:
            raise RuntimeError('original matcher code modified')
        value = self._run(0x4a488368, 0x5a5a5a58, spec['address'], self.CTX, EVENT)
        after = [bytes(self.uc.mem_read(spec['address'], 0x40)), bytes(self.uc.mem_read(EVENT, 0x20)),
                 bytes(self.uc.mem_read(EVENT_MODEL, 0x700))] + self._guard()
        if after != guard:
            raise RuntimeError('0x4a488368 modified the spec, the event, the model or the context')
        if value > 0xff:
            raise RuntimeError(f'0x4a488368 returned {value:#x}')
        return value
