#!/usr/bin/env python3
"""A walk through the game in a silent emulator: intro, lessons, map, shop, profile, settings, the save, with pictures to look at.

The player is new; the lessons are passed with the buttons, a fight only where its files are in the build. Emulator, not a console."""
import argparse
import time

from sf2_console import Console
from sf2_recovery import ROOT, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', default=ROOT / 'build/fighter-preview')
    parser.add_argument('--model', choices=('old', 'new'), default='old')
    parser.add_argument('--depth', type=int, choices=(0, 100), default=0)
    parser.add_argument('--sound', action='store_true', help='with the DSP: music and the sound of the film (the Mac stays silent)')
    args = parser.parse_args()
    name = f'game-{args.model}-depth{args.depth}'
    notes = {}
    with Console(args.app, name, args.model, args.depth, args.sound) as c:
        c.wait(lambda s: s['scene'] == 'logo' and not s['wanted'], 40, 'the logo')
        c.picture('01-logo')
        c.calm('film', 30)
        begin = c.read()['film_frame']
        start = time.monotonic()
        c.wait(lambda s: s['film_frame'] > begin + 150, 20, 'the film')
        s = c.read()
        notes['film_frames_per_second'] = (s['film_frame'] - begin) / (time.monotonic() - start)
        notes['film'] = {k: s[k] for k in ('film_late', 'film_ms', 'linear_free', 'heap_used')}
        if not 23 < notes['film_frames_per_second'] < 27 or s['film_late']:
            raise RuntimeError(f'the pace of the film: {notes}')
        c.picture('02-film')
        c.press('A')
        c.calm('dojo', 60)
        c.wait(lambda s: s['window'] == 'dialog', 15, 'the sensei')
        c.picture('03-dojo-dialog')
        c.dialogs()
        c.picture('04-dojo-lesson')
        c.hold(stick=(1, 0))
        c.wait(lambda s: s['tutorial'] == 2, 15, 'the lesson of moving')
        c.rpc.set_input()
        c.picture('05-dojo-punch')
        notes['dojo'] = {k: c.read()[k] for k in ('linear_free', 'heap_used', 'draw_ms', 'frame_ms')}
        c.press('START', after=.5)
        c.picture('06-roll')
        c.press('B', after=.5)
        memory = []
        for turn in range(2):                                   # round the screens twice: the memory comes back
            for item, scene in ((1, 'map'), (2, 'shop'), (3, 'profile'), (0, 'dojo')):
                c.touch(32 + 64 * item, 120)
                c.calm(scene, 60)
                time.sleep(.4)
                if not turn:
                    c.picture(f'{7 + item:02d}-{scene}')
            s = c.read()
            memory.append((s['linear_free'], s['heap_used']))
        notes['memory'] = memory
        if memory[0][0] != memory[1][0] or abs(memory[0][1] - memory[1][1]) > 64:
            raise RuntimeError(f'memory is lost between the screens: {memory}')
        c.touch(32 + 64 * 4, 120)
        c.wait(lambda s: s['window'] == 'settings', 10, 'the settings')
        c.picture('12-settings')
        c.press('DOWN')
        c.press('DOWN')
        c.press('A', after=.6)
        notes['language'] = c.read()['language']
        c.picture('13-settings-language')
        c.press('B', after=.8)
        s = c.read()
        if not s['save_writes'] or s['save_failures']:
            raise RuntimeError(f'nothing was saved: {s}')
        before = s
    with Console(args.app, name, args.model, args.depth, args.sound, fresh=False) as c:
        s = c.calm('dojo', 60)                                  # the film is shown once
        notes['again'] = {k: s[k] for k in ('save_state', 'language', 'level', 'money', 'bonus', 'tutorial')}
        if s['save_state'] != 1 or s['language'] != before['language'] or s['bonus'] != before['bonus']:
            raise RuntimeError(f'the save was not read: {s}')
        c.picture('14-again')
        c.save('report.json', dict(status='PASS', app_sha256=sha256((c.folder / 'sf2-fighter-preview.3dsx').read_bytes()), model=args.model, depth=args.depth,
                                   sound=args.sound, notes=notes, pictures=sorted(c.checks.glob('*.png'))))
    print(notes)


if __name__ == '__main__':
    main()
