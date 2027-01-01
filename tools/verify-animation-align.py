#!/usr/bin/env python3
"""Compare resolved original alignment with native C and ARM11 execution."""
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess

from unicorn.arm_const import UC_ARM_REG_LR

from sf2_recovery import ROOT, INPUT, ANIMATIONS, OriginalLoader, Arm11Reader, sha256


class Vec3(C.Structure):
    _fields_ = [(axis, C.c_float) for axis in ("x", "y", "z")]


class Animation(C.Structure):
    _fields_ = [("data", C.c_void_p), ("size", C.c_size_t),
                ("frame_count", C.c_uint32), ("point_count", C.c_uint32)]


class Working(C.Structure):
    _fields_ = [("points", C.c_void_p)] + [(name, C.c_uint32) for name in
                 ("frame_count", "node_count", "source_first", "source_last")]


SPEC_INTS = ("source_type", "target_type", "source_node", "source_mirror_node", "target_node",
             "target_mirror_node", "source_player", "target_player", "axis_mask",
             "source_wall_back", "target_wall_back")


class Spec(C.Structure):
    _fields_ = [(name, C.c_uint32) for name in SPEC_INTS] + [
        ("shift_x", C.c_float), ("shift_y", C.c_float), ("shift_model_node", C.c_uint32)]


class Actor(C.Structure):
    _fields_ = [("nodes", C.c_void_p), ("node_count", C.c_uint32), ("pivot_node", C.c_uint32),
                ("mirrored", C.c_uint32), ("alignment", Vec3), ("wall_at_e0", C.c_float),
                ("wall_at_e4", C.c_float), ("present", C.c_uint32)]


class Context(C.Structure):
    _fields_ = [("actors", Actor * 3), ("facing", C.c_int32), ("reference_x", C.c_float)]


def require(value, message):
    if not value:
        raise RuntimeError(message)


def shifted(data, shift):
    result = bytearray()
    for offset in range(0, len(data), 12):
        point = struct.unpack_from("<3f", data, offset)
        result.extend(struct.pack("<3f", *(a + b for a, b in zip(point, shift))))
    return bytes(result)


class Nodes(list):
    """A pivot behind the last node has a number (+0x58) and no node of this model (+0x5c): only the number is read for the source."""
    def __getitem__(self, i):
        return super().__getitem__(i) if not isinstance(i, int) or i < len(self) else 0


class Original(OriginalLoader):
    def install_pose_nodes(self, *args, **kwargs):
        model, nodes = super().install_pose_nodes(*args, **kwargs)
        return model, Nodes(nodes)

    def error(self, uc, address, size, context):
        """The two words to the log about a node behind the last one (0x4a1d5570 formats and writes a line, no more): not written here."""
        if address != 0x4a1d5570 or uc.reg_read(UC_ARM_REG_LR) not in (0x4a44d99c, 0x4a44dc08):
            super().error(uc, address, size, context)
        self.free(uc, address, size, context)


def main():
    output = ROOT / "build/recovery"
    library = output / "libsf2-align-native.so"
    modules = [str(path) for path in sorted((ROOT / "engine/src").glob("*.c"))]
    subprocess.run([os.environ.get("CC", "clang"), "-std=c11", "-O2", "-shared", "-fPIC",
                    "-Wall", "-Wextra", "-Werror", "-Wconversion", "-ffp-contract=off", "-fno-fast-math",
                    "-I", str(ROOT / "engine/include")] + modules + ["-lm", "-o", str(library)], check=True)
    lib = C.CDLL(str(library))
    lib.sf2_anim_open.argtypes = [C.POINTER(Animation), C.c_void_p, C.c_size_t]
    lib.sf2_anim_prepare_new.argtypes = [C.POINTER(Working), C.POINTER(Animation), C.c_uint32,
                                        C.c_uint32, C.c_void_p, C.c_size_t]
    lib.sf2_anim_align.argtypes = [C.POINTER(Working), C.POINTER(Spec), C.POINTER(Context)]
    original = Original(INPUT / "ShadowFight2.elf")
    original.allocation_fill = 0xa5
    arm = Arm11Reader(output / "armv6k/sf2-animation-armv6k.elf")
    digest_behind = hashlib.sha256()
    digest, cases, shifted_models, fallback_cases, beyond = hashlib.sha256(), 0, 0, 0, 0
    source_hashes = {}
    for file_index, path in enumerate(sorted(ANIMATIONS.glob("*.bin"))):
        data = path.read_bytes()
        source_hashes[path.name] = sha256(data)
        source = C.create_string_buffer(data)
        animation = Animation()
        require(lib.sf2_anim_open(C.byref(animation), source, len(data)) == 0, "native open")
        node_count = struct.unpack_from("<I", data, 5)[0]
        decoded = original.decode(data)["points"]
        previous_bytes, current_bytes = decoded[:node_count * 12], decoded[node_count * 12:node_count * 24]
        arm.uc.mem_write(arm.INPUT_ADDRESS, data)
        require(arm.call(arm.symbols["sf2_anim_open"], arm.OBJECT, arm.INPUT_ADDRESS, len(data)) == 0, "ARM open")
        # Beside every pair of types, the source nodes and pivots behind the last node of the animation, with a digest of their own.
        for behind, source_type, target_type in ((b, s, t) for b in (0, 1) for s in ((1, 4) if b else range(5)) for t in range(5)):
            if not behind or target_type != 4 and (target_type + file_index) % 5 < 2:
                case = source_type * 5 + target_type
                source_player, target_player = (case + file_index) % 4, (case // 2 + file_index) % 4
                spec_data = {"source_type": source_type, "target_type": target_type,
                             "source_node": node_count + case % 3 if behind else 0, "source_mirror_node": 1 if case % 2 else 0xffffffff,
                             "target_node": node_count - 1, "target_mirror_node": 1 if case % 3 else 0xffffffff,
                             "source_player": source_player, "target_player": target_player,
                             "axis_mask": (case + file_index) % 8, "source_wall_back": case % 2,
                             "target_wall_back": (case // 2) % 2,
                             "shift_x": 13.75 if case % 2 else -0.25,
                             "shift_y": 7.125 if case % 3 else -2.5,
                             "shift_model_node": min(3, node_count - 1) if case % 7 == 0 else 0xffffffff}
                actors, node_buffers, context = [], [], Context()
                arm_context = bytearray()
                for slot, translation in enumerate(((0, 0, 0), (200.25, -5.5, 0.5), (-120.75, 10.25, -0.75))):
                    present = slot == 0 or (case + slot + file_index) % 3 != 0
                    if source_type == 1 and source_player == slot + 1:
                        present = True
                    actor = {"current": shifted(current_bytes, translation), "previous": shifted(previous_bytes, translation),
                             "pivot": node_count if behind and slot == 0 else min(slot + 2, node_count - 1), "mirrored": (case + slot) % 2,
                             "alignment": (10.25 + slot, 20.5 - slot, 30.75 + slot),
                             "walls": (85.5 + slot, 143.25 - slot), "present": int(present)}
                    actors.append(actor)
                    nodes = bytearray(node_count * 64)
                    for i in range(node_count):
                        nodes[i * 64 + 8:i * 64 + 20] = actor["current"][i * 12:(i + 1) * 12]
                        nodes[i * 64 + 20:i * 64 + 32] = actor["previous"][i * 12:(i + 1) * 12]
                    buffer = C.create_string_buffer(bytes(nodes), len(nodes))
                    node_buffers.append(buffer)
                    context.actors[slot] = Actor(C.addressof(buffer), node_count, actor["pivot"], actor["mirrored"],
                                                 Vec3(*actor["alignment"]), *actor["walls"], actor["present"])
                    address = 0x10400000 + slot * 0x20000
                    arm.uc.mem_write(address, bytes(nodes))
                    arm_context.extend(struct.pack("<4I5fI", address, node_count, actor["pivot"], actor["mirrored"],
                                                   *actor["alignment"], *actor["walls"], actor["present"]))
                facing = -1 if case % 2 else 1
                context.facing = facing
                arm_context.extend(struct.pack("<if", facing, 0.0))
                spec = Spec(**spec_data)
                points_count = (animation.frame_count + 2) * node_count
                working, storage = Working(), C.create_string_buffer(points_count * 12)
                require(lib.sf2_anim_prepare_new(C.byref(working), C.byref(animation), 0, animation.frame_count - 1,
                                                 storage, points_count) == 0, "native prepare")
                context_before = bytearray(C.string_at(C.byref(context), C.sizeof(context)))
                require(lib.sf2_anim_align(C.byref(working), C.byref(spec), C.byref(context)) == 0, "native alignment")
                expected, expected_nodes, alignment, reference_x = original.align_working(data, actors, facing, spec_data)
                require(storage.raw == expected, f"native alignment points: {path.name}/{source_type}/{target_type}")
                nodes_after = b"".join(node_buffers[0].raw[i * 64 + 8:i * 64 + 32] for i in range(node_count))
                require(nodes_after == expected_nodes, f"model position/history: {path.name}/{case}")
                context_before[Actor.alignment.offset:Actor.alignment.offset + 12] = alignment
                context_before[Context.reference_x.offset:Context.reference_x.offset + 4] = reference_x
                require(C.string_at(C.byref(context), C.sizeof(context)) == bytes(context_before), "native alignment context")
                require(arm.call(arm.symbols["sf2_anim_prepare_new"], 0x10003000, arm.OBJECT, 0,
                                 animation.frame_count - 1, arm.OUTPUT, points_count) == 0, "ARM prepare")
                arm.uc.mem_write(0x10004000, bytes(arm_context))
                arm.uc.mem_write(0x10005000, bytes(spec))
                require(arm.call(arm.symbols["sf2_anim_align"], 0x10003000, 0x10005000, 0x10004000) == 0, "ARM alignment")
                require(bytes(arm.uc.mem_read(arm.OUTPUT, len(expected))) == expected, "ARM alignment points")
                arm_nodes = bytes(arm.uc.mem_read(0x10400000, node_count * 64))
                require(b"".join(arm_nodes[i * 64 + 8:i * 64 + 32] for i in range(node_count)) == expected_nodes, "ARM model state")
                arm_context[16:28] = alignment
                arm_context[124:128] = reference_x
                require(bytes(arm.uc.mem_read(0x10004000, 128)) == bytes(arm_context), "ARM alignment context")
                for part in (expected, expected_nodes, alignment, reference_x):
                    (digest_behind if behind else digest).update(part)
                cases += 1 - behind
                beyond += behind
                shifted_models += int(not behind and spec_data["shift_model_node"] != 0xffffffff)
                target_slot = target_player - 1 if target_player >= 2 else 0
                fallback_cases += int(not behind and not actors[target_slot]["present"])
        require(source_hashes[path.name] == sha256(path.read_bytes()), "source changed")
        if (file_index + 1) % 100 == 0:
            print(f"Original pose alignment: {file_index + 1}/559", flush=True)
    report = {"animations_compared": len(source_hashes), "alignment_cases_compared": cases,
              "shift_model_node_cases": shifted_models, "missing_target_fallback_cases": fallback_cases, "node_behind_the_last_cases": beyond, "node_behind_the_last_sha256": digest_behind.hexdigest(),
              "source_target_types": ["None", "Nodes", "Wall", "Animation", "Pivot"],
              "players": ["default/Me", "Enemy", "Parent"], "axis_masks": list(range(8)),
              "original_function": "0x4a44d520", "result_sha256": digest.hexdigest(),
              "original_allocator_fill": "0xA5", "source_files_unchanged": True,
              "armv6k_elf_sha256": sha256((output / "armv6k/sf2-animation-armv6k.elf").read_bytes()),
              "implementation_sha256": {
                  p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()) for p in
                  [ROOT / "engine/src/animation_align.c", ROOT / "engine/include/sf2/animation_step.h",
                   ROOT / "tools/verify-animation-align.py", ROOT / "tools/sf2_recovery.py"]},
              "limitations": ["XML names/player references are pre-resolved in the API",
                              "Typed actor fixtures use original animation coordinates plus explicit translations",
                              "Complete model composition and Move event lifecycle remain"]}
    (output / "animation-align-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {cases} alignments; ShiftModelNode={shifted_models}, target fallback={fallback_cases}, behind the last node={beyond}")


if __name__ == "__main__":
    main()
