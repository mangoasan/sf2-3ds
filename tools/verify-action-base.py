#!/usr/bin/env python3
"""Compare base Action XML scheduling against original ARM, not payload execution."""
import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter

from sf2_recovery import ROOT,INPUT,Arm11Reader,sha256
from sf2_move_document import preprocess
from sf2_action_assets import action_base,OriginalActions


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float',action='store_true')
    args=parser.parse_args()
    output=ROOT/'build/recovery';output.mkdir(parents=True,exist_ok=True)
    suffix='-hardfp' if args.hard_float else ''
    flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-I',str(ROOT/'engine/include')]
    module=ROOT/'engine/src/action.c'
    library=output/('libsf2-action'+suffix+'.so')
    subprocess.run(flags+['-O2','-shared','-fPIC',str(module),'-o',str(library)],check=True)
    native=C.CDLL(str(library))
    native.sf2_action_base_init.argtypes=[C.c_void_p,*([C.c_uint32]*4)]
    native.sf2_action_matches_frame.argtypes=[C.c_void_p,C.c_uint32]
    arm_path=output/('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    arm=Arm11Reader(arm_path)
    source=INPUT/"unpacked/files/assets/animations/moves.xml";before=sha256(source.read_bytes())
    root,_=preprocess(ET.parse(source).getroot())
    cases=[(move.get("Name"),node) for move in root.find("Moves") for node in move.findall("Actions/*")]
    source_count=len(cases)
    # Prove Frame precedence, absent scheduling, defaults and every Player.
    fixtures=['<Sound Frame="7" Event="UnknownIgnored"/>','<Sound Frame="" Event="UnknownIgnored"/>',
              '<Sound/>','<Sound Frame="-1"/>']
    fixtures += [f'<Sound Event="AnimationStart" Player="{player}"/>' for player in ("Null","Me","Enemy","Parent","Child","Both")]
    cases += [("fixture",ET.fromstring(text)) for text in fixtures]
    original=OriginalActions();original.allocation_fill=0xa5
    digest=hashlib.sha256();queries=0;tags=Counter();kinds=Counter();both=missing=0
    for index,(owner,node) in enumerate(cases):
        expected=action_base(node)
        actual=original.load_base(node)
        if expected!=actual:raise RuntimeError(f"Action base differs: {owner}/{node.tag}: {actual} vs {expected}")
        packed=struct.pack('<3I',expected['player'],expected['kind'],expected['value'])
        row=C.create_string_buffer(12)
        arguments=(expected['player'],int('Frame' in node.attrib),expected['value'],expected['value'])
        native.sf2_action_base_init(row,*arguments)
        arm.call(arm.symbols['sf2_action_base_init'],arm.OBJECT,*arguments)
        if row.raw!=packed or bytes(arm.uc.mem_read(arm.OBJECT,12))!=packed:
            raise RuntimeError('Portable Action base initialization differs')
        for frame in sorted({0,1,0x7fffffff,0x80000000,0xffffffff,*((expected["value"]+shift)&0xffffffff for shift in (-1,0,1))}):
            matched=original.matches_frame(frame)
            if matched!=int(expected["kind"]==0 and expected["value"]==frame):
                raise RuntimeError(f"Original Action frame match differs: {owner}/{node.tag}/{frame}")
            if native.sf2_action_matches_frame(row,frame)!=matched or arm.call(arm.symbols['sf2_action_matches_frame'],arm.OBJECT,frame)!=matched:
                raise RuntimeError('Portable Action frame predicate differs')
            digest.update(struct.pack("<2I",frame,matched));queries+=1
        digest.update(json.dumps([owner,node.tag,expected],sort_keys=True,separators=(",",":")).encode())
        if index<source_count:
            tags[node.tag]+=1;kinds[expected["kind"]]+=1
            both+=int("Frame" in node.attrib and "Event" in node.attrib)
            missing+=int("Frame" not in node.attrib and "Event" not in node.attrib)
        if (index+1)%500==0:print(f"Original Action bases: {index+1}/{source_count}",flush=True)
    if before!=sha256(source.read_bytes()):raise RuntimeError("source XML changed")
    executable=output/('test-actions'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-fno-omit-frame-pointer','-g',str(module),
                         str(ROOT/'engine/tests/test_action.c'),'-o',str(executable)],check=True)
    subprocess.run([str(executable)],check=True)
    report={"source_sha256":before,"source_files_unchanged":True,"source_actions_compared":source_count,
        "extra_fixtures_compared":len(fixtures),"frame_predicate_queries":queries,"action_tags":dict(tags),
        "frame_scheduled_actions":kinds[0],"named_event_actions":kinds[1],
        "frame_and_event_attributes":both,"absent_schedule_attributes":missing,"result_sha256":digest.hexdigest(),
        "original_execution":["pugixml 0x4a23a0cc","base constructor 0x4a452608","base Action load 0x4a452464",
                              "frame predicate 0x4a452640","named event enum 0x4a4667d4","player enum 0x4a704424"],
        "fixtures":["base Action constructor type=0; subclasses/payloads are not loaded","allocator fill 0xA5"],
        "armv6k_elf_sha256":sha256(arm_path.read_bytes()),"arm_float_abi":"hardfp" if args.hard_float else "softfp",
        "portable_bases_compared":len(cases),"portable_frame_predicate_queries":queries,
        "native_sanitizers":"ASan + UBSan passed",
        "implementation_sha256":{p.relative_to(ROOT).as_posix():sha256(p.read_bytes())for p in
            [ROOT/"tools/sf2_action_assets.py",ROOT/"tools/verify-action-base.py",ROOT/"tools/sf2_move_document.py",ROOT/"tools/sf2_recovery.py",
             module,ROOT/'engine/include/sf2/action.h',ROOT/'engine/tests/test_action.c']},
        "limitations":["XML parsed offline; C receives attribute-presence and resolved enum values",
                       "Top-level Moves/Actions only, not nested RandomSound children or Trigger Actions",
                       "Action payloads and actor mutation are not covered; gate has a separate report",
                       "Numeric conversion helper covers original decimal attributes and explicit fixtures, not arbitrary malformed XML"]}
    (output/('action-base'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+"\n")
    print(f"PASS: original/native/ARM11: {source_count} source Action bases + {len(fixtures)} fixtures / {queries} frame predicate queries",flush=True)


if __name__=="__main__":main()
