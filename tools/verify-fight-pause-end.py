#!/usr/bin/env python3
"""Fight pause-end member vs unchanged original ARM/native C/ARM11."""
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
from sf2_fight_pause_end_oracle import OriginalFightPauseEnd, BOUNDARIES

U, VP, B = C.c_uint32, C.c_void_p, C.c_uint8


class Hud(C.Structure):
    _fields_ = [('player', VP), ('enemy', VP)]


class Target(C.Structure):
    _fields_ = [('hud', VP), ('simulation_enabled', B), ('reserved', B*3)]


class GuardedTarget(C.Structure):
    _fields_ = [('before', U*2), ('value', Target), ('after', U*2)]


class State(C.Structure):
    _fields_ = [('payload', VP), ('pause_active', U), ('pause_remaining', U),
        ('effect_active', U), ('effect_remaining', U), ('effect_total', U),
        ('listeners', VP), ('listener_count', U)]


class Portable:
    TARGETS, HUDS, BARS, LISTS, STATE, PAYLOAD = (0x10400000+i*0x1000 for i in range(6))

    def __init__(self, hard):
        self.flags = [os.environ.get('CC', 'clang'), '-std=c11', '-Wall', '-Wextra',
            '-Werror', '-Wconversion', '-fno-fast-math', '-ffp-contract=off',
            '-I', str(ROOT/'engine/include')]
        self.sources = [str(ROOT/'engine/src'/n) for n in ('fight_pause_end.c', 'fight_shake.c')]
        suffix = '-hardfp' if hard else ''
        so = temp_path('libsf2-fight-pause-end'+suffix+'.so')
        subprocess.run(self.flags+['-O2', '-shared', '-fPIC', *self.sources, '-o', str(so)], check=True)
        self.lib = C.CDLL(str(so))
        self.end = self.lib.sf2_fight_pause_end
        self.end.argtypes, self.end.restype = [C.POINTER(Target)], C.c_int
        self.notify = self.lib.sf2_fight_pause_end_notify
        self.notify.argtypes, self.notify.restype = [C.POINTER(VP), U], C.c_int
        self.start = self.lib.sf2_fight_shake_notify
        self.start.argtypes, self.start.restype = [C.POINTER(State), VP], C.c_int
        self.elf = ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.elf)
        self.targets, self.huds, self.bars = (GuardedTarget*2)(), (Hud*2)(), (B*64)()
        self.recording = False
        for start, length in ((self.TARGETS, 48), (self.BARS, 64)):
            self.arm.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write, begin=start, end=start+length-1)

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording:
            return
        if self.TARGETS <= address < self.TARGETS+48:
            i, off = divmod(address-self.TARGETS, 24)
            name = 'simulation_enabled' if off == 12 else None
        else:
            i, off = divmod(address-self.BARS, 16)
            name = 'bar_paused' if off == 8 else None
        if name is None or size != 1:
            raise RuntimeError(f'Unexpected portable write {address:#x}/{size}')
        self.writes.append([i, name, value])

    def reset(self, sides, hud_ids, fill, simulations, bars):
        C.memset(C.addressof(self.targets), fill, C.sizeof(self.targets))
        C.memset(C.addressof(self.bars), fill, 64)
        raw_targets, raw_bars = bytearray(bytes([fill])*48), bytearray(bytes([fill])*64)
        for i in range(4):
            self.bars[i*16+8] = raw_bars[i*16+8] = bars[i]
        self.arm.uc.mem_write(self.BARS, bytes(raw_bars))
        for i in range(2):
            native, arm = [], []
            for index in sides[i*2:i*2+2]:
                native.append(C.addressof(self.bars)+index*16+8 if index >= 0 else None)
                arm.append(self.BARS+index*16+8 if index >= 0 else 0)
            self.huds[i] = Hud(*native)
            self.arm.uc.mem_write(self.HUDS+i*8, struct.pack('<2I', *arm))
            self.targets[i].value.hud = C.addressof(self.huds[hud_ids[i]])
            self.targets[i].value.simulation_enabled = simulations[i]
            struct.pack_into('<I', raw_targets, i*24+8, self.HUDS+hud_ids[i]*8)
            raw_targets[i*24+12] = simulations[i]
        self.arm.uc.mem_write(self.TARGETS, bytes(raw_targets))
        self.initial_native = [bytes(self.targets), bytes(self.bars)]
        self.initial_arm = [bytes(raw_targets), bytes(raw_bars)]
        self.input_native = bytes(self.huds)
        self.input_arm = bytes(self.arm.uc.mem_read(self.HUDS, 16))

    def run(self, listeners, channel, direct):
        native_list = (VP*2)(*[C.addressof(self.targets[i].value) for i in listeners])
        arm_list = struct.pack('<2I', *([self.TARGETS+i*24+8 for i in listeners]+[0]*(2-len(listeners))))
        self.arm.uc.mem_write(self.LISTS, arm_list)
        self.writes, self.recording = [], True
        try:
            if channel == 0:
                # Exercise the already validated C pause-start body. Its six
                # temporary scene stores are outside this listener comparison;
                # original channel-0 Subject invokes 4a407664 directly.
                payload = (U*6)(1, 2, 3, 4, 5, 6)
                state = State(listeners=C.addressof(native_list), listener_count=len(listeners))
                rc = self.start(C.byref(state), C.addressof(payload))
                self.arm.uc.mem_write(self.PAYLOAD, struct.pack('<6I', *payload))
                self.arm.uc.mem_write(self.STATE, struct.pack('<8I', 0, 0, 0, 0, 0, 0, self.LISTS, len(listeners)))
                arm_rc = self.arm.call(self.arm.symbols['sf2_fight_shake_notify'], self.STATE, self.PAYLOAD)
            elif direct is not None:
                rc = self.end(C.byref(self.targets[direct].value))
                arm_rc = self.arm.call(self.arm.symbols['sf2_fight_pause_end'], self.TARGETS+direct*24+8)
            else:
                rc = self.notify(native_list, len(listeners))
                arm_rc = self.arm.call(self.arm.symbols['sf2_fight_pause_end_notify'], self.LISTS, len(listeners))
            if rc != 0 or arm_rc != 0:
                raise RuntimeError(f'Portable status {rc}/{arm_rc}')
        finally:
            self.recording = False
        simulations, bars = [t.value.simulation_enabled for t in self.targets], list(self.bars[8::16])
        native = [bytearray(bytes(self.targets)), bytearray(bytes(self.bars))]
        arm = [bytearray(self.arm.uc.mem_read(self.TARGETS, 48)), bytearray(self.arm.uc.mem_read(self.BARS, 64))]
        if simulations != list(arm[0][12::24]) or bars != list(arm[1][8::16]):
            raise RuntimeError('Native/ARM output mismatch')
        for i in range(2):
            off = i*C.sizeof(GuardedTarget)+8+Target.simulation_enabled.offset
            native[0][off] = self.initial_native[0][off]
            arm[0][i*24+12] = self.initial_arm[0][i*24+12]
        for i in range(4):
            native[1][i*16+8] = self.initial_native[1][i*16+8]
            arm[1][i*16+8] = self.initial_arm[1][i*16+8]
        if native != self.initial_native or arm != self.initial_arm:
            raise RuntimeError('Portable pointer/reserved/canary changed')
        if bytes(self.huds) != self.input_native or bytes(self.arm.uc.mem_read(self.HUDS, 16)) != self.input_arm:
            raise RuntimeError('Borrowed HUD input changed')
        if bytes(self.arm.uc.mem_read(self.LISTS, 8)) != arm_list or bytes(native_list) != bytes((VP*2)(
            *[C.addressof(self.targets[i].value) for i in listeners])):
            raise RuntimeError('Borrowed registration list changed')
        return simulations, bars

    def sanitizers(self, hard):
        binary = temp_path('test-fight-pause-end-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
            self.sources[0], str(ROOT/'engine/tests/test_fight_pause_end.c'), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    original, portable = OriginalFightPauseEnd(), Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(cases=0, subject_cases=0, direct_cases=0, end_listener_calls=0,
        start_listener_calls=0, ordered_writes=0, registration_steps=0,
        exhaustive_side_cases=0, raw_byte_cases=0, start_end_cycles=0,
        generated_cases=0, ignored_argument_cases=0, other_channel_cases=0,
        aliased_bar_cases=0, shared_hud_cases=0)

    def case(sides=(0, 1, 2, 3), hud_ids=(0, 1), fill=0xa5,
             simulations=(0xa5, 0xa5), bars=(0xa5,)*4,
             scene=0, channel=1, direct=None, argument=0, keep=False):
        if not keep:
            original.reset(sides, hud_ids, fill, simulations, bars)
            portable.reset(sides, hud_ids, fill, simulations, bars)
        listeners = [direct] if direct is not None else original.members[scene][channel][:] if channel in (0, 1) else []
        expected = original.run(scene, channel, direct, argument)
        actual = portable.run(listeners, channel, direct)
        if actual != expected or portable.writes != original.writes or original.entered != listeners:
            raise RuntimeError(f'Pause-end mismatch case {counts["cases"]}: {actual}/{expected}; '
                f'writes {portable.writes}/{original.writes}; entered {original.entered}/{listeners}')
        counts['cases'] += 1
        counts['subject_cases' if direct is None else 'direct_cases'] += 1
        if channel in (0, 1):
            counts['start_listener_calls' if channel == 0 else 'end_listener_calls'] += len(listeners)
        counts['ordered_writes'] += len(original.writes)
        counts['aliased_bar_cases'] += int(len([i for i in sides if i >= 0]) != len(set(i for i in sides if i >= 0)))
        counts['shared_hud_cases'] += int(hud_ids[0] == hud_ids[1])
        digest.update(json.dumps([original.configuration, scene, channel, direct, argument, original.members, listeners,
            actual, original.writes, original.trace], separators=(',', ':')).encode())

    case()
    steps = [('attach', 0), ('attach', 0), ('attach', 1), ('detach', 0),
        ('detach', 0), ('attach', 0), ('detach', 1), ('attach', 1)]
    for scene in (0, 1):
        for channel in (0, 1):
            for action, target in steps:
                original.registration(action, scene, channel, target)
                counts['registration_steps'] += 1
                case(scene=scene, channel=channel)
    from itertools import product
    for sides in product(range(-1, 4), repeat=4):
        for hud_ids in product(range(2), repeat=2):
            case(sides=sides, hud_ids=hud_ids, scene=counts['cases']%2)
            counts['exhaustive_side_cases'] += 1
    for byte in range(256):
        for direct in (0, 1):
            values = dict(fill=byte, simulations=(byte, 255-byte), bars=(byte, 0, 255, 255-byte), direct=direct)
            case(**values); counts['raw_byte_cases'] += 1
            case(channel=0, direct=direct, keep=True)
            case(direct=direct, keep=True)
            case(direct=direct, keep=True)  # repeated end still writes
            counts['start_end_cycles'] += 1
    for argument in (0, 1, 0xffffffff, 0xf0000000, 0x10040000, 0x10040001):
        for scene in (0, 1):
            for direct in (None, 0, 1):
                case(argument=argument, scene=scene, direct=direct)
                counts['ignored_argument_cases'] += 1
    for scene in (0, 1):
        for channel in (2, 15, 17, 0xffffffff):
            case(scene=scene, channel=channel)
            counts['other_channel_cases'] += 1
    rng = random.Random(0x4a407684)
    for i in range(1024):
        case(sides=tuple(rng.randrange(-1, 4) for _ in range(4)),
            hud_ids=tuple(rng.randrange(2) for _ in range(2)), fill=rng.randrange(256),
            simulations=tuple(rng.randrange(256) for _ in range(2)),
            bars=tuple(rng.randrange(256) for _ in range(4)), scene=i%2,
            channel=0 if i%7 == 0 else 1, direct=None if i%3 == 0 else i%2,
            argument=rng.getrandbits(32))
        counts['generated_cases'] += 1
    if not all(original.counts.values()):
        raise RuntimeError(f'Missing ARM boundary: {original.counts}')
    portable.sanitizers(args.hard_float)
    files = ['engine/include/sf2/fight_pause_end.h', 'engine/src/fight_pause_end.c',
        'engine/tests/test_fight_pause_end.c', 'tools/sf2_fight_pause_end_oracle.py',
        'tools/verify-fight-pause-end.py', 'engine/include/sf2/fight_shake.h',
        'engine/src/fight_shake.c', 'engine/tests/perk_modifier_bridge.c',
        'engine/Makefile', 'tools/sf2_recovery.py']
    report = dict(status='pass', hard_float=args.hard_float, **counts,
        result_sha256=digest.hexdigest(), arm_boundaries_verified=len(BOUNDARIES),
        arm_boundary_counts=original.counts, native_and_arm_ordered_bits_exact=True,
        asan_ubsan=True, portable_arm32_layouts=dict(bar=1, hud=8, target=8),
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in files},
        source_hashes={str(p.relative_to(ROOT)):sha256(p.read_bytes()) for p in (
            INPUT/'ShadowFight2.elf', INPUT/'decompiled/functions/4a407684-FUN_4a407684.c',
            INPUT/'decompiled/functions/4a41509c-FUN_4a41509c.c')},
        arm_elf_sha256=sha256(portable.elf.read_bytes()),
        scope=['Complete scene channel-1 Fight pause-end member, original Subject and EABI -0x114 invocation',
            'End writes player bar=0, enemy bar=0, then Fight simulation byte=1; aliases retain repeated stores',
            'Channel-0 transitions execute original pause-start member and previously checked C ShakeScreen start closure',
            'Temporary C ShakeScreen scene stores are outside the start-listener comparison; no new producer claim',
            'Current fields and stable typed C registrations are borrowed fixtures, no generic C Subject registry',
            'No scene timer advance/end producer, full constructors, C XML parser, camera rendering, GUI or hardware run',
            'No allocation reuse or 3DS memory claim; stage 2 and full game remain incomplete'])
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/f'fight-pause-end{suffix}-validation.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')
    print(f'FIGHT PAUSE END PASS ({"hardfp" if args.hard_float else "softfp"}): '
        f'{counts["cases"]} cases, {counts["end_listener_calls"]} end listeners, '
        f'{counts["ordered_writes"]} ordered writes, digest={report["result_sha256"]}')


if __name__ == '__main__':
    main()
