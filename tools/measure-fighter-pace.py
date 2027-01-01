#!/usr/bin/env python3
"""Measure the loop pacing of a fighter build in Azahar, one profile at a time.

The application writes its own loop measurements into its RPC telemetry
(period from one loop start to the next, wait in C3D_FrameBegin, CPU time of
drawing the top and bottom screens, command buffer use, loops per second).
This tool starts a fight, presses nothing, and samples them together with the
round timer against the wall clock. Emulated times are not console times."""
import argparse
import importlib.util
import json
import os
import shutil
import statistics
import subprocess
import time
from pathlib import Path
from elftools.elf.elffile import ELFFile
from sf2_recovery import ROOT, sha256
from sf2_emulator import EmulatorProcess

spec = importlib.util.spec_from_file_location('fighter_check', ROOT/'tools/check-fighter-preview.py')
check = importlib.util.module_from_spec(spec); spec.loader.exec_module(check)
lab = check.lab
KEYS = ('frame_ms', 'wait_ms', 'draw_ms', 'top_ms', 'bottom_ms', 'cpu_ms', 'fight_ms', 'gpu_ms', 'cmdbuf_usage', 'loops_per_second')


def measure(app, model, depth, seconds, out, battle=0):
    profile = out/'emulator'; cfgdir = profile/'config/azahar-emu'; cfgdir.mkdir(parents=True, exist_ok=True)
    cfg = (ROOT/'.tools/azahar-user/config/azahar-emu/qt-config.ini').read_text()
    for key, val in dict(enable_rpc_server='true', is_new_3ds=str(model == 'new').lower(), render_3d='0', factor_3d=str(depth),
                         layout_option='0', resolution_factor='1', confirmClose='false', check_for_update_on_start='false', volume='0').items():
        cfg = lab.set_option(cfg, key, val)
    (cfgdir/'qt-config.ini').write_text(cfg)
    for name in ('sysdata', 'nand'):
        shutil.copytree(ROOT/'.tools/azahar-user/share/azahar-emu'/name, profile/'share/azahar-emu'/name, dirs_exist_ok=True)
    with (app/'sf2-fighter-preview.elf').open('rb') as f:
        elf = ELFFile(f)
        address = next(s['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols() if s.name == 'sf2_fighter_telemetry')
    spec = importlib.util.spec_from_file_location('AzaharRPC', lab.AZAHAR/'scripting/AzaharRPC.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    rpc = module.AzaharRPC(timeout=.5, retries=0)
    environment = dict(os.environ, XDG_DATA_HOME=str(profile/'share'), XDG_CONFIG_HOME=str(profile/'config'),
                       XDG_CACHE_HOME=str(profile/'cache'))

    def read():
        raw = rpc.read_memory(address, check.PACKET.size)
        s = dict(zip(check.FIELDS, check.PACKET.unpack(raw)))
        if s['magic'] != 0x46324653 or s['version'] != 12: raise RuntimeError('Unexpected telemetry')
        if s['error']: raise RuntimeError(f"Fighter error {s['error']}")
        return s
    process = EmulatorProcess(lab.AZAHAR/'Azahar.app', app/'sf2-fighter-preview.3dsx', environment, out/'emulator.log', True)
    rows = []
    try:
        end = time.monotonic()+60
        while True:
            if process.poll() is not None: raise RuntimeError('Emulator exited before startup')
            try:
                s = read()
                if s['ready'] and s['stage'] == 2: break
                last = {k: s[k] for k in ('ready', 'stage', 'loops', 'battle')}
            except (TimeoutError, RuntimeError) as e: last = e
            if time.monotonic() > end: raise RuntimeError(f'No fight: {last!r}')
            time.sleep(.2)
        for _ in range(battle):         # the button of the next battle on the bottom screen, as check-fighter-preview.py presses it
            count = s['recreate_count']; rpc.set_input(touch=(60, 225)); time.sleep(.15); rpc.set_input()
            end = time.monotonic()+60
            while not (s['recreate_count'] == count+1 and s['ready'] and s['stage'] == 2):
                if time.monotonic() > end: raise RuntimeError('No next battle')
                time.sleep(.1)
                try: s = read()
                except TimeoutError: pass
        if s['battle'] != battle: raise RuntimeError(f"Battle {s['battle']}, not {battle}")
        first = s; started = time.monotonic()
        while time.monotonic()-started < seconds:
            try: s = read()
            except TimeoutError: continue
            rows.append({k: s[k] for k in KEYS})
            time.sleep(.25)
        wall = time.monotonic()-started; last = s
        rpc.save_screenshot(str(out/'screen.png'), res_scale=1)
    finally:
        try: rpc.set_input()
        except TimeoutError: pass
        process.terminate()
        try: process.wait(timeout=5)
        except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=5)
    return dict(model=model, slider_percent=depth, wall_seconds=round(wall, 3), samples=len(rows),
                loops=last['loops']-first['loops'], fight_updates=last['frames']-first['frames'],
                loops_per_wall_second=(last['loops']-first['loops'])/wall,
                timer=[first['seconds'], last['seconds']], timer_seconds_per_wall_second=(first['seconds']-last['seconds'])/wall,
                slow_loops=last['slow_loops']-first['slow_loops'] if last['slow_loops'] >= first['slow_loops'] else last['slow_loops'],
                median={k: statistics.median(r[k] for r in rows) for k in KEYS},
                frame_ms_max=last['frame_ms_max'], draw_ms_max=last['draw_ms_max'], fight_ms_max=last['fight_ms_max'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, default=ROOT/'build/fighter-preview', help='directory with sf2-fighter-preview.{3dsx,elf}')
    parser.add_argument('--label', required=True)
    parser.add_argument('--seconds', type=float, default=20)
    parser.add_argument('--battle', type=int, default=0, help='number in kBattles')
    parser.add_argument('--model', choices=('old', 'new'), action='append')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.app = args.app.resolve()           # the emulator starts in a folder of its own
    runs = []
    for model in args.model or ('old', 'new'):
        for depth in (0, 100):        # one emulator at a time
            out = ROOT/'build/fighter-preview/pace'/f'{args.label}-{model}{depth}'
            if out.exists(): shutil.rmtree(out)
            out.mkdir(parents=True)
            runs.append(measure(args.app, model, depth, args.seconds, out, args.battle))
            r = runs[-1]
            print(f"{args.label} {model} {depth}%: {r['loops_per_wall_second']:.1f} loops/s, timer {r['timer']}, "
                  f"draw {r['median']['draw_ms']:.2f} ms, top {r['median']['top_ms']:.2f}, frame max {r['frame_ms_max']:.1f}, slow {r['slow_loops']}, command buffer {r['median']['cmdbuf_usage']:.3f}", flush=True)
    result = dict(label=args.label, battle=args.battle, binary_sha256=sha256((args.app/'sf2-fighter-preview.3dsx').read_bytes()),
                  elf_sha256=sha256((args.app/'sf2-fighter-preview.elf').read_bytes()),
                  tool_sha256=sha256(Path(__file__).read_bytes()), emulator='Azahar 2127.1, --direct-executable, sequential',
                  runs=runs, limitation='Emulated ARM11 time and an emulated GPU; not a console measurement')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2)+'\n')


if __name__ == '__main__':
    main()
