"""Genuine ARM calls of the sound layer: 0x4a2302e8 with 0x4a00311c and the WAV
loader 0x4a002184, 0x4a22e110, 0x4a22e068, from entry to return.

Service boundary: the heap and C++ runtime of OriginalFightHud; fopen 0x4a7a7450,
fread 0x4a7a7824, fseek 0x4a7a7860, fclose 0x4a7a69e4 on the genuine bytes of
assets/sounds; s3eSound (free channel, set int, play, stop, error) and
s3eAudioRegister record their arguments and return the given channel.
Fixtures: the folder string 0x4a8fb1cc and the suffix 0x4a8fb1e4.
"""
from pathlib import Path

from sf2_recovery import INPUT
from sf2_fight_hud_oracle import SCRATCH, OriginalFightHud, bits

SOUNDS = INPUT / 'assets/sounds'
PLAY, STOP, STOP_LOOPS = 0x4a2302e8, 0x4a22e110, 0x4a22e068
FOLDER, SUFFIX = 0x4a8fb1cc, 0x4a8fb1e4


class OriginalSound(OriginalFightHud):
    RANGES = ((0x4a002184, 0x4a00226c), (0x4a002d54, 0x4a0030e0), (0x4a00311c, 0x4a003778), (0x4a22d9f0, 0x4a22db60),
              (0x4a22dcc0, 0x4a22df00), (0x4a22e068, 0x4a22e200), (0x4a22f624, 0x4a22fda0), (0x4a22fdc8, 0x4a2302b0), (PLAY, 0x4a230620))

    def __init__(self):
        super().__init__()
        self.calls, self.opened, self.free, self.handles = [], [], lambda: 0, {}
        for address, body in ((0x4a7a7450, self._open), (0x4a7a7824, self._read), (0x4a7a7860, self._seek), (0x4a7a69e4, lambda: self.leave(0)),
                              (0x4a000ea8, self._free), (0x4a000ac4, self._set), (0x4a000cec, self._play), (0x4a000a64, self._stop),
                              (0x4a000d10, lambda: self.leave(0)), (0x4a0005a8, lambda: self.leave(0)), (0x4a000da0, lambda: self.leave(0))):
            self.hook(address, body)

    def start(self):
        self.begin()
        self.string(FOLDER, b'sounds/')
        self.string(SUFFIX, b'.wav')
        self.calls.clear()

    def _open(self):
        path = INPUT / 'assets' / self.text(self.reg(0))
        if not path.is_file():
            self.leave(0)
            return
        handle = 0x7000 + len(self.handles)
        self.handles[handle] = [path.read_bytes(), 0]
        self.opened.append(path.name)
        self.leave(handle)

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

    def _free(self):
        channel = self.free()
        self.calls.append(('free', channel))
        self.leave(channel & 0xffffffff)

    def _set(self):
        self.calls.append(('set', self.reg(0), self.reg(1), self.reg(2)))
        self.leave(0)

    def _play(self):
        channel, data, samples, repeat = (self.reg(i) for i in range(4))
        pcm = bytes(self.uc.mem_read(data, 2 * samples)) if samples else b''
        self.calls.append(('play', channel, pcm, repeat, self.words(self.reg32_sp(), 1)[0]))
        self.leave(0)

    def _stop(self):
        self.calls.append(('stop', self.reg(0)))
        self.leave(0)

    def reg32_sp(self):
        from unicorn.arm_const import UC_ARM_REG_SP
        return self.reg32_read(UC_ARM_REG_SP)

    def play(self, name, volume, looped):
        self.uc.mem_write(SCRATCH, name.encode() + b'\0')
        return self.run(PLAY, SCRATCH, int(looped), bits(volume))

    def stop(self, name):
        self.uc.mem_write(SCRATCH, name.encode() + b'\0')
        self.run(STOP, SCRATCH)

    def stop_loops(self):
        self.run(STOP_LOOPS)


def wav_pcm(path):
    """(samples as bytes, rate) of the data chunk, found as 0x4a002184 finds it: the rate of the file is ignored there."""
    data, at = Path(path).read_bytes(), 12
    if data[:4] != b'RIFF' or data[8:12] != b'WAVE':
        raise ValueError(path)
    rate = 0
    while data[at:at + 4] != b'data':
        if data[at:at + 4] == b'fmt ':
            kind, channels, rate, _, _, depth = (int.from_bytes(data[at + 8 + a:at + 8 + b], 'little') for a, b in (
                (0, 2), (2, 4), (4, 8), (8, 12), (12, 14), (14, 16)))
            if (kind, channels, depth) != (1, 1, 16):
                raise ValueError(f'{path}: not 16-bit mono PCM')
        at += 8 + int.from_bytes(data[at + 4:at + 8], 'little')
    size = int.from_bytes(data[at + 4:at + 8], 'little')
    return data[at + 8:at + 8 + size // 2 * 2], rate
