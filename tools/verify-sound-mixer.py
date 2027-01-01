#!/usr/bin/env python3
"""Sound calls of the Actions vs original ARM, host and ARM11: which channel is asked
for, which samples, volume and repeat it gets, which channels a stop stops.

Every call runs the original 0x4a2302e8 / 0x4a22e110 / 0x4a22e068 from entry to return
with the genuine WAV loader. The calls that reach s3eSound and the remembered lists
match exactly.
"""
import ctypes as C
import hashlib
import random
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

from sf2_hud_check import Check
from sf2_sound_mixer_oracle import SOUNDS, OriginalSound, wav_pcm

SIZE, RECENT, LOOPS = 216, 10, 16
FREE = C.CFUNCTYPE(C.c_int32, C.c_void_p)
PLAY = C.CFUNCTYPE(None, C.c_void_p, C.c_int32, C.c_uint32, C.c_int32, C.c_uint32)
STOP = C.CFUNCTYPE(None, C.c_void_p, C.c_int32)


class Output(C.Structure):
    _fields_ = [('free', FREE), ('play', PLAY), ('stop', STOP), ('context', C.c_void_p)]


def main():
    check = Check('sound-mixer', __doc__)
    lib, arm, o = check.lib, check.arm, OriginalSound()
    names = sorted(p.stem for p in SOUNDS.glob('*.wav'))
    pcm = [wav_pcm(SOUNDS / (n + '.wav')) for n in names]
    lib.sf2_sound_play.argtypes = [C.c_void_p, C.POINTER(Output), C.c_uint32, C.c_float, C.c_uint32]
    lib.sf2_sound_stop.argtypes = [C.c_void_p, C.POINTER(Output), C.c_uint32]
    lib.sf2_sound_stop_loops.argtypes = [C.c_void_p, C.POINTER(Output)]
    host_calls, arm_calls, channel = [], [], [0]
    output = Output(FREE(lambda c: (host_calls.append(('free', channel[0])), channel[0])[1]),
                    PLAY(lambda c, ch, s, v, l: host_calls.append(('play', ch, s, v, l))), STOP(lambda c, ch: host_calls.append(('stop', ch))), 0)
    host = C.create_string_buffer(SIZE)
    # The output of the ARM11 code: three addresses whose hooks record the arguments.
    mixer_at, out_at, stubs = arm.BASE, arm.BASE + 0x400, (arm.BASE + 0x800, arm.BASE + 0x810, arm.BASE + 0x820)
    m, signed = arm.m, lambda v: C.c_int32(v).value

    def stub(kind):
        def body(uc, address, size, user):
            r = [m.reg32_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
            if kind == 'free':
                arm_calls.append(('free', channel[0]))
                m.reg32_write(UC_ARM_REG_R0, channel[0] & 0xffffffff)
            elif kind == 'play':
                looped = struct.unpack('<I', uc.mem_read(m.reg32_read(UC_ARM_REG_SP), 4))[0]
                arm_calls.append(('play', signed(r[1]), r[2], signed(r[3]), looped))
            else:
                arm_calls.append(('stop', signed(r[1])))
            m.reg32_write(UC_ARM_REG_PC, m.reg32_read(UC_ARM_REG_LR))
        return body
    arm.write(out_at, struct.pack('<4I', *stubs, 0))
    for address, kind in zip(stubs, ('free', 'play', 'stop')):
        m.uc.mem_write(address, b'\x1e\xff\x2f\xe1')
        m.uc.hook_add(UC_HOOK_CODE, stub(kind), begin=address, end=address)
    counted = dict(sequences=0, plays=0, looped=0, stops=0, loop_stops=0, channel_stops=0, samples=0)
    digest, rng, played = hashlib.sha256(), random.Random(1000109), set()

    def compare(what):
        check.same(host_calls, arm_calls, f'calls of {what}')
        check.same(host.raw, arm.read(mixer_at, SIZE), 'lists')
        mine = []
        for c in host_calls:
            if c[0] == 'play':                              # volume first, then samples / 2, repeat 0 = for ever
                data = pcm[c[2]][0]
                mine += [('set', c[1] & 0xffffffff, 3, c[3] & 0xffffffff), ('play', c[1] & 0xffffffff, data, c[4] ^ 1, 0)]
                counted['samples'] += len(data) // 2
            elif c[0] == 'stop':
                mine.append(('stop', c[1] & 0xffffffff))
                counted['channel_stops'] += 1
            else:
                mine.append(c)
        if mine != o.calls:
            short = lambda rows: [tuple(len(v) if isinstance(v, bytes) else v for v in r) for r in rows]
            raise RuntimeError(f'calls of {what} differ from the original: {short(o.calls)} {short(mine)}')
        head = struct.unpack_from('<2I', host.raw)
        for base, count, at in ((0x4a8fb1fc, head[0], 8), (0x4a8fb1f0, head[1], 8 + 8 * RECENT)):
            begin, end = o.words(base, 2)
            got = [(o.string_value(begin + 16 * i), signed(o.read32(begin + 16 * i + 12))) for i in range((end - begin) // 16)] if end > begin else []
            want = [struct.unpack_from('<Ii', host.raw, at + 8 * i) for i in range(count)]
            if got != [(names[s], c) for s, c in want]:
                raise RuntimeError(f'remembered sounds after {what} differ from the original: {got}')
        check.settle()
        digest.update(repr([(c[:2] + c[3:] if c[0] == 'play' else c) for c in host_calls]).encode() + host.raw)
        o.calls.clear()
        host_calls.clear()
        arm_calls.clear()

    for sequence in range(24):
        o.start()
        C.memset(host, 0, SIZE)
        arm.fill(mixer_at, SIZE)
        arm.write(mixer_at, bytes(SIZE))
        counted['sequences'] += 1
        pool = names[sequence * 3:sequence * 3 + 8] if sequence < 23 else names
        o.free = lambda: channel[0]
        for _ in range(110):
            action, sound = rng.random(), names.index(rng.choice(pool or names))
            looping = struct.unpack_from('<I', host.raw, 4)[0]
            if action < 0.72:
                looped = rng.random() < 0.15 and looping < LOOPS
                volume = rng.choice((1.0, 1.0, 0.5, 0.25, 0.0, rng.uniform(0.0, 1.5)))
                volume = C.c_float(volume).value
                channel[0] = rng.choice((rng.randrange(8), rng.randrange(24), -1))
                if lib.sf2_sound_play(host, C.byref(output), sound, volume, looped) != channel[0] or \
                        signed(arm.call('sf2_sound_play', mixer_at, out_at, sound, volume, int(looped))) != channel[0]:
                    raise RuntimeError('play returned another channel')
                if signed(o.play(names[sound], volume, looped)) != channel[0]:
                    raise RuntimeError('the original returned another channel')
                counted['plays'] += 1
                counted['looped'] += looped
                played.add(sound)
                compare(f'play {names[sound]}')
            elif action < 0.96:
                lib.sf2_sound_stop(host, C.byref(output), sound)
                arm.call('sf2_sound_stop', mixer_at, out_at, sound)
                o.stop(names[sound])
                counted['stops'] += 1
                compare(f'stop {names[sound]}')
            else:
                lib.sf2_sound_stop_loops(host, C.byref(output))
                arm.call('sf2_sound_stop_loops', mixer_at, out_at)
                o.stop_loops()
                counted['loop_stops'] += 1
                compare('stop loops')
    check.report(digest, ['0x4a2302e8', '0x4a00311c', '0x4a002d54', '0x4a002184', '0x4a0029b4', '0x4a22f624', '0x4a22fdc8', '0x4a22e110',
                          '0x4a22dcc0', '0x4a22d9f0', '0x4a22e068', '0x4a002528', '0x4a002274'],
                 {'Sf2SoundEntry': 8, 'Sf2SoundMixer': SIZE},
                 ['s3eSound is a service: how it mixes, resamples and which channel it calls free is not ported; the application uses NDSP or CSND',
                  f'At most {LOOPS} looped sounds at once; the original has no limit',
                  'The original ignores the sample rate of the file (22050 Hz is set for the whole output): the six 44100 Hz swishes of swords and '
                  'nunchaku play at half speed there too; no Move of the fists uses them'],
                 **counted, files=len(names), files_played=len(played),
                 other_rates=[n for n, (_, r) in zip(names, pcm) if r != 22050])


if __name__ == '__main__':
    main()
