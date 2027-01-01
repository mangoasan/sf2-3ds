"""Genuine ARM effects of a location: the objects the original loader 0x4a42b458 builds from
params.xml and the particle files, updated by whole 0x4a42c83c of every layer.

The files of a location of a later zone come with the pack of the zone: the original mounts ZONE_2.dz into the same tree, here it is
unpacked/ZONE_2 (PACKS, tools/sf2_roots.py). A name is looked up in the files of the program first; no name is in both.

Added fixtures: the state of rand 0x4a7ab21c (a block of the C library behind 0x4a8f0178), the
time factor 0x4a8f414c.
"""
import struct

from sf2_fight_hud_oracle import ASSETS, POSITION, SCALE, SIZE, bits, f32
from sf2_fight_scene_oracle import OriginalFightScene
from sf2_roots import PICTURES

FACTOR, LIBRARY = 0x4a8f414c, 0x4a8f0178
PACKS = PICTURES
PICTURE, SEQUENCE, PARTICLES = 0, 1, 2
STILL = 0x4a8a7a10                      # vtable of the particles of a ParticleEffect: without waves
RECORD = 0xd8
# (first word, count) of the particle object -> Sf2SceneParticleRules, in its order
RULES = ((0x260, 1), (0x1dc, 1), (0x264, 1), (0x1e8, 2), (0x1f0, 2), (0x1f8, 2), (0x10c, 2), (0x11c, 2), (0x114, 2),
         (0x200, 2), (0x208, 2), (0x250, 2), (0x258, 2), (0x104, 2), (0x210, 4), (0x220, 4), (0x230, 4), (0x240, 4), (0x278, 4),
         (0x128, 4), (0x158, 4), (0x188, 2), (0x138, 4), (0x168, 4), (0x190, 1), (0x194, 1), (0x148, 4), (0x178, 4), (0x198, 2))
ZERO = (0x1e0, 0x1e4, 0x1a0, 0x274, 0x294, 0x2a8, 0x1c4)      # source place, tiles, radius mode, batch: not in the port


class OriginalSceneEffects(OriginalFightScene):
    RANGES = ((0x4a18a7a0, 0x4a18afd0), (0x4a04c9b8, 0x4a04d2a0), (0x4a04d2a0, 0x4a04d9e0), (0x4a185ef8, 0x4a1863f0), (0x4a42c83c, 0x4a42c8ac),
              (0x4a151758, 0x4a151868), (0x4a01bc90, 0x4a01bdd0), (0x4a051f04, 0x4a052184))

    def __init__(self):
        super().__init__()
        for address in (0x4a721664, 0x4a7210b4):            # glBufferSubData, glDeleteBuffers: more vertex buffer services
            self.hook(address, lambda: self.leave(0))

    def find(self, name):
        return super().find(name) or next((p / name for p in PACKS if (p / name).is_file()), None)

    def texture(self, name):
        """The textures of a pack go by their whole path."""
        path = None if (ASSETS / name).is_file() else self.find(name)
        return super().texture(str(path) if path else name)

    def stage(self, name, seed=1, factor=1):
        self.controller, self.view, self.location = self.start(name)
        library = self.read32(self.read32(LIBRARY)) if self.read32(LIBRARY) else 0
        if not library:
            raise RuntimeError('the C library has no state')
        self.random = library + 0xa8
        self.put(self.random, seed & 0xffffffff, seed >> 32)
        self.put(FACTOR, factor)
        begin, end = self.words(self.read32(self.location + 0x64), 2)
        self.layers = self.words(begin, (end - begin) // 4)
        self.effects = []
        for k, layer in enumerate(self.layers):
            first, last = self.words(layer + 0x140, 2)
            self.effects += [(k, at) for at in (self.words(first, (last - first) // 4) if first else [])]

    def update(self):
        for layer in self.layers:
            self.run(0x4a42c83c, layer)

    def random_state(self):
        low, high = self.words(self.random, 2)
        return high << 32 | low

    def kind(self, effect):
        return self.read32(effect + 0x18)

    # ------------------------------------------------------------ pictures
    def track(self, effect, offset):
        begin, end = self.words(effect + offset, 2)
        return [tuple(f32(w) for w in self.words(begin + 20 * k, 5)) for k in range((end - begin) // 20)] if begin else []

    def clocks(self, effect):
        """(bits of the time, index of the Point) of the same tracks."""
        return [tuple(self.words(effect + at, 2)) for at in (0x2c, 0x40, 0x78, 0x64)]

    def picture(self, effect):
        """Settings of a picture: tracks X, Y, angle, opacity with their clocks (Offset); speeds and base; bounds."""
        bounds = []
        for at in (0x80, 0x8c):
            bounds.append((int(self.uc.mem_read(effect + at, 1)[0] != 0), *(f32(w) for w in self.words(effect + at + 4, 2))))
        return dict(tracks=[self.track(effect, at) for at in (0x20, 0x34, 0x6c, 0x58)], clocks=self.clocks(effect),
                    speed=[f32(w) for w in self.words(effect + 0x48, 2)], base=[f32(w) for w in self.words(effect + 0x50, 2)], bounds=bounds)

    def picture_state(self, effect):
        """bits of x, y, angle, the opacity byte, then (time, index) of every track, base."""
        sprite = self.read32(effect + 4)
        times = self.clocks(effect)
        return (*self.words(sprite + POSITION, 2), self.read32(sprite + 0x14), self.run(self.read32(self.read32(sprite) + 0x19c), sprite) & 0xff), times, self.words(effect + 0x50, 2)

    # ------------------------------------------------------------ sprite animations
    def sequence(self, effect):
        """count of pictures, speed (frames of the fight for each), offset, pause; pictures: (texture object, corner in the atlas) in order.
        The place and what moves it: picture."""
        animation = self.read32(self.read32(effect + 0x1c) + 0x2c)
        frames = [self.read32(one + 0x14) for one in self.members(self.read32(animation + 0x20))]
        speed = round(f32(self.read32(animation + 0x18)) * 60.0, 3)
        if bits(f32(bits(speed)) / 60.0) != self.read32(animation + 0x18) or bits(1.0 + f32(bits(speed)) * len(frames)) != self.read32(effect + 0x9c):
            raise RuntimeError('speed of a sprite animation')
        return dict(count=len(frames), speed=speed, offset=f32(self.read32(effect + 0x10)), pause=f32(self.read32(effect + 0xa4)),
                    pictures=[(self.read32(k + 0x58), [int(f32(w)) for w in self.words(k + 0x24, 2)]) for k in frames])

    def members(self, array):
        count, _, items = self.words(self.read32(array + 0x14), 3)
        return self.words(items, count)

    def sequence_state(self, effect):
        """bits of at, rest, duration and elapsed of the animation, the next picture, then the corner of the one shown."""
        action, sprite = self.read32(effect + 0x1c), self.read32(effect + 4)
        return (*(self.read32(effect + k) for k in (0x98, 0xa0, 0x9c)), *self.words(action + 0x20, 2), self.read32(action + 0x34)), self.words(sprite + 0x138, 4)

    # ------------------------------------------------------------ particles
    def still(self, effect):
        return self.read32(self.read32(effect + 8)) == STILL

    def rules(self, effect):
        at, still = self.read32(effect + 8), self.still(effect)
        for offset in ZERO:
            if self.read32(at + offset):
                raise RuntimeError(f'a particle file uses +{offset:#x}')
        if self.read32(at + 0x28c) != (2 if still else 1):
            raise RuntimeError('particles are not relative to their layer')
        if still and any(self.read32(at + k) for k in range(0x128, 0x1a0, 4)):
            raise RuntimeError('a ParticleEffect with waves')
        return b''.join(bytes(self.uc.mem_read(at + offset, 4 * count)) for offset, count in RULES)

    def particles(self, effect):
        """(records of the living particles, waiting time bits, quads)."""
        at = self.read32(effect + 8)
        count, first, quads = self.read32(at + 0x1d8), self.read32(at + 0x1b8), self.read32(at + 0x298)
        return ([self.words(first + RECORD * k, RECORD // 4) for k in range(count)], self.read32(at + 0x1bc),
                [bytes(self.uc.mem_read(quads + 0x60 * k, 0x60)) for k in range(count)])
