#!/usr/bin/env python3
"""Beams of light and leaves of a location vs original ARM, host and ARM11.

The original loader builds the locations; every frame is the whole 0x4a42c83c of every layer.
After it the place, the angle and the opacity of every picture, the clock of every track, every
field of every particle, its four corners and colour, and the state of the random generator
match bit for bit. So do the clocks and the picture shown of every sprite animation.

LOCATIONS are the ones of the first step, their digest is result_sha256; MORE are the other locations of acts 1 and 2,
their digest is more_sha256.
"""
import ctypes as C
import hashlib
import random
import struct

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

from sf2_fight_hud_oracle import bits, f32
from sf2_hud_check import Check
from sf2_recovery import INPUT, ROOT, sha256
from sf2_scene_effects_oracle import PARTICLES, PICTURE, SEQUENCE, OriginalSceneEffects

ORDER = (0, 1, 0x18, 0x19, 0x14, 0x15, 0x16, 0x17, 0x1e, 0x1f, 0x20, 0x21, *range(4, 0xc), *range(0x10, 0x14), *range(0xc, 0x10), *range(0x23, 0x32))
CORNERS = (6, 7, 0x12, 0x13, 0, 1, 0xc, 0xd)
PARTICLE, ROOM = 188, 448
LOCATIONS = (('bamboo_grove', 1, 900), ('bamboo_grove', 7, 120), ('dojo', 1, 420), ('arena', 1, 420), ('arena', 2, 120))
MORE = (('moon', 1, 420), ('moon', 3, 120), ('mountain', 1, 900), ('mountain', 4, 400), ('chess_yard', 1, 120), ('chess_yard', 2, 60), ('night_bridge', 1, 300),
        ('autumn', 1, 240), ('emerald_forest', 1, 180), ('sakura', 1, 240), ('statue', 1, 300))


def patient(machine):
    """Arm11Reader.call with room for the first update of 400 drops of rain (150 double steps in one call)."""
    def call(address, *args):
        for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            machine.reg32_write(register, value)
        if len(args) > 4:
            machine.uc.mem_write(machine.STACK, struct.pack(f'<{len(args) - 4}I', *(v & 0xffffffff for v in args[4:])))
        machine.reg32_write(UC_ARM_REG_SP, machine.STACK)
        machine.reg32_write(UC_ARM_REG_LR, machine.STOP)
        machine.uc.emu_start(address, machine.STOP, count=2_000_000_000)
        if machine.reg32_read(UC_ARM_REG_PC) != machine.STOP:
            raise RuntimeError('instruction budget exhausted')
        return machine.reg32_read(UC_ARM_REG_R0)
    machine.call = call


class Track(C.Structure):
    _fields_ = [('points', C.c_void_p), ('count', C.c_uint32), ('at', C.c_uint32), ('time', C.c_float)]


class Picture(C.Structure):
    _fields_ = [('tracks', Track * 4), ('rest', C.c_uint32 * 14)]


class Sequence(C.Structure):
    _fields_ = [('place', Picture), ('rest', C.c_uint32 * 12)]


class Particles(C.Structure):
    _fields_ = [('rules', C.c_void_p), ('particles', C.c_void_p), ('rest', C.c_uint32 * 7)]


def main():
    check = Check('scene-effects', __doc__, extra=('sine',))
    lib, arm, o = check.lib, check.arm, OriginalSceneEffects()
    patient(arm.m)
    P, U, F = C.c_void_p, C.c_uint32, C.c_float
    for name, *types in (('picture_update', P, F), ('sequence_init', P, U, F, F, F), ('sequence_update', P, F), ('particles_init', P, P, P, U), ('particles_update', P, F, P), ('particle_corners', P, P)):
        getattr(lib, 'sf2_scene_' + name).argtypes = types
    lib.sf2_sine_double.argtypes, lib.sf2_sine_double.restype = [C.c_double], C.c_double
    lib.sf2_cosine.argtypes, lib.sf2_cosine.restype = [F], F
    first, more, rng = hashlib.sha256(), hashlib.sha256(), random.Random(1000109)
    counted = dict(sines=0, cosines=0, sequences=0, frames=0, pictures=0, particles=0, born=0, most=0)
    counted_more = dict(counted, sequences_shown=0, changes=0)
    counted_first = counted
    o.begin()
    for k in range(3000):
        x = rng.choice((rng.uniform(-9, 9), rng.uniform(-120, 120), rng.uniform(-1e-6, 1e-6), rng.randrange(-70, 70) * 1.5707963267948966))
        low, high = struct.unpack('<2I', struct.pack('<d', x))
        got = struct.pack('<2I', o.run(0x4a79d5b8, low, high), o.reg(1))
        if got != struct.pack('<d', lib.sf2_sine_double(x)):
            raise RuntimeError(f'sine of {x!r} differs from the original')
        y = f32(bits(x))
        want = o.run(0x4a79da08, bits(y))
        if bits(lib.sf2_cosine(y)) != want or (arm.call('sf2_cosine', y) if not arm.hard else arm.call_float('sf2_cosine', y)) != want:
            raise RuntimeError(f'cosine of {y} differs from the original')
        counted['sines'] += 1
        counted['cosines'] += 1
    sources = {}
    for number, (location, factor, frames) in enumerate(LOCATIONS + MORE):
        digest, counted = (first, counted_first) if number < len(LOCATIONS) else (more, counted_more)
        seed = rng.randrange(1 << 64)
        o.stage(location, seed, factor)
        params = INPUT / f'assets/locations/{location}/params.xml'
        sources[params.relative_to(ROOT).as_posix()] = sha256(params.read_bytes())
        step = f32(bits(1.0 / factor))
        state = C.c_uint64(seed)
        next_at = [arm.BASE]

        def room(data):
            at = next_at[0]
            next_at[0] = (at + len(data) + 31) & ~15
            arm.fill(at + 8, len(data))
            arm.write(at + 8, data)
            return at + 8
        next_at[0] += 16
        state_at = room(struct.pack('<Q', seed))
        corners_at = room(bytes(32))
        rows, keep = [], []
        for _, effect in o.effects:
            if o.kind(effect) in (PICTURE, SEQUENCE):
                s = o.picture(effect)
                mine, words = Picture(), []
                for k, (points, (time, at)) in enumerate(zip(s['tracks'], s['clocks'])):
                    data = b''.join(struct.pack('<5f', *p) for p in points)
                    keep.append(C.create_string_buffer(data, max(len(data), 1)))
                    mine.tracks[k] = Track(C.addressof(keep[-1]) if points else None, len(points), at, f32(time))
                    words += [room(data) if points else 0, len(points), at, time]
                rest = [*(bits(v) for v in s['speed'] + s['base']), *(w for on, low, high in s['bounds'] for w in (on, bits(low), bits(high))), 0, 0, 0, 255]
                mine.rest[:] = rest
                if o.kind(effect) == SEQUENCE:
                    q, whole = o.sequence(effect), Sequence()
                    settings = (q['count'], *(f32(bits(q[k])) for k in ('speed', 'offset', 'pause')))
                    lib.sf2_scene_sequence_init(C.byref(whole), *settings)
                    whole.place = mine
                    at = room(bytes(168))
                    arm.call('sf2_scene_sequence_init', at, *settings)
                    if arm.read(at, 168)[120:] != bytes(whole.rest):
                        raise RuntimeError('ARM11 sequence settings differ from the host')
                    arm.write(at, struct.pack('<30I', *words, *rest))
                    q['shown'] = -1
                    rows.append((effect, SEQUENCE, (whole, q), at))
                    continue
                rows.append((effect, PICTURE, mine, room(struct.pack('<30I', *words, *rest))))
            elif o.kind(effect) == PARTICLES:
                rules = o.rules(effect)
                keep.append(C.create_string_buffer(rules, len(rules)))
                storage = C.create_string_buffer(PARTICLE * ROOM)
                mine = Particles()
                lib.sf2_scene_particles_init(C.byref(mine), keep[-1], storage, ROOM)
                storage_at, at = room(bytes(PARTICLE * ROOM)), room(bytes(36))
                arm.call('sf2_scene_particles_init', at, room(rules), storage_at, ROOM)
                rows.append((effect, PARTICLES, (mine, storage), (at, storage_at)))
            else:
                raise RuntimeError(f'effect of type {o.kind(effect)} in {location}')
        for frame in range(frames):
            o.update()
            for effect, kind, mine, at in rows:
                if kind in (PICTURE, SEQUENCE):
                    if kind == SEQUENCE:
                        whole, q = mine
                        mine = whole.place
                    if kind == PICTURE:
                        lib.sf2_scene_picture_update(C.byref(mine), step)
                        arm.call('sf2_scene_picture_update', at, step)
                    else:
                        lib.sf2_scene_sequence_update(C.byref(whole), step)
                        arm.call('sf2_scene_sequence_update', at, step)
                        raw = arm.read(at, 168)
                        check.same(list(whole.rest), list(struct.unpack('<12I', raw[120:])), 'sequence')
                        length, _, _, duration, count, now, rest, elapsed, following, shown, *_ = whole.rest
                        clocks, corner = o.sequence_state(effect)
                        if (now, rest, length, duration, elapsed, following) != clocks or [int(f32(w)) for w in corner[:2]] != q['pictures'][shown][1]:
                            raise RuntimeError(f'a sprite animation of {location} differs from the original in frame {frame}: {clocks} {list(whole.rest)}')
                        counted['sequences_shown'] += 1
                        counted['changes'] += shown != q['shown']
                        q['shown'] = shown
                        digest.update(bytes(whole.rest))
                    got = struct.unpack('<30I', arm.read(at, 168 if kind == SEQUENCE else 120)[:120])
                    here = [w for t in mine.tracks for w in (t.at, bits(t.time))] + list(mine.rest)
                    check.same(here, [w for k in range(4) for w in got[4 * k + 2:4 * k + 4]] + list(got[16:]), 'picture')
                    shown, times, base = o.picture_state(effect)
                    if (mine.rest[10], mine.rest[11], mine.rest[12], mine.rest[13]) != shown:
                        raise RuntimeError(f'a picture of {location} differs from the original in frame {frame}: {shown} {list(mine.rest)}')
                    if [(bits(t.time), t.at) for t in mine.tracks] != times or list(mine.rest[2:4]) != base:
                        raise RuntimeError(f'a track of {location} differs from the original in frame {frame}')
                    counted['pictures'] += 1
                    digest.update(struct.pack(f'<{len(here)}I', *here))
                else:
                    (system, storage), (system_at, storage_at) = mine, at
                    before = system.rest[1]
                    lib.sf2_scene_particles_update(C.byref(system), step, C.byref(state))
                    arm.call('sf2_scene_particles_update', system_at, step, state_at)
                    count = system.rest[1]
                    check.same(list(system.rest), list(struct.unpack('<7I', arm.read(system_at, 36)[8:])), 'particle system')
                    check.same(storage.raw[:PARTICLE * count], arm.read(storage_at, PARTICLE * ROOM)[:PARTICLE * count], 'particles')
                    records, waiting, quads = o.particles(effect)
                    if len(records) != count or waiting != system.rest[4] or system.rest[6]:
                        raise RuntimeError(f'number of particles of {location} differs from the original in frame {frame}: {len(records)} {count}')
                    for k, record in enumerate(records):
                        words = struct.unpack_from('<47I', storage.raw, PARTICLE * k)
                        if [record[i] for i in ORDER] != list(words[:43]):
                            bad = [(hex(i), f32(record[i]), f32(w)) for i, w in zip(ORDER, words) if record[i] != w]
                            raise RuntimeError(f'a particle of {location} differs from the original in frame {frame}: {bad[:6]}')
                        corners = C.create_string_buffer(32)
                        lib.sf2_scene_particle_corners(C.byref(storage, PARTICLE * k), corners)
                        arm.call('sf2_scene_particle_corners', storage_at + PARTICLE * k, corners_at)
                        check.same(corners.raw, arm.read(corners_at, 32), 'corners')
                        quad = struct.unpack('<24I', quads[k])
                        if [quad[i] for i in CORNERS] != list(struct.unpack('<8I', corners.raw)) or any(quad[i] != words[46] for i in (3, 9, 15, 21)):
                            raise RuntimeError(f'corners of a particle of {location} differ from the original in frame {frame}')
                    counted['particles'] += count
                    counted['born'] += max(0, count - before)
                    counted['most'] = max(counted['most'], count)
                    digest.update(storage.raw[:PARTICLE * count])
            if state.value != o.random_state() or struct.pack('<Q', state.value) != arm.read(state_at, 8):
                raise RuntimeError(f'the random generator differs from the original in {location}')
            counted['frames'] += 1
        check.settle()
        counted['sequences'] += 1
        if not rows:
            raise RuntimeError(f'{location} has no effects')
    check.report(first, ['0x4a42b458', '0x4a42c83c', '0x4a18a7a0', '0x4a18b618', '0x4a04dc70', '0x4a04d2a0', '0x4a04c9b8', '0x4a185ef8', '0x4a051f04', '0x4a189adc', '0x4a151758', '0x4a01bc90', '0x4a7ab21c', '0x4a79d5b8', '0x4a79da08', '0x4a79dc2c'],
                 {'Sf2ScenePoint': 20, 'Sf2ScenePicture': 120, 'Sf2SceneParticleRules': 300, 'Sf2SceneParticle': PARTICLE, 'Sf2SceneParticles': 36},
                 ['SimpleEffect of Type Picture and Sequention, NewParticleEffect and ParticleEffect of emitterType 0 without tiles',
                  'The caller gives room for the particles; the original has room for capacity of them',
                  'The state of rand is a fixture: the original seeds it from the clock',
                  'Pixels are drawn by citro2d, not by the original renderer'],
                 **counted_first, **{'more_' + k: v for k, v in counted_more.items()}, more_sha256=more.hexdigest(), more_layouts={'Sf2SceneSequence': 168},
                 locations=[l for l, _, _ in LOCATIONS], more_locations=[l for l, _, _ in MORE], sources=sources)


if __name__ == '__main__':
    main()
