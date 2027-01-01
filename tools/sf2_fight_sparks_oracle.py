"""Genuine ARM flashes and drops of a hit, on the scene of OriginalFightScene.

A flash goes through 0x4a497348 (what 0x4a40fab0 leaves in the model) and the whole HitEffect
Action 0x4a4540a8 -> 0x4a496444 -> 0x4a40a31c -> 0x4a4aa12c with the original animation loader
0x4a153110 on the original plist files; the pictures change in the whole action manager
0x4a0236b4; 0x4a4ab514 ends the flash. The drops go through 0x4a3f0e18, whole frames
0x4a3f0938 (0x4a4aa2e8) and 0x4a3f0cc0 (0x4a4aa7b0).

Added fixtures: the axis (1, 0, 0) of 0x4a905c84 (a static constructor of the original sets
it), the fight 0x4a902364 whose +0x28c is the controller, a model that holds only
+0x6b4..+0x6d0 and +0x770, an Action that holds only its FileName, the node of the flash
running (+0xd8: the scene of the original is on the stage), seconds of a tick.
"""
import plistlib
import re

from sf2_fight_hud_oracle import ASSETS, POSITION, SCALE, SCRATCH, bits, f32
from sf2_fight_scene_oracle import OriginalFightScene

FOLDER = 'textures/effects/fight/'
RANDOM, AXIS, FIGHT = 0x4a8faea0, 0x4a905c84, 0x4a902364
ROTATION, RECT = 0x14, 0x138


def clip_rows(name):
    """Frames of one flash in their order: plist rows NAME_1.png, NAME_2.png..."""
    rows = plistlib.loads((ASSETS / (FOLDER + name + '.plist')).read_bytes())['frames']
    out = [rows[f'{name}_{k}.png'] for k in range(1, len(rows) + 1)]
    return out


def numbers(text):
    return [int(v) for v in re.findall(r'-?\d+', text)]


class OriginalFightSparks(OriginalFightScene):
    RANGES = ((0x4a3f0e00, 0x4a3f0e4c), (0x4a40a31c, 0x4a40a34c), (0x4a496444, 0x4a4964bc), (0x4a497348, 0x4a497388), (0x4a4aa12c, 0x4a4aa690),
              (0x4a4aa6a8, 0x4a4aa780), (0x4a4aa7b0, 0x4a4aa840), (0x4a4ab514, 0x4a4ab55c), (0x4a0236b4, 0x4a023800), (0x4a0221a0, 0x4a022400))

    def stage(self, name='bamboo_grove', state=1):
        self.controller, self.view, self.location = self.start(name)
        self.sprite = self.read32(self.view + 0x78c)
        self.manager = self.read32(self.sprite + 0xd4)
        self.uc.mem_write(self.sprite + 0xd8, b'\1')
        self.vector(AXIS, (1.0, 0.0, 0.0))
        self.put(FIGHT, self.controller - 0x28c)
        self.put(RANDOM, state)
        self.model, self.action = self.arena(0x800), self.arena(0x40)
        self.place((868.0, -94.0, 0.0), (1068.0, -94.0, 0.0), (868.0, -94.0, 0.0))

    def vector(self, at, values):
        self.put(at, *(bits(v) for v in values))

    def flash(self, name, point, direction, delay, scale):
        self.vector(SCRATCH + 0x100, point)
        self.vector(SCRATCH + 0x110, direction)
        self.run(0x4a497348, self.model, SCRATCH + 0x100, SCRATCH + 0x110, bits(delay))
        self.put(self.model + 0x770, bits(scale))
        self.string(self.action + 0x1c, name.encode())
        self.run(0x4a4540a8, self.action, self.model)

    def tick(self, seconds):
        self.run(0x4a0236b4, self.manager, bits(seconds))

    def settle(self):
        self.run(0x4a4ab514, self.view)

    def picture(self):
        """(clip name or None, frame numbers) of the node: some rows of a clip are the same picture."""
        texture = next(n for n, at in self.textures.items() if at == self.read32(self.sprite + 0x134))
        if not texture.startswith(FOLDER):
            return None, [0]
        name = texture[len(FOLDER):-4]
        corner = [int(f32(w)) for w in self.words(self.sprite + RECT, 2)]
        found = [(k, row) for k, row in enumerate(clip_rows(name), 1) if numbers(row['frame'])[:2] == corner]
        if not found or any(row != found[0][1] for _, row in found):
            raise RuntimeError(f'frames of {name} share a corner')
        return name, [k for k, _ in found]

    def node(self):
        """visible, bits of x, y, scale, rotation."""
        x, y = self.words(self.sprite + POSITION, 2)
        sx, sy = self.words(self.sprite + SCALE, 2)
        rx, ry = self.words(self.sprite + ROTATION, 2)
        if sx != sy or rx != ry:
            raise RuntimeError('the flash is stretched or skewed')
        return self.visible(self.sprite), x, y, sx, rx

    def ask_drops(self, point, impulse):
        self.vector(SCRATCH + 0x100, point)
        self.vector(SCRATCH + 0x110, impulse)
        self.run(0x4a3f0e18, self.controller, SCRATCH + 0x100, SCRATCH + 0x110, 4)

    def drops(self):
        begin, end = self.words(self.view + 0x630, 2)
        return self.words(begin, (end - begin) // 4) if end > begin else []
