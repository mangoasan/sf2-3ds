#!/usr/bin/env python3
"""Hit/Strike event matcher against genuine ARM RTTI and frame/part getters."""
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

from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
from sf2_move_event_hit_oracle import OriginalMoveEventHit, HIT_BOUNDARIES
import sf2_move_event_assets as A

spec = importlib.util.spec_from_file_location('verify_move_transition', ROOT/'tools/verify-move-transition.py')
T = importlib.util.module_from_spec(spec)
spec.loader.exec_module(T)
require = T.require
FIXTURES = ['<Events>' + ''.join(f'<{tag} Name="{name}" Type="{kind}" Not="{neg}"/>'
    for tag in ('Hit', 'Strike') for name in ('', 'Arm', 'Ar', 'arm')
    for kind in ('', 'Critical', 'Shock', 'Critica', 'Criticalx', 'Shoc', 'Shockx', 'Other')
    for neg in (0, 1)) + '</Events>']


def contexts(name):
    frames = [(0, 0, 0, 0, 0), (0, 1, 0, 0, 0), (0, 1, 3, 0, 0),
              (0, 1, 7, 0, 0), (1, 0, 0, 0, 4), (255, 1, 0, 0, -1),
              (0, 1, 0xffffffff, 0x7fffffff, 0), (1, 1, 0, 0, -8)]
    for cls in (0, 1, 2):
        for k, (active, move, counter, start, phys) in enumerate(frames):
            yield dict(class_kind=cls, parts=[(name or b'Arm', -1, 0), (b'Other', 0, 4), (b'arm', 5, 0x7fffffff)],
                       physics_active=active, animation_move=move, animation_counter=counter,
                       animation_start=start, physics_frame=phys, critical=(0, 1, 255, 0)[k % 4],
                       shock=(0, 255, 0, 1)[k % 4])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hard-float', action='store_true')
    p.add_argument('--arm-elf', type=lambda s: ROOT/s)
    p.add_argument('--report-name')
    args = p.parse_args()
    output = ROOT/'build/recovery'
    suffix = '-hardfp' if args.hard_float else ''
    flags = [os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion',
             '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT/'engine/include')]
    sources = sorted((ROOT/'engine/src').glob('*.c'))
    libpath = temp_path('libsf2-move-event-hit'+suffix+'.so')
    subprocess.run(flags+['-shared', '-fPIC']+list(map(str,sources))+['-lm', '-o', str(libpath)], check=True)
    arm = args.arm_elf or output/('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(C.CDLL(str(libpath))), T.ArmMachine(arm)]
    moves = INPUT/'unpacked/files/assets/animations/moves.xml'
    moves_sha = sha256(moves.read_bytes())
    root, _ = preprocess(ET.parse(moves).getroot())
    items = [(m.get('Name'), m.find('Events')) for m in root.find('Moves') if m.find('Events') is not None]
    items += [(f'fixture{i}', ET.fromstring(x)) for i,x in enumerate(FIXTURES)]
    oracle = OriginalMoveEventHit()
    parsed = oracle.parse_events([e for _,e in items])
    digest, stats, coverage = hashlib.sha256(), Counter(), set()

    def c_match(s, h, event_type, old=False):
        got=[]
        for m in machines:
            m.reset()
            sp, ep, hp, ip = [m.alloc(128) for _ in range(4)]
            raw = T.put_text(m,s['name'])+T.put_text(m,s['type_name'])+struct.pack('<IIi4B',s['type'],s['player'],0,s['negate'],0,0,0)
            m.write(sp,raw)
            m.write(ep,T.pack_struct([('P',0),('I',event_type),('i',0),('I',0)],m.ptr))
            parts=m.alloc(128)
            for i,(name,first,last) in enumerate(h['parts']):
                m.write(parts+i*(16 if m.ptr==4 else 24),T.put_text(m,name)+struct.pack('<ii',first,last))
            m.write(ip,T.pack_struct([('P',parts),('I',len(h['parts'])),('I',h['class_kind'])],m.ptr))
            m.write(hp,T.pack_struct([('P',ip if h['class_kind'] else 0),('i',h['physics_frame']),
                ('i',h['animation_start']),('I',h['animation_counter']),('I',h['animation_move']),
                ('B',h['physics_active']),('B',h['critical']),('B',h['shock']),('B',0)],m.ptr))
            out=m.alloc(4);m.write(out,b'\xee'*4)
            guard=[(a,m.read(a,n)) for a,n in ((sp,len(raw)),(ep,16 if m.ptr==4 else 24),(hp,24 if m.ptr==4 else 32))]
            rc=m.call('sf2_move_event_match','ppp',sp,ep,out) if old else m.call('sf2_move_event_match_hit','pppp',sp,ep,hp,out)
            require(all(m.read(a,len(b))==b for a,b in guard),f'{m.name}: borrowed input changed')
            got.append((rc,struct.unpack('<I',m.read(out,4))[0]))
        require(got[0]==got[1],f'native/ARM11 mismatch {got}')
        return got[0]

    for index,((label,elem),(pointers,_)) in enumerate(zip(items,parsed)):
        for pos,(child,pointer) in enumerate(zip(elem,pointers)):
            s=oracle.read_spec(pointer)
            if s['type'] not in (6,7):continue
            want=A.event_spec(child);want.pop('stage_logged')
            fields={k:s[k] for k in want};fields['stage']=0
            require(fields==want,f'{label}: converter mismatch')
            stats['specs']+=1
            for k,h in enumerate(contexts(s['name'])):
                value=oracle.match_hit(s,s['type'],h)
                rc,v=c_match(s,h,s['type'])
                if value is None:
                    require((rc,v)==(6,0xeeeeeeee),f'{label}: static guard must be refused')
                    stats['static_guard_refused']+=1
                else:
                    require((rc,v)==(0,value),f'{label}: {s} {h}: C {rc,v} != ARM {value}')
                    stats['matches']+=1;stats['true_values']+=value
                coverage.add(f"{s['type']}={h['class_kind']}={s['type_name'].decode()}={s['negate']}={value}")
                digest.update(struct.pack('<4I',index,pos,k,0xffffffff if value is None else value))
            h=next(contexts(s['name']))
            require(c_match(s,h,s['type'],old=True)==(6,0xeeeeeeee),'checkpointed matcher changed')
            require(c_match(s,h,2)==(0,0),'different type not zero')
            stats['old_refused']+=1;stats['mismatch_zero']+=1
    require(all(oracle.hit_counts.values()),f'ARM boundaries missing {oracle.hit_counts}')
    require(stats['static_guard_refused']>0,'guard refusal not exercised')
    require(moves_sha==sha256(moves.read_bytes()),'source changed')
    test=temp_path('test-move-event-hit'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-fno-omit-frame-pointer','-g']+list(map(str,sources))+
                   [str(ROOT/'engine/tests/test_move_event_hit.c'),'-lm','-o',str(test)],check=True)
    subprocess.run([str(test)],check=True)
    armhash=sha256(arm.read_bytes())
    paths=['engine/include/sf2/move_event.h','engine/src/move_event.c','engine/tests/test_move_event_hit.c',
           'tools/sf2_move_event_hit_oracle.py','tools/verify-move-event-hit.py','tools/sf2_move_event_oracle.py',
           'tools/sf2_move_event_assets.py','tools/sf2_move_transition_oracle.py']
    report=dict(status='pass',hard_float=args.hard_float,arm_float_abi='hardfp' if args.hard_float else 'softfp',
        arm_elf_sha256=armhash,armv6k_elf_sha256=armhash,statistics=dict(sorted(stats.items())),coverage=sorted(coverage),
        arm_boundaries_verified=len(HIT_BOUNDARIES),original_arm_boundaries={k:hex(v) for k,v in HIT_BOUNDARIES.items()},
        original_arm_hit_counts=oracle.hit_counts,portable_arm32_layouts=dict(event_spec=32,event=16,hit_part=16,hit_interval=12,hit_context=24),
        original_functions_stubbed=False,result_sha256=digest.hexdigest(),native_sanitizers='ASan + UBSan passed',
        source_files_unchanged=True,source_sha256=moves_sha,implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in paths},
        limitations=['Event, both model current fields and Attack parts are typed borrowed fixtures; full models and producers are not constructed',
            'IntervalAnimation and Attack use genuine constructors and RTTI; portable class_kind identifies these concrete classes, not the interval type',
            'No matching Attack part stops before __cxa_guard_acquire at 0x4a470930; C refuses UNSUPPORTED without writing',
            'FPSCR is 0; arena allocation/deallocation adapters do not prove C++ ownership or 3DS memory budgets'])
    (output/(args.report_name or 'move-event-hit'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: {dict(stats)}, digest={digest.hexdigest()}',flush=True)


if __name__=='__main__':main()
