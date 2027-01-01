#!/usr/bin/env python3
"""Validate SFA1, original Hit windows and original attacking-edge binding."""
import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT,INPUT,ANIMATIONS,Arm11Reader,sha256
from sf2_move_document import preprocess
from sf2_attack_assets import attack_definition,compile_attacks,original_attack
from sf2_scene_assets import OriginalSceneLoader,compile_scene


class Catalog(C.Structure):
    _fields_=[("data",C.c_void_p),("size",C.c_size_t)]+[(n,C.c_uint32)for n in
        ("attack_count","name_count","hit_count","factor_count","attacks_offset","names_offset","hits_offset","factors_offset","strings_offset","strings_size")]
class Scene(C.Structure):
    _fields_=[("data",C.c_void_p),("size",C.c_size_t)]+[(n,C.c_uint32)for n in
        ("node_count","edge_count","link_count","nodes_offset","edges_offset","links_offset","strings_offset","strings_size")]
class Text(C.Structure):
    _fields_=[("offset",C.c_uint32),("length",C.c_uint32)]


def require(value,message):
    if not value:raise RuntimeError(message)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hard-float",action="store_true")
    parser.add_argument("--arm-elf",type=lambda p:ROOT/p)
    parser.add_argument("--report-name")
    args=parser.parse_args()
    output=ROOT/"build/recovery";suffix="-hardfp"if args.hard_float else ""
    source=INPUT/"unpacked/files/assets/animations/moves.xml";before=sha256(source.read_bytes())
    root,_=preprocess(ET.parse(source).getroot())
    cases=[(m,n,attack_definition(n,m.get("Name")))for m in root.find("Moves")
           for n in m.findall("Intervals/*")if n.get("Type")=="Attack"]
    blob=compile_attacks([r for _,_,r in cases]);(output/"attacks.sfa").write_bytes(blob)
    flags=[os.environ.get("CC","clang"),"-std=c11","-Wall","-Wextra","-Werror","-Wconversion",
           "-ffp-contract=off","-fno-fast-math","-I",str(ROOT/"engine/include")]
    modules=[str(ROOT/"engine/src/attack.c"),str(ROOT/"engine/src/scene.c")]
    library=output/("libsf2-attack"+suffix+".so")
    subprocess.run(flags+["-O2","-shared","-fPIC"]+modules+["-o",str(library)],check=True)
    lib=C.CDLL(str(library))
    lib.sf2_attacks_open.argtypes=[C.POINTER(Catalog),C.c_void_p,C.c_size_t]
    lib.sf2_attack_at.argtypes=[C.POINTER(Catalog),C.c_uint32,C.c_void_p]
    lib.sf2_attack_select_hit.argtypes=[C.POINTER(Catalog),C.c_void_p,C.c_int32,C.POINTER(C.c_uint32)]
    lib.sf2_attack_append_edges.argtypes=[C.POINTER(Catalog),C.c_void_p,C.POINTER(Scene),C.c_void_p,
        C.c_uint32,C.c_uint32,C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t)]
    lib.sf2_attack_text.argtypes=[C.POINTER(Catalog),Text,C.POINTER(C.c_void_p),C.POINTER(C.c_size_t)]
    for name in ("name","hit","factor"):
        getattr(lib,"sf2_attack_"+name+"_at").argtypes=[C.POINTER(Catalog),C.c_uint32,C.c_void_p]
    lib.sf2_scene_open.argtypes=[C.POINTER(Scene),C.c_void_p,C.c_size_t]
    lib.sf2_scene_build.argtypes=[C.POINTER(Scene),C.c_void_p,C.c_size_t,C.c_void_p,C.c_size_t]
    native_input=C.create_string_buffer(b"\0"+blob);catalog=Catalog()
    require(lib.sf2_attacks_open(C.byref(catalog),C.addressof(native_input)+1,len(blob))==0,"native SFA open")
    arm_path=args.arm_elf or output/("armv6k/sf2-engine-hardfp.elf"if args.hard_float else "armv6k/sf2-animation-armv6k.elf")
    arm=Arm11Reader(arm_path)
    arm.uc.mem_write(arm.INPUT_ADDRESS,blob)
    require(arm.call(arm.symbols["sf2_attacks_open"],arm.OBJECT,arm.INPUT_ADDRESS,len(blob))==0,"ARM SFA open")
    scene_path=INPUT/"unpacked/files/assets/models/skeleton.xml";scene_blob=compile_scene(scene_path)
    scene_input=C.create_string_buffer(scene_blob);scene=Scene()
    require(lib.sf2_scene_open(C.byref(scene),scene_input,len(scene_blob))==0,"native scene")
    nodes=C.create_string_buffer(scene.node_count*64);edges=C.create_string_buffer(scene.edge_count*64)
    require(lib.sf2_scene_build(C.byref(scene),nodes,scene.node_count,edges,scene.edge_count)==0,"native edges")
    arm.uc.mem_write(0x10300001,scene_blob)
    require(arm.call(arm.symbols["sf2_scene_open"],0x10008000,0x10300001,len(scene_blob))==0,"ARM scene")
    require(arm.call(arm.symbols["sf2_scene_build"],0x10008000,0x10400000,scene.node_count,0x10410000,scene.edge_count)==0,"ARM edges")
    original=OriginalSceneLoader();original.allocation_fill=0xa5
    original.load(scene_path.read_bytes());checkpoint=original.heap
    original_edges=[original.read32(p)for p in range(original.read32(0x10006000+0x58),original.read32(0x10006000+0x5c),4)]
    edge_ids={address:i for i,address in enumerate(original_edges)}
    # The lazy static empty C++ string needs runtime initialization outside
    # this closure. Supply its initialized representation; do not hook the
    # selector or replace any Hit/edge selection logic.
    original.uc.mem_write(0x1000f000,bytes(8))
    original.uc.mem_write(0x4a904cb8,struct.pack("<3I",0x1000f000,0x1000f000,0x1000f008))
    original.uc.mem_write(0x4a904cc4,struct.pack("<I",1))
    digest=hashlib.sha256();hit_cases=edge_cases=matched_edges=missing_edges=0
    for index,(move,node,row)in enumerate(cases):
        original.heap=checkpoint;original.allocations=[]
        loaded=original_attack(original,node,move.get("Name"),reset=False)
        require(loaded==row,"original Attack data "+move.get("Name"))
        attack=C.create_string_buffer(112)
        require(lib.sf2_attack_at(C.byref(catalog),index,attack)==0,"native Attack at")
        expected=blob[44+index*112:44+(index+1)*112]
        require(attack.raw==expected,"native Attack representation")
        require(arm.call(arm.symbols["sf2_attack_at"],arm.OBJECT,index,0x10004000)==0,"ARM Attack at")
        require(bytes(arm.uc.mem_read(0x10004000,112))==expected,"ARM Attack representation")
        words=struct.unpack("<2i26I",expected)
        for offset,value in ((16,row["name"]),(24,row["owner"]),(32,row["body_part"])):
            pair=Text(*struct.unpack_from("<2I",expected,offset));pointer=C.c_void_p();length=C.c_size_t()
            require(lib.sf2_attack_text(C.byref(catalog),pair,C.byref(pointer),C.byref(length))==0,"native text")
            require(C.string_at(pointer.value,length.value).decode()==value,"native source string")
            require(arm.call(arm.symbols["sf2_attack_text"],arm.OBJECT,pair.offset,pair.length,0x10005000,0x10005004)==0,"ARM text")
            require(bytes(arm.uc.mem_read(arm.read32(0x10005000),arm.read32(0x10005004))).decode()==value,"ARM source string")
        hit_pointers=[original.read32(p)for p in range(original.read32(original.OBJECT+0x6c),original.read32(original.OBJECT+0x70),4)]
        frames={-2147483648,2147483647,0}
        for h in row["hits"]:
            for f in (h["start"],h["end"]):frames.update((f-1,f,f+1))
        filename=move.get("FileName")
        clip_frames=struct.unpack_from("<I",(ANIMATIONS/filename).read_bytes())[0]if filename else 0
        frames.update(range(clip_frames+3))
        for frame in sorted(f for f in frames if -2147483648<=f<=2147483647):
            result=original.call(0x4a4708b0,original.OBJECT,frame)
            selected=0xffffffff if result==0x4a904cb8 else words[18]+hit_pointers.index(result)
            native_selected=C.c_uint32();status=lib.sf2_attack_select_hit(C.byref(catalog),attack,frame,C.byref(native_selected))
            require(status==int(selected==0xffffffff)and native_selected.value==selected,"native Hit window "+move.get("Name"))
            require(arm.call(arm.symbols["sf2_attack_select_hit"],arm.OBJECT,0x10004000,frame,0x10005000)==status,"ARM Hit status")
            require(arm.read32(0x10005000)==selected,"ARM Hit window")
            digest.update(struct.pack("<iI",frame,selected));hit_cases+=1
        for mirrored in (0,1):
            pb=0x1000b000;original.uc.mem_write(pb,bytes(0x130))
            original.uc.mem_write(pb+0xdc,struct.pack("<I",0x10006000));original.uc.mem_write(pb+0x7c,bytes([mirrored]))
            original.uc.mem_write(0x10081000,struct.pack("<2I",original_edges[3],original_edges[7]))
            original.uc.mem_write(pb+0x28,struct.pack("<3I",0x10081000,0x10081008,0x10082000))
            original.call(0x4a44e17c,pb,original.OBJECT)
            wanted=[edge_ids[original.read32(p)]for p in range(original.read32(pb+0x28),original.read32(pb+0x2c),4)]
            capacity=2+len(row["parts"]);out=(C.c_uint32*capacity)(3,7);count=C.c_size_t(2)
            require(lib.sf2_attack_append_edges(C.byref(catalog),attack,C.byref(scene),edges,scene.edge_count,
                mirrored,out,capacity,C.byref(count))==0,"native edge binding")
            require(list(out[:count.value])==wanted,"native edge order/mirroring "+move.get("Name"))
            arm.uc.mem_write(0x10500000,struct.pack("<2I",3,7));arm.uc.mem_write(0x10005000,struct.pack("<I",2))
            require(arm.call(arm.symbols["sf2_attack_append_edges"],arm.OBJECT,0x10004000,0x10008000,0x10410000,
                scene.edge_count,mirrored,0x10500000,capacity,0x10005000)==0,"ARM edge binding")
            size=arm.read32(0x10005000)
            require(list(struct.unpack(f"<{size}I",arm.uc.mem_read(0x10500000,size*4)))==wanted,"ARM edge IDs")
            digest.update(struct.pack(f"<{len(wanted)}I",*wanted));edge_cases+=1
            matched_edges+=len(wanted)-2;missing_edges+=len(row["parts"])-(len(wanted)-2)
        digest.update(expected)
        if (index+1)%50==0:print(f"Original/native/ARM11 Attack: {index+1}/529",flush=True)
    # Check every auxiliary row, not only ranges reached by the sample Move.
    for name,count,offset,stride in (("name",catalog.name_count,catalog.names_offset,8),
        ("hit",catalog.hit_count,catalog.hits_offset,16),("factor",catalog.factor_count,catalog.factors_offset,12)):
        for i in range(count):
            native=C.create_string_buffer(stride);require(getattr(lib,"sf2_attack_"+name+"_at")(C.byref(catalog),i,native)==0,"native list")
            expected=blob[offset+i*stride:offset+(i+1)*stride];require(native.raw==expected,"native list bits")
            require(arm.call(arm.symbols["sf2_attack_"+name+"_at"],arm.OBJECT,i,0x10006000)==0,"ARM list")
            require(bytes(arm.uc.mem_read(0x10006000,stride))==expected,"ARM list bits")
    executable=output/("test-attack"+suffix)
    subprocess.run(flags+["-fsanitize=address,undefined","-fno-omit-frame-pointer","-O1","-g"]+modules+
        [str(ROOT/"engine/tests/test_attack.c"),"-o",str(executable)],check=True)
    subprocess.run([str(executable),str(output/"attacks.sfa"),str(output/"scenes/files__skeleton.sfs")],check=True)
    require(before==sha256(source.read_bytes()),"source changed")
    report={"attacks_compared":len(cases),"hit_selection_cases":hit_cases,"edge_binding_cases":edge_cases,
        "matched_edge_references":matched_edges,"missing_edge_references_skipped":missing_edges,
        "sfa1_bytes":len(blob),"sfa1_sha256":sha256(blob),"result_sha256":digest.hexdigest(),
        "source_files_unchanged":True,"source_sha256":before,"armv6k_elf_sha256":sha256(arm_path.read_bytes()),
        "arm_float_abi":"hardfp"if args.hard_float else "softfp","native_sanitizers":"ASan + UBSan passed",
        "original_execution":["Attack 0x4a47042c/0x4a46fc80/0x4a471420","Hit selection 0x4a4708b0","edge binding 0x4a44e17c; real RTTI cast and model edge lookup"],
        "fixtures":["initialized lazy static empty Hit string; its runtime initializer is outside this closure",
                    "actual original skeleton loaded; existing edge IDs 3 and 7 before append"],
        "implementation_sha256":{p.relative_to(ROOT).as_posix():sha256(p.read_bytes())for p in
            [ROOT/"engine/src/attack.c",ROOT/"engine/include/sf2/attack.h",ROOT/"engine/tests/test_attack.c",
             ROOT/"tools/sf2_attack_assets.py",ROOT/"tools/verify-attacks.py",ROOT/"tools/sf2_move_document.py",ROOT/"tools/sf2_scene_assets.py"]},
        "limitations":["Original data load and Hit/edge selection; no evaluated damage or collision detection",
                       "Binding uses standard unarmed skeleton; missing equipment edges are skipped by original behavior",
                       "Original C++ runtime initialization, full Move ownership and event delivery remain"]}
    (output/(args.report_name or "attack"+suffix+"-validation.json")).write_text(json.dumps(report,indent=2)+"\n")
    print(f"PASS: {len(cases)} Attacks, {hit_cases} Hit selections, {edge_cases} edge bindings",flush=True)


if __name__=="__main__":main()
