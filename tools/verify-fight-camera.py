#!/usr/bin/env python3
"""Camera of a fight, shake of a hit and the layers of the location vs original ARM.

The original loader builds bamboo_grove; every frame runs the original 0x4a3f0938 from
entry to return, hits call the original 0x4a3f0660. After each frame the camera and its
target, the timers, the scale, the shift, the shake and the place and scale of every
layer match bit for bit, on the host and on ARM11.
"""
import ctypes as C
import hashlib
import random
import struct
import xml.etree.ElementTree as ElementTree

from sf2_recovery import INPUT, ROOT, sha256
from sf2_fight_hud_oracle import OBJECTS, POSITION, SCALE, SETTINGS, bits, f32
from sf2_fight_scene_oracle import OriginalFightScene
from sf2_hud_check import Check

SCENE, CAMERA, SHAKE, PLACE = 40, 124, struct.Struct('<4f2i'), 12
PARAMS = INPUT / 'assets/locations/bamboo_grove/params.xml'
FIELDS = ('CriticalHit', 'HeadHit', 'Shock')


class Vec3(C.Structure):
    _fields_ = [('x', C.c_float), ('y', C.c_float), ('z', C.c_float)]


def effects():
    rows = {r.get('Type'): r for r in ElementTree.parse(SETTINGS).getroot().iter('HitEffect')}
    return [SHAKE.pack(*(float(rows[n].get(k)) for k in ('AmplitudeX', 'AmplitudeY', 'FrequencyX', 'FrequencyY')),
                       int(rows[n].get('PauseTime')), int(rows[n].get('EffectTime'))) for n in FIELDS]


def walk(rng, kind):
    """Positions of both fighters, the pivot and the hit effect (or None) of each frame."""
    a, b = [868.0, -94.0, 0.0], [1068.0, -94.0, 0.0]
    va, vb = 0.0, 0.0
    for frame in range(420):
        if frame % 30 == 0:
            va, vb = (rng.uniform(-v, v) for v in ((6, 6), (25, 25), (4, 9))[kind])
        for p, v in ((a, va), (b, vb)):
            p[0] = min(1936.0, max(0.0, C.c_float(p[0] + v + rng.uniform(-0.5, 0.5)).value))
            p[1] = C.c_float(-94.0 - abs(rng.gauss(0, 4 if kind else 1)) * (frame % 60 < 20)).value
            p[2] = C.c_float(rng.uniform(-3, 3)).value
        if kind == 1 and frame % 140 == 139:                    # thrown across the arena
            b[0] = rng.uniform(0, 1936)
        hit = rng.randrange(3) if rng.random() < 0.02 else None
        if not kind and frame in (0, 100, 200):                 # each effect once, undisturbed
            hit = frame // 100
        elif not kind:
            hit = None
        yield tuple(a), tuple(b), (C.c_float(a[0] + rng.uniform(-20, 20)).value, a[1], 0.0), hit


def main():
    check = Check('fight-camera', __doc__, extra=('camera_follow', 'sine'))
    lib, arm, o = check.lib, check.arm, OriginalFightScene()
    F = C.c_float
    lib.sf2_fight_scene_init.argtypes = [C.c_void_p] + [F] * 5
    lib.sf2_fight_camera_init.argtypes = [C.c_void_p, C.POINTER(Vec3)]
    lib.sf2_fight_camera_shake.argtypes = [C.c_void_p, C.c_char_p]
    lib.sf2_fight_camera_step.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(Vec3), C.POINTER(Vec3), F, F]
    lib.sf2_fight_camera_layer.argtypes = [C.c_void_p, C.c_void_p, F, C.c_uint32, C.c_void_p]
    scene, camera, place = C.create_string_buffer(SCENE), C.create_string_buffer(CAMERA), C.create_string_buffer(PLACE)
    shakes = effects()
    scene_at, camera_at, place_at, vec_at, shake_at = (arm.BASE + 0x100 * k for k in range(5))
    vec = lambda v, k: arm.write(vec_at + 16 * k, struct.pack('<3f', *v)) or vec_at + 16 * k
    lib.sf2_sine.argtypes, lib.sf2_sine.restype = [F], F
    angles = {f32(bits(f32(bits(f)) * k)) for f in (1.1, 1.0) for k in range(91)} | {f32(bits(random.Random(7 + k).uniform(0, 99))) for k in range(4000)}
    for angle in sorted(angles):
        want = o.run(0x4a79dc2c, bits(angle))
        if bits(lib.sf2_sine(angle)) != want or (arm.call('sf2_sine', angle) if not arm.hard else arm.call_float('sf2_sine', angle)) != want:
            raise RuntimeError(f'sine of {angle} differs from the original')
    counted = dict(sines=len(angles), sequences=0, frames=0, hits=0, standing_frames=0, layers=0, far_frames=0, shaken_frames=0)
    digest = hashlib.sha256()
    for sequence in range(9):
        rng = random.Random(1000109 + sequence)
        screen = ((400, 240), (320, 240), (800, 480))[sequence // 3]
        controller, view, location = o.start(screen=screen)
        hud = f32(bits(screen[1] / 768.0))
        width, height, floor = (f32(o.read32(location + k)) for k in (0x38, 0x3c, 0x2c))
        lib.sf2_fight_scene_init(scene, width, height, floor, *map(float, screen))
        arm.fill(scene_at, SCENE)
        arm.call('sf2_fight_scene_init', scene_at, width, height, floor, *map(float, screen))
        check.same(scene.raw, arm.read(scene_at, SCENE), 'scene')
        s = struct.unpack('<10f', scene.raw)
        if [bits(s[k]) for k in (9, 8, 6, 7)] != o.words(view + 0x7ac, 4):
            raise RuntimeError(f'scene differs from the original: {s}')
        start = Vec3(*(f32(w) for w in o.words(controller + 0x1b8 + 0xc, 3)))
        lib.sf2_fight_camera_init(camera, start)
        arm.fill(camera_at, CAMERA)
        arm.call('sf2_fight_camera_init', camera_at, vec((start.x, start.y, start.z), 0))
        first, last = o.words(o.read32(location + 0x64), 2)
        layers = [(n, f32(o.read32(n + 0x130)), int(o.read32(n + 0x12c) == 2 or bool(o.uc.mem_read(n + 0x154, 1)[0])))
                  for n in o.words(first, (last - first) // 4)]
        counted['sequences'] += 1
        for a, b, pivot, hit in walk(rng, sequence % 3):
            if hit is not None:
                amplitude_x, amplitude_y, frequency_x, frequency_y, pause, effect = SHAKE.unpack(shakes[hit])
                payload = OBJECTS + 0x9100 + 0x40 * hit
                o.string(payload, FIELDS[hit].encode())
                o.put(payload + 0xc, pause, effect, *(bits(v) for v in (amplitude_x, amplitude_y, frequency_x, frequency_y)))
                o.run(0x4a3f0660, controller, payload)
                lib.sf2_fight_camera_shake(camera, shakes[hit])
                arm.write(shake_at, shakes[hit])
                arm.call('sf2_fight_camera_shake', camera_at, shake_at)
                counted['hits'] += 1
            o.place(a, b, pivot)
            o.run(0x4a3f0938, controller)
            lib.sf2_fight_camera_step(camera, scene, Vec3(*a), Vec3(*b), pivot[0], hud)
            arm.call('sf2_fight_camera_step', camera_at, scene_at, vec(a, 0), vec(b, 1), pivot[0], hud)
            check.same(camera.raw, arm.read(camera_at, CAMERA), 'camera')
            w = struct.unpack('<31I', camera.raw)
            mine = [*w[0:6], *w[8:14], w[16], w[17], w[18], w[19], w[20], w[27], w[28]]
            got = [*o.words(controller + 0x174 + 0xc, 6), *o.words(controller + 0x1b8 + 0xc, 6), o.read32(controller + 0x210),
                   o.read32(controller + 0x214), o.read32(controller + 0x218), o.read32(controller + 0x21c), o.read32(controller + 0x220),
                   o.read32(view + 0x7a8), o.read32(view + 0x7bc)]
            if mine != got:
                raise RuntimeError(f'camera differs from the original in frame {counted["frames"]}: '
                                   f'{[f32(v) for v in got]} {[f32(v) for v in mine]}')
            at = [f32(v) for v in o.words(view + POSITION, 2)]
            want = [C.c_float(screen[k] // 2 + f32(w[29 + k])).value for k in (0, 1)]
            if w[18] and [bits(v) for v in at] != [bits(v) for v in want]:
                raise RuntimeError(f'shake differs from the original: {at} {want}')
            for node, factor, scales in layers:
                lib.sf2_fight_camera_layer(camera, scene, factor, scales, place)
                arm.fill(place_at, PLACE)
                arm.call('sf2_fight_camera_layer', camera_at, scene_at, factor, scales, place_at)
                check.same(place.raw, arm.read(place_at, PLACE), 'layer')
                x, y, scale = struct.unpack('<3I', place.raw)
                if o.words(node + POSITION, 2) != [x, y] or o.words(node + SCALE, 2) != [scale] * 2:
                    raise RuntimeError(f'layer {factor} differs from the original')
                counted['layers'] += 1
                digest.update(place.raw)
            digest.update(camera.raw)
            counted['frames'] += 1
            counted['standing_frames'] += w[16]
            counted['shaken_frames'] += w[18]
            counted['far_frames'] += abs(a[0] - b[0]) > 800
    check.report(digest, ['0x4a42c134', '0x4a42b458', '0x4a3f1154', '0x4a3f04c0', '0x4a4ac4a8', '0x4a4ac208', '0x4a3f0938', '0x4a3f0660',
                          '0x4a48c488', '0x4a4959c8', '0x4a3f0730', '0x4a48c510', '0x4a4a9868', '0x4a21bd78', '0x4a4aa840', '0x4a79dc2c', '0x4a7a19f4', '0x4a7a335c', '0x4a7a2a58'],
                 {'Sf2FightScene': SCENE, 'Sf2FightCamera': CAMERA, 'Sf2FightHitShake': 24, 'Sf2FightLayerPlace': PLACE},
                 ['Zoom Actions (+0x224), blood (+0x148) and the arrow over the player are not part of the step',
                  'Positions of the models and of NPivot are fixtures; CameraSettings 100 / 50 / 1100 are those of internalSettings.xml'],
                 **counted, location='bamboo_grove', params_sha256=sha256(PARAMS.read_bytes()), params=PARAMS.relative_to(ROOT).as_posix())


if __name__ == '__main__':
    main()
