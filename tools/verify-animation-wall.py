#!/usr/bin/env python3
"""Execute original arena-wall correction on all original animation files."""
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess

from sf2_recovery import ROOT, INPUT, ANIMATIONS, OriginalLoader, Arm11Reader, sha256


class Working(C.Structure):
    _fields_ = [("points", C.c_void_p)] + [(name, C.c_uint32) for name in
                 ("frame_count", "node_count", "source_first", "source_last")]


def require(value, message):
    if not value: raise RuntimeError(message)


def main():
    output = ROOT / "build/recovery"
    library = output / "libsf2-wall-native.so"
    source = ROOT / "engine/src/animation_wall.c"
    subprocess.run([os.environ.get("CC", "clang"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
        "-Wconversion", "-ffp-contract=off", "-fno-fast-math", "-shared", "-fPIC", "-I",
        str(ROOT / "engine/include"), str(source), "-o", str(library)], check=True)
    lib = C.CDLL(str(library))
    lib.sf2_anim_correct_walls.argtypes = [C.POINTER(Working), C.c_uint32, C.c_uint32, C.c_void_p]
    original = OriginalLoader(INPUT / "ShadowFight2.elf")
    original.allocation_fill = 0xa5
    arm_path = output / "armv6k/sf2-animation-armv6k.elf"
    arm = Arm11Reader(arm_path)
    cases = point_records = 0
    digest = hashlib.sha256()
    for file_index, path in enumerate(sorted(ANIMATIONS.glob("*.bin"))):
        data = path.read_bytes()
        original_hash = sha256(data)
        frames = struct.unpack_from("<I", data)[0]
        count = struct.unpack_from("<I", data, 5)[0]
        base, _ = original.prepare_working(data, 0, frames - 1)
        for facing in (-1, 1, 0):
            for branch in range(8):
                index = (frames // 2 if branch < 6 else frames - 1 if branch == 6 else frames)
                pivot = count - 1 if branch % 2 else 0
                x = struct.unpack_from("<f", base, ((index + 2) * count + pivot) * 12)[0] if branch < 7 else 0
                left, right = x - 200, x + 200
                if branch == 1: left = x + 20
                if branch == 2: right = x - 20
                no_wall = int(branch in (3, 5))
                inherit = int(branch in (4, 5))
                state = struct.pack("<3i2I4f", facing, 10, 25, no_wall, inherit, left, right,
                                    -8.5 if branch == 4 else 9.5, 3.25)
                expected, shift = original.correct_walls(data, index, pivot, state)
                storage = C.create_string_buffer(base, len(base))
                working = Working(C.addressof(storage), frames + 2, count, 0, frames - 1)
                native_state = C.create_string_buffer(state, len(state))
                require(lib.sf2_anim_correct_walls(C.byref(working), index, pivot, native_state) == 0, "native wall")
                label = f"{path.name}/{facing}/branch{branch}"
                require(storage.raw == expected and native_state.raw == state[:-4] + shift, "native mismatch " + label)
                arm.uc.mem_write(arm.OUTPUT, base)
                arm.uc.mem_write(0x10003000, struct.pack("<5I", arm.OUTPUT, frames + 2, count, 0, frames - 1))
                arm.uc.mem_write(0x10004000, state)
                require(arm.call(arm.symbols["sf2_anim_correct_walls"], 0x10003000, index, pivot, 0x10004000) == 0, "ARM wall")
                require(bytes(arm.uc.mem_read(arm.OUTPUT, len(base))) == expected, "ARM points mismatch " + label)
                require(bytes(arm.uc.mem_read(0x10004000, len(state))) == state[:-4] + shift, "ARM state mismatch " + label)
                digest.update(expected); digest.update(shift)
                cases += 1; point_records += len(base) // 12
        require(sha256(path.read_bytes()) == original_hash, "source changed")
        if (file_index + 1) % 100 == 0: print(f"Original wall correction: {file_index + 1}/559", flush=True)
    report = {"animations_compared": 559, "wall_cases_compared": cases,
        "working_point_records_compared": point_records, "result_sha256": digest.hexdigest(),
        "original_function": "0x4a44e874", "original_allocator_fill": "0xA5",
        "branches": ["inside", "either wall", "NoWallRepulsion preserves old shift", "parent inheritance with and without repulsion",
                     "only one future frame", "no future frame"], "source_files_unchanged": True,
        "armv6k_elf_sha256": sha256(arm_path.read_bytes()),
        "implementation_sha256": {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in
            [source, ROOT / "engine/include/sf2/animation_step.h", ROOT / "tools/sf2_recovery.py", ROOT / "tools/verify-animation-wall.py"]},
        "limitations": ["Typed pivot/margin/wall/parent fixtures; full game actor ownership and physical arena not initialized"]}
    (output / "animation-wall-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {cases} original wall corrections; {point_records} working points compared", flush=True)


if __name__ == "__main__": main()
