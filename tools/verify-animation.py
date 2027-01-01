#!/usr/bin/env python3
"""Compare native C and ARMv6K C against the original 1.9.38 ARM loader.

Usage: .tools/python/bin/python tools/verify-animation.py
First run tools/build-animation-armv6k. All source assets remain read-only.
"""

import argparse
import bisect
import csv
import ctypes as C
import json
import os
import hashlib
import struct
import subprocess
from collections import Counter

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from elftools.elf.elffile import ELFFile

from sf2_recovery import (ROOT, INPUT, ANIMATIONS, sha256, read_skeleton,
                          OriginalLoader, Arm11Reader)


class Animation(C.Structure):
    _fields_ = [("data", C.c_void_p), ("size", C.c_size_t),
                ("frame_count", C.c_uint32), ("point_count", C.c_uint32)]


class Frame(C.Structure):
    _fields_ = [("xyz_le", C.c_void_p), ("point_count", C.c_uint32),
                ("source_flags", C.c_uint8)]


class Vec3(C.Structure):
    _fields_ = [("x", C.c_float), ("y", C.c_float), ("z", C.c_float)]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def native_library(output):
    cc = os.environ.get("CC", "clang")
    flags = [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wconversion",
             "-fno-fast-math", "-ffp-contract=off", "-I", str(ROOT / "engine/include")]
    modules = [str(ROOT / "engine/src/animation.c"), str(ROOT / "engine/src/vector.c")]
    executable = output / "test-animation"
    subprocess.run(flags + ["-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                            "-g"] + modules + [str(ROOT / "engine/tests/test_animation.c"),
                            "-o", str(executable)], check=True)
    subprocess.run([str(executable), str(ANIMATIONS / "stance_idle.bin")], check=True)
    library = output / "libsf2-animation-native.so"
    subprocess.run(flags + ["-O2", "-shared", "-fPIC"] + modules + ["-o", str(library)], check=True)
    lib = C.CDLL(str(library))
    lib.sf2_anim_open.argtypes = [C.POINTER(Animation), C.c_void_p, C.c_size_t]
    lib.sf2_anim_decode.argtypes = [C.POINTER(Animation), C.POINTER(Vec3), C.c_size_t]
    lib.sf2_anim_frame.argtypes = [C.POINTER(Animation), C.c_uint32, C.POINTER(Frame)]
    lib.sf2_anim_end_frame.argtypes = [C.POINTER(Animation), C.c_uint8]
    lib.sf2_anim_end_frame.restype = C.c_uint8
    lib.sf2_vec3_lerp.argtypes = [C.POINTER(Vec3), C.POINTER(Vec3), C.POINTER(Vec3), C.c_float]
    lib.sf2_vec3_lerp.restype = C.c_void_p
    return lib


def check_original_image():
    raw = (INPUT / "ShadowFight2.s3e.raw").read_bytes()
    digest = sha256(raw)
    # The 4b22... checksum in VITA_PORT_REVIEW is the LZMA-compressed APK entry.
    require(digest == "0cd914903535194a4ffb1d5a639ac81a4be833b83aa0a673961a9879debe5220",
            "unexpected original XE3U image")
    manifest = json.loads((INPUT / "image-manifest.json").read_text())
    with (INPUT / "ShadowFight2.elf").open("rb") as stream:
        elf = ELFFile(stream)
        segment = next(elf.iter_segments())
        require(segment["p_vaddr"] == 0x4a000000, "unexpected original ELF base")
        original = raw[manifest["code_off"]:manifest["code_off"] + manifest["code_file"]]
        require(segment.data() == original, "ELF payload differs from original XE3U")
    return {"raw_sha256": digest, "elf_sha256": sha256((INPUT / "ShadowFight2.elf").read_bytes()),
            "elf_payload_matches_xe3u": True, "base": "0x4a000000"}


def check_arm_binary(path, hardfp=False, application=False):
    attributes = path.with_suffix(".attributes").read_text()
    require("Tag_CPU_arch: v6K" in attributes, "ARM ELF must declare ARMv6K")
    require("Tag_FP_arch: VFPv2" in attributes, "unexpected FPU target")
    has_vfp_args = "Tag_ABI_VFP_args: VFP registers" in attributes
    require(has_vfp_args == hardfp, "unexpected ELF float ABI")
    forbidden = {"movw", "movt", "ubfx", "sbfx", "bfi", "bfc"}
    count = 0
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        text = elf.get_section_by_name(".text")
        symbols = elf.get_section_by_name(".symtab")
        sdk_weak = {"userAppInit", "userAppExit", "__deregister_frame_info", "__register_frame_info",
                    "__syscall_tls_create", "__syscall_tls_delete", "__syscall_tls_set", "__syscall_tls_get",
                    "__gnu_Unwind_Find_exidx"}
        weak_hooks = [s.name for s in symbols.iter_symbols() if s.name and s["st_shndx"] == "SHN_UNDEF"
                      and application and s["st_info"]["bind"] == "STB_WEAK" and s.name in sdk_weak]
        undefined = [s.name for s in symbols.iter_symbols()
                     if s.name and s["st_shndx"] == "SHN_UNDEF" and s.name not in weak_hooks]
        require(not undefined, f"unresolved ARM ELF symbols: {undefined}")
        # Respect ELF ARM mapping symbols: literal pools in .text are data.
        text_index = next(i for i, section in enumerate(elf.iter_sections()) if section.name == ".text")
        markers = sorted((s["st_value"], s.name[:2]) for s in symbols.iter_symbols()
                         if s["st_shndx"] == text_index and s.name[:2] in ("$a", "$d", "$t"))
        require(markers and markers[0] == (text["sh_addr"], "$a"), "missing ARM mapping symbols")
        markers.append((text["sh_addr"] + text["sh_size"], "$d"))
        for (start, kind), (end, _) in zip(markers, markers[1:]):
            if kind == "$d":
                continue
            require(kind == "$a", "unexpected Thumb code in ARM-only module")
            region = text.data()[start - text["sh_addr"]:end - text["sh_addr"]]
            instructions = list(Cs(CS_ARCH_ARM, CS_MODE_ARM).disasm(region, start))
            require(sum(ins.size for ins in instructions) == len(region), "undecoded ARM code")
            for ins in instructions:
                require(ins.mnemonic not in forbidden, f"forbidden instruction {ins.mnemonic}")
                count += 1
        code_bytes = text["sh_size"]
    return {"elf_sha256": sha256(path.read_bytes()), "text_bytes": code_bytes,
            "instruction_count": count, "unresolved_symbols": undefined, "optional_sdk_weak_hooks": weak_hooks,
            "cpu": "ARMv6K", "fpu": "VFPv2", "abi": "SDK hardfp, Vec3 lerp explicitly base AAPCS" if hardfp else "base AAPCS (softfp)",
            "unaligned_input": "base + 1; compiled with -mno-unaligned-access",
            "armv7_negative_control": "ARM11 rejects MOVW (UC_ERR_INSN_INVALID)",
            "execution_model": "Unicorn ARM11 MPCore"}


def trace_closure(original, data):
    with (INPUT / "decompiled/functions.tsv").open() as stream:
        functions = sorted(csv.DictReader(stream, delimiter="\t"),
                           key=lambda row: int(row["address"], 16))
    addresses = [int(row["address"], 16) for row in functions]
    found = {}
    for address in original.trace(data):
        index = bisect.bisect_right(addresses, address) - 1
        if index < 0:
            continue
        row = functions[index]
        # body_bytes comes from Ghidra, whose function boundaries remain evidence.
        if address < addresses[index] + int(row["body_bytes"]):
            found[row["address"]] = row["name"]
    return [{"address": address, "name": found[address]} for address in sorted(found)]


def check_lerp(lib, original, arm11, sample):
    reference = original.decode(sample)
    points = reference["points"]
    node_count = reference["frames"][0][1]
    tested, digest = 0, hashlib.sha256()
    alphas = (-0.25, 0.0, 0.1, 1 / 3, 0.5, 0.9, 1.0, 1.25)
    for frame in range(len(reference["frames"]) - 1):
        for node in (0, 18, 54, 66):
            offset = (frame * node_count + node) * 12
            a_bytes = points[offset:offset + 12]
            b_bytes = points[offset + node_count * 12:offset + node_count * 12 + 12]
            for t in alphas:
                t_bits = struct.unpack("<I", struct.pack("<f", t))[0]
                native_a, native_b = Vec3.from_buffer_copy(a_bytes), Vec3.from_buffer_copy(b_bytes)
                out = Vec3()
                pointer = lib.sf2_vec3_lerp(C.byref(out), C.byref(native_a), C.byref(native_b), t)
                require(pointer == C.addressof(out), "native lerp return pointer")
                expected = original.lerp(0x4a21cc0c, a_bytes, b_bytes, t_bits)
                actual = arm11.lerp(arm11.symbols["sf2_vec3_lerp"], a_bytes, b_bytes, t_bits)
                require(expected == actual == bytes(out), f"lerp mismatch at frame {frame}, node {node}, t={t}")
                digest.update(expected)
                tested += 1
    for alias in (1, 2):
        a, b = Vec3.from_buffer_copy(points[:12]), Vec3.from_buffer_copy(points[12:24])
        out = a if alias == 1 else b
        lib.sf2_vec3_lerp(C.byref(out), C.byref(a), C.byref(b), 0.1)
        t_bits = struct.unpack("<I", struct.pack("<f", 0.1))[0]
        expected = original.lerp(0x4a21cc0c, points[:12], points[12:24], t_bits, alias)
        actual = arm11.lerp(arm11.symbols["sf2_vec3_lerp"], points[:12], points[12:24], t_bits, alias)
        require(expected == actual == bytes(out), "aliased lerp mismatch")
        digest.update(expected)
        tested += 1
    return {"original_address": "0x4a21cc0c", "caller": "0x4a48aa64",
            "comparisons": tested, "result_sha256": digest.hexdigest(),
            "input": "adjacent stance_idle.bin frames, nodes 0/18/54/66",
            "alphas": alphas, "input_aliases": "both passed",
            "float_argument": "r3, base AAPCS softfp", "fp_contract": "off"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm-elf", type=lambda x: ROOT / x,
                        default=ROOT / "build/recovery/armv6k/sf2-animation-armv6k.elf")
    parser.add_argument("--hard-float", action="store_true", help="validate the SDK-compatible hardfp ELF")
    parser.add_argument("--report-name", help="separate report filename for application ELF validation")
    parser.add_argument("--application", action="store_true", help="allow the SDK's named optional weak hooks")
    args = parser.parse_args()
    output = ROOT / "build/recovery"
    output.mkdir(parents=True, exist_ok=True)
    image = check_original_image()
    arm_build = check_arm_binary(args.arm_elf, args.hard_float, args.application)
    lib = native_library(output)
    original = OriginalLoader(INPUT / "ShadowFight2.elf")
    arm11 = Arm11Reader(args.arm_elf)
    # Install trace before Unicorn caches these translation blocks.
    closure = trace_closure(original, (ANIMATIONS / "stance_idle.bin").read_bytes())
    require(any(f["address"] == "4a46ab60" for f in closure), "missing original execution trace")
    paths = sorted(ANIMATIONS.glob("*.bin"))
    require(len(paths) == 559, f"expected 559 original animations, found {len(paths)}")
    before = {p.name: sha256(p.read_bytes()) for p in paths}
    node_counts, flags = Counter(), Counter()
    records = []
    for file_index, path in enumerate(paths):
        data = path.read_bytes()
        # +1 offset verifies unaligned input for the host module as well.
        source = C.create_string_buffer(b"\0" + data)
        animation = Animation()
        require(lib.sf2_anim_open(C.byref(animation), C.addressof(source) + 1, len(data)) == 0,
                f"native open failed: {path.name}")
        decoded = (Vec3 * animation.point_count)()
        require(lib.sf2_anim_decode(C.byref(animation), decoded, animation.point_count) == 0,
                f"native decode failed: {path.name}")
        native_bytes = bytes(decoded)
        reference = original.decode(data)
        require(native_bytes == reference["points"], f"original/native mismatch: {path.name}")
        require(len(reference["frames"]) == animation.frame_count, "frame count mismatch")
        require(reference["end_frame"] == lib.sf2_anim_end_frame(C.byref(animation), 0),
                "default EndFrame mismatch")
        offset = 0
        frame_counts = set()
        for frame_index, (original_offset, original_count) in enumerate(reference["frames"]):
            frame = Frame()
            require(lib.sf2_anim_frame(C.byref(animation), frame_index, C.byref(frame)) == 0,
                    "native frame lookup failed")
            require(frame.point_count == original_count and original_offset == offset,
                    f"frame span mismatch: {path.name}/{frame_index}")
            offset += original_count * 12
            node_counts[original_count] += 1
            frame_counts.add(original_count)
            flags[frame.source_flags] += 1
        arm_bytes, arm_frames, arm_end = arm11.decode(data, animation.point_count)
        require(arm_bytes == reference["points"] and arm_frames == animation.frame_count and
                arm_end == reference["end_frame"], f"ARM11 mismatch: {path.name}")
        records.append({"file": path.name, "sha256": before[path.name], "bytes": len(data),
                        "frames": animation.frame_count, "points": animation.point_count,
                        "points_per_frame": sorted(frame_counts),
                        "original_allocation_bytes": reference["allocation_bytes"],
                        "decoded_sha256": sha256(native_bytes)})
        if (file_index + 1) % 100 == 0:
            print(f"Compared original/native/ARM11: {file_index + 1}/{len(paths)}", flush=True)

    sample = (ANIMATIONS / "stance_idle.bin").read_bytes()
    lerp = check_lerp(lib, original, arm11, sample)
    reuse = original.decode(sample, end_frame=17, reuse_points=True)
    require(reuse["end_frame"] == 17 and reuse["points"] == original.decode(sample)["points"],
            "existing point container / explicit EndFrame branch failed")
    # Original has no bounds checks; malformed assets go only to the safe reader.
    # Well-formed edge cases can be compared with original ARM safely.
    edge_cases = [struct.pack("<I", 0), struct.pack("<IBI", 1, 255, 0),
                  struct.pack("<IBIBI3I", 2, 1, 0, 5, 1, 0x80000000, 0x7fa12345, 0x7f800000)]
    for data in edge_cases:
        source = C.create_string_buffer(data)
        animation = Animation()
        require(lib.sf2_anim_open(C.byref(animation), source, len(data)) == 0, "edge open")
        decoded = (Vec3 * animation.point_count)()
        require(lib.sf2_anim_decode(C.byref(animation), decoded, animation.point_count) == 0, "edge decode")
        reference = original.decode(data)
        require(reference["points"] == bytes(decoded), "edge original/native mismatch")
        arm_bytes, _, arm_end = arm11.decode(data, animation.point_count)
        require(arm_bytes == reference["points"] and arm_end == reference["end_frame"] ==
                lib.sf2_anim_end_frame(C.byref(animation), 0), "edge ARM11 mismatch")

    skeleton_paths = sorted((INPUT / "unpacked").glob("*/assets/models/skeleton*.xml"))
    skeletons = [read_skeleton(path) for path in skeleton_paths]
    standard = next(s for s in skeletons if s["source"].endswith("files/assets/models/skeleton.xml"))
    require(len(standard["nodes"]) == 67, "standard skeleton node count")
    require(next(r for r in records if r["file"] == "stance_idle.bin")["points_per_frame"] == [67],
            "stance/skeleton count mismatch")
    require(before == {p.name: sha256(p.read_bytes()) for p in paths}, "source assets changed")
    require(check_original_image() == image, "original executable changed")
    require(all(s["sha256"] == sha256((ROOT / s["source"]).read_bytes()) for s in skeletons),
            "source skeleton changed")
    corpus_digest = sha256(json.dumps(before, sort_keys=True).encode())
    report = {"version": "1.9.38 / 1000109", "original": image, "armv6k": arm_build,
              "implementation_sha256": {
                  path.relative_to(ROOT).as_posix(): sha256(path.read_bytes())
                  for path in sorted(list((ROOT / "engine").rglob("*.c")) +
                                     list((ROOT / "engine").rglob("*.h")) +
                                     [ROOT / "engine/Makefile", ROOT / "tools/sf2_recovery.py",
                                      ROOT / "tools/verify-animation.py", ROOT / "tools/build-animation-armv6k",
                                      ROOT / "tools/requirements-recovery.txt"])},
              "animations_compared": len(records), "frames_compared": sum(r["frames"] for r in records),
              "points_compared": sum(r["points"] for r in records),
              "source_bytes": sum(r["bytes"] for r in records), "corpus_sha256": corpus_digest,
              "points_per_frame_histogram": dict(sorted(node_counts.items())),
              "source_flags_histogram": dict(sorted(flags.items())),
              "sample": next(r for r in records if r["file"] == "stance_idle.bin"),
              "max_original_animation_allocation": max(r["original_allocation_bytes"] for r in records),
              "sum_individual_original_allocations": sum(r["original_allocation_bytes"] for r in records),
              "source_files_unchanged": True, "native_sanitizers": "ASan + UBSan passed",
              "additional_original_cases": len(edge_cases),
              "existing_point_container_and_explicit_endframe": "passed",
              "vector_interpolation": lerp,
              "sample_executed_closure": closure,
              "skeletons_read": [{"source": s["source"], "sha256": s["sha256"],
                                   "nodes": len(s["nodes"]), "edges": len(s["edges"])} for s in skeletons],
              "limitations": ["No complete game or scene constructors were executed",
                              "new/delete are hooked; original containers and memcpy execute unchanged",
                              "Full runtime XML/physics are outside this reader check; graph restoration has a separate report",
                              "Source flag meaning remains unknown; playback/timing have separate reports",
                              "ARM11 emulation is not real Old/New 3DS validation"]}
    report_name = args.report_name or ("animation-hardfp-validation.json" if args.hard_float else "animation-validation.json")
    (output / report_name).write_text(json.dumps(report, indent=2) + "\n")
    (output / "animation-corpus.json").write_text(json.dumps(records, indent=2) + "\n")
    (output / "skeletons.json").write_text(json.dumps(skeletons, indent=2) + "\n")
    print(f"PASS: {len(records)} animations, {report['frames_compared']} frames, "
          f"{report['points_compared']} points; original == native C == ARMv6K on ARM11", flush=True)
    print(f"Report: {output / report_name}")


if __name__ == "__main__":
    main()
