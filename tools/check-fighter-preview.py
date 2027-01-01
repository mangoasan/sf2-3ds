#!/usr/bin/env python3
"""Sequential isolated GUI verification of the two-fighter build on the fight cycle.

Buttons and the Circle Pad go in through the emulated HID; the Moves that follow
are chosen by the original selection, never named by the application."""
import argparse
import importlib.util
import json
import os
import random
import shutil
import struct
import subprocess
import time
from elftools.elf.elffile import ELFFile
from PIL import Image
from sf2_recovery import ROOT,sha256
from sf2_emulator import EmulatorProcess

spec=importlib.util.spec_from_file_location('labcheck',ROOT/'tools/check-animation-lab.py')
lab=importlib.util.module_from_spec(spec);spec.loader.exec_module(lab)
FIELDS=('magic version ready fighter_count node_count_sum edge_count_sum capsule_count_sum triangle_count_sum '
        'frames recreate_count sprite_creates sprite_releases sprite_retained_sum paused controlled held_keys '
        'p0_move p1_move moves_started sounds active_attack_edges pose_crc random_state heap_used heap_after_destroy '
        'error pack_bytes block_bytes linear_free slider cpu_ms gpu_ms fight_ms fight_ms_max rendered_capsules '
        'rendered_triangles p0_x p1_x touches last_touch p0_facing p1_facing p0_health p1_health last_damage hits guarded '
        'falling stage round wins0 wins1 seconds label slow over start0 start1 labels slow_frames brain decisions sparing '
        'frame_ms frame_ms_max wait_ms draw_ms draw_ms_max cmdbuf_usage loops_per_second top_ms bottom_ms loops slow_loops '
        'sound_backend sound_played sound_missing sound_active music columns top_buffer flashes leaves taught battle battles narrow').split()
PACKET=struct.Struct('<29I5f2I2i2I2i3f3I4Ii3I2f5I9f15I')
ROUND,FIGHT,PERFECT,GREAT,TIME=2,5,6,7,9       # labels
CIRCLE=0x9a
# (file name, stick, button) -> Moves of the original selection that may follow.
ATTACKS=(('low-kick',(0,-1),'B',('LowKick','Sweep','SuckerKick')),('front-kick',(1,0),'B',('FrontKick','HighKneeUp')),
         ('upper-cut',(0,1),'A',('UpperCut','ShortUpwardElbowStrike')),('punch',(0,0),'A',('HighPunch','ShortUpwardElbowStrike')),
         ('kick',(0,0),'B',('HighKick','HighKneeUp')))
STEPS=(('Duck',(0,-1)),('StepForward',(1,0)),('JumpUp',(0,1)),('StepBack',(-1,0)),('ForwardRoll',(1,-1)),('BackRoll',(-1,-1)))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model',choices=('old','new'),required=True)
    parser.add_argument('--depth',type=int,choices=(0,100),required=True)
    parser.add_argument('--direct-executable',action='store_true')
    parser.add_argument('--short',action='store_true',help='start, pictures, sound and pace only (depth 0)')
    parser.add_argument('--wide',action='store_true',help='only the 800 columns shown with 3D off, with the slow software renderer (about 4 minutes)')
    args=parser.parse_args();app=ROOT/'build/fighter-preview';label=f'{args.model}-depth{args.depth}'
    profile=app/('emulator-'+label);checks=app/'checks'/label;checks.mkdir(parents=True,exist_ok=True)
    (checks/('wide.json' if args.wide else 'report.json')).unlink(missing_ok=True)      # a failed run leaves no older verdict
    cfgdir=profile/'config/azahar-emu';cfgdir.mkdir(parents=True,exist_ok=True)
    cfg=(ROOT/'.tools/azahar-user/config/azahar-emu/qt-config.ini').read_text()
    for key,val in dict(enable_rpc_server='true',is_new_3ds=str(args.model=='new').lower(),render_3d='0',
        factor_3d=str(args.depth),layout_option='0',resolution_factor='1',confirmClose='false',check_for_update_on_start='false',volume='0').items():
        cfg=lab.set_option(cfg,key,val)
    (cfgdir/'qt-config.ini').write_text(cfg)
    for name in ('sysdata','nand'):
        shutil.copytree(ROOT/'.tools/azahar-user/share/azahar-emu'/name,profile/'share/azahar-emu'/name,dirs_exist_ok=True)
    # Both outputs of the sound: DSP with music in the 100% profiles, CSND in the 0% ones. The emulated
    # DSP ignores its firmware; libctru only wants the file to exist, so it is a file of zeros.
    firm=profile/'share/azahar-emu/sdmc/3ds/dspfirm.cdc';firm.parent.mkdir(parents=True,exist_ok=True);dsp=args.depth==100
    # The program starts in the game; this file sends it straight into the fights (fighter/source/test_fight.h).
    direct=firm.parent/'sf2/test.txt';direct.parent.mkdir(exist_ok=True);direct.write_text('fight')
    # The check of the wide screen uses the software renderer: only it leaves the true picture in the memory of the
    # console, where the 800 columns are read (the Vulkan one writes its pages there out of order).
    if args.wide:(cfgdir/'qt-config.ini').write_text(lab.set_option(cfg,'graphics_api','0'))
    if dsp:firm.write_bytes(bytes(0xc000))
    else:firm.unlink(missing_ok=True)
    with (app/'sf2-fighter-preview.elf').open('rb') as f:
        elf=ELFFile(f);address=next(s['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols() if s.name=='sf2_fighter_telemetry')
    spec=importlib.util.spec_from_file_location('AzaharRPC',lab.AZAHAR/'scripting/AzaharRPC.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);rpc=module.AzaharRPC(timeout=.5,retries=3)
    environment=dict(os.environ,XDG_DATA_HOME=str(profile/'share'),XDG_CONFIG_HOME=str(profile/'config'),XDG_CACHE_HOME=str(profile/'cache'))
    observations=[];screens={};peak=0;process=None;facings=set();started=False
    names=json.loads((app/'assets-manifest.json').read_text())['pack']['moves']
    name=lambda s,k='p0_move':names[s[k]-1] if s[k] else None
    def read():
        nonlocal peak
        for attempt in range(4):        # one lost datagram is not a verdict
            try:raw=rpc.read_memory(address,PACKET.size);break
            except TimeoutError:
                if attempt==3 or process is None or process.poll() is not None or not started:raise
        if not raw or len(raw)!=PACKET.size:raise RuntimeError('No fighter telemetry')
        s=dict(zip(FIELDS,PACKET.unpack(raw)))
        if s['magic']!=0x46324653 or s['version']!=12:raise RuntimeError('Uninitialized fighter telemetry')
        if s['error']:raise RuntimeError(f"Fighter error {s['error']}")
        peak=max(peak,s['heap_used']);facings.add((s['p0_facing'],s['p1_facing']));return s
    def wait(pred,timeout=5):
        end=time.monotonic()+timeout;seen=[]
        while time.monotonic()<end:
            s=read()
            if pred(s):return s
            row=(name(s),name(s,'p1_move'),s['held_keys'],s['paused'])
            if not seen or seen[-1][1]!=row:seen.append((s['frames'],row))
            time.sleep(.04)
        raise RuntimeError(f'Expected fighter state did not arrive: {seen[-12:]}')
    def hold(stick=(0,0),*buttons):
        rpc.set_input(buttons=buttons,circle_pad=tuple(CIRCLE*k if not all(stick) else int(CIRCLE*.7)*k for k in stick))
    def tap(button):
        rpc.set_input(buttons=(button,));time.sleep(.08);rpc.set_input();time.sleep(.12)
    def brain(on):
        """The touch screen gives the fighter without keys its brain, or takes it."""
        if read()['brain']!=on:
            rpc.set_input(touch=(160,60));time.sleep(.08);rpc.set_input()
        return wait(lambda s:s['brain']==on)
    def pacing(seconds=5):
        """One update of the fight per loop, and one loop per vertical blank
        (59.83 Hz): the round timer of a running fight falls by about a second
        of wall time per second. The application measures its own loop too."""
        a=read();t=time.monotonic();time.sleep(seconds);b=read();wall=time.monotonic()-t
        got=dict(wall_seconds=round(wall,3),loops_per_wall_second=(b['loops']-a['loops'])/wall,
                 frames_per_wall_second=(b['frames']-a['frames'])/wall,loops_per_second=b['loops_per_second'],
                 slow_loops=b['slow_loops']-a['slow_loops'],timer=[a['seconds'],b['seconds']],stage=[a['stage'],b['stage']],
                 frame_ms_max=b['frame_ms_max'],draw_ms=b['draw_ms'],draw_ms_max=b['draw_ms_max'],top_ms=b['top_ms'],
                 bottom_ms=b['bottom_ms'],wait_ms=b['wait_ms'],cmdbuf_usage=b['cmdbuf_usage'],fight_ms_max=b['fight_ms_max'])
        if got['loops_per_wall_second']<56 or got['frames_per_wall_second']<56 or got['loops_per_second']<57:
            raise RuntimeError(f'The loop is slower than the screen: {got}')
        if (a['stage'],b['stage'])==(2,2) and a['round']==b['round'] and not b['slow'] and not seconds-1<=a['seconds']-b['seconds']<=seconds+1:
            raise RuntimeError(f'The round timer does not follow the wall clock: {got}')
        return got
    lost=[]
    def act(pred,stick,*buttons):
        """Press and wait. The original controller forgets its taps on every 30th
        tick before it selects (verify-fight-pack.py: lost_press), so about one
        press in thirty does nothing; a player presses again, and so does this."""
        for attempt in range(3):
            hold(stick)
            if buttons:
                if any(stick):time.sleep(.06)
                hold(stick,*buttons)
            try:return wait(pred,1.2)
            except RuntimeError as error:
                lost.append(str(error)[:200]);rpc.set_input();time.sleep(.5);stance()
        raise RuntimeError(f'Three presses did nothing: {lost[-3:]}')
    idle=lambda n:n is not None and (n=='StanceIdle' or n.startswith('FistsStartStanceIdle'))
    def fighting():
        """Label, both stances and FIGHT: about 5.5 s without any button."""
        return wait(lambda s:s['stage']==2,14)
    def restart():
        before=read();tap('SELECT');s=wait(lambda s:s['recreate_count']==before['recreate_count']+1)
        if (s['stage'],s['round'],s['wins0'],s['wins1'],s['over'])!=(0,1,0,0,0):raise RuntimeError(f'A new fight differs: {s}')
        fighting();stance();stance('p1_move');return s
    def results():
        """All rows of the prize: 272 frames after the end of the fight."""
        end=read()['frames'];return wait(lambda s:s['over'] and s['frames']>end+285,12)
    def stance(key='p0_move'):
        return wait(lambda s:idle(name(s,key)),12)
    def approach(limit):
        for _ in range(8):
            s=read()
            if s['p1_x']-s['p0_x']<limit:return s
            act(lambda s:name(s)=='StepForward',(1,0));rpc.set_input();stance()
        raise RuntimeError(f'The enemy is not reached: {s}')
    def opponent():
        """The Tactic Beginner: nobody presses the keys of the other fighter."""
        def begin():
            before=read();tap('SELECT');wait(lambda s:s['recreate_count']==before['recreate_count']+1);return fighting()
        brain(1);first=begin();seen=[];pictures=[];end=time.monotonic()+40
        while time.monotonic()<end and (len(set(seen))<6 or len(pictures)<2 or read()['touches']<first['touches']+4):
            s=read();move=name(s,'p1_move')
            if move and (not seen or seen[-1]!=move):seen.append(move)
            if s['active_attack_edges'] and abs(s['p1_x']-s['p0_x'])<200 and move not in pictures and len(pictures)<2:
                pictures.append(move);capture(f'opponent-{len(pictures)}')
            time.sleep(.03)
        alone=read();observations.append(alone)
        if len(set(seen))<6 or len(pictures)<2 or alone['decisions']<6 or alone['touches']<first['touches']+3:
            raise RuntimeError(f'The opponent does not fight: {seen} {alone}')
        # A whole fight against it, in both directions.
        first=begin();rounds=[];moves=set();low=1.0;end=time.monotonic()+420;turn=0
        while True:
            s=read();moves.add(name(s,'p1_move'));low=min(low,s['p0_health'])
            if s['over']:break
            if time.monotonic()>end:raise RuntimeError(f'Nobody won against the opponent: {s} {rounds}')
            if s['stage']!=2:
                rpc.set_input()
                if s['stage']==3 and s['label']!=ROUND and (not rounds or rounds[-1]['number']!=s['round']):
                    rounds.append(dict(number=s['round'],health=[s['p0_health'],s['p1_health']],seconds=s['seconds']))
                time.sleep(.1);continue
            apart=s['p1_x']-s['p0_x']
            if abs(apart)>110:
                hold((1 if apart>0 else -1,0));time.sleep(.1);rpc.set_input();time.sleep(.15);continue
            turn+=1
            if turn%3==0:hold((0,0),'A')
            elif turn%3==1:hold((0,-1));time.sleep(.06);hold((0,-1),'B')
            else:hold((0,0),'B')
            time.sleep(.1);rpc.set_input();time.sleep(.2)
        rpc.set_input();last=read();observations.append(last);results();capture('opponent-fight-over')
        if last['decisions']<20 or low==1 or len(moves)<10:raise RuntimeError(f'The fight against the opponent differs: {last} {sorted(map(str,moves))}')
        # The other side: the player takes Kenji, the brain goes to Shadow.
        begin();tap('R');wait(lambda s:s['controlled']==1);start=read()
        s=wait(lambda s:name(s) and 'Stance' not in name(s) and s['decisions']>start['decisions'],12);shadow=name(s);capture('opponent-shadow')
        # Random keys against it: no frame may be refused.
        rng=random.Random(11);end=time.monotonic()+30;before=read()
        while time.monotonic()<end:
            hold((rng.randint(-1,1),rng.randint(-1,1)),*rng.sample('ABXY',rng.choice((0,1,1,2))));time.sleep(rng.uniform(.03,.35))
            s=read()
            if s['over']:rpc.set_input();begin()
            if rng.random()<.04:tap('R')
        rpc.set_input();s=read();observations.append(s)
        if s['controlled']:tap('R')
        return dict(alone=seen,pictures=pictures,rounds=rounds,wins=[last['wins0'],last['wins1']],moves=sorted(str(m) for m in moves if m),lowest_health=low,
            decisions=last['decisions'],sparing_frames=s['sparing'],shadow=shadow,random_key_frames=s['frames']-before['frames'],
            fight_ms_max=s['fight_ms_max'])
    def capture(name):
        path=checks/(name+'.png');labelled=read()['label'];rpc.save_screenshot(str(path),res_scale=1);labelled=labelled or read()['label']
        with Image.open(path).convert('RGB') as img:
            if img.size!=(400,480):raise RuntimeError('Unexpected fighter screenshot dimensions')
            dark=[sum(1 for y in range(35,220) for x in range(lo,hi) if max(img.getpixel((x,y)))<65) for lo,hi in ((0,200),(200,400))]
        if min(dark)<100:raise RuntimeError(f'Two silhouettes missing: {dark}')
        label_pixels=0
        if name in ('round-label','fight-label'):
            with Image.open(path).convert('RGB') as img:
                label_pixels=sum(1 for y in range(90,150) for x in range(105,295)
                                 if (lambda p:p[0]>180 and p[1]>80 and p[2]<100)(img.getpixel((x,y))))
            if label_pixels<500:raise RuntimeError(f'Original label pixels missing: {name}/{label_pixels}')
        # The original HUD (not behind ROUND): cream digits of the timer, orange bars, the two portraits.
        hud={}
        if name in ('winner','opponent-fight-over'):        # the results: YOU WIN or YOU LOSE, pale words, blue numbers, coins; no HUD
            with Image.open(path).convert('RGB') as img:
                count=lambda box,test:sum(1 for y in range(box[1],box[3]) for x in range(box[0],box[2]) if test(*img.getpixel((x,y))))
                hud=dict(label=count((140,12,260,46),lambda r,g,b:r>170 and g>90),words=count((100,56,200,212),lambda r,g,b:min(r,g)>170 and b>110),
                    numbers=count((270,56,300,225),lambda r,g,b:b>150 and g>130 and r<150),coins=count((255,56,295,225),lambda r,g,b:r>170 and g>120 and b<120),
                    timer=count((184,4,216,10),lambda r,g,b:r-b>35))
            if hud['label']<200 or hud['words']<300 or hud['numbers']<60 or hud['coins']<150:raise RuntimeError(f'Results missing: {name} {hud}')
        elif name!='round-label' and name!='round-two':
            with Image.open(path).convert('RGB') as img:
                count=lambda box,test:sum(1 for y in range(box[1],box[3]) for x in range(box[0],box[2]) if test(*img.getpixel((x,y))))
                dim=bool(labelled)                 # every label but ROUND darkens the screen
                hud=dict(timer=count((184,4,216,26),lambda r,g,b:r-b>(8 if dim else 35)),
                    left_face=count((42,4,100,62),lambda r,g,b:g-r>(8 if dim else 25)),right_face=count((300,4,358,62),lambda r,g,b:b-r>(8 if dim else 25)))
            if hud['timer']<40 or min(hud['left_face'],hud['right_face'])<300:raise RuntimeError(f'Original HUD missing: {name} {hud}')
        screens[path.name]=dict(sha256=sha256(path.read_bytes()),silhouette_pixels=dark,original_label_pixels=label_pixels,hud_pixels=hud)
        return path
    def heard(s):
        got={k:s[k] for k in ('sound_backend','sound_played','sound_missing','music')}
        if not s['sounds'] or got['sound_backend']!=(1 if dsp else 2) or not got['sound_played'] or got['music']!=int(dsp):raise RuntimeError(f'Sound output: {got}')
        return dict(got,dsp_firmware='file of zeros, ignored by the emulated DSP' if dsp else 'absent')
    def narrow(timeout=5):
        rpc.write_memory(address+4*(len(FIELDS)-1),struct.pack('<I',1));return wait(lambda s:s['columns']==400,timeout)
    def wide_picture():
        """With 3D off the top screen has 800 columns. Azahar shows the first 400 of them only, so the picture is
        read from the memory of the console, and compared with the same paused frame in 400 columns."""
        def press():
            rpc.set_input(buttons=('START',));time.sleep(1.5);rpc.set_input();time.sleep(1.5)
        press();s=wait(lambda s:s['paused']==1,10);time.sleep(2);s=read()
        if s['columns']!=800:raise RuntimeError(f'No wide screen: {s["columns"]}')
        def buffer(s,columns):      # columns from the left, each from the bottom up, B G R; read page by page
            begin=s['top_buffer'];page=begin&~4095;raw=b'';size=240*columns*3
            while len(raw)<(begin&4095)+size:raw+=rpc.read_memory(page+len(raw),4096)
            return Image.frombytes('RGB',(240,columns),raw[begin&4095:][:size],'raw','BGR').transpose(Image.Transpose.ROTATE_90)
        picture=buffer(s,800);path=checks/'wide.png';picture.save(path)
        narrow(30);time.sleep(2);single=buffer(read(),400);other=checks/'narrow.png';single.save(other)
        half=picture.resize((400,240),Image.Resampling.BOX)
        difference=sum(abs(a-b) for p,q in zip(half.getdata(),single.getdata()) for a,b in zip(p,q))/(400*240*3)
        doubled=single.resize((800,240),Image.Resampling.NEAREST)
        finer=sum(1 for p,q in zip(picture.getdata(),doubled.getdata()) if max(abs(a-b) for a,b in zip(p,q))>24)
        if difference>6 or finer<4000:raise RuntimeError(f'The wide picture differs: {difference} {finer}')
        for p in (path,other):screens[p.name]=dict(sha256=sha256(p.read_bytes()))
        return dict(columns=800,mean_difference_from_400=round(difference,3),pixels_400_columns_lose=finer)
    def short_run():
        """Start, pictures, sound and pace. Everything else is checked by the full runs of the other depth."""
        narrow();brain(0);fighting();stance();capture('stances');pace=dict(standing=pacing())
        for stick,button in (((0,0),'A'),((0,0),'B'),((1,0),None),((0,-1),'B')):
            act(lambda s:not idle(name(s)),stick,*((button,) if button else ()));rpc.set_input();stance()
        capture('after-moves');brain(1);seen=set();a=read();t=time.monotonic();rng=random.Random(5)
        while time.monotonic()<t+15:
            hold((rng.randint(-1,1),rng.randint(-1,1)),*rng.sample('ABXY',rng.choice((0,1,1,2))));time.sleep(rng.uniform(.03,.35))
            s=read();seen|={name(s),name(s,'p1_move')}
        rpc.set_input();b=read();wall=time.monotonic()-t;capture('against-opponent')
        pace['opponent']=dict(wall_seconds=round(wall,3),loops_per_wall_second=(b['loops']-a['loops'])/wall,draw_ms_max=b['draw_ms_max'],fight_ms_max=b['fight_ms_max'])
        if pace['opponent']['loops_per_wall_second']<56 or len(seen)<8:raise RuntimeError(f'The short fight differs: {pace} {seen}')
        before=read();tap('SELECT');wait(lambda s:s['recreate_count']==before['recreate_count']+1);s=fighting();capture('restarted')
        return dict(status='pass',short=True,model=args.model,slider_percent=args.depth,two_original_models=True,
            binary_sha256=sha256((app/'sf2-fighter-preview.3dsx').read_bytes()),elf_sha256=sha256((app/'sf2-fighter-preview.elf').read_bytes()),
            verifier_sha256=sha256((ROOT/'tools/check-fighter-preview.py').read_bytes()),launch_mode=process.launch_mode,screenshots=screens,
            pace=pace,sound_output=heard(s),moves=sorted(str(m) for m in seen if m),repeated_presses=lost,peak_ordinary_heap_bytes=peak,
            limitations=['Short run: attacks, rounds, the whole fight and repeated recreation are checked at the other depth','Emulation, not real consoles'])
    try:
        process=EmulatorProcess(lab.AZAHAR/'Azahar.app',app/'sf2-fighter-preview.3dsx',environment,checks/'emulator.log',args.direct_executable)
        end=time.monotonic()+45
        while True:
            if process.poll() is not None:raise RuntimeError('Emulator exited before startup')
            try:
                initial=read()
                if initial['ready'] and initial['rendered_triangles']:break
            except (TimeoutError,RuntimeError):pass
            if time.monotonic()>end:raise RuntimeError('Fighter startup timed out')
            time.sleep(.15)
        started=True
        if (initial['fighter_count'],initial['node_count_sum'],initial['capsule_count_sum'],initial['triangle_count_sum'])!=(2,522,168,583):
            raise RuntimeError('Original model counts differ')
        if abs(initial['slider']-args.depth/100)>.05:raise RuntimeError('Stereo slider differs')
        # draw_arena_and_fighters resets telemetry counters for EACH eye.
        initial=wait(lambda s: (s['rendered_capsules'],s['rendered_triangles'])==(168,583))
        if (initial['start0'],initial['start1'])!=(868,1068):raise RuntimeError('The places of the arena differ')
        if args.wide:
            wait(lambda s:s['stage']==2,240);time.sleep(3)
            report=dict(status='pass',wide=True,model=args.model,binary_sha256=sha256((app/'sf2-fighter-preview.3dsx').read_bytes()),
                verifier_sha256=sha256((ROOT/'tools/check-fighter-preview.py').read_bytes()),**wide_picture(),screenshots=screens)
            (checks/'wide.json').write_text(json.dumps(report,indent=2)+'\n');print('PASS fighter (800 columns):',{k:report[k] for k in ('mean_difference_from_400','pixels_400_columns_lose')},flush=True);return
        if args.short:
            report=short_run();(checks/'report.json').write_text(json.dumps(report,indent=2)+'\n')
            print(f'PASS fighter (short) / {label}: {report["sound_output"]}; {len(report["moves"])} Moves; heap {peak}',flush=True);return
        narrow()
        # Without its brain the opponent stands still: the buttons are checked first.
        if initial['brain']!=1:raise RuntimeError('The opponent has no brain at the start')
        brain(0)
        # ROUND 1 over a hidden scene, two stances, FIGHT, then the controls.
        observations.append(initial);restart_before=initial['recreate_count'];tap('SELECT')
        opening=[wait(lambda s:s['recreate_count']==restart_before+1 and s['label']==ROUND)];capture('round-label')
        hold((1,0));opening.append(wait(lambda s:s['stage']==1));rpc.set_input();time.sleep(1);opening.append(read());capture('stances')
        opening.append(wait(lambda s:s['label']==FIGHT,8));capture('fight-label');opening.append(fighting())
        if [name(opening[2]),name(opening[2],'p1_move')]!=['FistsStartStance-Left','FistsStartStance-Right']:raise RuntimeError(f'Stances differ: {opening[2]}')
        if any(s['p0_health']!=1 or s['seconds']!=99 for s in opening[:4]):raise RuntimeError('The time runs before the fight')
        observations+=opening;stance();tap('START');wait(lambda s:s['paused']==1);time.sleep(.2)
        paused=read();capture('stance-paused')
        time.sleep(.2)
        still=lambda s:(s['frames'],s['pose_crc'],s['random_state'])
        if still(read())!=still(paused):raise RuntimeError('Pause advanced the fight')
        rpc.set_input(touch=(50,160));time.sleep(.15);hold((1,0),'A');time.sleep(.15);rpc.set_input();time.sleep(.1)
        if still(read())!=still(paused):raise RuntimeError('Input advanced the paused fight')
        for _ in range(4):tap('R')
        if read()['frames']!=paused['frames']+4:raise RuntimeError('Single step failed')
        tap('START');wait(lambda s:s['paused']==0)
        pace=dict(standing=pacing())

        # One press of the stick starts one movement of the original.
        moved={}
        for expected,stick in STEPS:
            restart();before=read()
            got=act(lambda s:name(s)==expected,stick);rpc.set_input();after=stance();moved[expected]=after['p0_x']-before['p0_x']
            observations.append(got)
        if not moved['StepForward']>20 or not moved['StepBack']<-20 or not moved['ForwardRoll']>60 or not moved['BackRoll']<-60:
            raise RuntimeError(f'Movement differs: {moved}')
        restart();rpc.set_input(buttons=('RIGHT',));wait(lambda s:name(s)=='StepForward');rpc.set_input();stance()

        # Stick and button together, then the pause with the attacking parts.
        chosen={}
        for label_,stick,button,allowed in ATTACKS:
            restart();s=act(lambda s:name(s) in allowed,stick,button);chosen[label_]=name(s);rpc.set_input()
            tap('START');wait(lambda s:s['paused']==1)
            if label_=='low-kick':tap('L')
            for _ in range(60):
                s=read()
                if s['active_attack_edges']:break
                tap('R')
            if not s['active_attack_edges'] or name(s)!=chosen[label_]:raise RuntimeError(f'{label_}: attacking parts not reached')
            observations.append(s);capture(label_)
            if label_=='low-kick':tap('L')
            tap('START');wait(lambda s:s['paused']==0)
        stance()

        # Near the enemy a strike lands. Both face each other for longer than one stance animation (3.65 s).
        restart();time.sleep(4.2);s=stance()
        if (s['p0_facing'],s['p1_facing'])!=(1,-1) or s['p0_x']>=s['p1_x'] or not 90<=s['seconds']<=96:raise RuntimeError(f'Facing or time differ: {s}')
        approach(95)
        before=read();s=act(lambda s:name(s) in ('LowKick','SuckerKick'),(0,-1),'B');rpc.set_input();landed=name(s)
        tap('START');wait(lambda s:s['paused']==1)
        for _ in range(60):
            s=read()
            if s['touches']>before['touches']:break
            tap('R')
        if s['touches']<=before['touches'] or s['last_touch']>>16 or not s['last_touch']&0xffff:raise RuntimeError(f'No touch: {before} {s}')
        # The standing enemy guards: a little health is lost and the block of that height follows.
        if s['hits']!=before['hits']+1 or s['guarded']!=before['guarded']+1 or s['p0_health']!=1 or not .9<s['p1_health']<1 or \
                abs(1-s['p1_health']-s['last_damage'])>1e-6:raise RuntimeError(f'Guarded hit differs: {before} {s}')
        observations.append(s);capture('touch')
        for _ in range(3):tap('R')
        s=read();guarded_by=name(s,'p1_move')
        if 'Block' not in guarded_by:raise RuntimeError(f'No guard follows: {guarded_by}')
        observations.append(s);capture('guarded');tap('START');wait(lambda s:s['paused']==0);stance('p1_move')

        # Both strike at each other, round after round, until the fight has a winner.
        restart();first=read();reactions=set();fell=False;turn=0;end=time.monotonic()+420;rounds=[];slow=first['slow_frames']
        def picture_of_fall():
            rpc.set_input();tap('START');s=wait(lambda s:s['paused']==1)
            if s['falling']:observations.append(s);capture('falling')
            tap('START');wait(lambda s:s['paused']==0);return bool(s['falling'])
        while True:
            s=read();reactions|={name(s),name(s,'p1_move')}
            if s['falling'] and not fell:fell=picture_of_fall()
            if s['stage']==3:
                rpc.set_input();finished=wait(lambda s:any(n and (n.startswith('Win') or n.startswith('FistsStartStance')) for n in (name(s),name(s,'p1_move'))),20)
                if finished['wins0']+finished['wins1']!=s['round']:raise RuntimeError(f'Wins differ: {finished}')
                rounds.append(dict(number=s['round'],health=[s['p0_health'],s['p1_health']],seconds=s['seconds'],
                    wins=[finished['wins0'],finished['wins1']],moves=[name(finished),name(finished,'p1_move')]))
                if len(rounds)==1:capture('round-end')
                s=wait(lambda s:s['over'] or s['round']==rounds[-1]['number']+1,25)
                if s['over']:break
                if (s['p0_health'],s['p1_health'],s['label'])!=(1,1,ROUND):raise RuntimeError(f'The next round differs: {s}')
                if len(rounds)==1:capture('round-two')
                fighting();continue
            if time.monotonic()>end:raise RuntimeError(f'Nobody won: {s} {rounds}')
            if s['stage']!=2:time.sleep(.1);continue
            me,other=('p0','p1') if s['controlled']==0 else ('p1','p0');apart=s[other+'_x']-s[me+'_x']
            if abs(apart)>95:
                hold((1 if apart>0 else -1,0));time.sleep(.12);rpc.set_input();time.sleep(.5);continue
            # A kick is open to the other's low kick or punch while it lasts.
            turn+=1;hold((0,0),'B');time.sleep(.1);rpc.set_input();tap('R')
            if turn%3:hold((0,-1));time.sleep(.06);hold((0,-1),'B')
            else:hold((0,0),'A')
            time.sleep(.1);rpc.set_input()
            for _ in range(10):
                s=read();reactions|={name(s),name(s,'p1_move')}
                if s['falling'] and not fell:fell=picture_of_fall()
                time.sleep(.06)
        rpc.set_input();lost_fight=read();observations.append(lost_fight)
        reactions={r for r in reactions if r and ('Hit' in r or 'Fall' in r or 'Block' in r or 'Physical' in r or 'Standup' in r)}
        if not fell or not {'PhysicalFall'}<=reactions or lost_fight['hits']-first['hits']<=lost_fight['guarded']-first['guarded']:
            raise RuntimeError(f'Reactions differ: {sorted(reactions)} {lost_fight}')
        if max(rounds[-1]['wins'])!=2 or lost_fight['over']!=1+(rounds[-1]['wins'][1]==2):raise RuntimeError(f'The winner differs: {rounds} {lost_fight}')
        results();capture('winner')
        if read()['controlled']:tap('R')
        # A button starts the next fight only 90 frames after the end of this one.
        before=wait(lambda s:s['frames']>lost_fight['frames']+110,20);tap('A')
        wait(lambda s:s['recreate_count']==before['recreate_count']+1 and not s['over'])

        # The other fighter moves forward to the left.
        restart();tap('R');wait(lambda s:s['controlled']==1);stance('p1_move');before=read()
        act(lambda s:name(s,'p1_move')=='StepForward',(-1,0));rpc.set_input();s=stance('p1_move')
        if not s['p1_x']<before['p1_x']-20:raise RuntimeError('The second fighter does not walk towards the first')

        # A flip over the enemy; the next step of each fighter turns it round.
        tap('R');restart();approach(150);act(lambda s:name(s)=='FrontFlip',(1,1));rpc.set_input();s=stance()
        if not s['p0_x']>s['p1_x']:raise RuntimeError(f'The flip does not pass the enemy: {s}')
        act(lambda s:name(s)=='StepForward' and s['p0_facing']==-1,(-1,0));rpc.set_input();stance()
        tap('R');act(lambda s:name(s,'p1_move')=='StepForward' and s['p1_facing']==1,(1,0));rpc.set_input();stance('p1_move')
        s=read();observations.append(s)
        if (s['p0_facing'],s['p1_facing'])!=(-1,1):raise RuntimeError(f'The fighters do not face each other: {s}')
        capture('changed-sides')
        s=act(lambda s:name(s,'p1_move') in ATTACKS[0][3],(0,-1),'B');rpc.set_input()
        chosen['second fighter']=name(s,'p1_move');observations.append(s);stance('p1_move');tap('R');wait(lambda s:s['controlled']==0)

        # Anything the buttons can do, for a while: no frame may be refused.
        rng=random.Random(3);before=read();played=set();soak_start=time.monotonic();end=soak_start+25
        while time.monotonic()<end:
            hold((rng.randint(-1,1),rng.randint(-1,1)),*rng.sample('ABXY',rng.choice((0,1,1,2))));time.sleep(rng.uniform(.03,.35))
            s=read();played|={name(s),name(s,'p1_move')}
            if s['over']:rpc.set_input();restart()
            if rng.random()<.04:tap('R')
        rpc.set_input();soak=read();observations.append(soak);soak_wall=time.monotonic()-soak_start
        pace['random_keys']=dict(wall_seconds=round(soak_wall,3),loops_per_wall_second=(soak['loops']-before['loops'])/soak_wall,
                                 frame_ms_max=soak['frame_ms_max'],draw_ms_max=soak['draw_ms_max'],fight_ms_max=soak['fight_ms_max'])
        if pace['random_keys']['loops_per_wall_second']<56:raise RuntimeError(f'Random keys slow the loop: {pace}')
        if len(played)<12 or soak['moves_started']<before['moves_started']+15:raise RuntimeError(f'Too few Moves: {sorted(map(str,played))}')
        output=heard(soak)
        capture('after-random-keys')
        if read()['controlled']:tap('R')
        thoughts=opponent();pace['opponent']=pacing()
        brain(0);restart()
        heaps=[];destroyed=[]
        for _ in range(6):
            before=read();tap('SELECT');s=wait(lambda s:s['recreate_count']==before['recreate_count']+1)
            if (s['sprite_creates']-s['sprite_releases'],s['sprite_retained_sum'])!=(2,2):raise RuntimeError('Sprite lifetime imbalance')
            heaps.append(s['heap_used']);destroyed.append(s['heap_after_destroy'])
        if max(heaps)-min(heaps)>2048 or max(destroyed)-min(destroyed)>2048:raise RuntimeError('Repeated recreate heap growth')
        if max(destroyed)>min(heaps)-900000:raise RuntimeError('The fight block was not released')
        stance();capture('recreated-both');observations.append(read())
        # Every battle of kBattles in turn and the first one again: their locations, opponents and music, no memory left behind.
        battles=[];first=read()
        for _ in range(first['battles']):
            before=read();rpc.set_input(touch=(60,225));time.sleep(.15);rpc.set_input()
            s=wait(lambda s:s['recreate_count']==before['recreate_count']+1 and s['ready'],20)
            if s['error'] or s['battle']!=(before['battle']+1)%s['battles'] or s['battles']<2:raise RuntimeError(f'The next battle differs: {s["battle"]} {s["error"]}')
            wait(lambda s:s['stage']==2 and not s['label'],30);time.sleep(.15);stance();capture(f'battle{s["battle"]}')
            s=read();battles.append(dict(battle=s['battle'],starts=[s['start0'],s['start1']],linear_free=s['linear_free'],heap_used=s['heap_used'],music=s['music']))
        if battles[-1]['linear_free']!=first['linear_free'] or [b['battle'] for b in battles]!=[*range(1,first['battles']),0] or not all(b['music'] for b in battles):
            raise RuntimeError(f'Changing battles differs: {battles} {first["linear_free"]}')
        report=dict(status='pass',model=args.model,slider_percent=args.depth,
            binary_sha256=sha256((app/'sf2-fighter-preview.3dsx').read_bytes()),
            elf_sha256=sha256((app/'sf2-fighter-preview.elf').read_bytes()),
            verifier_sha256=sha256((ROOT/'tools/check-fighter-preview.py').read_bytes()),
            launch_mode=process.launch_mode,observations=observations,screenshots=screens,
            two_original_models=True,pause_single_step_touch_ignored=True,chosen_attacks=chosen,movement=moved,
            strike_that_landed=landed,guarded_by=guarded_by,reactions=sorted(reactions),
            opening=[dict(stage=s['stage'],label=s['label'],moves=[name(s),name(s,'p1_move')],seconds=s['seconds']) for s in opening],
            rounds=rounds,labels_seen=[k for k in range(16) if soak['labels']>>k&1],slow_motion_frames=lost_fight['slow_frames']-slow,
            whole_fight=dict(hits=lost_fight['hits']-first['hits'],guarded=lost_fight['guarded']-first['guarded'],
                frames=lost_fight['frames']-first['frames'],health=[lost_fight['p0_health'],lost_fight['p1_health']]),touches=soak['touches'],facings=sorted(facings),
            opponent=thoughts,pace=pace,repeated_presses=lost,random_key_moves=sorted(map(str,played)),random_key_frames=soak['frames']-initial['frames'],
            moves_started=soak['moves_started'],sound_calls=soak['sounds'],sound_output=output,pack_bytes=initial['pack_bytes'],
            fight_block_bytes=initial['block_bytes'],
            original_attack_edges=True,animation_end_return_to_stance=True,recreate_cycles=6,
            recreated_heap_bytes=heaps,destroyed_heap_bytes=destroyed,battles=battles,peak_ordinary_heap_bytes=peak,
            limitations=['Rounds, damage, reactions, falls and the Tactic Beginner are ported',
                         'Sounds and music are checked by their calls and channels, not by ear; the host output is muted',
                         'Round labels, health bars, timer, round marks, portraits, names and hit messages use original pixels and places; so do the style bars and the results of the fight, without their touch button; sparks remain application drawings',
                         'Loop pacing (one fight update per loop, loops per second, draw CPU time) is measured in emulation; console frame times need the user console',
                         'Emulation, not real consoles; ordinary heap excludes linear/GPU/stack/SDK caches'])
        (checks/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(f'PASS fighter / {label}: {chosen}; {sorted(reactions)}; {len(played)} Moves from random keys; {len(lost)} repeated presses; opponent {thoughts["wins"]} {thoughts["decisions"]} decisions; heap {peak}',flush=True)
    finally:
        if process:
            try:rpc.set_input()
            except TimeoutError:pass
            process.terminate()
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)

if __name__=='__main__':main()
