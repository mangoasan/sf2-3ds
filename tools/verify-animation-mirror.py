#!/usr/bin/env python3
"""Verify full original working-frame mirroring with typed model fixtures."""
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess

from sf2_recovery import ROOT, INPUT, ANIMATIONS, OriginalLoader, Arm11Reader, sha256
from sf2_scene_assets import OriginalSceneLoader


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
    library = output / "libsf2-mirror-native.so"
    modules = [str(path) for path in sorted((ROOT / "engine/src").glob("*.c"))]
    subprocess.run([os.environ.get("CC", "clang"), "-std=c11", "-O2", "-shared", "-fPIC",
                    "-Wall", "-Wextra", "-Werror", "-Wconversion", "-ffp-contract=off", "-fno-fast-math",
                    "-I", str(ROOT / "engine/include")] + modules + ["-lm", "-o", str(library)], check=True)
    lib = C.CDLL(str(library))
    lib.sf2_anim_open.argtypes = [C.POINTER(Animation), C.c_void_p, C.c_size_t]
    lib.sf2_anim_prepare_new.argtypes = [C.POINTER(Working), C.POINTER(Animation), C.c_uint32,
                                        C.c_uint32, C.c_void_p, C.c_size_t]
    lib.sf2_anim_mirror_working.argtypes = [C.POINTER(Working), C.c_void_p, C.c_uint32, C.c_void_p,
                                           C.c_uint32, C.c_uint32, C.c_int32, C.c_void_p]
    base = OriginalSceneLoader().load((INPUT / "unpacked/files/assets/models/skeleton.xml").read_bytes())
    base_names = [node["name"] for node in base["nodes"]]
    base_positions = b"".join(node["state"][:12] for node in base["nodes"])
    anchor_base, pivot_base = base_names.index("NHeel_1"), base_names.index("NPivot")
    original = OriginalLoader(INPUT / "ShadowFight2.elf")
    original.allocation_fill = 0xa5
    arm = Arm11Reader(output / "armv6k/sf2-animation-armv6k.elf")
    cases, active_cases, swapped, unchanged = 0, 0, 0, 0
    digest = hashlib.sha256()
    source_hashes = {}
    for file_index, path in enumerate(sorted(ANIMATIONS.glob("*.bin"))):
        data = path.read_bytes()
        source_hashes[path.name] = sha256(data)
        source = C.create_string_buffer(data)
        animation = Animation()
        require(lib.sf2_anim_open(C.byref(animation), source, len(data)) == 0, "native open")
        node_count = struct.unpack_from("<I", data, 5)[0]
        decoded = original.decode(data)["points"]
        service = decoded[:node_count * 24]
        if node_count >= 67:
            positions = base_positions + decoded[67 * 12:node_count * 12] + decoded[:24]
            names = base_names + [f"Extra{i}" for i in range(67, node_count)] + ["ExtraPair_1", "ExtraPair_2"]
            pairs = base["mirror_pairs"] + [(node_count, node_count + 1)]
            anchor, pivots, reflections = anchor_base, (anchor_base, pivot_base, node_count), (False, True)
        else:
            positions = decoded[:node_count * 12]
            names, pairs = [f"Point{i}" for i in range(node_count)], []
            anchor, pivots, reflections = 0xffffffff, (0,), (False,)
        pair_data = b"".join(struct.pack("<2I", *pair) for pair in pairs)
        pair_buffer = C.create_string_buffer(pair_data)
        arm.uc.mem_write(arm.INPUT_ADDRESS, data)
        require(arm.call(arm.symbols["sf2_anim_open"], arm.OBJECT, arm.INPUT_ADDRESS, len(data)) == 0, "ARM open")
        for reflected in reflections:
            model_positions = bytearray(positions)
            if reflected:
                for offset in range(0, len(model_positions), 12):
                    bits = struct.unpack_from("<I", model_positions, offset)[0] ^ 0x80000000
                    struct.pack_into("<I", model_positions, offset, bits)
            model_nodes = bytearray(len(names) * 64)
            for i in range(len(names)):
                model_nodes[i * 64 + 8:i * 64 + 20] = model_positions[i * 12:(i + 1) * 12]
                model_nodes[i * 64 + 20:i * 64 + 32] = model_positions[i * 12:(i + 1) * 12]
            nodes_buffer = C.create_string_buffer(bytes(model_nodes))
            for pivot in pivots:
                for facing in (-1, 1):
                    points_count = node_count * (animation.frame_count + 2)
                    storage, working = C.create_string_buffer(points_count * 12), Working()
                    require(lib.sf2_anim_prepare_new(C.byref(working), C.byref(animation), 0,
                                                     animation.frame_count - 1, storage, points_count) == 0, "native prepare")
                    C.memmove(storage, service, len(service))
                    initial = (pivot, int(anchor == 0xffffffff))
                    state = C.create_string_buffer(struct.pack("<2I", *initial), 8)
                    require(lib.sf2_anim_mirror_working(C.byref(working), nodes_buffer, len(names), pair_buffer,
                                                       len(pairs), anchor, facing, state) == 0, "native mirror")
                    expected, expected_state = original.mirror_working(data, bytes(model_positions), names, pairs,
                                                                         anchor, facing, initial, service)
                    require(storage.raw == expected and struct.unpack("<2I", state.raw) == expected_state,
                            f"native mirror mismatch: {path.name}, facing={facing}, reflected={reflected}, pivot={pivot}")
                    require(nodes_buffer.raw[:len(model_nodes)] == bytes(model_nodes), "reference model changed")
                    require(arm.call(arm.symbols["sf2_anim_prepare_new"], 0x10003000, arm.OBJECT, 0,
                                     animation.frame_count - 1, arm.OUTPUT, points_count) == 0, "ARM prepare")
                    arm.uc.mem_write(arm.OUTPUT, service)
                    arm.uc.mem_write(0x10400000, bytes(model_nodes))
                    arm.uc.mem_write(0x10600000, pair_data)
                    arm.uc.mem_write(0x10004000, struct.pack("<2I", *initial))
                    require(arm.call(arm.symbols["sf2_anim_mirror_working"], 0x10003000, 0x10400000,
                                     len(names), 0x10600000, len(pairs), anchor, facing, 0x10004000) == 0, "ARM mirror")
                    require(bytes(arm.uc.mem_read(arm.OUTPUT, len(expected))) == expected, "ARM mirror points")
                    require(struct.unpack("<2I", arm.uc.mem_read(0x10004000, 8)) == expected_state, "ARM mirror state")
                    digest.update(expected)
                    digest.update(struct.pack("<2I", *expected_state))
                    cases += 1
                    if anchor != 0xffffffff:
                        active_cases += 1
                        swapped += int(bool(expected_state[1]))
                        unchanged += int(not expected_state[1])
        require(source_hashes[path.name] == sha256(path.read_bytes()), "original asset changed")
        if (file_index + 1) % 100 == 0:
            print(f"Original working-frame mirror: {file_index + 1}/559", flush=True)
    require(swapped and unchanged, "both relative mirror branches must execute")
    report = {"animations_compared": len(source_hashes), "mirror_cases_compared": cases,
              "relative_mirror_cases": active_cases, "relative_swapped": swapped, "relative_unchanged": unchanged,
              "original_function": "0x4a44d258", "reference_scene_pairs": len(base["mirror_pairs"]),
              "result_sha256": digest.hexdigest(), "original_allocator_fill": "0xA5",
              "source_files_unchanged": True,
              "armv6k_elf_sha256": sha256((output / "armv6k/sf2-animation-armv6k.elf").read_bytes()),
              "implementation_sha256": {
                  p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in
                  [ROOT / "engine/src/animation_mirror.c", ROOT / "engine/include/sf2/animation_step.h",
                   ROOT / "tools/verify-animation-mirror.py", ROOT / "tools/sf2_recovery.py"]},
              "limitations": ["Typed model fixtures use original skeleton positions/names/pairs plus explicit extra nodes",
                              "This verifies mirroring, not complete Move initialization or model composition"]}
    (output / "animation-mirror-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {cases} mirror cases; relative swap={swapped}, no swap={unchanged}")


if __name__ == "__main__":
    main()
