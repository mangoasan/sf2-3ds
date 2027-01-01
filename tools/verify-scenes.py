#!/usr/bin/env python3
"""Compare portable scene initialization with original ARM XML/model loaders."""
import ctypes as C
import json
import os
import struct
import subprocess

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256
from sf2_scene_assets import OriginalSceneLoader, compile_scene


class Scene(C.Structure):
    _fields_ = [("data", C.c_void_p), ("size", C.c_size_t)] + [(n, C.c_uint32) for n in
                 ("node_count", "edge_count", "link_count", "nodes_offset", "edges_offset",
                  "links_offset", "strings_offset", "strings_size")]


def require(value, message):
    if not value:
        raise RuntimeError(message)


def compare(data, nodes, edges, original):
    header = struct.unpack_from("<9I", data, 4)
    strings_offset, strings_size = header[7:9]

    def text(record, offset):
        start, length = struct.unpack_from("<2I", record, offset)
        return data[strings_offset + start:strings_offset + start + length].decode()

    for i, node in enumerate(original["nodes"]):
        actual = nodes[i * 64:(i + 1) * 64]
        require(text(actual, 0) == node["name"], f"node name {i}")
        require(actual[8:32] == node["state"], f"node coordinates {i}")
        require(actual[32:40] == node["mass_attenuation"], f"node mass/attenuation {i}")
        require(node["index"] == i, f"node index {i}")
        first, count, source_kind = struct.unpack_from("<3I", actual, 40)
        defined_flags = range(12) if source_kind != 2 else (*range(8), 11)
        require(all(actual[52 + j] == node["flags"][j] for j in defined_flags), f"defined node flags {i}")
        require(node["type"] == int(source_kind == 2), f"node runtime kind {i}")
        if source_kind == 2:
            links_offset = header[6]
            pairs = [(struct.unpack_from("<I", data, links_offset + (first + j) * 8)[0],
                      data[links_offset + (first + j) * 8 + 4:links_offset + (first + j) * 8 + 8])
                     for j in range(count)]
            require(pairs == node["links"], f"macro node links {i}")
        elif source_kind == 1:
            links_offset = header[6]
            indices = [struct.unpack_from("<I", data, links_offset + (first + j) * 8)[0] for j in range(count)]
            require(indices == original["center_of_mass_nodes"], "COM links")
    for i, edge in enumerate(original["edges"]):
        actual = edges[i * 64:(i + 1) * 64]
        require(text(actual, 0) == edge["name"], f"edge name {i}")
        require(struct.unpack_from("<2I", actual, 8) == edge["ends"], f"edge endpoints {i}")
        require(actual[16:20] == edge["kind_subtype"][:4], f"edge kind {i}")
        subtype = struct.unpack_from("<I", actual, 20)[0]
        if subtype != 0xffffffff:
            require(actual[20:24] == edge["kind_subtype"][4:], f"edge subtype {i}")
        collisible, flags = struct.unpack_from("<2I", actual, 24)
        require(collisible == edge["collisible"], f"edge Collisible {i}")
        require(flags == edge["flags"][0] | edge["flags"][1] << 1, f"edge flags {i}")
        require(actual[32:48] == edge["values"], f"edge float parameters {i}")
        require(text(actual, 48) == edge["body_part"] and text(actual, 56) == edge["defense"], f"edge categories {i}")


def main():
    output = ROOT / "build/recovery"
    output.mkdir(parents=True, exist_ok=True)
    original_elf_sha256 = sha256((INPUT / "ShadowFight2.elf").read_bytes())
    require(original_elf_sha256 == "88fe05c2643ea7f08bfa3a27fec94f42a45d91d86bbab23edb562a9f22e6bcc2", "unexpected original ELF")
    flags = [os.environ.get("CC", "clang"), "-std=c11", "-Wall", "-Wextra", "-Werror",
             "-Wconversion", "-fno-fast-math", "-ffp-contract=off", "-I", str(ROOT / "engine/include")]
    module = str(ROOT / "engine/src/scene.c")
    library = output / "libsf2-scene-native.so"
    subprocess.run(flags + ["-O2", "-shared", "-fPIC", module, "-o", str(library)], check=True)
    lib = C.CDLL(str(library))
    lib.sf2_scene_open.argtypes = [C.POINTER(Scene), C.c_void_p, C.c_size_t]
    lib.sf2_scene_build.argtypes = [C.POINTER(Scene), C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t]
    lib.sf2_scene_mirror_pairs.argtypes = [C.POINTER(Scene), C.c_void_p, C.c_size_t, C.POINTER(C.c_uint32)]
    arm = Arm11Reader(output / "armv6k/sf2-animation-armv6k.elf")
    paths = sorted((INPUT / "unpacked").glob("*/assets/models/skeleton*.xml"))
    records = []
    for path in paths:
        before = sha256(path.read_bytes())
        data = compile_scene(path)
        source = C.create_string_buffer(b"\0" + data)
        scene = Scene()
        require(lib.sf2_scene_open(C.byref(scene), C.addressof(source) + 1, len(data)) == 0, "native open")
        nodes, edges = C.create_string_buffer(scene.node_count * 64), C.create_string_buffer(scene.edge_count * 64)
        require(lib.sf2_scene_build(C.byref(scene), nodes, scene.node_count, edges, scene.edge_count) == 0, "native build")
        original = OriginalSceneLoader().load(path.read_bytes())
        require(len(original["nodes"]) == scene.node_count and len(original["edges"]) == scene.edge_count, "original graph counts")
        compare(data, nodes.raw, edges.raw, original)
        pair_buffer, pair_count = C.create_string_buffer(scene.node_count * 8), C.c_uint32()
        require(lib.sf2_scene_mirror_pairs(C.byref(scene), pair_buffer, scene.node_count, C.byref(pair_count)) == 0,
                "native mirror pairs")
        expected_pairs = b"".join(struct.pack("<2I", *pair) for pair in original["mirror_pairs"])
        require(pair_buffer.raw[:pair_count.value * 8] == expected_pairs, "original mirror pairs")
        poison_loader = OriginalSceneLoader()
        poison_loader.allocation_fill = 0xa5
        poisoned = poison_loader.load(path.read_bytes())
        compare(data, nodes.raw, edges.raw, poisoned)
        arm.uc.mem_write(arm.INPUT_ADDRESS, data)
        require(arm.call(arm.symbols["sf2_scene_open"], arm.OBJECT, arm.INPUT_ADDRESS, len(data)) == 0, "ARM11 scene open")
        require(arm.call(arm.symbols["sf2_scene_build"], arm.OBJECT, arm.OUTPUT, scene.node_count,
                         arm.OUTPUT + 0x100000, scene.edge_count) == 0, "ARM11 scene build")
        require(bytes(arm.uc.mem_read(arm.OUTPUT, scene.node_count * 64)) == nodes.raw, "ARM11 node mismatch")
        require(bytes(arm.uc.mem_read(arm.OUTPUT + 0x100000, scene.edge_count * 64)) == edges.raw, "ARM11 edge mismatch")
        require(arm.call(arm.symbols["sf2_scene_mirror_pairs"], arm.OBJECT, 0x10400000, scene.node_count,
                         0x10004000) == 0, "ARM mirror pairs")
        require(arm.read32(0x10004000) == pair_count.value and
                bytes(arm.uc.mem_read(0x10400000, pair_count.value * 8)) == expected_pairs, "ARM pair values")
        require(before == sha256(path.read_bytes()), "source changed")
        records.append({"source": path.relative_to(ROOT).as_posix(), "source_sha256": before,
                        "compiled_sha256": sha256(data), "compiled_bytes": len(data),
                        "nodes": scene.node_count, "edges": scene.edge_count, "links": scene.link_count,
                        "mirror_pairs": pair_count.value,
                        "node_state_sha256": sha256(nodes.raw), "edge_state_sha256": sha256(edges.raw),
                        "original_allocation_bytes": original["allocation_bytes"],
                        "allocator_poison_comparison": "all defined fields match with fill=0xA5",
                        "decimal_index_adapter_calls": original["decimal_index_adapter_calls"]})
        print(f"Original/native/ARM11 scene passed: {path.relative_to(INPUT / 'unpacked').parts[0]}/{path.name}", flush=True)
    executable = output / "test-scene"
    subprocess.run(flags + ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g", module,
                            str(ROOT / "engine/tests/test_scene.c"), "-o", str(executable)], check=True)
    subprocess.run([str(executable), str(output / "scenes/files__skeleton.sfs")], check=True)
    report = {"scenes_compared": len(records), "nodes_compared": sum(r["nodes"] for r in records),
              "original_elf_sha256": original_elf_sha256,
              "armv6k_elf_sha256": sha256((output / "armv6k/sf2-animation-armv6k.elf").read_bytes()),
              "implementation_sha256": {
                  p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in
                  [ROOT / "engine/src/scene.c", ROOT / "engine/include/sf2/scene.h",
                   ROOT / "tools/sf2_scene_assets.py", ROOT / "tools/verify-scenes.py",
                   ROOT / "tools/sf2_recovery.py", ROOT / "engine/tests/test_scene.c"]},
              "edges_compared": sum(r["edges"] for r in records), "records": records,
              "source_files_unchanged": True, "native_sanitizers": "ASan + UBSan passed",
              "original_execution": ["pugixml parse 0x4a23a0cc", "nodes 0x4a49238c/0x4a491234",
                                     "macro finalization 0x4a49ca24", "edges 0x4a4924c8/0x4a48f2a8"],
              "adapters": ["new/delete arena", "0x4a48fcf8 decimal index -> C++ string"],
              "unwritten_fields": ["Macro copy leaves Shock/Collisible/Weak unwritten: validity mask 0x8ff",
                                   "Absent edge SubType is unwritten: portable value UINT32_MAX"],
              "limitations": ["Supported skeleton XML compiled offline, runtime XML parser is not ported",
                              "Iterations != 1 and non-ASCII identifiers are rejected explicitly",
                              "Physics solving, animation alignment and complete scene finalization remain"]}
    (output / "scene-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {report['scenes_compared']} scenes, {report['nodes_compared']} nodes, {report['edges_compared']} edges")


if __name__ == "__main__":
    main()
