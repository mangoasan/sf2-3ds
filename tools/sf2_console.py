"""One silent Azahar with a build of the game, driven through its RPC: buttons in, the telemetry of the menus and pictures out."""
import importlib.util
import json
import os
import shutil
import signal
import socket
import struct
import sys
import threading
import time
from pathlib import Path

from elftools.elf.elffile import ELFFile

import sf2_packed_files
from sf2_emulator import EmulatorProcess
from sf2_recovery import ROOT

spec = importlib.util.spec_from_file_location('labcheck', ROOT / 'tools/check-animation-lab.py')
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)
SCENES = ('none', 'logo', 'film', 'dojo', 'map', 'fight', 'shop', 'profile', 'versus', 'wheel', 'credits')
WINDOWS = ('', 'dialog', 'settings', 'pause', 'act', 'roll', 'set')
NUMBERS = ('magic version scene wanted window frame film_frame film_late battles chosen level fights quests_started quest_queue unknown dialogs '
           'save_state save_writes save_failures linear_free heap_used scene_changes tutorial failed').split()
MENU = struct.Struct('<24I4i4f56s56s64s8s64s2i2f6I24s24s2I3fI4I2f6I2I')
STICK = 0x9a


CONSOLE_HEAP = 31 << 20                   # bytes: half of the 64 MB of an application without its own image. Azahar gives a .3dsx 96 MB, so without this limit a fight that does not fit opens here all the same


class Console:
    """folder: with sf2-fighter-preview.elf and .3dsx. fresh: the card of the profile starts empty. test: what test.txt says.
    stereo: the pictures show both eyes of the top screen side by side. speed: percent of the pace of a console; more than 100 only for
    checks of the story, never for those of the pace."""
    def __init__(self, folder, name, model='old', depth=0, sound=False, fresh=True, test=None, save=None, stereo=False, speed=100):
        self.folder, self.checks = Path(folder).resolve(), ROOT / 'build/fighter-preview/checks' / name
        self.checks.mkdir(parents=True, exist_ok=True)
        if fresh or save:                                       # pictures of an earlier run prove nothing about this one
            for old in (*self.checks.glob('*.png'), self.checks / 'report.json'):
                old.unlink(missing_ok=True)
        profile = ROOT / 'build/fighter-preview' / f'emulator-{name}'
        config = profile / 'config/azahar-emu'
        config.mkdir(parents=True, exist_ok=True)
        text = (ROOT / '.tools/azahar-user/config/azahar-emu/qt-config.ini').read_text()
        for key, value in dict(enable_rpc_server='true', is_new_3ds=str(model == 'new').lower(), render_3d=str(int(stereo)), factor_3d=str(depth), layout_option='0', frame_limit=str(speed),
                               resolution_factor='1', confirmClose='false', check_for_update_on_start='false', volume='0').items():
            text = lab.set_option(text, key, value)
        (config / 'qt-config.ini').write_text(text)
        share = profile / 'share/azahar-emu'
        for part in ('sysdata', 'nand'):
            shutil.copytree(ROOT / '.tools/azahar-user/share/azahar-emu' / part, share / part, dirs_exist_ok=True)
        self.card = share / 'sdmc/3ds'
        (self.card / 'sf2').mkdir(parents=True, exist_ok=True)
        if fresh:
            for file in (self.card / 'sf2').glob('save.*'):
                file.unlink()
        if save:
            shutil.copyfile(save, self.card / 'sf2/save.sf2')
        firmware, request = self.card / 'dspfirm.cdc', self.card / 'sf2/test.txt'
        if sound:
            firmware.write_bytes(bytes(0xc000))
        else:
            firmware.unlink(missing_ok=True)
        if test:
            request.write_text(test)
        else:
            request.unlink(missing_ok=True)
        with (self.folder / 'sf2-fighter-preview.elf').open('rb') as f:
            symbols = {s.name: s['st_value'] for s in ELFFile(f).get_section_by_name('.symtab').iter_symbols()}
        self.menu, self.fighter, self.request = symbols['sf2_app_telemetry'], symbols['sf2_fighter_telemetry'], symbols.get('sf2_app_request')
        self.heap = (symbols['__ctru_heap'], symbols['fake_heap_end'])
        spec = importlib.util.spec_from_file_location('AzaharRPC', lab.AZAHAR / 'scripting/AzaharRPC.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.rpc = module.AzaharRPC(timeout=.5, retries=3)
        environment = dict(os.environ, XDG_DATA_HOME=str(profile / 'share'), XDG_CONFIG_HOME=str(profile / 'config'), XDG_CACHE_HOME=str(profile / 'cache'))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as port:      # another emulator would answer for this one
            try:
                port.bind(('127.0.0.1', 45987))
            except OSError:
                raise RuntimeError('another emulator holds the port 45987 of the RPC: lsof -nP -iUDP:45987') from None
        self.process = EmulatorProcess(lab.AZAHAR / 'Azahar.app', self.folder / 'sf2-fighter-preview.3dsx', environment, self.checks / 'emulator.log', True)
        self.pictures, self.costs, self.fighter_narrow, self.speed = [], {}, False, speed

    def __enter__(self):
        """A script that is ended from outside (kill) must not leave its emulator behind: SIGTERM then ends this block as an exception does."""
        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
        return self

    def __exit__(self, *_):
        self.process.terminate()
        try:
            self.process.wait(10)
        except Exception:
            self.process.kill()

    def read(self):
        raw = self.rpc.read_memory(self.menu, MENU.size)
        v = MENU.unpack(raw)
        s = dict(zip(NUMBERS, v), **dict(zip(('money', 'bonus', 'experience', 'shop_row', 'film_ms', 'frame_ms', 'slowest_ms', 'draw_ms'), v[24:32])),
                 **{k: t.split(b'\0')[0].decode('utf-8', 'replace') for k, t in zip(('focus', 'fight', 'dialog', 'language', 'last_unknown'), v[32:37])},
                 **dict(zip(('player_x', 'enemy_x', 'player_health', 'enemy_health', 'stage', 'over', 'touches', 'wins', 'losses', 'shop_state'), v[37:47])),
                 **dict(zip(('song', 'sound'), (t.split(b'\0')[0].decode() for t in v[47:49]))), **dict(zip(('song_place', 'sounds', 'song_level', 'cpu_ms', 'layers', 'pictures', 'cries_men', 'cries_women', 'starved', 'shakes', 'ring', 'charge', 'magics', 'bottoms', 'page', 'bombs', 'perks_mine', 'perks_theirs', 'video_free', 'outside'), v[49:])))
        s['scene'], s['window'] = SCENES[s['scene']], WINDOWS[s['window']]
        return s

    def wait(self, test, timeout=20, what=''):
        end, last = time.monotonic() + timeout, None
        while time.monotonic() < end:
            if self.process.poll() is not None:
                raise RuntimeError('the emulator is gone')
            try:
                last = self.read()
            except TimeoutError:
                time.sleep(.2)
                continue
            if last['magic'] == 0x41324653:
                if last['failed']:
                    self.picture('failed')
                    raise RuntimeError(f'the game stopped: {last}')
                self.confine()
                if test(last):
                    return last
            time.sleep(.05 if self.speed == 100 else .01)
        self.picture('timeout')
        raise RuntimeError(f'{what or "state"} did not come: {last}')

    def confine(self):
        """The ordinary memory ends where it does on a console: the end sbrk stops at is moved, once."""
        if not self.heap:
            return
        (heap, end), self.heap = self.heap, None
        start, = struct.unpack('<I', self.rpc.read_memory(heap, 4))
        now, = struct.unpack('<I', self.rpc.read_memory(end, 4))
        self.rpc.write_memory(end, struct.pack('<I', min(now, start + CONSOLE_HEAP)))

    def weaken(self):
        """The opponent keeps almost no health, the player all of his: for checks of the story."""
        self.rpc.write_memory(self.request, b'!\0\0\0')

    def charge(self, percent):
        """The charge of the magic of the player: 100 is a ready one."""
        self.rpc.write_memory(self.request, f'%{percent}'.encode().ljust(8, b'\0'))

    def win(self, timeout=90):
        """The fight that begins ends at once with a victory: its Reward, its quests and the way back to the map are those of the game."""
        begun = self.wait(lambda s: s['scene'] == 'fight' and not s['wanted'] and s['fight'], timeout, 'a fight')
        while True:
            self.rpc.write_memory(self.request, b'+\0\0\0')
            s = self.wait(lambda s: s['scene'] != 'fight' or s['wanted'] or s['window'] or not self.rpc.read_memory(self.request, 1)[0], timeout, 'the end of the fight')
            if s['scene'] != 'fight' or s['wanted'] or s['window']:
                return begun

    def ask_fight(self, name):
        """Any fight of stages.xml from the map, without the quests before it."""
        at = self.request
        raw = name.encode().ljust(56, b'\0')
        self.rpc.write_memory(at + 4, raw[4:])                  # the first letters last: they start it
        self.rpc.write_memory(at, raw[:4])

    def calm(self, scene=None, timeout=30):
        """The scene is there and no change is going on. The row of the opponents and VS pass by themselves: without a name they are no scene."""
        if scene == 'dojo':                                     # the film comes at every start of the game, before the dojo
            def there(s):
                if s['scene'] == 'film' and not s['wanted']:
                    self.press('A')
                return not s['wanted'] and s['scene'] == 'dojo'
            return self.wait(there, timeout, 'the dojo')
        return self.wait(lambda s: not s['wanted'] and (s['scene'] != 'versus' if scene is None else s['scene'] == scene), timeout, f'scene {scene}')

    def hold(self, *buttons, stick=(0, 0)):
        self.rpc.set_input(buttons=buttons, circle_pad=tuple(int(STICK * (1 if not all(stick) else .7)) * k for k in stick))

    def seen(self, frames=3, limit=3.0):
        """Waits until the game has gone through so many frames: on a busy Mac a press by the clock can fall between two of them."""
        begin, end = None, time.monotonic() + limit
        while time.monotonic() < end:
            try:
                now = self.read()['frame']
            except (TimeoutError, IndexError):
                now = None
            if now is not None:
                begin = now if begin is None or now < begin else begin
                if now - begin >= frames:
                    return True
            time.sleep(.01)
        return False

    def rest(self, seconds):
        """Seconds of the game: on a faster emulator its frames are counted, the clock of the Mac says nothing there."""
        if self.speed == 100:
            time.sleep(seconds)
        else:
            self.seen(max(1, round(seconds * 60)), seconds * 2 + 1)

    def pass_film(self):
        """The film comes at every start: any button ends it."""
        if self.wait(lambda s: s['scene'] not in ('none', 'logo') and not s['wanted'], 60, 'the first screen')['scene'] == 'film':
            self.rest(.3)
            self.press('A')

    def press(self, *buttons, stick=(0, 0), seconds=.08, after=.14):
        self.hold(*buttons, stick=stick)
        self.rest(seconds)
        self.seen()
        self.rpc.set_input()
        self.rest(after)

    def touch(self, x, y):
        self.rpc.set_input(touch=(x, y))
        self.rest(.08)
        self.seen()
        self.rpc.set_input()
        self.rest(.14)

    def picture(self, name):
        if not self.fighter_narrow:                             # Azahar shows 800 columns as 400: ask for 400, also with 3D off
            self.rpc.write_memory(self.fighter + 344, struct.pack('<I', 1))
            self.fighter_narrow = True
            self.rest(.6)
        path = self.checks / f'{name}.png'
        self.rpc.save_screenshot(str(path), res_scale=1)
        self.pictures.append(path.name)
        s = self.read()
        self.costs[path.name] = f'({s["layers"]:.1f} layers, draw {s["draw_ms"]:.1f} ms, cpu {s["cpu_ms"]:.1f} ms)'
        return path

    def dialogs(self, most=40, picture=None, middle=()):
        """Answers every window with A until the game is calm. Returns their first lines. middle: first lines of the windows whose middle
        button is the right answer; the one that is chosen at first stands on the right."""
        seen = []
        for n in range(most):
            s = self.calm()
            self.rest(.25)
            s = self.calm()
            if s['window'] == 'act':
                self.wait(lambda s: s['window'] != 'act', 20, 'the end of the act')
                continue
            if s['window'] != 'dialog':
                return seen
            if not seen or seen[-1] != s['dialog']:
                seen.append(s['dialog'])
                if picture:
                    self.picture(f'{picture}-{len(seen)}')
            if any(s['dialog'] and line.startswith(s['dialog'].rstrip('\ufffd')) for line in middle):
                self.press('LEFT')
            self.press('A')
        raise RuntimeError('the dialogs do not end')

    def fight(self, timeout=420, picture=None, easy=False):
        """Plays with the buttons until the fight has a winner and its results are closed. True: the player won."""
        end, turn, taken = time.monotonic() + timeout, 0, False
        while True:
            s = self.read()
            if s['failed']:
                self.picture('failed')
                raise RuntimeError(f'the game stopped: {s}')
            if s['over'] or s['scene'] != 'fight':
                break
            if time.monotonic() > end:
                raise RuntimeError(f'nobody won: {s}')
            if s['stage'] != 2:
                self.rpc.set_input()
                self.rest(.1)
                continue
            if easy:                                            # every time: a combination can take everything between two looks
                self.weaken()
            apart = s['enemy_x'] - s['player_x']
            if abs(apart) > 110:
                self.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.12)
                continue
            turn += 1
            if turn % 3 == 1:
                self.hold(stick=(0, -1))
                self.rest(.06)
                self.hold('B', stick=(0, -1))
            else:
                self.hold('A' if turn % 3 == 0 else 'B')
            self.rest(.1)
            self.rpc.set_input()
            if picture and not taken and turn == 4:
                self.picture(picture)
                taken = True
            self.rest(.2)
        won = s['over'] == 1
        self.rpc.set_input()
        self.rest(1.5)
        for _ in range(30):
            if self.read()['scene'] != 'fight' or self.read()['wanted']:
                return won
            self.press('A', after=.5)
        raise RuntimeError('the results do not close')

    def save(self, name, data):
        (self.checks / name).write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + '\n')


def make_save(folder, path, *words, base=None):
    """A save at some place of the story (engine/tests/make_save.c). folder: the prepared files of the build. base: a save to change."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory(prefix='sf2-save-') as d:
        subprocess.run(['clang', '-std=c11', '-O1', '-Wall', '-Wextra', '-Werror', '-I', ROOT / 'engine/include', ROOT / 'engine/tests/make_save.c',
                        ROOT / 'engine/src/account.c', ROOT / 'engine/src/data_tree.c', '-o', Path(d) / 'make'], check=True)
        path_user = Path(folder) / 'romfs/game/user.sf2'
        if path_user.exists():
            user = path_user.read_bytes()
            (Path(d) / 'user.sf2').write_bytes(sf2_packed_files.unpack(user) if user[:4] == b'SF2Z' else user)
        else:
            import sf2_data_files as D, sf2_game_files as G
            D.write_tree(Path(d) / 'user.sf2', D.load_xml(G.TABLES / 'usersDefault.xml'))
        subprocess.run([Path(d) / 'make', base or Path(d) / 'user.sf2', path, *words], check=True)
    return Path(path)
