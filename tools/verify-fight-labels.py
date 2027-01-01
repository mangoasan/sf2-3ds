#!/usr/bin/env python3
"""Label atlas selection and ROUND placement vs original ARM, host and ARM11.
This is a rendering increment, not a full HUD or a font-loader port.
"""
import argparse
import ctypes as C
import hashlib
import json
import os
import random
import struct
import subprocess
from pathlib import Path
from PIL import Image
from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_fight_labels_oracle import OriginalFightLabels, PREFIXES, bits
from sf2_fight_labels_assets import source_frames, WIDTH, HEIGHT

class Placement(C.Structure):
    _fields_=[('word',C.c_float),('number',C.c_float)]

def cstr(m,p):
    if not p: return None
    result=bytearray()
    for k in range(40):
        b=m.uc.mem_read(p+k,1)[0]
        if not b:return result.decode()
        result.append(b)
    raise RuntimeError('Unterminated sprite name')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--hard-float',action='store_true');ap.add_argument('--application',action='store_true')
    ap.add_argument('--report-name');args=ap.parse_args();hard=args.hard_float or args.application
    flags=['clang','-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-ffp-contract=off','-I',str(ROOT/'engine/include')]
    sources=[str(ROOT/'engine/src/fight_labels.c')]
    so=temp_path('libsf2-fight-labels.so');subprocess.run(flags+['-O2','-shared','-fPIC',*sources,'-o',str(so)],check=True)
    lib=C.CDLL(str(so));lib.sf2_fight_label_sprite.argtypes=[C.c_uint32];lib.sf2_fight_label_sprite.restype=C.c_char_p
    lib.sf2_fight_label_place.argtypes=[C.c_float,C.c_float,C.POINTER(Placement)]
    elf=ROOT/('build/fighter-preview/sf2-fighter-preview.elf' if args.application else 'build/recovery/armv6k/'+('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf'))
    arm=Arm11Reader(elf);original=OriginalFightLabels();digest=hashlib.sha256();base=0x10400000
    prefixes=[]
    for row in PREFIXES:
        kind,name=original.prefix(row)
        ptr=arm.call(arm.symbols['sf2_fight_label_sprite'],row[0])
        native=lib.sf2_fight_label_sprite(row[0]).decode()
        if (kind,name)!=(row[0],native) or name!=cstr(arm,ptr):raise RuntimeError('Label atlas request differs')
        prefixes.append(dict(label=kind,sprite=name,entry=hex(row[1]),stop='0x4a1870c4'))
    for kind in [0,1,3,4,8,10,255,0xffffffff]:
        if lib.sf2_fight_label_sprite(kind) or arm.call(arm.symbols['sf2_fight_label_sprite'],kind):raise RuntimeError('Unsupported label accepted')
    rng=random.Random(219);cases=[(367,38),(367,88),(367,176),(0,0),(1,1),(486,447)]
    cases += [(rng.uniform(0,4000),rng.uniform(0,2000)) for _ in range(2000)]
    for word,number in cases:
        word,number=struct.unpack('<2f',struct.pack('<2f',word,number))
        expected=original.placement(word,number);out=Placement();lib.sf2_fight_label_place(word,number,C.byref(out))
        arm.uc.mem_write(base,b'\xa5'*24)
        callargs=(base+8,) if hard else (bits(word),bits(number),base+8)
        if hard:
            from unicorn.arm_const import UC_ARM_REG_S0,UC_ARM_REG_S1
            arm.reg32_write(UC_ARM_REG_S0,bits(word));arm.reg32_write(UC_ARM_REG_S1,bits(number))
        arm.call(arm.symbols['sf2_fight_label_place'],*callargs)
        raw=bytes(arm.uc.mem_read(base,24));actual=list(struct.unpack('<2I',raw[8:16]))
        native=list(struct.unpack('<2I',bytes(out)))
        if actual!=expected or native!=expected:raise RuntimeError(f'ROUND placement differs: {word}/{number}: {expected} != {native}/{actual}')
        if raw[:8]+raw[16:]!=b'\xa5'*16:raise RuntimeError('ROUND output canary changed')
        digest.update(struct.pack('<4I',bits(word),bits(number),*expected))
    # Independent inverse tiling formula, all source pixels; no screenshots replace this check.
    manifest=json.loads((ROOT/'build/fighter-preview/assets-manifest.json').read_text())['labels']
    raw=None
    # Recreate pack outside input/history, then compare every recovered rectangle.
    from sf2_fight_labels_assets import prepare
    prepared=ROOT/'build/recovery/labels-prepared';(prepared/'source').mkdir(parents=True,exist_ok=True)
    regenerated=prepare(prepared);raw=(prepared/'romfs/fight/labels.rgba8').read_bytes()
    if manifest!=regenerated:raise RuntimeError('Application labels do not match original assets')
    reference=json.loads((ROOT/'docs/recovery/fight-labels-texture-reference.json').read_text())
    if sha256(raw)!=reference['raw_sha256']:raise RuntimeError('PICA200 bytes differ from pinned SDK tex3ds')
    pixels=0
    for (name,source,_),r in zip(source_frames(),manifest['frames']):
        recovered=bytearray()
        for y in range(r['y'],r['y']+r['height']):
            gy=y
            for x in range(r['x'],r['x']+r['width']):
                offset=((gy//8)*(WIDTH//8)+x//8)*256
                for bit in range(3):offset+=(((x>>bit)&1)<<(2*bit)|((gy>>bit)&1)<<(2*bit+1))*4
                recovered.extend(raw[offset:offset+4][::-1])
        if recovered!=source.tobytes():raise RuntimeError(f'PICA200 pixels differ: {name}')
        pixels+=source.width*source.height
    digest.update(json.dumps(prefixes,sort_keys=True).encode());digest.update(raw)
    sanitizer=temp_path('test-fight-labels-sanitize')
    subprocess.run(flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',*sources,str(ROOT/'engine/tests/test_fight_labels.c'),'-o',str(sanitizer)],check=True)
    sanitized=subprocess.check_output([str(sanitizer)],text=True).strip()
    paths=['engine/src/fight_labels.c','engine/include/sf2/fight_labels.h','engine/tests/test_fight_labels.c',
           'tools/sf2_fight_labels_oracle.py','tools/sf2_fight_labels_assets.py','tools/verify-fight-labels.py',
           'fighter/source/hud_labels.h','fighter/source/main.cpp','tools/prepare-fighter-preview.py']
    report=dict(status='pass',hard_float=hard,application_elf=args.application,original_sha256=sha256((INPUT/'ShadowFight2.elf').read_bytes()),
                artifact=elf.relative_to(ROOT).as_posix(),artifact_sha256=sha256(elf.read_bytes()),
                implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in paths},
                source_hashes={r['path']:r['sha256'] for r in manifest['sources']},original_label_prefixes=prefixes,placement_cases=len(cases),source_pixels=pixels,atlas_sha256=sha256(raw),
                portable_arm32_layouts={'Placement':8},sanitizer_run=sanitized,result_sha256=digest.hexdigest(),
                limitations=['Prefixes end before texture service; no whole label/font constructor claim',
                             'Bounded ROUND X placement after font measurement; live CCNode getters and setters',
                             'BMFont/PICA200 rendering is an application adapter; timer, bars, combo, critical and results remain open'])
    name=args.report_name or ('fighter-preview-fight-labels' if args.application else 'fight-labels'+('-hardfp' if hard else ''))+'-validation.json'
    (ROOT/'build/recovery'/name).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS fight labels:',len(cases),'placements,',pixels,'original pixels; digest',digest.hexdigest(),flush=True)

if __name__=='__main__':main()
