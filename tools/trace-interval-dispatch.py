#!/usr/bin/env python3
"""Observe original interval dispatch, with explicit external callback sinks.

Default mode records original behavior. With --portable, native C and ARM11
command plans are compared too. The original selector and 4a44e40c execute
unchanged. Edge binding and event delivery are observed at their call
boundaries; their effects are not run.
"""
import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_LR, UC_ARM_REG_PC
from sf2_recovery import ROOT, INPUT, ANIMATIONS, Arm11Reader, sha256
from sf2_interval_assets import OriginalIntervals, definitions
from sf2_move_document import preprocess


class OriginalDispatch(OriginalIntervals):
    PLAYBACK = 0x10050000
    PARTS = 0x10052000

    def __init__(self):
        super().__init__()
        self.trace = []
        self.uc.hook_add(UC_HOOK_CODE, self.activate, begin=0x4a44e17c, end=0x4a44e17c)
        self.uc.hook_add(UC_HOOK_CODE, self.event, begin=0x4a202560, end=0x4a202560)

    @staticmethod
    def return_to_caller(uc):
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def activate(self, uc, address, size, context):
        index = self.interval_addresses.index(uc.reg_read(UC_ARM_REG_R1))
        self.trace.append(["activate", index])
        # A distinguishable marker in place of the already verified edge
        # resolver. This checks the handler's clearing/append ordering only.
        end = self.read32(self.PLAYBACK + 0x2c)
        uc.mem_write(end, struct.pack("<I", index))
        uc.mem_write(self.PLAYBACK + 0x2c, struct.pack("<I", end + 4))
        self.return_to_caller(uc)

    def event(self, uc, address, size, context):
        self.trace.append(["event", uc.reg_read(UC_ARM_REG_R1),
                           self.interval_addresses.index(uc.reg_read(UC_ARM_REG_R2))])
        uc.reg_write(UC_ARM_REG_R0, 0xffffffff)
        self.return_to_caller(uc)

    def dispatch(self, first, working, physics, initialize=True):
        pb = self.PLAYBACK
        self.trace.clear()
        if initialize:
            self.uc.mem_write(pb, bytes(0x130))
            for target, source in ((pb + 8, 0x10003000), (pb + 0x14, 0x10003010)):
                self.uc.mem_write(target, bytes(self.uc.mem_read(source, 12)))
            self.uc.mem_write(pb + 0x28, struct.pack("<3I", self.PARTS, self.PARTS + 8, self.PARTS + 0x1000))
            self.uc.mem_write(self.PARTS, struct.pack("<2I", 0xdeadbeef, 0xfeedface))
        self.uc.mem_write(pb + 0x20, struct.pack("<I", self.OBJECT))
        self.uc.mem_write(pb + 0x4c, struct.pack("<I", self.suppressed))
        self.uc.mem_write(pb + 0x60, struct.pack("<I", first))
        self.uc.mem_write(pb + 0x6c, struct.pack("<I", working))
        self.uc.mem_write(self.OBJECT + 0x99, bytes([physics]))
        self.call(0x4a44e40c, pb)
        count = (self.read32(pb + 0x2c) - self.PARTS) // 4
        return list(self.trace), list(struct.unpack(f"<{count}I", self.uc.mem_read(self.PARTS, count * 4))) if count else []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portable",action="store_true",help="also compare native C and ARMv6K command plans")
    parser.add_argument("--hard-float",action="store_true")
    args = parser.parse_args()
    if args.hard_float and not args.portable: parser.error("--hard-float requires --portable")
    output = ROOT / "build/recovery"
    native = arm = None
    suffix = "-hardfp" if args.hard_float else ""
    if args.portable:
        flags = [os.environ.get("CC","clang"),"-std=c11","-Wall","-Wextra","-Werror","-Wconversion",
                 "-I",str(ROOT/"engine/include")]
        module = ROOT/"engine/src/interval_dispatch.c"
        library = output/("libsf2-interval-dispatch"+suffix+".so")
        subprocess.run(flags+["-O2","-shared","-fPIC",str(module),"-o",str(library)],check=True)
        native = C.CDLL(str(library))
        native.sf2_interval_dispatch_plan.argtypes = [C.c_void_p,C.c_uint32,C.c_uint32,C.c_uint32,
            C.c_void_p,C.c_uint32,C.c_void_p,C.c_uint32,C.c_void_p,C.c_size_t,C.c_void_p]
        arm_path = output/("armv6k/sf2-engine-hardfp.elf" if args.hard_float else "armv6k/sf2-animation-armv6k.elf")
        arm = Arm11Reader(arm_path)
    source = INPUT / "unpacked/files/assets/animations/moves.xml"
    before = sha256(source.read_bytes())
    root, _ = preprocess(ET.parse(source).getroot())
    original = OriginalDispatch()
    digest = hashlib.sha256()
    cases = owners = starts = ends = activations = repeated = 0
    samples = []
    for move in root.find("Moves"):
        block = move.find("Intervals")
        if block is None: continue
        rows = definitions(block)
        if args.portable:
            packed = b"".join(struct.pack("<2i2I",row["start"],row["end"],row["type"],row["id"]) for row in rows)
            native_rows = C.create_string_buffer(packed)
            if packed: arm.uc.mem_write(0x10400000,packed)
            capacity = 1+3*len(rows)
            native_commands = C.create_string_buffer(capacity*8)
            native_count = C.c_size_t()
        first = int(move.get("FirstFrame", "0"))
        last = int(move.get("EndFrame", "0"))
        filename = move.get("FileName")
        if not last:
            last = struct.unpack_from("<I", (ANIMATIONS / filename).read_bytes())[0] - 1 if filename else 200
        last &= 255
        working_indices = {0, 1, 2, 3, last + 2, last + 3, 0xffffffff}
        for row in rows:
            for boundary in (row["start"], row["end"]):
                if first <= boundary <= last:
                    working_indices.update((boundary - first + 1, boundary - first + 2, boundary - first + 3))
                    working_indices.update((boundary, boundary + 1))
        for suppressed in ((), (4,), (0, 1, 2, 3, 4, 5, 6, 7)):
            original.prepare_selection(rows, first, last, suppressed)
            for physics in (0, 1):
                for working in sorted(working_indices):
                    frame = working if physics else (first + max(working - 2, 0)) & 0xffffffff
                    active, ending = original.select(frame)
                    expected = []
                    for index in active:
                        if rows[index]["type"] == 4: expected.append(["activate", index])
                        # The dispatcher's max is signed; selection's lower
                        # clipping uses unsigned max. Do not conflate them.
                        signed_frame = frame if frame < 0x80000000 else frame - 0x100000000
                        if max(first, rows[index]["start"]) == signed_frame:
                            expected.append(["event", 2, index])
                    expected.extend(["event", 3, index] for index in ending)
                    expected_parts = [index for index in active if rows[index]["type"] == 4]
                    trace, parts = original.dispatch(first, working, physics)
                    if trace != expected or parts != expected_parts:
                        raise RuntimeError(f"Original dispatch differs: {move.get('Name')}/{frame}/{physics}/{suppressed}: {trace} vs {expected}")
                    if move.get("Name")=="UpperCut" and not physics and not suppressed and frame==9:
                        again, again_parts = original.dispatch(first,working,physics,initialize=False)
                        if again!=trace or again_parts!=parts: raise RuntimeError("Repeated frame dispatch differs")
                        repeated += 1
                    if args.portable:
                        commands = [(0,0xffffffff)]+[(1,item[1]) if item[0]=="activate" else (item[1],item[2]) for item in trace]
                        wanted = b"".join(struct.pack("<2I",*command) for command in commands)
                        native_active = (C.c_uint32*len(active))(*active)
                        native_ending = (C.c_uint32*len(ending))(*ending)
                        result = native.sf2_interval_dispatch_plan(native_rows,len(rows),first,frame,
                            native_active,len(active),native_ending,len(ending),native_commands,capacity,C.byref(native_count))
                        if result or native_count.value!=len(commands) or native_commands.raw[:len(wanted)]!=wanted:
                            raise RuntimeError("Native interval dispatch differs")
                        if active: arm.uc.mem_write(0x10500000,struct.pack(f"<{len(active)}I",*active))
                        if ending: arm.uc.mem_write(0x10510000,struct.pack(f"<{len(ending)}I",*ending))
                        result = arm.call(arm.symbols["sf2_interval_dispatch_plan"],0x10400000,len(rows),first,frame,
                            0x10500000,len(active),0x10510000,len(ending),0x10600000,capacity,0x10004000)
                        if result or arm.read32(0x10004000)!=len(commands) or bytes(arm.uc.mem_read(0x10600000,len(wanted)))!=wanted:
                            raise RuntimeError("ARM11 interval dispatch differs")
                    encoded = json.dumps([move.get("Name"), physics, working, suppressed, trace, parts], separators=(",", ":")).encode()
                    digest.update(encoded)
                    cases += 1
                    starts += sum(item[:2] == ["event", 2] for item in trace)
                    ends += sum(item[:2] == ["event", 3] for item in trace)
                    activations += sum(item[0] == "activate" for item in trace)
                    if move.get("Name") == "UpperCut" and not physics and not suppressed and 8 <= frame <= 13:
                        samples.append({"working_index":working,"source_frame":frame,"calls":trace,"parts_markers":parts})
        owners += 1
        if owners % 100 == 0: print(f"Original dispatch: {owners} Moves / {cases} calls", flush=True)
    if sha256(source.read_bytes()) != before: raise RuntimeError("source XML changed")
    if args.portable:
        executable = output/("test-interval-dispatch"+suffix)
        subprocess.run(flags+["-fsanitize=address,undefined","-fno-omit-frame-pointer","-g",str(module),
            str(ROOT/"engine/tests/test_interval_dispatch.c"),"-o",str(executable)],check=True)
        subprocess.run([str(executable)],check=True)
    report = {"source_sha256":before,"source_files_unchanged":True,"moves_with_intervals":owners,
        "dispatch_calls":cases,"attack_activation_calls":activations,"start_notifications":starts,"end_notifications":ends,
        "repeated_same_frame_checks":repeated,
        "result_sha256":digest.hexdigest(),"samples":samples,
        "original_execution":["0x4a44e40c dispatch","0x4a46a290 interval selection"],
        "observed_rules":["clears attacking parts on every dispatch","rebinds every active Type=4 before a possible start notification",
            "start event 2 at signed max(playback.first, interval.start)","end event 3 after all active intervals, in ending-list order",
            "same frame dispatched repeatedly may notify repeatedly; no local deduplication"],
        "fixtures":["original base interval memory populated from prepared XML; not complete C++ Attack objects",
                    "0x4a44e17c observed and replaced by index-marker append","0x4a202560 observed as an event sink; listeners do not execute",
                    "missing explicit clip range uses file length, otherwise 0..200 fixture"],
        "implementation_sha256":{p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in
            [ROOT/"tools/trace-interval-dispatch.py",ROOT/"tools/sf2_interval_assets.py",ROOT/"tools/sf2_move_document.py"]+
            ([module,ROOT/"engine/include/sf2/interval_dispatch.h",ROOT/"engine/tests/test_interval_dispatch.c"] if args.portable else [])},
        "limitations":["Command order with explicit callback sinks; not a complete actor dispatcher",
                       "Does not validate actor listeners, event mutation/reentrancy, collisions or damage"]}
    if args.portable:
        report.update(armv6k_elf_sha256=sha256(arm_path.read_bytes()),arm_float_abi="hardfp" if args.hard_float else "softfp",
                      native_sanitizers="ASan + UBSan passed",portable_command_plans_compared=cases)
    filename = "interval-dispatch"+suffix+"-validation.json" if args.portable else "interval-dispatch-research.json"
    (output/filename).write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {'original/native/ARM11' if args.portable else 'original'} interval dispatch / {owners} Moves / {cases} calls; external callbacks observed only", flush=True)


if __name__ == "__main__": main()
