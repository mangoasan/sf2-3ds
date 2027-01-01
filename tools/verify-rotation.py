#!/usr/bin/env python3
"""Compare original XY rotation and the recovered C/libm on original poses."""
import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT, INPUT, ANIMATIONS, OriginalLoader, Arm11Reader, sha256


class Vec3(C.Structure):
    _fields_ = [(axis, C.c_float) for axis in ("x", "y", "z")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hard-float", action="store_true")
    parser.add_argument("--arm-elf", type=lambda name: ROOT / name)
    parser.add_argument("--report-name")
    args = parser.parse_args()
    output = ROOT / "build/recovery"
    source = ROOT / "engine/src/rotation.c"
    flags = [os.environ.get("CC", "clang"), "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wconversion",
             "-ffp-contract=off", "-fno-fast-math", "-fno-builtin-sin", "-fno-builtin-cos",
             "-I", str(ROOT / "engine/include")]
    suffix = "-hardfp" if args.hard_float else ""
    library = output / ("libsf2-rotation-native" + suffix + ".so")
    subprocess.run(flags + ["-O2", "-shared", "-fPIC", str(source), "-lm", "-o", str(library)], check=True)
    lib = C.CDLL(str(library))
    lib.sf2_vec3_rotate_xy.argtypes = [C.POINTER(Vec3), C.c_float, C.POINTER(Vec3)]
    arm_path = args.arm_elf or output / ("armv6k/sf2-engine-hardfp.elf" if args.hard_float else "armv6k/sf2-animation-armv6k.elf")
    arm, original = Arm11Reader(arm_path), OriginalLoader(INPUT / "ShadowFight2.elf")
    moves = INPUT / "unpacked/files/assets/animations/moves.xml"
    original_angles = sorted({float(node.attrib["Angle"]) for node in ET.parse(moves).getroot().iter("Rotation")})
    if original_angles != [-90.0, -5.0, 5.0]: raise RuntimeError("rotation corpus changed")
    angles = [-90.0,-5.0,0.0,5.0,90.0,180.0,360.0]
    digest, cases, aliases = hashlib.sha256(), 0, 0

    def compare(point_bytes, pivot_bytes, angle, alias, label):
        nonlocal cases, aliases
        point, pivot = Vec3.from_buffer_copy(point_bytes), Vec3.from_buffer_copy(pivot_bytes)
        original.uc.mem_write(0x10002000, point_bytes)
        original.uc.mem_write(0x10002010, pivot_bytes)
        angle_bits = struct.unpack("<I", struct.pack("<f", angle))[0]
        original.call(0x4a21c898, 0x10002000, angle_bits, 0x10002000 if alias else 0x10002010)
        expected = bytes(original.uc.mem_read(0x10002000, 12))
        if lib.sf2_vec3_rotate_xy(C.byref(point), angle, C.byref(point if alias else pivot)):
            raise RuntimeError("native rotation rejected " + label)
        if bytes(point) != expected: raise RuntimeError("native rotation mismatch " + label)
        arm.uc.mem_write(arm.OUTPUT, point_bytes)
        arm.uc.mem_write(arm.OUTPUT + 16, pivot_bytes)
        if arm.call(arm.symbols["sf2_vec3_rotate_xy"], arm.OUTPUT, angle_bits,
                    arm.OUTPUT if alias else arm.OUTPUT + 16): raise RuntimeError("ARM rotation rejected " + label)
        if bytes(arm.uc.mem_read(arm.OUTPUT, 12)) != expected: raise RuntimeError("ARM rotation mismatch " + label)
        if bytes(point)[8:] != point_bytes[8:]: raise RuntimeError("Z changed")
        if not alias and (bytes(pivot) != pivot_bytes or bytes(arm.uc.mem_read(arm.OUTPUT + 16,12)) != pivot_bytes):
            raise RuntimeError("pivot input changed")
        digest.update(expected); cases += 1; aliases += bool(alias)

    hashes = {}
    for index, path in enumerate(sorted(ANIMATIONS.glob("*.bin"))):
        raw = path.read_bytes(); hashes[path.name] = sha256(raw)
        nodes = struct.unpack_from("<I", raw, 5)[0]
        decoded = original.decode(raw)["points"]
        frames = len(decoded) // 12 // nodes
        for frame in sorted({0,frames // 2,frames - 1}):
            pivot = decoded[(frame * nodes + nodes // 2) * 12:(frame * nodes + nodes // 2 + 1) * 12]
            for node in sorted({0,nodes // 2,nodes - 1}):
                point = decoded[(frame * nodes + node) * 12:(frame * nodes + node + 1) * 12]
                for angle in angles: compare(point,pivot,angle,False,f"{path.name}/{frame}/{node}/{angle}")
        compare(decoded[:12], decoded[:12], 5.0, True, path.name + "/alias")
        if sha256(path.read_bytes()) != hashes[path.name]: raise RuntimeError("source changed")
        if (index + 1) % 100 == 0: print(f"Original XY rotation: {index + 1}/559", flush=True)
    for point in (struct.pack("<3I",0,0x80000000,0x80000000), struct.pack("<3f",1,2,3)):
        for angle in (0.0,-0.0,5.0,-5.0,90.0,-90.0): compare(point,point,angle,True,"zero/alias fixture")
    for bad_angle in (0x7f800000,0xff800000,0x7fc12345):
        saved = struct.pack("<3f",1,2,3)
        arm.uc.mem_write(arm.OUTPUT,saved)
        if arm.call(arm.symbols["sf2_vec3_rotate_xy"],arm.OUTPUT,bad_angle,arm.OUTPUT) != 5:
            raise RuntimeError("ARM accepted a nonfinite angle")
        if bytes(arm.uc.mem_read(arm.OUTPUT,12)) != saved: raise RuntimeError("invalid angle wrote output")
    executable = output / ("test-rotation" + suffix)
    subprocess.run(flags + ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g", str(source),
        str(ROOT / "engine/tests/test_rotation.c"), "-lm", "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
    report = {"animations_compared": len(hashes), "rotation_cases_compared": cases, "aliased_cases_compared": aliases,
        "source_rotation_angles": original_angles, "tested_angles": angles, "result_sha256": digest.hexdigest(),
        "original_function": "0x4a21c898", "original_trig": ["0x4a79d0a0", "0x4a79d5b8"],
        "original_math_functions_stubbed": False, "armv6k_elf_sha256": sha256(arm_path.read_bytes()),
        "float_abi": "base AAPCS, angle in r1", "build_abi": "hardfp" if args.hard_float else "softfp",
        "source_files_unchanged": True, "native_sanitizers": "ASan + UBSan passed",
        "implementation_sha256": {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in
            [source, ROOT / "engine/include/sf2/rotation.h", ROOT / "engine/tests/test_rotation.c", ROOT / "tools/verify-rotation.py"]},
        "limitations": ["Rotation primitive only; Position resolution/model transforms/full 0x4a44f454 remain",
                        "Bitwise comparison covers original coordinate/angle corpus and listed fixtures, not all finite floats",
                        "Uses host/SDK libm; arbitrary platforms require this differential check again"]}
    filename = args.report_name or ("rotation" + suffix + "-validation.json")
    (output / filename).write_text(json.dumps(report,indent=2) + "\n")
    print(f"PASS: {cases} original rotations, including {aliases} pivot aliases / {report['build_abi']}", flush=True)


if __name__ == "__main__": main()
