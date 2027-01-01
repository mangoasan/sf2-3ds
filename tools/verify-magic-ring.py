#!/usr/bin/env python3
"""The ring of the button of the magic (sf2_fight_cooldown_step, fighter/source/magic_ring.h) against the original ARM code.

Whole and unchanged: 0x4a16436c (a frame of a button), through its table 0x4a164154 (the picture of a full one) and 0x4a19489c (the end of the
sector), 0x4a194920 (the point of the picture on its edge at an angle: from the top, clockwise). A fixture: the object of the button with the fields
of the constructor 0x4a16420c, one sector, and a picture whose setVisible the check answers. The second library stops at undefined behaviour (UBSan)."""
import ctypes as C
import hashlib
import json
import math
import random
import struct
import subprocess

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

from sf2_recovery import INPUT, ROOT, OriginalLoader, temp_path

STEP, EDGE = 0x4a16436c, 0x4a194920
BUTTON, PICTURE, TABLE, SECTOR, ROW, SHOWN, SIZE = (0x10040000 + 0x1000 * n for n in range(7))
OUT, TABLE_OF_BUTTON = 0x10048000, 0x4a8ae5f8


def bits(value): return struct.unpack('<I', struct.pack('<f', value))[0]
def number(value): return struct.unpack('<f', struct.pack('<I', value))[0]


class Original(OriginalLoader):
    def __init__(self):
        super().__init__(INPUT / 'ShadowFight2.elf')
        self.visible = None
        for at, words in ((PICTURE, (TABLE,)), (TABLE + 0x90, (SHOWN,)), (TABLE + 0x8c, (SIZE,)), (SECTOR + 0x130, (ROW, ROW + 12, ROW + 12)), (SECTOR + 0x12c, (PICTURE,)), (ROW, (0, 0, 0)),
                          (OUT + 16, (bits(110.0), bits(110.0))), (BUTTON, (TABLE_OF_BUTTON,)), (BUTTON + 0x1c8, (PICTURE, SECTOR))):
            self.uc.mem_write(at, struct.pack(f'<{len(words)}I', *words))
        for at in (SHOWN, SIZE):
            self.uc.hook_add(UC_HOOK_CODE, self.answer, begin=at, end=at)

    def answer(self, uc, address, size, context):
        if address == SHOWN: self.visible = uc.reg_read(UC_ARM_REG_R1)
        else: uc.reg_write(UC_ARM_REG_R0, OUT + 16)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def step(self, current, rate, target):
        self.uc.mem_write(BUTTON + 0x1b8, struct.pack('<I', current))
        self.uc.mem_write(BUTTON + 0x1d0, struct.pack('<2I', target, rate))
        self.visible = None
        self.call(STEP, BUTTON, bits(1 / 60))
        return self.read32(BUTTON + 0x1b8), self.visible, self.read32(ROW + 8)

    def edge(self, angle):
        self.call(EDGE, OUT, SECTOR, bits(angle))
        return number(self.read32(OUT)), number(self.read32(OUT + 4))


class Indicator(C.Structure):
    _fields_ = [(n, C.c_uint32) for n in ('current', 'rate', 'target')]


def main():
    original, digest, count = Original(), hashlib.sha256(), 0
    libraries = []
    for name, extra in (('plain', ()), ('checked', ('-fsanitize=undefined', '-fsanitize-trap=undefined'))):
        path = temp_path(f'magic-ring-{name}.so')
        subprocess.run(['clang', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-shared', '-fPIC', *extra, '-I', ROOT / 'engine/include',
                        ROOT / 'engine/src/fight_cooldown.c', '-o', path], check=True)
        f = C.CDLL(str(path)).sf2_fight_cooldown_step
        f.argtypes, f.restype = [C.POINTER(Indicator), C.POINTER(C.c_uint32)], C.c_float
        libraries.append(f)

    def compare(current, rate, target):
        nonlocal count
        now, shown, end = original.step(current, rate, target)
        moved = shown is not None                                       # equal: the original does nothing at all
        for f in libraries:
            i, full = Indicator(current, rate, target), C.c_uint32(9)
            degrees = f(C.byref(i), C.byref(full))
            if i.current != now or (i.rate, i.target) != (rate, target) or (moved and (full.value != shown or bits(degrees) != end)):
                raise SystemExit(f'{number(current)} {number(rate)} {number(target)}: {number(now)} {shown} {number(end)}, here {number(i.current)} {full.value} {degrees}')
        digest.update(struct.pack('<4I', now, 9 if shown is None else shown, end, count))
        count += 1
        return now

    draw = random.Random(38)
    for target in (0.0, 1.0, 33.3, 97.0, 100.0):                        # whole ways of the ring, a frame after another
        for start in (0.0, 12.5, 97.0, 100.0):
            at, frames = bits(start), 0
            while at != bits(target):
                at, frames = compare(at, bits(1.0), bits(target)), frames + 1
                if frames > 101: raise SystemExit('the ring does not arrive')
            compare(at, bits(1.0), bits(target))
    for _ in range(4000):
        compare(bits(draw.uniform(0, 100)), bits(draw.choice((0.0, .25, 1.0, 7.5, 150.0))), bits(draw.choice((0.0, 97.0, 100.0, draw.uniform(0, 100)))))
    worst = 0.0
    for tenth in range(3601):                                           # clockwise from the top: the same ray as the one of FigureMesh::sector
        angle = tenth / 10
        u, v = original.edge(angle)
        a, x, y = math.radians(angle), u - .5, v - .5
        k = .5 / max(abs(math.sin(a)), abs(math.cos(a)))
        worst = max(worst, abs(x - k * math.sin(a)), abs(y + k * math.cos(a)))
        digest.update(struct.pack('<2f', u, v))
    if worst > 1e-4: raise SystemExit(f'the edge of the sector is another one by {worst}')
    report = dict(status='pass', steps=count, angles=3601, edge_error=worst, result_sha256=digest.hexdigest())
    (ROOT / 'build/recovery/magic-ring.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
