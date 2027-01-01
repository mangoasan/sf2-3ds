#!/usr/bin/env python3
"""Complete Fight cooldown observer vs original ARM, native C and ARM11 C.

Registrations and live HUD fields are fixtures. Genuine Subject delivery and
all nine listed ARM boundaries execute without listener/getter/math stubs.
The C member is invoked for each borrowed registration in the observed order;
this does not implement a new general-purpose C Subject registry.
"""
import argparse
import ctypes as C
import hashlib
import json
import os
import random
import struct
import subprocess
from unicorn import UC_HOOK_MEM_WRITE
from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_fight_cooldown_oracle import OriginalFightCooldown, BOUNDARIES

U = C.c_uint32


class Indicator(C.Structure):
    _fields_ = [('current', U), ('rate', U), ('target', U)]


class Hud(C.Structure):
    _fields_ = [('indicators', C.c_void_p * 5)]


class Message(C.Structure):
    _fields_ = [(name, U) for name in ('button', 'fraction', 'duration', 'unused')]


class Guarded(C.Structure):
    _fields_ = [('before', U * 2), ('value', Indicator), ('after', U * 2)]


def bits(value):
    return struct.unpack('<I', struct.pack('<f', value))[0]


class Portable:
    ROWS = 0x10400000
    HUD = 0x10401000
    MESSAGE = 0x10401100

    def __init__(self, hard):
        self.flags = [os.environ.get('CC', 'clang'), '-std=c11', '-Wall', '-Wextra',
            '-Werror', '-Wconversion', '-fno-fast-math', '-ffp-contract=off',
            '-I', str(ROOT / 'engine/include')]
        self.source = str(ROOT / 'engine/src/fight_cooldown.c')
        suffix = '-hardfp' if hard else ''
        so = temp_path('libsf2-fight-cooldown' + suffix + '.so')
        subprocess.run(self.flags + ['-O2', '-shared', '-fPIC', self.source, '-lm', '-o', str(so)], check=True)
        self.native = C.CDLL(str(so))
        self.notify = self.native.sf2_fight_cooldown_notify
        self.notify.argtypes = [C.POINTER(Hud), C.POINTER(Message)]
        self.notify.restype = C.c_int
        self.elf = ROOT / 'build/recovery/armv6k' / (
            'sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.elf)
        self.rows = (Guarded * 10)()
        self.huds = [Hud((C.c_void_p * 5)(*(C.addressof(self.rows[i*5+j].value) for j in range(5))))
            for i in range(2)]
        for i in range(2):
            pointers = [self.ROWS + (i*5+j)*28 + 8 for j in range(5)]
            self.arm.uc.mem_write(self.HUD + i*20, struct.pack('<5I', *pointers))
        self.recording = False
        self.writes = []
        self.arm.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write,
            begin=self.ROWS, end=self.ROWS + 10*28 - 1)

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording:
            return
        row, offset = divmod(address - self.ROWS, 28)
        if offset not in (12, 16) or size != 4:
            raise RuntimeError(f'Unexpected C/ARM indicator write {address:#x}/{size}')
        self.writes.append([row, 'rate' if offset == 12 else 'target', value])

    def reset(self, rows):
        words = []
        for row in rows:
            words.extend([0xa5a5a5a5]*2 + row + [0xa5a5a5a5]*2)
        raw = struct.pack('<70I', *words)
        C.memmove(C.addressof(self.rows), raw, len(raw))
        self.arm.uc.mem_write(self.ROWS, raw)
        self.initial = raw

    def run(self, message, listeners):
        msg = Message(*message)
        raw = struct.pack('<4I', *message)
        self.arm.uc.mem_write(self.MESSAGE, raw)
        self.writes = []
        self.recording = True
        try:
            for listener in listeners:
                rc = self.notify(C.byref(self.huds[listener]), C.byref(msg))
                arm_rc = self.arm.call(self.arm.symbols['sf2_fight_cooldown_notify'],
                    self.HUD + 20*listener, self.MESSAGE)
                if rc != 0 or arm_rc != 0:
                    raise RuntimeError(f'C/ARM status {rc}/{arm_rc}')
        finally:
            self.recording = False
        native = bytes(self.rows)
        arm = bytes(self.arm.uc.mem_read(self.ROWS, len(native)))
        if native != arm:
            raise RuntimeError(f'Native/ARM bits differ: {native.hex()}/{arm.hex()}')
        if bytes(msg) != raw or bytes(self.arm.uc.mem_read(self.MESSAGE, 16)) != raw:
            raise RuntimeError('C payload changed')
        rows = []
        for i in range(10):
            row = list(struct.unpack_from('<7I', arm, i*28))
            rows.append(row[2:5])
            before = struct.unpack_from('<7I', self.initial, i*28)
            if row[:3] != list(before[:3]) or row[5:] != list(before[5:]):
                raise RuntimeError('C current/canary changed')
        return rows, self.writes

    def sanitizers(self, hard):
        binary = temp_path('test-fight-cooldown-sanitize' + ('-hardfp' if hard else ''))
        subprocess.run(self.flags + ['-O1', '-g', '-fsanitize=address,undefined',
            '-fno-omit-frame-pointer', self.source, str(ROOT / 'engine/tests/test_fight_cooldown.c'),
            '-lm', '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    original = OriginalFightCooldown()
    portable = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(cases=0, subject_cases=0, direct_cases=0, unknown_button_cases=0,
        listener_calls=0, ordered_writes=0, negative_duration_cases=0,
        zero_duration_cases=0, positive_duration_cases=0, registration_steps=0,
        generated_cases=0, threshold_cases=0)

    def case(message, current, direct=None, channel=12):
        rows = [[bits(10.25 + i), 0x12345600+i, 0x87654300+i] for i in range(10)]
        for listener in range(2):
            for slot in range(5):
                rows[listener*5+slot][0] = current
        original.reset(rows)
        portable.reset(rows)
        expected_listeners = ([direct] if direct is not None else original.members[:]) if channel == 12 else []
        expected, writes, entered = original.run(message, direct, channel)
        actual, arm_writes = portable.run(message, expected_listeners)
        if entered != expected_listeners or actual != expected or arm_writes != writes:
            raise RuntimeError(f'Fight cooldown mismatch at case {counts["cases"]}: '
                f'message={message},current={current:#x},listeners={entered}/{expected_listeners},'
                f'rows={actual}/{expected},writes={arm_writes}/{writes}')
        counts['cases'] += 1
        counts['subject_cases' if direct is None else 'direct_cases'] += 1
        counts['listener_calls'] += len(entered)
        counts['ordered_writes'] += len(writes)
        if not 13 <= message[0] <= 17:
            counts['unknown_button_cases'] += 1
            if writes or actual != rows:
                raise RuntimeError('Unknown enum modified an indicator')
        duration = message[2]
        counts['negative_duration_cases' if duration >= 0x80000000 else
            'zero_duration_cases' if duration == 0 else 'positive_duration_cases'] += 1
        if duration >= 0x80000000 and any(w[1] == 'rate' for w in writes):
            raise RuntimeError('Negative duration wrote rate')
        digest.update(json.dumps([message, current, entered, actual, writes], separators=(',', ':')).encode())

    # Genuine registration/dedup/detach/order, including empty and wrong channels.
    case([13, bits(0.25), 3, 0], bits(70.0))
    for action, listener in [('attach', 0), ('attach', 0), ('attach', 1),
        ('detach', 0), ('detach', 0), ('attach', 0), ('detach', 1), ('attach', 1)]:
        getattr(original, action)(listener)
        counts['registration_steps'] += 1
        case([16, bits(0.99), 1, 0xa5a5a5a5], bits(100.0))
    case([13, bits(0.5), 3, 0], bits(70.0), channel=11)
    # At this point the genuine Subject order is 0,1 again.
    if original.members != [0, 1]:
        raise RuntimeError('Registration fixture order differs')

    fractions = [bits(f) for f in (0.0, -0.0, 0.25, -0.25, 0.5, 0.97, 0.99, 1.0, 1.25, -2.0)]
    fractions += [1, 0x80000001, 0x007fffff, 0x00800000, 0x7f7fffff, 0xff7fffff,
        0x7f800000, 0xff800000, 0x7fc00000, 0xffc12345, 0x7f800001, 0xff800001]
    currents = [bits(f) for f in (0.0, -0.0, -9.75, 50.25, 97.0, 100.0, 200.0,
        2147483520.0, 2147483648.0, -2147483648.0)]
    currents += [1, 0x80000001, 0x7f800000, 0xff800000, 0x7fc12345, 0xff800001]
    durations = [0x80000000, 0xfffffff0, 0xffffffff, 0, 1, 2, 3, 60, 0x01000001, 0x7fffffff]
    for button in range(13, 18):
        for fraction in fractions:
            for current in currents:
                for duration in durations:
                    case([button, fraction, duration, 0xa5a5a5a5], current)
    for button in (0, 1, 12, 18, 0xffffffff, 0x80000000, 0x10000010):
        for fraction in fractions:
            for duration in durations:
                case([button, fraction, duration, 0], bits(100.0))
    # Fraction-space neighbours are multiplied by the genuine VMUL before gating.
    for edge in (bits(0.97), bits(1.0)):
        for fraction in range(edge-4, edge+5):
            for button in (13, 16):
                for duration in durations:
                    case([button, fraction, duration, 0], bits(99.125))
                    counts['threshold_cases'] += 1
    for button in range(13, 18):
        for duration in durations:
            for listener in (0, 1):
                case([button, bits(1.25), duration, 0xffffffff], bits(-23.75), direct=listener)
    rng = random.Random(0x4a4076ac)
    for _ in range(1024):
        message = [rng.randrange(13, 18), rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)]
        case(message, rng.getrandbits(32))
        counts['generated_cases'] += 1
    if any(count == 0 for count in original.counts.values()):
        raise RuntimeError(f'Unexecuted original boundary: {original.counts}')
    portable.sanitizers(args.hard_float)
    files = ['engine/include/sf2/fight_cooldown.h', 'engine/src/fight_cooldown.c',
        'engine/include/sf2/perk_modifier.h', 'engine/src/perk_modifier.c',
        'engine/tests/test_fight_cooldown.c', 'engine/tests/perk_modifier_bridge.c',
        'engine/Makefile', 'tools/sf2_fight_cooldown_oracle.py', 'tools/verify-fight-cooldown.py',
        'tools/sf2_recovery.py']
    report = dict(status='pass', hard_float=args.hard_float, **counts,
        arm_boundaries_verified=len(BOUNDARIES), arm_boundary_counts=original.counts,
        result_sha256=digest.hexdigest(), max_arm_ulp=0, max_host_ulp=0,
        native_and_arm_ordered_bits_exact=True, asan_ubsan=True,
        portable_arm32_layouts=dict(indicator=12, hud=20, message=16),
        implementation_sha256={f: sha256((ROOT/f).read_bytes()) for f in files},
        source_hashes={'input/marmalade-1.9.38/ShadowFight2.elf': sha256((INPUT/'ShadowFight2.elf').read_bytes())},
        arm_elf_sha256=sha256(portable.elf.read_bytes()),
        scope=['Complete unchanged 4a4076ac/4a419bb4/4a418080/4a1643c8; all five enum routes and signed duration branches',
            'Real Subject ctor/attach/dedup/detach/notify/ARM EABI member invocation; C member executes for borrowed registrations in order',
            'Directed current HUD fields and messages; no complete Fight/HUD/ModelObject constructor or new C Subject registry',
            'Unselected indicators/current/payload/canaries unchanged; bounded write hooks only',
            'No GUI run; new module not connected to GUI lab; stage 2 and full game remain incomplete'])
    suffix = '-hardfp' if args.hard_float else ''
    path = ROOT/'build/recovery'/f'fight-cooldown{suffix}-validation.json'
    path.write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')
    print(f'FIGHT COOLDOWN PASS ({"hardfp" if args.hard_float else "softfp"}): '
        f'{counts["cases"]} cases, {counts["ordered_writes"]} ordered writes, '
        f'{len(BOUNDARIES)}/9 ARM boundaries, 0 ULP, digest={report["result_sha256"]}')


if __name__ == '__main__':
    main()
