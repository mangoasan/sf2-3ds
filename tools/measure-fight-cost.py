#!/usr/bin/env python3
"""What the calculation of a fight costs on an ARM11: the fight of the application without a picture and a sound (fight_cost/bench.cpp, the objects of
the ARM11 build) on an emulated MPCore (fight_cost/runner.c: instructions, misses of both caches, waiting for results). It is a model that ranks
functions and compares two builds, no console: there a frame took 1.12 times as long.

measure-fight-cost.py APP SAVE FIGHT [--frames N] [--seed N] [--keep N] [--after N] [--digests]
APP: a folder built by tools/build-fighter-preview or its copy (source, engine, obj, romfs with packed or plain files); SAVE: a save.sf2 whose player
has things of the level of FIGHT, for example ZONE_6|BOSS_SAMURAI|6. --digests: only the digests of the frames, to show that nothing has changed."""
import argparse
import subprocess
import sys
from pathlib import Path

import unicorn

from sf2_recovery import ROOT, temp_path

IMAGE = 'devkitpro/devkitarm@sha256:116afba8df8453961de2936ffab20dd441edf4d682856c1ec8b0e53d7ed0bbf5'
LINK = r'''P=/opt/devkitpro; G=$P/devkitARM/bin/arm-none-eabi-g++; A="-march=armv6k -mtune=mpcore -marm -mfpu=vfp -mfloat-abi=hard -mtp=soft -mno-unaligned-access"
$G $A -O2 -g -std=gnu++20 -ffp-contract=off -fno-fast-math -fno-exceptions -fno-rtti -D__3DS__ -Iengine/include -Isource -Iobj -I$P/libctru/include -I$P/portlibs/3ds/include -c bench.cpp -o bench.o &&
$G $A -specs=3dsx-armv6k.specs -Wl,--allow-multiple-definition,-u,sf2_bench_start bench.o $(ls obj/*.o | grep -v obj/main.o) -L$P/libctru/lib -L$P/portlibs/3ds/lib -lmad -llzma -lz -lcitro2d -lcitro3d -lctru -lm -o bench.elf'''


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('app', type=Path)
    parser.add_argument('save', type=Path)
    parser.add_argument('fight')
    for name, value in (('frames', 420), ('seed', 1), ('keep', 3), ('every', 300), ('after', 600)):
        parser.add_argument('--' + name, type=int, default=value)
    parser.add_argument('--digests', action='store_true')
    args = parser.parse_args()
    app = args.app.resolve()
    (app / 'bench.cpp').write_bytes((ROOT / 'tools/fight_cost/bench.cpp').read_bytes())
    subprocess.run(['docker', 'run', '--rm', '--network', 'none', '-v', f'{app}:/work', '-w', '/work', IMAGE, 'sh', '-c', LINK], check=True)
    home, runner = Path(unicorn.__file__).parent, temp_path('sf2-fight-cost-runner')
    library = next(p for p in home.rglob('libunicorn*.dylib')) if sys.platform == 'darwin' else next(home.rglob('libunicorn.so*'))
    subprocess.run(['cc', '-O2', '-I', str(home / 'include'), str(ROOT / 'tools/fight_cost/runner.c'), str(library), f'-Wl,-rpath,{library.parent}', '-o', str(runner)], check=True)
    out = app / 'fight-cost.txt'
    done = subprocess.run([str(runner), str(app / 'bench.elf'), str(app / 'romfs'), str(args.save), args.fight, str(args.frames), str(args.seed), str(args.keep), str(args.every),
                           '0' if args.digests else '1', str(out), str(args.after)])
    print(out if not args.digests else '')
    return done.returncode


if __name__ == '__main__':
    raise SystemExit(main())
