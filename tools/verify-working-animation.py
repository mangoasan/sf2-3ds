#!/usr/bin/env python3
"""Verify original working-frame preparation and three-point interpolation."""
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess

from sf2_recovery import ROOT, INPUT, ANIMATIONS, OriginalLoader, Arm11Reader, sha256


class Vec3(C.Structure):
    _fields_ = [(axis, C.c_float) for axis in ("x", "y", "z")]


class Animation(C.Structure):
    _fields_ = [("data", C.c_void_p), ("size", C.c_size_t),
                ("frame_count", C.c_uint32), ("point_count", C.c_uint32)]


class Working(C.Structure):
    _fields_ = [("points", C.c_void_p)] + [(name, C.c_uint32) for name in
                 ("frame_count", "node_count", "source_first", "source_last")]


def require(value, message):
    if not value:
        raise RuntimeError(message)


def main():
    output = ROOT / "build/recovery"
    flags = [os.environ.get("CC", "clang"), "-std=c11", "-Wall", "-Wextra", "-Werror",
             "-Wconversion", "-fno-fast-math", "-ffp-contract=off", "-I", str(ROOT / "engine/include")]
    modules = [str(ROOT / "engine/src" / name) for name in ("animation.c", "vector.c", "animation_working.c")]
    library = output / "libsf2-working-native.so"
    subprocess.run(flags + ["-O2", "-shared", "-fPIC"] + modules + ["-o", str(library)], check=True)
    lib = C.CDLL(str(library))
    lib.sf2_anim_open.argtypes = [C.POINTER(Animation), C.c_void_p, C.c_size_t]
    lib.sf2_anim_prepare_new.argtypes = [C.POINTER(Working), C.POINTER(Animation), C.c_uint32,
                                        C.c_uint32, C.POINTER(Vec3), C.c_size_t]
    lib.sf2_anim_curve.argtypes = [C.POINTER(Vec3)] * 3 + [C.c_uint32, C.POINTER(Vec3), C.c_size_t]
    original = OriginalLoader(INPUT / "ShadowFight2.elf")
    arm = Arm11Reader(output / "armv6k/sf2-animation-armv6k.elf")
    windows, curves, curve_points = 0, 0, 0
    digest = hashlib.sha256()
    counts = (1, 2, 3, 4, 6, 7, 21) # Every MidFrames+1 in original moves.xml.
    source_hashes = {}
    for file_index, path in enumerate(sorted(ANIMATIONS.glob("*.bin"))):
        data = path.read_bytes()
        source_hashes[path.name] = sha256(data)
        source = C.create_string_buffer(b"\0" + data)
        animation = Animation()
        require(lib.sf2_anim_open(C.byref(animation), C.addressof(source) + 1, len(data)) == 0, "native open")
        arm.uc.mem_write(arm.INPUT_ADDRESS, data)
        require(arm.call(arm.symbols["sf2_anim_open"], arm.OBJECT, arm.INPUT_ADDRESS, len(data)) == 0, "ARM open")
        node_count = struct.unpack_from("<I", data, 5)[0]
        for first, last, fallback in ((0, animation.frame_count - 1, False),
                                      (1, min(animation.frame_count - 1, 6), True)):
            frame_count = last - first + 3
            points = (Vec3 * (node_count * frame_count))()
            work = Working()
            require(lib.sf2_anim_prepare_new(C.byref(work), C.byref(animation), first, last,
                                             points, len(points)) == 0, "native prepare")
            expected, spans = original.prepare_working(data, first, last, fallback)
            require(expected == bytes(points), f"working data mismatch: {path.name}/{first}")
            require(len(spans) == work.frame_count == frame_count and work.node_count == node_count, "working counts")
            require(spans == [(i * node_count * 12, node_count) for i in range(frame_count)], "original spans")
            require(arm.call(arm.symbols["sf2_anim_prepare_new"], 0x10003000, arm.OBJECT, first, last,
                             arm.OUTPUT, len(points)) == 0, "ARM prepare")
            require(bytes(arm.uc.mem_read(arm.OUTPUT, len(expected))) == expected, "ARM working data")
            require(struct.unpack("<5I", arm.uc.mem_read(0x10003000, 20)) ==
                    (arm.OUTPUT, frame_count, node_count, first, last), "ARM working descriptor")
            digest.update(expected)
            windows += 1
        # At least two source frames exist. Reuse the final frame if only two.
        decoded = original.decode(data)["points"]
        frame_indices = (0, 1, min(2, animation.frame_count - 1))
        for node in sorted({0, node_count // 3, node_count // 2, node_count - 1}):
            triplet = [decoded[(f * node_count + node) * 12:(f * node_count + node + 1) * 12]
                       for f in frame_indices]
            values = [Vec3.from_buffer_copy(value) for value in triplet]
            for samples in counts:
                result = (Vec3 * samples)()
                require(lib.sf2_anim_curve(*(C.byref(value) for value in values), samples,
                                           result, samples) == 0, "native curve")
                expected = original.curve(*triplet, samples)
                require(expected == bytes(result), f"curve native mismatch: {path.name}, node {node}, n={samples}")
                for address, value in zip((0x1000a000, 0x1000a010, 0x1000a020), triplet):
                    arm.uc.mem_write(address, value)
                require(arm.call(arm.symbols["sf2_anim_curve"], 0x1000a000, 0x1000a010,
                                 0x1000a020, samples, 0x10400000, samples) == 0, "ARM curve")
                require(bytes(arm.uc.mem_read(0x10400000, samples * 12)) == expected, "ARM curve result")
                digest.update(expected)
                curves += 1
                curve_points += samples
        require(source_hashes[path.name] == sha256(path.read_bytes()), "original asset changed")
        if (file_index + 1) % 100 == 0:
            print(f"Working frames / three-point curve: {file_index + 1}/559", flush=True)
    executable = output / "test-working"
    subprocess.run(flags + ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g"] + modules +
                   [str(ROOT / "engine/tests/test_working.c"), "-o", str(executable)], check=True)
    subprocess.run([str(executable), str(ANIMATIONS / "stance_idle.bin")], check=True)
    report = {"animations_compared": len(source_hashes), "working_windows_compared": windows,
              "curve_cases_compared": curves, "curve_points_compared": curve_points,
              "sample_counts": counts, "result_sha256": digest.hexdigest(),
              "source_files_unchanged": True, "native_sanitizers": "ASan + UBSan passed",
              "original_functions": ["0x4a46f764", "0x4a202b7c", "0x4a202f00", "0x4a21cbc8"],
              "implementation_sha256": {
                  p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in
                  [ROOT / "engine/src/animation_working.c", ROOT / "engine/include/sf2/animation.h",
                   ROOT / "tools/verify-working-animation.py", ROOT / "tools/sf2_recovery.py",
                   ROOT / "engine/tests/test_working.c"]},
              "armv6k_elf_sha256": sha256((output / "armv6k/sf2-animation-armv6k.elf").read_bytes()),
              "limitations": ["Preparation verified for new empty working containers; history reuse is not ported",
                              "Curve sample count is explicit; full game scheduling and alignment are not ported"]}
    (output / "working-animation-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {windows} working windows, {curves} curve cases, {curve_points} curve points")


if __name__ == "__main__":
    main()
