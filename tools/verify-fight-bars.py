#!/usr/bin/env python3
"""Health bar and damage trail of one fighter vs original ARM, host and ARM11.

Every frame of every sequence compares the whole Sf2FightBar (76 bytes) with the
original object after the real 0x4a3fddf0 (and the resets 0x4a3fd520/0x4a3fd8a8).
The corners used for drawing are compared with the real transform 0x4a02855c
within a reported bound. Bars of several sections are not covered.
"""
import argparse
import ctypes as C
import hashlib
import json
import random
import struct
import subprocess

from unicorn.arm_const import UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_S2, UC_ARM_REG_S3

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_fight_bars_oracle import OriginalFightBar, bits, f32, WIDTH, LENGTH, HEIGHT

SIZE = 76


class Child(C.Structure):
    _fields_ = [('scale_x', C.c_float), ('position_x', C.c_float), ('visible', C.c_uint8), ('pad', C.c_uint8 * 3)]


class Bar(C.Structure):
    _fields_ = [('speed', C.c_float), ('width', C.c_float), ('length', C.c_float), ('offset', C.c_float),
                ('delay', C.c_float), ('frozen', C.c_uint8), ('pad', C.c_uint8 * 3), ('per_bar', C.c_float),
                ('target', C.c_float), ('shown', C.c_float), ('frames', C.c_int32),
                ('trail_target', C.c_float), ('trail_shown', C.c_float), ('trail_frames', C.c_int32),
                ('trail', Child), ('full', Child)]


def words(raw):
    """Sf2FightBar bytes -> the words OriginalFightBar.state() reads."""
    w = struct.unpack('<5I4B7I', raw[:52])
    out = list(w[:5]) + [w[5]] + list(w[9:16])
    for k in (52, 64):
        scale, position, visible = struct.unpack('<2IB', raw[k:k + 9])
        out += [scale, position, visible]
    return out


def sequences(rng):
    """(init health, width, length, offset, steps); a step is (health, factor, frozen) or ('reset', h)."""
    hud = (WIDTH, LENGTH, -3.0)
    cases = []
    # A whole fight as the application plays it: hits of real sizes, a knockout, a new round.
    steps, h = [], 1.0
    for hit in (0.12, 0.004, 0.31, 0.0, 0.2, 0.009, 0.01, 0.35):
        h -= hit
        steps += [(h, 1, 0)] * rng.randint(3, 80)
    steps += [(0.0, 1, 0)] * 90 + [('reset', 1.0)] + [(1.0, 1, 0)] * 5
    cases.append((1.0, *hud, steps))
    # LifeBarMin, healing, frozen bars, slow motion, negative and tiny health.
    cases.append((1.0, *hud, [(0.5, 1, 0)] * 3 + [(0.004, 1, 0)] * 40 + [(0.0, 1, 0)] * 20 + [(0.006, 2, 0)] * 30
                  + [(0.9, 1, 0)] * 40 + [(0.3, 1, 1)] * 20 + [(0.3, 1, 0)] * 70 + [(-0.2, 3, 0)] * 50
                  + [(1e-30, 1, 0)] * 10 + [(0.0101, 1, 0)] * 5 + [(0.0001, 1, 0)] * 70))
    cases.append((1.0, *hud, [(1.0 - 0.0099, 1, 0)] * 5 + [(1.0 - 0.0199, 1, 0)] * 70 + [(0.97, 4, 0)] * 200))
    # Sections bigger than 1 (per_bar is the health when the bar was made) and other HUD sizes.
    for health, width, length, offset in ((2.5, *hud), (100.0, *hud), (1.0, 141.0, 137.5, 0.0), (0.4, 600.0, 512.0, 7.25)):
        steps, h = [('reset', health)], health
        for _ in range(12):
            h = max(-0.1 * health, h - rng.choice((0.0, 0.003, 0.05, 0.2, 0.5)) * health)
            if rng.random() < 0.15:
                h = min(health, h + 0.3 * health)
            steps += [(h, rng.choice((1, 1, 1, 2, 3)), int(rng.random() < 0.1))] * rng.randint(1, 75)
        cases.append((health, width, length, offset, steps))
    # Random sequences with uniformly drawn floats.
    for _ in range(40):
        health = rng.choice((1.0, 1.0, rng.uniform(0.5, 300.0)))
        steps, h = [], health
        for _ in range(rng.randint(5, 40)):
            if rng.random() < 0.05:
                steps.append(('reset', rng.uniform(0.0, health)))
                continue
            h = rng.uniform(-0.2, 1.2) * health if rng.random() < 0.2 else h - rng.uniform(0.0, 0.3) * health
            steps += [(h, rng.choice((1, 1, 2, 5)), int(rng.random() < 0.08))] * rng.randint(1, 50)
        cases.append((health, rng.uniform(10.0, 700.0), rng.uniform(1.0, 600.0), rng.uniform(-20.0, 20.0), steps))
    return cases


class Arm11Bar:
    """The compiled C inside an ARM11 ELF; softfp or hardfp calling convention."""
    BASE = 0x10400000

    def __init__(self, elf, hard):
        self.m, self.hard = Arm11Reader(elf), hard
        self.s = self.m.symbols

    def floats(self, values):
        for reg, value in zip((UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_S2, UC_ARM_REG_S3), values):
            self.m.reg32_write(reg, bits(value))

    def init(self, health, width, length, offset):
        self.m.uc.mem_write(self.BASE - 8, b'\xa5' * (SIZE + 16))
        if self.hard:
            self.floats((health, width, length, offset))
            return self.m.call(self.s['sf2_fight_bar_init'], self.BASE)
        return self.m.call(self.s['sf2_fight_bar_init'], self.BASE, bits(health), bits(width), bits(length), bits(offset))

    def reset(self, health):
        if self.hard:
            self.floats((health,))
            return self.m.call(self.s['sf2_fight_bar_reset'], self.BASE)
        return self.m.call(self.s['sf2_fight_bar_reset'], self.BASE, bits(health))

    def update(self, health, minimum, factor):
        if self.hard:
            self.floats((health, minimum))
            return self.m.call(self.s['sf2_fight_bar_update'], self.BASE, factor)
        return self.m.call(self.s['sf2_fight_bar_update'], self.BASE, bits(health), bits(minimum), factor)

    def raw(self):
        raw = bytes(self.m.uc.mem_read(self.BASE - 8, SIZE + 16))
        if raw[:8] + raw[-8:] != b'\xa5' * 16:
            raise RuntimeError('ARM11 bar canary changed')
        return raw[8:-8]

    def poke_frozen(self, frozen):
        self.m.uc.mem_write(self.BASE + 20, bytes([frozen]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--application', action='store_true')
    ap.add_argument('--report-name')
    args = ap.parse_args()
    hard = args.hard_float or args.application
    flags = ['clang', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off',
             '-I', str(ROOT / 'engine/include')]
    sources = [str(ROOT / 'engine/src/fight_bars.c')]
    so = temp_path('libsf2-fight-bars.so')
    subprocess.run(flags + ['-O2', '-shared', '-fPIC', *sources, '-o', str(so)], check=True)
    lib = C.CDLL(str(so))
    lib.sf2_fight_bar_init.argtypes = [C.POINTER(Bar), C.c_float, C.c_float, C.c_float, C.c_float]
    lib.sf2_fight_bar_reset.argtypes = [C.POINTER(Bar), C.c_float]
    lib.sf2_fight_bar_update.argtypes = [C.POINTER(Bar), C.c_float, C.c_float, C.c_uint32]
    lib.sf2_fight_bar_corners.argtypes = [C.POINTER(Child), C.c_float, C.c_float, C.POINTER(C.c_float)]
    if C.sizeof(Bar) != SIZE:
        raise RuntimeError('native layout differs')
    elf = ROOT / ('build/fighter-preview/sf2-fighter-preview.elf' if args.application else
                  'build/recovery/armv6k/' + ('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf'))
    arm = Arm11Bar(elf, hard)
    original = OriginalFightBar()
    minimum = f32(bits(0.01))
    digest = hashlib.sha256()
    rng = random.Random(1000109)
    frames = resets = changes = frozen_frames = slow_frames = transforms = 0
    worst = 0.0
    slope = f32(0)
    for health, width, length, offset, steps in sequences(rng):
        native = Bar()
        if lib.sf2_fight_bar_init(C.byref(native), health, width, length, offset) or arm.init(health, width, length, offset):
            raise RuntimeError('init refused')
        state = {k: getattr(native, k) for k in ('width', 'length', 'offset', 'delay', 'per_bar', 'target',
                                                 'shown', 'frames', 'trail_target', 'trail_shown', 'trail_frames')}
        original.build(state)
        slope = f32(original.tangent)
        if original.tangent != 0x3eeebfe1:
            raise RuntimeError('tangent of 25 degrees differs from SF2_FIGHT_BAR_SLOPE_BITS')
        steps = [('reset', health)] + steps
        for step in steps:
            if step[0] == 'reset':
                original.reset(step[1])
                if lib.sf2_fight_bar_reset(C.byref(native), step[1]) or arm.reset(step[1]):
                    raise RuntimeError('reset refused')
                resets += 1
            else:
                value, factor, frozen = step
                before = original.state()
                original.update(value, factor, frozen)
                native.frozen = frozen
                arm.poke_frozen(frozen)
                if lib.sf2_fight_bar_update(C.byref(native), value, minimum, factor) or arm.update(value, minimum, factor):
                    raise RuntimeError('update refused')
                frames += 1
                frozen_frames += frozen
                slow_frames += factor != 1
                changes += original.state() != before
            expected = original.state()
            got_native, got_arm = words(bytes(native)), words(arm.raw())
            if got_native != expected or got_arm != expected:
                raise RuntimeError(f'bar differs after {step}:\n{expected}\n{got_native}\n{got_arm}')
            digest.update(struct.pack(f'<{len(expected)}I', *expected))
            for index, child in ((0, native.trail), (1, native.full)):
                extra = original.child_extra(index)
                if extra[0] != 0 or extra[2] != 0 or extra[3:] != [bits(1.0), bits(HEIGHT * 0.5), bits(1.0)]:
                    raise RuntimeError('child anchor, Y or scale Y changed')
                if child.scale_x <= 0.0:
                    continue
                a, b, c, d, tx, ty = original.transform(index)
                corners = (C.c_float * 8)()
                lib.sf2_fight_bar_corners(C.byref(child), slope, HEIGHT, corners)
                for k in range(4):
                    x, y = float(k & 1), float(k >> 1) * HEIGHT
                    worst = max(worst, abs(a * x + c * y + tx - corners[2 * k]), abs(b * x + d * y + ty - corners[2 * k + 1]))
                transforms += 1
    bound = 1.0 / 64.0
    if worst > bound:
        raise RuntimeError(f'drawn corners differ from 4a02855c by {worst}')
    sanitizer = temp_path('test-fight-bars-sanitize')
    subprocess.run(flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer', *sources,
                            str(ROOT / 'engine/tests/test_fight_bars.c'), '-o', str(sanitizer)], check=True)
    sanitized = subprocess.check_output([str(sanitizer)], text=True).strip()
    paths = ['engine/src/fight_bars.c', 'engine/include/sf2/fight_bars.h', 'engine/tests/test_fight_bars.c',
             'tools/sf2_fight_bars_oracle.py', 'tools/verify-fight-bars.py']
    report = dict(
        status='pass', hard_float=hard, application_elf=args.application,
        original_sha256=sha256((INPUT / 'ShadowFight2.elf').read_bytes()),
        artifact=elf.relative_to(ROOT).as_posix(), artifact_sha256=sha256(elf.read_bytes()),
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        sequences=len(sequences(random.Random(1000109))), frames=frames, resets=resets, changed_frames=changes,
        frozen_frames=frozen_frames, slow_frames=slow_frames, transforms=transforms,
        corner_bound=bound, corner_max_difference=worst, slope_bits=hex(original.tangent),
        original_entries=['0x4a3fddf0', '0x4a3fd520', '0x4a3fd8a8', '0x4a3fd1a8', '0x4a3fd534', '0x4a157168',
                          '0x4a157740', '0x4a1576e4', '0x4a02855c', '0x4a79dd08', '0x4a6d540c', '0x4a6d556c',
                          '0x4a6d557c', '0x4a67e1a4', '0x4a6ad284', '0x4a155854'],
        portable_arm32_layouts={'Sf2FightBarChild': 12, 'Sf2FightBar': SIZE},
        sanitizer_run=sanitized, result_sha256=digest.hexdigest(),
        limitations=['One section only: raid counts 0; the tint actions 4a021df0/4a029970 of several sections are not ported',
                     'The constructor 0x4a3fd8bc is not run (texture service); the bar object, its two children and the '
                     'fighter are fixtures; content width 282 of HealthBar_Empty.png and 1 x 22 frames come from the plist',
                     'Corners for drawing are within corner_bound of the real 0x4a02855c, not bit-exact',
                     'The HUD panel 0x4a4011a8 and its place on the screen are an application adapter'])
    name = args.report_name or ('fighter-preview-fight-bars' if args.application else
                                'fight-bars' + ('-hardfp' if hard else '')) + '-validation.json'
    (ROOT / 'build/recovery' / name).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS fight bars:', frames, 'frames,', resets, 'resets,', transforms, 'transforms, corners within',
          worst, '; digest', digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
