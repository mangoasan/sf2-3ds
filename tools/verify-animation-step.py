#!/usr/bin/env python3
"""Verify history initialization and the translation-only original step."""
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
    modules = [str(path) for path in sorted((ROOT / "engine/src").glob("*.c"))]
    flags = [os.environ.get("CC", "clang"), "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wconversion",
             "-ffp-contract=off", "-fno-fast-math", "-I", str(ROOT / "engine/include")]
    library = output / "libsf2-step-native.so"
    subprocess.run(flags + ["-O2", "-shared", "-fPIC"] + modules + ["-lm", "-o", str(library)], check=True)
    lib = C.CDLL(str(library))
    lib.sf2_anim_open.argtypes = [C.POINTER(Animation), C.c_void_p, C.c_size_t]
    lib.sf2_anim_prepare_new.argtypes = [C.POINTER(Working), C.POINTER(Animation), C.c_uint32,
                                        C.c_uint32, C.c_void_p, C.c_size_t]
    lib.sf2_anim_seed_history.argtypes = [C.POINTER(Working), C.c_void_p, C.c_void_p, C.c_size_t, C.c_uint16]
    lib.sf2_anim_curve.argtypes = [C.POINTER(Vec3)] * 3 + [C.c_uint32, C.POINTER(Vec3), C.c_size_t]
    lib.sf2_anim_apply_step.argtypes = [C.c_void_p, C.c_uint32, C.c_void_p, C.c_uint32,
                                       C.c_void_p, C.c_uint32, C.c_uint32]
    original = OriginalLoader(INPUT / "ShadowFight2.elf")
    original.allocation_fill = 0xa5
    arm = Arm11Reader(output / "armv6k/sf2-animation-armv6k.elf")
    history_cases, step_cases, applied_nodes = 0, 0, 0
    digest = hashlib.sha256()
    source_hashes = {}
    for file_index, path in enumerate(sorted(ANIMATIONS.glob("*.bin"))):
        data = path.read_bytes()
        source_hashes[path.name] = sha256(data)
        source = C.create_string_buffer(data)
        animation = Animation()
        require(lib.sf2_anim_open(C.byref(animation), source, len(data)) == 0, "native open")
        node_count = struct.unpack_from("<I", data, 5)[0]
        reference_working, _ = original.prepare_working(data, 0, animation.frame_count - 1)
        decoded = reference_working[node_count * 24:]
        current_bytes, previous_bytes = decoded[node_count * 12:node_count * 24], decoded[:node_count * 12]
        current, previous = C.create_string_buffer(current_bytes), C.create_string_buffer(previous_bytes)
        storage = C.create_string_buffer(len(reference_working))
        working = Working()
        require(lib.sf2_anim_prepare_new(C.byref(working), C.byref(animation), 0, animation.frame_count - 1,
                                         storage, len(reference_working) // 12) == 0, "native prepare")
        arm.uc.mem_write(arm.INPUT_ADDRESS, data)
        require(arm.call(arm.symbols["sf2_anim_open"], arm.OBJECT, arm.INPUT_ADDRESS, len(data)) == 0, "ARM open")
        require(arm.call(arm.symbols["sf2_anim_prepare_new"], 0x10003000, arm.OBJECT, 0,
                         animation.frame_count - 1, arm.OUTPUT, len(reference_working) // 12) == 0, "ARM prepare")
        arm.uc.mem_write(0x10400000, current_bytes)
        arm.uc.mem_write(0x10410000, previous_bytes)
        for mid_frames in (0, 1, 2, 3, 5, 6, 20):
            require(lib.sf2_anim_seed_history(C.byref(working), current, previous, node_count, mid_frames) == 0,
                    "native history")
            expected = original.seed_history(current_bytes, previous_bytes, mid_frames)
            require(storage.raw[:node_count * 24] == expected, f"history mismatch: {path.name}/{mid_frames}")
            require(storage.raw[node_count * 24:] == decoded, "history modified source working frames")
            require(arm.call(arm.symbols["sf2_anim_seed_history"], 0x10003000, 0x10400000,
                             0x10410000, node_count, mid_frames) == 0, "ARM history")
            require(bytes(arm.uc.mem_read(arm.OUTPUT, node_count * 24)) == expected, "ARM history data")
            digest.update(expected)
            history_cases += 1
        base_nodes = bytearray(node_count * 64)
        for i in range(node_count):
            base_nodes[i * 64 + 8:i * 64 + 20] = current_bytes[i * 12:(i + 1) * 12]
            base_nodes[i * 64 + 20:i * 64 + 32] = previous_bytes[i * 12:(i + 1) * 12]
            base_nodes[i * 64 + 60] = int(i % 3 == 0) # Shock input for skip branch.
        for samples in (1, 3, 7):
            curves = bytearray()
            for i in range(node_count):
                triple = [Vec3.from_buffer_copy(decoded[(f * node_count + i) * 12:(f * node_count + i + 1) * 12])
                          for f in (0, 1, min(2, animation.frame_count - 1))]
                values = (Vec3 * samples)()
                require(lib.sf2_anim_curve(*(C.byref(value) for value in triple), samples, values, samples) == 0,
                        "curve input generation")
                curves.extend(bytes(values))
            curve_buffer = C.create_string_buffer(bytes(curves))
            for index in sorted({0, samples // 2, samples - 1}):
                for timing_factor, current_factor in ((1, 1), (2, 2), (4, 2), (2, 4), (3, 3)):
                    skip = (index + timing_factor) % 2
                    state = struct.pack("<10f2IB3x", 3.5, -1.25, 0.0, 0.5, 0.125, -0.25,
                                        0.0625, 0.015625, -0.03125, 1 / timing_factor,
                                        index, timing_factor, 0)
                    nodes = C.create_string_buffer(bytes(base_nodes), len(base_nodes))
                    native_state = C.create_string_buffer(state, 52)
                    require(lib.sf2_anim_apply_step(nodes, node_count, curve_buffer, samples, native_state,
                                                    current_factor, skip) == 0, "native apply")
                    expected_nodes, expected_state = original.apply_step(bytes(base_nodes), bytes(curves), samples,
                                                                         state, current_factor, skip)
                    require(nodes.raw == expected_nodes, f"step nodes mismatch: {path.name}, {samples}, {index}")
                    require(native_state.raw == expected_state,
                            f"step state mismatch: {path.name}, n={samples}, i={index}, factors={timing_factor}/{current_factor}")
                    arm.uc.mem_write(0x10400000, bytes(base_nodes))
                    arm.uc.mem_write(0x10500000, bytes(curves))
                    arm.uc.mem_write(0x10004000, state)
                    require(arm.call(arm.symbols["sf2_anim_apply_step"], 0x10400000, node_count, 0x10500000,
                                     samples, 0x10004000, current_factor, skip) == 0, "ARM apply")
                    require(bytes(arm.uc.mem_read(0x10400000, len(base_nodes))) == expected_nodes, "ARM step nodes")
                    require(bytes(arm.uc.mem_read(0x10004000, 52)) == expected_state, "ARM step state")
                    digest.update(expected_nodes)
                    digest.update(expected_state)
                    step_cases += 1
                    applied_nodes += node_count
        require(source_hashes[path.name] == sha256(path.read_bytes()), "source changed")
        if (file_index + 1) % 100 == 0:
            print(f"History and translation step: {file_index + 1}/559", flush=True)
    report = {"animations_compared": len(source_hashes), "history_cases_compared": history_cases,
              "step_cases_compared": step_cases, "node_updates_compared": applied_nodes,
              "mid_frames": [0, 1, 2, 3, 5, 6, 20], "result_sha256": digest.hexdigest(),
              "original_functions": ["0x4a44de08", "0x4a44f5a0"],
              "original_allocator_fill": "0xA5", "source_files_unchanged": True,
              "armv6k_elf_sha256": sha256((output / "armv6k/sf2-animation-armv6k.elf").read_bytes()),
              "implementation_sha256": {
                  p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in
                  [ROOT / "engine/src/animation_working.c", ROOT / "engine/src/animation_step.c",
                   ROOT / "engine/include/sf2/animation_step.h", ROOT / "engine/include/sf2/animation.h",
                   ROOT / "tools/verify-animation-step.py", ROOT / "tools/sf2_recovery.py"]},
              "limitations": ["Step comparison uses typed pose/curve fixtures, not the full game scene",
                              "Move.Rotation is zero; rotation remains; alignment/mirroring have separate reports",
                              "Unwritten MacroNode Shock is rejected when skip_shocked is requested",
                              "Frame scheduling and complete Move transitions remain"]}
    executable = output / "test-step"
    subprocess.run(flags + ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g"] + modules +
                   [str(ROOT / "engine/tests/test_step.c"), "-lm", "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
    report["native_sanitizers"] = "ASan + UBSan passed"
    report["implementation_sha256"]["engine/tests/test_step.c"] = sha256((ROOT / "engine/tests/test_step.c").read_bytes())
    (output / "animation-step-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {history_cases} histories, {step_cases} steps, {applied_nodes} node updates")


if __name__ == "__main__":
    main()
