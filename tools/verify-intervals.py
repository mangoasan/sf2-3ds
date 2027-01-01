#!/usr/bin/env python3
"""Validate original base interval parsing and frame/type selection."""
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT, INPUT, ANIMATIONS, Arm11Reader, sha256
from sf2_interval_assets import OriginalIntervals, definitions


def require(value, message):
    if not value: raise RuntimeError(message)


def main():
    output = ROOT / "build/recovery"
    source = INPUT / "unpacked/files/assets/animations/moves.xml"
    original_hash = sha256(source.read_bytes())
    root = ET.parse(source).getroot()
    sources = [ROOT / "engine/src/interval.c"]
    flags = [os.environ.get("CC", "clang"), "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wconversion",
        "-ffp-contract=off", "-fno-fast-math", "-I", str(ROOT / "engine/include")]
    library = output / "libsf2-interval-native.so"
    subprocess.run(flags + ["-O2", "-shared", "-fPIC"] + list(map(str, sources)) + ["-o", str(library)], check=True)
    lib = C.CDLL(str(library))
    lib.sf2_intervals_select.argtypes = [C.c_void_p] + [C.c_uint32] * 4 + [C.c_void_p, C.c_uint32,
        C.c_void_p, C.c_size_t, C.c_void_p, C.c_void_p, C.c_size_t, C.c_void_p]
    original = OriginalIntervals()
    original.allocation_fill = 0xa5
    arm_path = output / "armv6k/sf2-animation-armv6k.elf"
    arm = Arm11Reader(arm_path)
    digest = hashlib.sha256()
    records, cases, active_total, ending_total = [], 0, 0, 0

    def compare(rows, first, last, frames, label):
        nonlocal cases, active_total, ending_total
        count = len(rows)
        data = b"".join(struct.pack("<2i2I", row["start"], row["end"], row["type"], row["id"]) for row in rows)
        native_input = C.create_string_buffer(data)
        active, ending = (C.c_uint32 * max(count,1))(), (C.c_uint32 * max(count,1))()
        a_count, e_count = C.c_uint32(), C.c_uint32()
        if data: arm.uc.mem_write(0x10400000, data)
        for suppressed in ((), (0,2,4), (0,1,2,3,4,5,6,7)):
            original.prepare_selection(rows, first, last, suppressed)
            native_skip = (C.c_uint32 * len(suppressed))(*suppressed)
            if suppressed: arm.uc.mem_write(0x10006000, struct.pack(f"<{len(suppressed)}I", *suppressed))
            for frame in frames:
                expected = original.select(frame)
                require(lib.sf2_intervals_select(native_input, count, first, last, frame, native_skip, len(suppressed),
                    active, count, C.byref(a_count), ending, count, C.byref(e_count)) == 0, "native select")
                require([list(active[:a_count.value]), list(ending[:e_count.value])] == expected,
                        f"native interval mismatch {label}/{frame}/{suppressed}")
                require(arm.call(arm.symbols["sf2_intervals_select"], 0x10400000, count, first, last, frame,
                    0x10006000, len(suppressed), 0x10500000, count, 0x10004000,
                    0x10510000, count, 0x10004004) == 0, "ARM select")
                actual = []
                for address, count_address in ((0x10500000, 0x10004000), (0x10510000, 0x10004004)):
                    size = arm.read32(count_address)
                    actual.append(list(struct.unpack(f"<{size}I", arm.uc.mem_read(address, size * 4))) if size else [])
                require(actual == expected, f"ARM interval mismatch {label}/{frame}/{suppressed}")
                digest.update(struct.pack("<3I", first, last, frame))
                for selected in expected:
                    digest.update(struct.pack("<I", len(selected)))
                    digest.update(struct.pack(f"<{len(selected)}I", *selected))
                cases += 1; active_total += len(expected[0]); ending_total += len(expected[1])

    for owner in list(root.iter("Template")) + list(root.iter("Move")):
        block = owner.find("Intervals")
        if block is None: continue
        rows = definitions(block)
        expected_rows = original.load(block)
        require(rows == expected_rows, "base XML parse mismatch " + owner.attrib["Name"])
        first, last = int(owner.get("FirstFrame", "0")), int(owner.get("EndFrame", "0"))
        filename = owner.get("FileName")
        if not last:
            last = struct.unpack_from("<I", (ANIMATIONS / filename).read_bytes())[0] - 1 if filename else 200
        last &= 255
        compare(rows, first, last, range(last + 3), owner.attrib["Name"])
        records.append({"owner": owner.attrib["Name"], "owner_tag": owner.tag,
                        "first_fixture": first, "last_fixture": last, "definitions": rows,
                        "child_tags": [node.tag for node in block]})
        if len(records) % 100 == 0: print(f"Original interval blocks: {len(records)}/563", flush=True)
    # Explicit signed/unsigned edge fixtures, not invented game data.
    edge_rows = [{"start": start, "end": end, "type": 0, "id": 0xffffffff} for start,end in
                 ((-1,0), (0,0), (-2147483648,2147483647), (4,3))]
    for first in (0,3,0x80000000,0xffffffff):
        compare(edge_rows, first, 5, (0,1,3,4,5,6,0x7fffffff,0x80000000,0xffffffff), "signed edge fixture")
    require(original_hash == sha256(source.read_bytes()), "original XML changed")
    executable = output / "test-interval"
    subprocess.run(flags + ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g"] +
        list(map(str, sources)) + [str(ROOT / "engine/tests/test_interval.c"), "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
    report = {"source_sha256": original_hash, "source_files_unchanged": True,
        "source_blocks_compared": len(records), "source_base_items_compared": sum(len(x["definitions"]) for x in records),
        "selection_cases_compared": cases, "active_indices_compared": active_total, "ending_indices_compared": ending_total,
        "result_sha256": digest.hexdigest(), "armv6k_elf_sha256": sha256(arm_path.read_bytes()),
        "original_execution": ["pugixml 0x4a23a0cc", "type 0x4a47010c", "base constructor 0x4a47005c",
            "XML bind 0x4a46fc3c", "base parse 0x4a46fc80", "selection 0x4a46a290"],
        "original_allocator_fill": "0xA5", "native_sanitizers": "ASan + UBSan passed",
        "implementation_sha256": {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in
            sources + [ROOT / "engine/include/sf2/interval.h", ROOT / "tools/sf2_interval_assets.py",
                       ROOT / "tools/verify-intervals.py", ROOT / "engine/tests/test_interval.c"]},
        "limitations": ["Base view only: original Attack subclass/damage/hitboxes not parsed",
                        "Direct XML blocks; Move/Template merge and runtime Attack ID assignment remain",
                        "Clip ranges and suppression sets are explicit fixtures; full actor events not executed"]}
    (output / "interval-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "interval-corpus.json").write_text(json.dumps(records, indent=2) + "\n")
    print(f"PASS: {report['source_base_items_compared']} base items / {len(records)} blocks, {cases} selections", flush=True)


if __name__ == "__main__": main()
