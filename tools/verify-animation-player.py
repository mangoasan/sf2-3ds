#!/usr/bin/env python3
"""Compare pose-only f800 traces with original ARM and recovered ARM11 C."""
import ctypes as C
import argparse
import hashlib
import json
import os
import struct
import subprocess

from sf2_recovery import ROOT, INPUT, ANIMATIONS, OriginalLoader, Arm11Reader, sha256


class Animation(C.Structure):
    _fields_ = [("data", C.c_void_p), ("size", C.c_size_t),
                ("frame_count", C.c_uint32), ("point_count", C.c_uint32)]


class Working(C.Structure):
    _fields_ = [("points", C.c_void_p)] + [(name, C.c_uint32) for name in
                 ("frame_count", "node_count", "source_first", "source_last")]


def require(value, message):
    if not value: raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hard-float", action="store_true")
    parser.add_argument("--arm-elf", type=lambda name: ROOT / name)
    parser.add_argument("--report-name")
    args = parser.parse_args()
    output = ROOT / "build/recovery"
    flags = [os.environ.get("CC", "clang"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wconversion",
             "-ffp-contract=off", "-fno-fast-math", "-I", str(ROOT / "engine/include")]
    sources = sorted((ROOT / "engine/src").glob("*.c"))
    library = output / "libsf2-player-native.so"
    subprocess.run(flags + ["-shared", "-fPIC"] + list(map(str, sources)) + ["-lm", "-o", str(library)], check=True)
    lib = C.CDLL(str(library))
    lib.sf2_anim_player_begin.argtypes = [C.c_void_p, C.POINTER(Working)] + [C.c_uint32] * 4
    lib.sf2_anim_player_update_pose.argtypes = [C.c_void_p, C.POINTER(Working), C.c_void_p,
        C.c_uint32, C.c_void_p, C.c_size_t, C.c_uint32, C.c_uint32]
    original = OriginalLoader(INPUT / "ShadowFight2.elf")
    original.allocation_fill = 0xa5
    arm_path = args.arm_elf or output / ("armv6k/sf2-engine-hardfp.elf" if args.hard_float else "armv6k/sf2-animation-armv6k.elf")
    arm = Arm11Reader(arm_path)
    digest = hashlib.sha256()
    traces = updates = applied_nodes = ends = loop_returns = 0
    modes, physics_cases, source_hashes = {}, {}, {}

    def trace(path, first, last, mid, looped, physics, mode, limit=None):
        nonlocal traces, updates, applied_nodes, ends, loop_returns
        data = path.read_bytes()
        working_bytes, current, previous = original.begin_pose_player(data, first, last, mid, looped, physics, mode)
        count = len(current) // 12
        storage = C.create_string_buffer(working_bytes, len(working_bytes))
        working = Working(C.addressof(storage), last - first + 3, count, first, last)
        records = bytearray(count * 64)
        for i in range(count):
            records[i * 64 + 8:i * 64 + 20] = current[i * 12:(i + 1) * 12]
            records[i * 64 + 20:i * 64 + 32] = previous[i * 12:(i + 1) * 12]
        nodes = C.create_string_buffer(bytes(records), len(records))
        player = C.create_string_buffer(120)
        require(lib.sf2_anim_player_begin(player, C.byref(working), mid, looped, physics, mode) == 0, "native begin")
        # Nonzero translation fixtures verify integration and acceleration.
        velocity = struct.pack("<6f", .25, -.125, .0625, .015625, -.0078125, .00390625)
        C.memmove(C.addressof(player) + 12, velocity, 24)
        original.uc.mem_write(0x1000b000 + 0xb0, velocity)
        arm.uc.mem_write(arm.OUTPUT, working_bytes)
        arm.uc.mem_write(0x10003000, struct.pack("<5I", arm.OUTPUT, working.frame_count, count, first, last))
        arm.uc.mem_write(0x10400000, bytes(records))
        require(arm.call(arm.symbols["sf2_anim_player_begin"], 0x10004000, 0x10003000,
                         mid, looped, physics, mode) == 0, "ARM begin")
        arm.uc.mem_write(0x10004000 + 12, velocity)
        capacity = count * (mid + 1) * 4
        curves = C.create_string_buffer(capacity * 12)
        previous_index = 0
        end_seen = False
        try:
            for tick in range(limit or 1500):
                factor = (1, 1, 2, 4, 2, 1, 1)[tick % 7]
                expected_state, expected_pose, expected_frames = original.update_pose_player(factor)
                require(lib.sf2_anim_player_update_pose(player, C.byref(working), nodes, count, curves,
                    capacity, factor, 0) == 0, "native update")
                label = f"{path.name}/{first}:{last}/mid{mid}/loop{looped}/physics{physics}/mode{mode}/tick{tick}"
                if player.raw != expected_state:
                    want, got = struct.unpack("<30I", expected_state), struct.unpack("<30I", player.raw)
                    raise RuntimeError(f"state mismatch {label}: " + str([(i, hex(a), hex(b)) for i, (a,b) in enumerate(zip(want,got)) if a != b]))
                pose = b"".join(nodes.raw[i * 64 + 8:i * 64 + 32] for i in range(count))
                require(pose == expected_pose, "native pose mismatch " + label)
                require(working.frame_count == expected_frames, "native working view mismatch " + label)
                require(arm.call(arm.symbols["sf2_anim_player_update_pose"], 0x10004000, 0x10003000,
                    0x10400000, count, 0x10500000, capacity, factor, 0) == 0, "ARM update")
                require(bytes(arm.uc.mem_read(0x10004000, 120)) == expected_state, "ARM state mismatch " + label)
                arm_nodes = bytes(arm.uc.mem_read(0x10400000, count * 64))
                require(b"".join(arm_nodes[i * 64 + 8:i * 64 + 32] for i in range(count)) == expected_pose,
                        "ARM pose mismatch " + label)
                require(arm.read32(0x10003000 + 4) == expected_frames, "ARM working view mismatch " + label)
                state = struct.unpack("<30I", expected_state)
                index = state[16]
                if looped and index < previous_index: loop_returns += 1
                previous_index = index
                digest.update(expected_state); digest.update(expected_pose)
                updates += 1; applied_nodes += count
                if state[29]: ends += 1; end_seen = True
                if end_seen and not state[27] and not state[26]: break
            if not looped:
                require(end_seen and not state[27], "trace never completed " + label)
        finally:
            original.end_pose_player()
        traces += 1
        modes[str(mode)] = modes.get(str(mode), 0) + 1
        physics_cases[str(physics)] = physics_cases.get(str(physics), 0) + 1

    for file_index, path in enumerate(sorted(ANIMATIONS.glob("*.bin"))):
        data = path.read_bytes()
        source_hashes[path.name] = sha256(data)
        frames = struct.unpack_from("<I", data)[0]
        first = min(3 if file_index % 2 else 0, frames - 1)
        last = min(first + 5, frames - 1)
        looped = int(file_index % 5 == 0 and first + 2 < last - first + 3)
        trace(path, first, last, (0, 1, 2, 5)[file_index % 4], looped,
              (file_index // 2) % 2, file_index % 2, 90 if looped else None)
        require(source_hashes[path.name] == sha256(path.read_bytes()), "source changed")
        if (file_index + 1) % 50 == 0: print(f"Original f800 traces: {file_index + 1}/559", flush=True)
    for name in ("stance_idle", "upper_cut", "front_kick", "magic_death_ray_player", "ranged_light_player"):
        path = ANIMATIONS / (name + ".bin")
        frames = struct.unpack_from("<I", path.read_bytes())[0]
        for mode in (0, 1): trace(path, 0, frames - 1, 2, 0, 0, mode)
        trace(path, 0, frames - 1, 2, 1, 0, 0, frames * 10)
    report = {"animations_compared": len(source_hashes), "traces_compared": traces,
        "updates_compared": updates, "pose_node_records_compared": applied_nodes, "end_events_observed": ends,
        "loop_returns_observed": loop_returns, "modes": modes, "physics_frame_numbering": physics_cases,
        "current_factor_sequence": [1,1,2,4,2,1,1], "result_sha256": digest.hexdigest(),
        "original_functions": ["0x4a44f800", "0x4a44dfa4", "0x4a44f5a0", "0x4a44eff8", "0x4a44e40c"],
        "original_allocator_fill": "0xA5", "original_update_functions_stubbed": False,
        "source_files_unchanged": True, "armv6k_elf_sha256": sha256(arm_path.read_bytes()),
        "implementation_sha256": {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in
            sources + [ROOT / "engine/include/sf2/animation_player.h", ROOT / "tools/sf2_recovery.py", ROOT / "tools/verify-animation-player.py"]},
        "limitations": ["Pose-only: Rotation=0, NoWallRepulsion=1, no parent, empty interval/trigger/observer vectors",
                        "Original dispatch code executes; no battle interval, damage or trigger behavior is claimed",
                        "Typed model/Move fixture, not full original scene initialization",
                        "Invalid original loop indices are rejected instead of logged frame-zero fallback"]}
    suffix = "-hardfp" if args.hard_float else ""
    report["arm_float_abi"] = "hardfp" if args.hard_float else "softfp"
    executable = output / "test-player"
    subprocess.run(flags + ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g"] +
        list(map(str, sources)) + [str(ROOT / "engine/tests/test_player.c"), "-lm", "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
    report["native_sanitizers"] = "ASan + UBSan passed"
    report["implementation_sha256"]["engine/tests/test_player.c"] = sha256((ROOT / "engine/tests/test_player.c").read_bytes())
    (output / (args.report_name or ("animation-player" + suffix + "-validation.json"))).write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {traces} original f800 traces, {updates} updates, {ends} ends, {loop_returns} loop returns", flush=True)


if __name__ == "__main__": main()
