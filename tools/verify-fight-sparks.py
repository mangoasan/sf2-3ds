#!/usr/bin/env python3
"""Flashes and drops of a hit vs original ARM, host and ARM11.

Whole HitEffect Actions start flashes, alone and over each other; the original action manager
changes the pictures. After every tick the picture, the place, the angle, the scale and the
visibility of the node match bit for bit. Drops of critical hits leave at the end of the pause
in whole frames 0x4a3f0938 and fly in 0x4a3f0cc0: number, places, speeds, angles and the state of the
random generator match bit for bit.
"""
import ctypes as C
import hashlib
import random
import struct

from sf2_fight_hud_oracle import ASSETS, OBJECTS, POSITION, SIZE, SCALE, bits, f32
from sf2_fight_sparks_oracle import FOLDER, RANDOM, ROTATION, OriginalFightSparks, clip_rows, numbers
from sf2_hud_check import Check
from sf2_recovery import ROOT, sha256

CLIPS = ('critical', 'block', 'hit_blade')
SPARK, DROPS, SHAKE = 132, 116, struct.Struct('<4f2i')
NORMAL, CRITICAL = f32(0x3c088889), f32(0x3c888889)


class Vec3(C.Structure):
    _fields_ = [('x', C.c_float), ('y', C.c_float), ('z', C.c_float)]


def main():
    check = Check('fight-sparks', __doc__, extra=('arctan', 'random', 'sine'))
    lib, arm, o = check.lib, check.arm, OriginalFightSparks()
    P, U, F, V = C.c_void_p, C.c_uint32, C.c_float, C.POINTER(Vec3)
    for name, *types in (('spark_init', P), ('spark_start', P, U, U, F, V, V, F), ('spark_tick', P, F), ('spark_settle', P), ('spark_place', P, F, F, P),
                         ('drops_init', P), ('drops_ask', P, V, V), ('drops_step', P), ('drops_release', P, P)):
        getattr(lib, 'sf2_fight_' + name).argtypes = types
    lib.sf2_arctan.argtypes, lib.sf2_arctan.restype = [C.c_double], C.c_double
    lib.sf2_arctan2f.argtypes, lib.sf2_arctan2f.restype = [F, F], F
    spark, drops, state, point2 = C.create_string_buffer(SPARK), C.create_string_buffer(DROPS), C.c_uint32(), C.create_string_buffer(8)
    spark_at, drops_at, state_at, vec_at, place_at = (arm.BASE + 0x100 * k for k in range(5))
    vec = lambda v, k: arm.write(vec_at + 16 * k, struct.pack('<3f', *v)) or vec_at + 16 * k
    rng, digest = random.Random(1000109), hashlib.sha256()
    counted = dict(arctangents=0, sequences=0, flashes=0, overlapping=0, ticks=0, frames=0, places=0, showers=0, drop_frames=0)
    single = lambda v: f32(bits(v))

    o.begin()
    for k in range(3000):
        y, x = single(rng.uniform(-1, 1) if k % 40 else 0.0), single(rng.choice((rng.uniform(-1, 1), rng.uniform(-1e-3, 1e-3), 0.0, 1.0)))
        want = o.run(0x4a79e958, bits(y), bits(x))
        if bits(lib.sf2_arctan2f(y, x)) != want or (arm.call('sf2_arctan2f', y, x) if not arm.hard else arm.call_float('sf2_arctan2f', y, x)) != want:
            raise RuntimeError(f'arctan2f({y}, {x}) differs from the original')
        counted['arctangents'] += 1
    frames = {name: len(clip_rows(name)) for name in CLIPS}
    for sequence in range(10):
        o.stage(state=rng.randrange(1 << 31))
        seconds = (1 / 60, 1 / 60, 1 / 60, 1 / 60, 1 / 60, 1 / 60, 1 / 30, 1 / 59, 1 / 60, 1 / 60)[sequence]
        lib.sf2_fight_spark_init(spark)
        arm.fill(spark_at, SPARK)
        arm.call('sf2_fight_spark_init', spark_at)
        plan, started = list(CLIPS) if sequence < 2 else [], False
        for step in range(260):
            o.tick(seconds)
            lib.sf2_fight_spark_tick(spark, seconds)
            arm.call('sf2_fight_spark_tick', spark_at, single(seconds))
            running = struct.unpack_from('<I', spark.raw, 96)[0]
            start = (step % 40 == 5 and plan) if sequence < 2 else rng.random() < (0.05, 0.12)[sequence & 1] and running < 4
            if start:
                name = plan.pop(0) if sequence < 2 else rng.choice(CLIPS)
                p, d = [tuple(single(v) for v in t) for t in ((rng.uniform(100, 1800), rng.uniform(-300, 0), rng.uniform(-90, 90)),
                                                              (rng.uniform(-40, 40), rng.choice((0.0, rng.uniform(-40, 40))), rng.uniform(-9, 9)))]
                delay, scale = CRITICAL if name == 'critical' else NORMAL, single(rng.choice((1.0, 1.0, 1.5, 0.7)))
                o.flash(name, p, d, delay, scale)
                got = lib.sf2_fight_spark_start(spark, CLIPS.index(name), frames[name], delay, Vec3(*p), Vec3(*d), scale)
                if got or arm.call('sf2_fight_spark_start', spark_at, CLIPS.index(name), frames[name], *((delay, vec(p, 0), vec(d, 1), scale))):
                    raise RuntimeError('a flash was refused')
                counted['flashes'] += 1
                started = True
                counted['overlapping'] += running > 0
            o.settle()
            lib.sf2_fight_spark_settle(spark)
            arm.call('sf2_fight_spark_settle', spark_at)
            check.same(spark.raw, arm.read(spark_at, SPARK), 'spark')
            _, _, visible, clip, frame, x, y, scale, angle = struct.unpack_from('<9I', spark.raw, 96)
            counted['ticks'] += 1
            digest.update(spark.raw)
            if not started:                             # a point of the original picture, drawn for nobody
                continue
            name, number = o.picture()
            node = o.node()
            if node != (visible, x, y, scale, angle):
                raise RuntimeError(f'node of the flash differs from the original: {node[0]} {[f32(v) for v in node[1:]]} {visible} {[f32(v) for v in (x, y, scale, angle)]}')
            if name != (CLIPS[clip] if frame else None) or frame not in number:
                raise RuntimeError(f'picture differs from the original at step {step}: {name} {number} {CLIPS[clip]} {frame}')
            if visible and frame:
                a, b, c, d_, tx, ty = o.transform(o.sprite)
                width, height = (f32(w) for w in o.words(o.sprite + SIZE, 2))
                for across, up in ((0.0, 0.0), (width / 2, 0.0), (-40.0, height / 2)):
                    u, v = width / 2 + across, height / 2 + up
                    lib.sf2_fight_spark_place(spark, across, up, point2)
                    arm.fill(place_at, 8)
                    arm.call('sf2_fight_spark_place', spark_at, across, up, place_at)
                    check.same(point2.raw, arm.read(place_at, 8), 'place')
                    mine = struct.unpack('<2f', point2.raw)
                    if abs(mine[0] - (u * a + v * c + tx)) > 1 / 256 or abs(mine[1] - (u * b + v * d_ + ty)) > 1 / 256:
                        raise RuntimeError(f'place of the picture differs from the original: {mine} {(u * a + v * c + tx, u * b + v * d_ + ty)}')
                    counted['places'] += 1
        check.settle()
        counted['sequences'] += 1
    parent = o.read32(o.sprite + 0xa8)
    if [f32(w) for w in o.words(parent + SCALE, 2)] != [1.0, -1.0]:
        raise RuntimeError('the node of the flash does not stand in the mirrored space of the models')

    for shower in range(6):
        o.stage(state=rng.randrange(1 << 31))
        state.value = o.read32(RANDOM)
        arm.write(state_at, struct.pack('<I', state.value))
        lib.sf2_fight_drops_init(drops)
        arm.fill(drops_at, DROPS)
        arm.call('sf2_fight_drops_init', drops_at)
        again = 70 + 13 * shower
        for step in range(again + 170):
            standing = o.read32(o.controller + 0x210)
            if step in (3, again):
                p, d = [tuple(single(v) for v in t) for t in ((rng.uniform(100, 1800), rng.uniform(-300, 0), 5.0), (rng.uniform(-900, 900), rng.uniform(-900, 300), 1.0))]
                if shower == 5:
                    d = (0.0, 0.0, 0.0)
                payload = OBJECTS + 0x9100
                o.string(payload, b'CriticalHit')
                o.put(payload + 0xc, 20, 30, *(bits(v) for v in (5.0, 15.0, 1.1, 1.0)))
                o.ask_drops(p, d)
                o.run(0x4a3f0660, o.controller, payload)
                lib.sf2_fight_drops_ask(drops, Vec3(*p), Vec3(*d))
                arm.call('sf2_fight_drops_ask', drops_at, vec(p, 0), vec(d, 1))
                counted['showers'] += 1
                standing = 1
            elif not standing:                          # a frame of the fight
                o.run(0x4a3f0cc0, o.controller)
                lib.sf2_fight_drops_step(drops)
                arm.call('sf2_fight_drops_step', drops_at)
            o.run(0x4a3f0938, o.controller)
            if standing and not o.read32(o.controller + 0x210):
                lib.sf2_fight_drops_release(drops, C.byref(state))
                arm.call('sf2_fight_drops_release', drops_at, state_at)
            check.same(drops.raw + struct.pack('<I', state.value), arm.read(drops_at, DROPS) + bytes(arm.m.uc.mem_read(state_at, 4)), 'drops')
            if state.value != o.read32(RANDOM):
                raise RuntimeError('the random generator differs from the original')
            nodes = o.drops()
            count = struct.unpack_from('<I', drops.raw, 28)[0]
            if len(nodes) != count:
                raise RuntimeError(f'number of drops differs from the original at {step}: {len(nodes)} {count}')
            for k, node in enumerate(nodes):
                got = (*o.words(node + POSITION, 2), *o.words(node + 0x130, 2), o.read32(node + ROTATION))
                mine = struct.unpack_from('<5I', drops.raw, 36 + 20 * k)
                if got != mine and not (got[:4] == mine[:4] and f32(got[4]) != f32(got[4]) and f32(mine[4]) != f32(mine[4])):
                    raise RuntimeError(f'a drop differs from the original at {step}: {[f32(v) for v in got]} {[f32(v) for v in mine]}')
                if [f32(w) for w in o.words(node + SCALE, 2)] != [f32(bits(0.6))] * 2:
                    raise RuntimeError('size of a drop differs')
                counted['drop_frames'] += 1
            counted['frames'] += 1
            digest.update(drops.raw)
        check.settle()
    sources = {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for n in CLIPS for p in (ASSETS / (FOLDER + n + '.plist'),)}
    check.report(digest, ['0x4a497348', '0x4a4540a8', '0x4a496444', '0x4a40a31c', '0x4a3f0e00', '0x4a4aa12c', '0x4a21bdc4', '0x4a79e958', '0x4a153110', '0x4a0221a0',
                          '0x4a029970', '0x4a0236b4', '0x4a019970', '0x4a4ab514', '0x4a3f0e18', '0x4a3f0660', '0x4a3f0938', '0x4a4aa2e8', '0x4a20f008',
                          '0x4a3f0cc0', '0x4a4aa7b0', '0x4a4aa6a8', '0x4a79ccb8'],
                 {'Sf2FightSpark': SPARK, 'Sf2FightDrops': DROPS, 'Sf2FightDrop': 20},
                 ['Seconds of a tick are given by the caller: the original passes the real time between two pictures, the port 1/60',
                  'At most four flashes at once; which Trigger runs on which hit is checked by verify-fight-hit',
                  'A stroke of zero length has no angle (not a number), as in the original',
                  'The fight, the model and the Action are fixtures that hold the fields read here',
                  'Pixels are drawn by citro2d, not by the original renderer'],
                 **counted, clip_frames=frames, sources=sources)


if __name__ == '__main__':
    main()
