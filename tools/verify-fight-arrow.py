#!/usr/bin/env python3
"""The arrow under the player vs original ARM, host and ARM11.

Whole frames 0x4a3f0938 on the bamboo_grove of the original loader; after each of them the place
and the opacity of the arrow node and its frame counter match bit for bit.
"""
import ctypes as C
import hashlib
import importlib.util
import random
import struct
import xml.etree.ElementTree as ElementTree

from sf2_fight_hud_oracle import POSITION, SCALE, SETTINGS, SIZE, bits, f32
from sf2_fight_scene_oracle import OriginalFightScene
from sf2_hud_check import Check
from sf2_recovery import ROOT

spec = importlib.util.spec_from_file_location('verify_fight_camera', ROOT / 'tools/verify-fight-camera.py')
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)
ARROW, FLASHING = 16, 0x4a8f4074


def main():
    check = Check('fight-arrow', __doc__, extra=('fight_camera', 'camera_follow', 'sine'))
    lib, arm, o, F = check.lib, check.arm, OriginalFightScene(), C.c_float
    lib.sf2_fight_scene_init.argtypes = [C.c_void_p] + [F] * 5
    lib.sf2_fight_camera_init.argtypes = [C.c_void_p, C.POINTER(V.Vec3)]
    lib.sf2_fight_camera_step.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(V.Vec3), C.POINTER(V.Vec3), F, F]
    lib.sf2_fight_arrow_step.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, F, C.c_int32]
    scene, camera, arrow = C.create_string_buffer(V.SCENE), C.create_string_buffer(V.CAMERA), C.create_string_buffer(ARROW)
    scene_at, camera_at, arrow_at = (arm.BASE + 0x100 * k for k in range(3))
    flashing = int(next(ElementTree.parse(SETTINGS).getroot().iter('ArrowFlashingFrames')).get('Value'))
    counted, digest = dict(sequences=0, frames=0, turns=0, dark=0, bright=0), hashlib.sha256()
    for sequence in range(6):
        rng = random.Random(1000109 + sequence)
        controller, view, location = o.start()
        o.put(FLASHING, flashing)
        hud = f32(bits(240 / 768.0))
        size = [f32(o.read32(location + k)) for k in (0x38, 0x3c, 0x2c)]
        lib.sf2_fight_scene_init(scene, *size, 400.0, 240.0)
        start = V.Vec3(*(f32(w) for w in o.words(controller + 0x1b8 + 0xc, 3)))
        lib.sf2_fight_camera_init(camera, start)
        C.memset(arrow, 0, ARROW)
        arm.fill(arrow_at, ARROW)
        arm.write(arrow_at, bytes(ARROW))
        node = o.read32(view + 0x640)
        for a, b, pivot, _ in V.walk(rng, sequence % 3):
            o.place(a, b, pivot)
            o.run(0x4a3f0938, controller)
            lib.sf2_fight_camera_step(camera, scene, V.Vec3(*a), V.Vec3(*b), pivot[0], hud)
            lib.sf2_fight_arrow_step(arrow, camera, scene, pivot[0], flashing)
            arm.write(scene_at, scene.raw)
            arm.write(camera_at, camera.raw)
            arm.call('sf2_fight_arrow_step', arrow_at, camera_at, scene_at, *((pivot[0], flashing)))
            check.same(arrow.raw, arm.read(arrow_at, ARROW), 'arrow')
            frame, x, y, alpha = struct.unpack('<4I', arrow.raw)
            got = (o.read32(view + 0x64c), *o.words(node + POSITION, 2), o.run(o.read32(o.read32(node) + 0x19c), node) & 0xff)
            if got != (frame, x, y, alpha):
                raise RuntimeError(f'arrow differs from the original in frame {counted["frames"]}: {got[0]} {[f32(w) for w in got[1:3]]} {got[3]}; '
                                   f'{frame} {[f32(x), f32(y)]} {alpha}')
            counted['frames'] += 1
            counted['turns'] += frame == 1
            counted['dark'] += alpha == 127
            counted['bright'] += alpha == 255
            digest.update(arrow.raw)
        if [f32(w) for w in o.words(node + SCALE, 2)] != [1.0, 1.0] or [f32(w) for w in o.words(node + SIZE, 2)] != [120.0, 19.0]:
            raise RuntimeError('size of the arrow differs from the original')
        check.settle()
        counted['sequences'] += 1
    check.report(digest, ['0x4a42b458', '0x4a4ac208', '0x4a3f0938', '0x4a4a9868', '0x4a79d5b8', '0x4a67dfe8'], {'Sf2FightArrow': ARROW},
                 ['The camera of the port moves the arrow; verify-fight-camera checks it against the same frames',
                  'When the arrow is shown (0x4a3f0db8 with the scene) is decided by the caller',
                  'Positions of the models and of NPivot are fixtures'], **counted, flashing_frames=flashing)


if __name__ == '__main__':
    main()
