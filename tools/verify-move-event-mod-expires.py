#!/usr/bin/env python3
"""ModExpires event Name parser/getter/matcher against genuine ARM code."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter

from sf2_recovery import ROOT,INPUT,sha256,temp_path
from sf2_move_document import preprocess
from sf2_move_event_mod_expires_oracle import OriginalMoveEventModExpires,MOD_BOUNDARIES
import sf2_move_event_assets as A

loader=importlib.util.spec_from_file_location('verify_move_transition',ROOT/'tools/verify-move-transition.py')
T=importlib.util.module_from_spec(loader)
loader.loader.exec_module(T)
require=T.require
FIXTURES=['<Events><ModExpires/><ModExpires Not="1"/><ModExpires Name="Bleeding"/>'
    '<ModExpires Name="Bleeding" Not="true"/><ModExpires Name="B"/><ModExpires Name="b"/>'
    '<ModExpires Name="$Move" Type="Critical" Player="Both"/><ModExpires Name="&#x416;"/>'
    '<ModExpires Name="LongName0123456789" Not="yes"/></Events>']


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hard-float',action='store_true')
    p.add_argument('--arm-elf',type=lambda s:ROOT/s)
    p.add_argument('--report-name')
    args=p.parse_args()
    suffix='-hardfp' if args.hard_float else ''
    output=ROOT/'build/recovery'
    flags=[os.environ.get('CC','clang'),'-std=c11','-O2','-Wall','-Wextra','-Werror','-Wconversion',
           '-ffp-contract=off','-fno-fast-math','-I',str(ROOT/'engine/include')]
    sources=sorted((ROOT/'engine/src').glob('*.c'))
    lib=temp_path('libsf2-move-event-mod-expires'+suffix+'.so')
    subprocess.run(flags+['-shared','-fPIC']+list(map(str,sources))+['-lm','-o',str(lib)],check=True)
    arm=args.arm_elf or output/('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    machines=[T.NativeMachine(C.CDLL(str(lib))),T.ArmMachine(arm)]
    moves=INPUT/'unpacked/files/assets/animations/moves.xml';moves_sha=sha256(moves.read_bytes())
    root,_=preprocess(ET.parse(moves).getroot())
    items=[(m.get('Name'),m.find('Events')) for m in root.find('Moves') if m.find('Events') is not None]
    items += [(f'fixture{i}',ET.fromstring(x)) for i,x in enumerate(FIXTURES)]
    oracle=OriginalMoveEventModExpires()
    parsed=oracle.parse_events([e for _,e in items])
    digest,stats,coverage=hashlib.sha256(),Counter(),set()

    def c_match(s,name,event_type,old=False):
        got=[]
        for m in machines:
            m.reset()
            sp,ep,np,out=[m.alloc(128) for _ in range(4)]
            raw=T.put_text(m,s['name'])+T.put_text(m,s['type_name'])+struct.pack('<IIi4B',s['type'],s['player'],0,s['negate'],0,0,0)
            m.write(sp,raw)
            m.write(ep,T.pack_struct([('P',0),('I',event_type),('i',0),('I',0)],m.ptr))
            nr=T.put_text(m,name);m.write(np,nr);m.write(out,b'\xee'*4)
            rc=m.call('sf2_move_event_match','ppp',sp,ep,out) if old else m.call('sf2_move_event_match_mod_expires','pppp',sp,ep,np,out)
            require(m.read(sp,len(raw))==raw and m.read(np,len(nr))==nr,'borrowed input changed')
            got.append((rc,struct.unpack('<I',m.read(out,4))[0]))
        require(got[0]==got[1],f'native/ARM11 mismatch {got}')
        return got[0]

    for index,((label,elem),(pointers,_)) in enumerate(zip(items,parsed)):
        for pos,(child,pointer) in enumerate(zip(elem,pointers)):
            s=oracle.read_spec(pointer)
            if s['type']!=15:continue
            want=A.event_spec(child);want.pop('stage_logged')
            fields={k:s[k] for k in want};fields['stage']=0
            require(fields==want,f'{label}: converter mismatch')
            require(oracle.read_mod_name(s)==s['name'],f'{label}: dedicated Name differs from base Name')
            stats['specs']+=1
            pool=[s['name'],s['name']+b'x',s['name'][:-1],s['name'].swapcase(),b'',b'Bleeding',
                  b'B',b'LongName0123456789',b'B\0leeding',bytes(range(32)),b'\xd0\x96']
            require(c_match(s,b'',15,old=True)==(6,0xeeeeeeee),'checkpointed matcher changed')
            stats['old_refused']+=1
            for k,name in enumerate(pool):
                value=oracle.match_mod(s,15,name)
                require(c_match(s,name,15)==(0,value),f'{label}: {s} name {name}: expected {value}')
                stats['matches']+=1;stats['true_values']+=value
                coverage.add(f"empty_spec={not s['name']}=empty_event={not name}=not={s['negate']}=value={value}")
                digest.update(struct.pack('<4I',index,pos,k,value))
                require(oracle.match_mod(s,14,name)==0 and c_match(s,name,14)==(0,0),'type mismatch')
                stats['mismatch_zero']+=1
    require(all(oracle.mod_hits.values()),f'missing boundaries {oracle.mod_hits}')
    require(moves_sha==sha256(moves.read_bytes()),'source changed')
    for a,b,n,v in ((1,0,0,0),(1,1,0,1),(1,0,1,1),(0,0,0,1),(0,0,1,0)):
        require(f'empty_spec={bool(a)}=empty_event={bool(b)}=not={n}=value={v}' in coverage,'missing coverage')
    test=temp_path('test-move-event-mod-expires'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-fno-omit-frame-pointer','-g']+list(map(str,sources))+
                   [str(ROOT/'engine/tests/test_move_event_mod_expires.c'),'-lm','-o',str(test)],check=True)
    subprocess.run([str(test)],check=True)
    armhash=sha256(arm.read_bytes())
    paths=['engine/include/sf2/move_event.h','engine/src/move_event.c','engine/tests/test_move_event_mod_expires.c',
        'tools/sf2_move_event_mod_expires_oracle.py','tools/verify-move-event-mod-expires.py',
        'tools/sf2_move_event_oracle.py','tools/sf2_move_event_assets.py','tools/sf2_move_transition_oracle.py']
    report=dict(status='pass',hard_float=args.hard_float,arm_float_abi='hardfp' if args.hard_float else 'softfp',
        arm_elf_sha256=armhash,armv6k_elf_sha256=armhash,statistics=dict(sorted(stats.items())),coverage=sorted(coverage),
        arm_boundaries_verified=len(MOD_BOUNDARIES),original_arm_boundaries={k:hex(v) for k,v in MOD_BOUNDARIES.items()},
        original_arm_hit_counts=oracle.mod_hits,portable_arm32_layouts=dict(event_spec=32,event=16,text=8),
        original_functions_stubbed=False,result_sha256=digest.hexdigest(),native_sanitizers='ASan + UBSan passed',
        source_files_unchanged=True,source_sha256=moves_sha,implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in paths},
        limitations=['The event and expired-name string are typed borrowed fixtures; producer and owner lifetime are not ported',
            'Dedicated Name +0x3c equals base Name only for genuine parsed specs; arbitrary mutated C++ specs are not an input contract',
            'Allocator/deallocator adapters do not prove C++ ownership or 3DS memory budgets; FPSCR is 0'])
    (output/(args.report_name or 'move-event-mod-expires'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: {dict(stats)}, digest={digest.hexdigest()}',flush=True)


if __name__=='__main__':main()
