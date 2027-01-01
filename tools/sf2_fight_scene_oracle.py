"""Genuine ARM scene of a fight: the location loader 0x4a42b458 on params.xml, the view
0x4a4ac4a8 / 0x4a4ac208 with its layers, the controller 0x4a3f1154 and its whole frame
0x4a3f0938 (timers, camera 0x4a3f0730, layers 0x4a4a9868, shake 0x4a4aa840), from entry
to return, on the runtime and service boundary of OriginalFightHud.

More services: 0x4a1cfb4c gives the genuine bytes of params.xml to the original XML
parser; fopen/fread/fseek/fclose read particle files. Fixtures: CameraSettings of
internalSettings.xml, the friction defaults, the texture quality 0x4a67d6e0 (-1: the
pack in use), the screen 400 x 240, two models and the node NPivot holding positions.
"""
from sf2_recovery import INPUT
from sf2_fight_hud_oracle import ASSETS, OBJECTS, SCRATCH, OriginalFightHud, bits

SCREEN, SCREEN_PIXELS, HUD_SCALE, CAMERA_SETTINGS, CAMERA_GUARD = 0x4a8fa4e8, 0x4a8fa4a8, 0x4a8f3f1c, 0x4a90cd44, 0x4a90cd40
MODELS = OBJECTS + 0x6000


class OriginalFightScene(OriginalFightHud):
    RANGES = ((0x4a3f0660, 0x4a3f0cc0), (0x4a48c450, 0x4a48c600), (0x4a4a9708, 0x4a4a9bd0), (0x4a4aa840, 0x4a4aa8c0), (0x4a4ac208, 0x4a4ac380))

    def __init__(self):
        super().__init__()
        self.handles = {}
        for address, body in ((0x4a1cfb4c, self._document), (0x4a7a7450, self._open), (0x4a7a7824, self._read), (0x4a7a7860, self._seek),
                              (0x4a7a69e4, lambda: self.leave(0)), (0x4a67d6e0, lambda: self.leave(0xffffffff)),
                              (0x4a683720, lambda: self.leave(OBJECTS + 0x9000)), (0x4a683758, lambda: self.leave(OBJECTS + 0x9004))):
            self.hook(address, body)

    def find(self, name):
        return next((p for p in (INPUT / name, INPUT / 'assets' / name, ASSETS / name) if p.is_file()), None)

    def _document(self):
        data = self.find(self.text(self.reg(0))).read_bytes()
        at = self.arena(len(data) + 1)
        self.uc.mem_write(at, data + b'\0')
        self.put(self.reg(1), at, at + len(data), at + len(data) + 1)
        self.leave(len(data))

    def _file_data(self):
        name = self.text(self.reg(1))
        if self.find(name) is None:         # neural_network_sparks.plist is in no pack of 1.9.38: no data, the original goes on without the sparks
            self.put(self.reg(3), 0)
            return self.leave(0)
        data = self.find(name).read_bytes()
        self.files.append(name)
        at = self.arena(len(data) + 1)
        self.uc.mem_write(at, data + b'\0')
        self.put(self.reg(3), len(data))
        self.leave(at)

    def _open(self):
        path = self.find(self.text(self.reg(0)))
        if path:
            self.handles[0x7000 + len(self.handles)] = [path.read_bytes(), 0]
        self.leave(0x7000 + len(self.handles) - 1 if path else 0)

    def _read(self):
        buffer, size, count, handle = (self.reg(i) for i in range(4))
        row = self.handles[handle]
        data = row[0][row[1]:row[1] + size * count]
        row[1] += len(data)
        self.uc.mem_write(buffer, data)
        self.leave(len(data) // size if size else 0)

    def _seek(self):
        row = self.handles[self.reg(0)]
        row[1] = self.reg(1) + (0, row[1], len(row[0]))[self.reg(2)]
        self.leave(0)

    def start(self, name='bamboo_grove', screen=(400, 240)):
        """(controller, view, location record)."""
        self.begin()
        self.put(SCREEN_PIXELS, *screen)
        hud = screen[1] / 768.0
        self.put(HUD_SCALE, bits(hud))
        self.put(SCREEN, bits(screen[0] / hud), bits(768.0))
        self.put(CAMERA_GUARD, 1)
        self.string(CAMERA_SETTINGS, b'COM')
        self.string(CAMERA_SETTINGS + 0xc, b'NPivot')
        self.put(CAMERA_SETTINGS + 0x18, bits(100.0), bits(50.0), bits(1100.0))
        self.put(OBJECTS + 0x9000, bits(0.2), bits(0.2))
        self.uc.mem_write(SCRATCH, name.encode() + b'\0')
        self.uc.mem_write(SCRATCH + 0x40, b'music\0')
        location = self.arena(0x84)
        self.run(0x4a42c134, location, SCRATCH, SCRATCH + 0x40)
        self.run(0x4a42b458, location)
        controller = self.arena(0x230)
        self.run(0x4a3f1154, controller)
        self.run(0x4a3f04c0, controller, location)
        view = self.read32(controller + 0x14c)
        viewer = self.run(0x4a4ab314, view)
        self.put(viewer + 0x15c, MODELS, MODELS + 0x400)
        self.put(controller + 0x200, MODELS + 0x800)
        return controller, view, location

    def place(self, first, second, pivot):
        for at, p in ((MODELS + 0x94, first), (MODELS + 0x494, second), (MODELS + 0x800, pivot)):
            self.put(at + 0xc, *(bits(v) for v in p))
