#!/usr/bin/env python3
"""One quick look at what was changed: opens the screens, takes pictures, compares them with the last accepted ones and says PASS or what broke.

quick-check.py [--app FOLDER] [VIEW...]        without VIEW: those the changed files of Git belong to
quick-check.py --list | --all | --accept       --accept: the pictures of this run become the ones to compare with
Every view starts from a ready save, in one emulator at 400 %, so a picture costs some seconds. A silent Azahar, not a console; the pictures
must be looked at: a number does not prove a picture. The pace is not measured here."""
import argparse
import json
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from sf2_console import Console, make_save
from sf2_recovery import ROOT

# The best things of level 8 with their upgrades: a bare fighter dies of one strike.
GEAR = ('item=WEAPON_KNIVES:100', 'item=WEAPON_MACHETE:800', 'wear=Weapon:WEAPON_MACHETE', 'item=ARMOR_CHAIN_ROBE:800', 'wear=Armor:ARMOR_CHAIN_ROBE', 'item=HELM_BLOOD:800', 'wear=Helm:HELM_BLOOD')
OPEN = ('language=rus', 'film=1', 'tutorial=END', 'level=8', 'exp=100', 'money=5000', 'win=ZONE_1|BOSS_LYNX|1', 'battle=ZONE_1|Tournament', 'battle=ZONE_1|Survival', 'battle=ZONE_1|Duel',
        'focus=ZONE_1|Tournament|', 'set=Title_Assistant:characterMay', 'set=Avatar_Assistant_1:character_may_1', 'set=StrangerTriggerLevel:99', 'set=ShowUpgrades:1', 'perk=PERK_DOUBLE_SWEEP', *GEAR)
NEW = ('language=rus', 'film=1', 'tutorial=MOVE', 'level=1')
VIEWS = {}


def view(save=OPEN, files=(), test=None, live=False):
    """live: a fighter moves in it, only a black or a torn picture is found by itself."""
    def keep(f):
        VIEWS[f.__name__] = dict(run=f, save=save, files=files, live=live)
        return f
    return keep


def go(c, item, scene):
    c.touch(32 + 64 * item, 120)
    c.dialogs()
    s = c.calm(scene, 60)
    c.rest(.6)
    return s


@view(files=('map_screen', 'windows', 'ui'))
def map(c):
    go(c, 1, 'map'); c.picture('map')
    c.press('UP', after=.6); c.press('LEFT', after=.6); c.picture('map-other')


@view(files=('shop_screen', 'windows', 'ui', 'fight_screen'), live=True)
def shop(c):
    go(c, 2, 'shop'); c.picture('shop-weapon')
    c.press('DOWN', after=.7); c.picture('shop-weapon-next')
    for name in ('armor', 'helm', 'ranged', 'magic'):
        c.press('R', after=.8); c.picture(f'shop-{name}')
    c.press('R', after=.8); c.press('LEFT', after=.8); c.picture('shop-drawer'); c.press('LEFT', after=1.2); c.picture('shop-properties')
    c.press('UP', after=1); c.picture('shop-properties-other')


@view(save=OPEN + ('count=PerfectRound:1', 'feat=achievement_name_perfect_1:0'), files=('shop_screen', 'windows', 'ui', 'achievements'), live=True)
def profile(c):
    go(c, 3, 'profile'); c.picture('profile-perks')
    c.press('R', after=.8); c.picture('profile-moves')
    c.press('R', after=1.2); c.picture('profile-feats')
    rubies = c.read()['bonus']
    c.press('A', after=1); c.picture('profile-feats-taken')
    if c.read()['bonus'] <= rubies: raise RuntimeError('the reward of an achievement did not come')


@view(files=('windows', 'ui', 'app'))
def windows(c):
    go(c, 1, 'map')
    c.press('START', after=.6); c.picture('roll'); c.press('B', after=.6)
    c.touch(32 + 64 * 4, 120); c.rest(.6); c.picture('settings'); c.press('B', after=.6)
    go(c, 2, 'shop'); c.press('DOWN', after=.5); c.press('UP', after=.5); c.press('DOWN', after=.5); c.press('DOWN', after=.5); c.press('A', after=.7); c.picture('window-buy'); c.press('B', after=.4)


@view(save=tuple(w for w in OPEN if not w.startswith(('level', 'exp'))) + ('level=2', 'exp=185'), files=('ui', 'windows', 'app', 'game'))
def level(c):
    """The Sensei tells of a new level after a victory."""
    go(c, 1, 'map'); c.press('A'); c.rest(.5)
    while c.calm()['scene'] != 'fight': c.dialogs(); c.rest(.3)
    c.win(); c.wait(lambda s: s['window'] == 'dialog', 40); c.dialogs(picture='level-up')


@view(files=('versus_screen', 'game', 'music_output', 'sound_output', 'fight_screen'), live=True)
def start(c):
    """The way into a fight: what is on the screen and what is heard, by the frames of the game."""
    go(c, 1, 'map')
    c.ask_fight('ZONE_1|BOSS_LYNX|1')
    rows, seen, end, shown = [], None, time.monotonic() + 60, set()
    while time.monotonic() < end:
        s = c.read()
        now = s['scene'], s['wanted'], s['song'], round(s['song_level'], 1), s['sound'], s['sounds'], s['stage']
        if now != seen:
            rows.append((s['frame'], *now, s['song_place'])); seen = now
        if s['scene'] == 'map' and s['wanted'] and s['song_level'] < .8 and 'between' not in shown:
            c.rpc.save_screenshot(str(c.checks / 'start-between.png'), res_scale=1); c.pictures.append('start-between.png'); shown.add('between')
        if s['scene'] == 'fight' and 'round' not in shown and not s['wanted']: c.rest(.2); c.picture('start-round'); shown.add('round')
        if s['scene'] == 'versus' and 'row' not in shown and not s['wanted']: c.rest(1.2); c.picture('start-row'); shown.add('row')
        if s['scene'] == 'versus' and s['song_place'] > 44100 * 6 and 'vs' not in shown: c.picture('start-vs'); shown.add('vs')
        if s['scene'] == 'fight' and s['stage'] == 2: break
    c.picture('start-fight')
    for r in rows: print('   ', r)
    c.save('start.json', rows)


@view(files=('fight_view', 'fight_scene', 'fight_screen', 'hud_', 'hit_sparks', 'engine/src/fight'), live=True)
def fight(c):
    go(c, 1, 'map'); c.ask_fight('ZONE_1|Tournament|7'); c.calm('fight', 60); c.wait(lambda s: s['stage'] == 2, 60)
    touches = c.read()['touches']
    for n in range(24):
        s = c.read(); apart = s['enemy_x'] - s['player_x']
        if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.05)
        else: c.press('A' if n % 2 else 'B', after=.15)
        if n == 14: c.picture('fight')
    s = c.read()
    if s['touches'] == touches: raise RuntimeError('no strike has landed')
    c.press('START', after=.6); c.picture('pause'); c.press('B', after=.4)
    c.win(); c.calm('map', 60)


@view(save=('language=eng', 'film=1', 'tutorial=END', 'level=1', 'exp=10', 'money=50', 'item=WEAPON_KNIVES:100', 'wear=Weapon:WEAPON_KNIVES', 'battle=ZONE_1|Tournament', 'focus=ZONE_1|BOSS_LYNX|'),
      files=('windows', 'ui', 'versus_screen'), live=True)
def english(c):
    """The same moments as on the recording of the original: the words of Lynx, the row, VS."""
    go(c, 1, 'map'); c.press('A', after=.8); c.picture('eng-lynx')
    for _ in range(6):
        if c.read()['scene'] != 'map' or c.read()['wanted']: break
        c.press('A', after=.5)
    c.wait(lambda s: s['scene'] == 'versus' and s['song_place'] > 44100 * 7, 40); c.picture('eng-vs')
    c.wait(lambda s: s['stage'] == 2, 60); s = c.read(); c.picture('eng-fight')
    if s['starved']: raise RuntimeError(f'the music had to wait {s["starved"]} times')


@view(files=('sound_output', 'fight_view', 'sf2_game_files'), live=True)
def voices(c):
    """A woman cries as a woman and a man as a man; the player is a man."""
    go(c, 1, 'map')
    for name, woman in (('ZONE_1|BOSS_LYNX|3', True), ('ZONE_1|Tournament|2', None), ('ZONE_1|BOSS_LYNX|1', False), ('ZONE_1|BOSS_LYNX|2', False)):
        c.ask_fight(name); c.calm('fight', 60); c.wait(lambda s: s['stage'] == 2, 60)
        before = c.read()
        for n in range(40):
            s = c.read(); apart = s['enemy_x'] - s['player_x']
            if s['over']: break
            if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.05)
            else: c.press('A' if n % 2 else 'B', after=.15)
        s = c.read(); c.picture('voice-' + name.replace('|', '_'))
        men, women = (s[k] - before[k] for k in ('cries_men', 'cries_women'))
        print(f'    {name}: cries of men {men}, of women {women}')
        if woman is not None and (women > 0) != woman: raise RuntimeError(f'{name}: {women} cries of women')
        c.win(); c.calm('map', 60)


@view(files=('hud_results', 'fight_view', 'achievement'), live=True)
def results(c):
    """The end of a fight with its prize, the dojo, an act."""
    c.picture('dojo'); go(c, 1, 'map'); c.ask_fight('ZONE_1|Tournament|2'); c.calm('fight', 60); c.wait(lambda s: s['stage'] == 2, 60)
    end = time.monotonic() + 60
    while not c.read()['over'] and time.monotonic() < end:
        c.weaken(); s = c.read(); apart = s['enemy_x'] - s['player_x']
        if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.05)
        else: c.press('A', after=.1)
    c.rest(.4); c.picture('end-strip'); c.rest(4); c.picture('end-results'); c.rest(3); c.picture('end-results-2')
    for _ in range(8):
        if c.read()['scene'] != 'fight': break
        c.press('A', after=.6)
    c.calm('map', 60)


@view(save=NEW, files=('game', 'windows'), live=True)
def lesson(c):
    c.wait(lambda s: s['window'] == 'dialog', 30); c.rest(.5); c.picture('lesson-window'); c.dialogs(); c.rest(.8); c.picture('lesson-line')


@view(save=None, files=('film_player', 'game'), live=True)
def film(c):
    c.wait(lambda s: s['scene'] == 'logo', 30); c.picture('logo'); c.calm('film', 30); c.wait(lambda s: s['film_frame'] > 60, 30); c.picture('film')
    c.press('X', after=.5); c.calm('dojo', 60)


@view(save=(*OPEN, 'win=ZONE_1|BOSS_LYNX|6', 'item=WEAPON_STAFF:100', 'item=RANGED_SHURIKENS:100', 'wear=Ranged:RANGED_SHURIKENS', 'set=DiscipleFlag:1',
            'set=ShowDojoDisciple:1', 'set=Disciple:1'), files=('fight_view', 'fight_screen'), live=True)
def disciple(c):
    """The disciple of the dojo with a random thing of the player: he moves by himself, nobody loses health."""
    xs = []
    for n in range(12):
        c.rest(.5); s = c.read(); xs.append(round(s['enemy_x'], 2))
        if n in (3, 9): c.picture(f'disciple-{n}')
    print('   disciple x:', xs)
    for n in range(10):
        s = c.read(); apart = s['enemy_x'] - s['player_x']
        if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.05)
        else: c.press('A' if n % 2 else 'B', after=.15)
    c.picture('disciple-hit')


@view(save=(*OPEN, 'level=25', 'win=ZONE_1|BOSS_LYNX|6', 'win=ZONE_2|BOSS_HERMIT|6', 'win=ZONE_3|BOSS_BUTCHER|6'),
      files=('fight_scene', 'sf2_fight_scene_assets', 'sf2_packs', 'sf2_roots'), live=True)
def act34(c):
    """Fights of acts 3 and 4 on their own locations: the reflection under the bridge (frames by the box of their pixels), the Butcher,
    the drops of the cave (empty frames at one corner) and the Wasp. Each one starts, takes some strikes and is won."""
    go(c, 1, 'map')
    for name in ('ZONE_3|Tournament|1', 'ZONE_3|BOSS_BUTCHER|6', 'ZONE_4|Survival|1', 'ZONE_4|BOSS_WASP|6'):
        c.ask_fight(name); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90)
        touches = c.read()['touches']
        for n in range(16):
            s = c.read(); apart = s['enemy_x'] - s['player_x']
            if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.05)
            else: c.press('A' if n % 2 else 'B', after=.15)
            if n == 10: c.picture(name.lower().replace('|', '-'))
        print('   ', name, 'touches', c.read()['touches'] - touches)
        c.win(); c.calm('map', 90)


PAST = (*OPEN, *(f'win={z}|{b}|6' for z, b in (('ZONE_1', 'BOSS_LYNX'), ('ZONE_2', 'BOSS_HERMIT'), ('ZONE_3', 'BOSS_BUTCHER'), ('ZONE_4', 'BOSS_WASP'))))


def leave(c):
    """The way out of a fight of spar: it is won at once, or it was lost and the results wait for A."""
    if c.read()['scene'] == 'fight' and not c.read()['over']: c.win()
    end = time.monotonic() + 60
    while time.monotonic() < end:                               # one A too many begins the next fight on the map
        s = c.read()
        if s['scene'] != 'fight' or s['wanted'] or not s['over']: break
        c.press('A', after=1.5)


def spar(c, name, most, magic=False, shot=10, act='act5'):
    """A fight begun and fought for `most` presses. Returns the free linear memory in it."""
    c.ask_fight(name); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); begun = c.read(); free = begun['linear_free']
    for n in range(most):
        s = c.read(); apart = s['enemy_x'] - s['player_x']; free = min(free, s['linear_free'])
        if s['over'] or s['scene'] != 'fight' or s['window']: break
        if magic and n % 12 == 0: c.charge(100); c.rest(.1); c.press('X', after=.35)
        elif abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.05)
        else: c.press('A' if n % 2 else 'B', after=.15)
        if n == shot: c.picture(act + '-' + name.lower().replace('|', '-'))
    s = c.read(); print('   ', name, 'touches', s['touches'] - begun['touches'], 'free, MB:', round(free / 2 ** 20, 1), 'scene', s['scene'], 'over', s['over'], 'window', repr(s['window']))
    if s['window'] or s['scene'] not in ('fight', 'map'): c.picture(act + '-stopped'); raise RuntimeError('the fight has stopped')
    return free


@view(save=(*PAST, 'level=31', 'item=MAGIC_WATER_BALL:3100', 'wear=Magic:MAGIC_WATER_BALL'), files=('fight_scene', 'sf2_fight_scene_assets', 'sf2_packs', 'sf2_roots', 'battle_rules'), live=True)
def act5(c):
    """The locations of act 5, the contests with rules nobody had before it (only a throw hurts; a shock loses the round), then the Widow, whose
    second and third forms vanish and throw ice; the player throws the ball of water."""
    go(c, 1, 'map')
    for name in ('ZONE_5|Tournament|1', 'ZONE_5|Challenge|11', 'ZONE_5|Challenge|21', 'ZONE_5|Survival|1', 'ZONE_5|Duel|1', 'ZONE_5|BOSS_HUNTRESS|6'):
        spar(c, name, 26, magic=name.endswith('|6'))
        leave(c)
        c.calm('map', 90)


@view(save=(*PAST, 'win=ZONE_5|BOSS_HUNTRESS|6', 'level=37', 'item=WEAPON_BATTLE_HAMMERS:3700', 'wear=Weapon:WEAPON_BATTLE_HAMMERS', 'item=MAGIC_ASTEROID:3700', 'wear=Magic:MAGIC_ASTEROID'),
      files=('fight_scene', 'sf2_fight_scene_assets', 'sf2_packs', 'sf2_roots', 'battle_rules', 'rule_views', 'fight_child', 'film_player'), live=True)
def act6(c):
    """The locations of act 6, the turned directions (Challenge 1), the area of a rule (8 and 13), the guard of the story, the Shogun with his
    warriors and the last battle: six opponents, every one with a rule of his own."""
    go(c, 1, 'map')
    for name in ('ZONE_6|Tournament|1', 'ZONE_6|Challenge|1', 'ZONE_6|Challenge|8', 'ZONE_6|Challenge|13', 'ZONE_6|Survival|1', 'ZONE_6|Duel|1', 'ZONE_6|QuestBattle|1', 'ZONE_6|BOSS_SAMURAI|5', 'ZONE_6|BOSS_SAMURAI|6',
                 'ZONE_6|FINAL_BATTLE|1'):
        spar(c, name, 40 if name.endswith('|6') else 26, magic=name.endswith('|6'), act='act6')
        leave(c)
        c.calm('map', 90)


@view(save=(*PAST, 'win=ZONE_5|BOSS_HUNTRESS|6', 'win=ZONE_6|BOSS_SAMURAI|6', 'win=ZONE_6|FINAL_BATTLE|1', 'level=40', 'money=99000000000', 'set=DenominationDigits:5', 'set=CoinIcon:platinum.png', 'label=ZONE_IM',
            'item=WEAPON_BARBED_GLAIVE:4000', 'wear=Weapon:WEAPON_BARBED_GLAIVE', 'item=MAGIC_WAVE:4000', 'wear=Magic:MAGIC_WAVE', 'battle=ZONE_1|BOSS_LYNX_INTERMISSION', 'focus=ZONE_1|BOSS_LYNX_INTERMISSION|'),
      files=('sf2_roots', 'sf2_packs', 'battle_rules', 'account', 'hud_results', 'shop_screen', 'item_pictures'), live=True)
def interlude(c):
    """The interlude: the map with the new coins, the shop with its things, a boss with his guards in one fight, contests with points and with an
    area, the duel; the player throws the wave, the prize is told in platinum."""
    go(c, 1, 'map'); c.rest(1); c.picture('interlude-map')
    for name in ('ZONE_1|BOSS_LYNX_INTERMISSION|1', 'ZONE_2|BOSS_HERMIT_INTERMISSION|1', 'ZONE_3|Challenge_INTERMISSION|3', 'ZONE_4|Challenge_INTERMISSION|2', 'ZONE_6|Duel_INTERMISSION|1', 'ZONE_6|Stranger_INTERMISSION|lvl40',
                 'ZONE_6|BOSS_SAMURAI_INTERMISSION|1'):
        spar(c, name, 30, magic='BOSS' in name, act='interlude')
        leave(c)
        c.rest(3); c.picture('interlude-' + name.lower().replace('|', '-') + '-won')
        c.calm('map', 120)
        c.rest(1); c.dialogs()                                  # the bosses of the interlude speak on the map


@view(save=(*OPEN, 'level=25', 'win=ZONE_1|BOSS_LYNX|6', 'win=ZONE_2|Tournament|4', 'set=ForgeEnabled:2', 'set=InEclipseMode:0', 'set=EclipseModeEnabled:1', 'set=EclipseModeReplayTutorial:1',
            'battle=ZONE_1|Tournament_ECLIPSEMODE', 'battle=ZONE_1|BOSS_LYNX_ECLIPSEMODE'),
      files=('ECLIPSE', 'battle_rules', 'fight_player', 'map_screen'), live=True)
def eclipse(c):
    """The mode of the eclipse: the tinted map with its button, then fights *_ECLIPSEMODE of acts 1-5 (the opponents of the Battle, the
    rules Eclipse="0" left out) won, the Lynx 6 last with its reward (WEAPON_LYNX_CLAWS of the EclipseModeReward)."""
    go(c, 1, 'map'); c.rest(1); c.picture('eclipse-sun')
    for _ in range(3): c.press(stick=(1, 1), seconds=.1, after=.3)             # the stick goes up to the sun: it grows, no letter under it
    c.picture('eclipse-sun-chosen'); c.press('A', after=2); c.rest(1); c.picture('eclipse-map')     # EclipseMode_ButtonOn: the mask, the battles
    c.press('X', after=2); c.rest(1); c.picture('eclipse-off')                # X, wherever the cross stands: back to the sun
    c.press('X', after=2); c.rest(1)
    print('    after the button: unknown to the quests:', repr(c.read()['last_unknown']))
    for name in ('ZONE_1|Tournament_ECLIPSEMODE|1', 'ZONE_2|Challenge_ECLIPSEMODE|1', 'ZONE_2|BOSS_HERMIT_ECLIPSEMODE|6', 'ZONE_4|BOSS_WASP_ECLIPSEMODE|6', 'ZONE_5|BOSS_HUNTRESS_ECLIPSEMODE|6',
                 'ZONE_1|BOSS_LYNX_ECLIPSEMODE|6'):
        c.ask_fight(name); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90)
        touches = c.read()['touches']
        for n in range(12):
            s = c.read(); apart = s['enemy_x'] - s['player_x']
            if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.05)
            else: c.press('A' if n % 2 else 'B', after=.15)
            if n == 8: c.picture(name.lower().replace('|', '-'))
        print('   ', name, 'touches', c.read()['touches'] - touches)
        c.win(); c.rest(3); c.picture(name.lower().replace('|', '-') + '-won')
        for _ in range(8):
            if c.read()['scene'] != 'fight': break
            c.press('A', after=.6)
        c.calm('map', 90)


@view(save=(*OPEN, 'level=9', 'zone=ZONE_2', *(f'win=ZONE_1|BOSS_LYNX|{n}' for n in range(2, 7)), *(f'win=ZONE_2|Tournament|{n}' for n in range(1, 2)),
            'battle=ZONE_2|Tournament', 'battle=ZONE_2|BOSS_HERMIT', 'focus=ZONE_2|Tournament|', 'set=CurrentZone:ZONE_2', 'set=ForgeEnabled:2'), files=('sf2_game_files', 'quest', 'map_screen'), live=True)
def eclipse_lesson(c):
    """A save from before the eclipse at the beginning of the Hermit: the lesson comes after his tournament 4, A presses the sun; tournament
    5 is fought in the eclipse and the second part leads back; after tournament 11 the Lynx of the eclipse is on the map of act 1."""
    go(c, 1, 'map'); c.rest(1); c.picture('lesson-before')
    words = {4: 'first', 5: 'back', 11: 'replay'}
    for number in range(2, 12):                             # from the map with A: a fight that is asked for has no reward and no quests
        while c.read()['focus'] != 'ZONE_2|Tournament|': c.press(stick=(0, -1), seconds=.1, after=.3)
        c.press('A', after=.3); c.wait(lambda s: s['fight'] == f'ZONE_2|Tournament|{number}' and s['scene'] in ('versus', 'fight'), 60, f'tournament {number}')
        c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); c.win(); c.wait(lambda s: s['scene'] == 'map', 90); c.rest(2)
        said = c.dialogs(); c.rest(1)
        if number < 4 and any('атмени' in line or 'олнц' in line or 'Врата Теней' in line for line in said): raise RuntimeError(f'the lesson comes after tournament {number}: {said}')
        if number not in words:
            if said: print(f'    after {number}:', said)
            continue
        print(f'    after {number}:', len(said), 'dialogs'); c.picture(f'lesson-{words[number]}')
        if not said: raise RuntimeError(f'no lesson after tournament {number}')
        if number != 11:
            c.press('A', after=2); print('    after the button:', len(c.dialogs()), 'dialogs'); c.rest(1); c.picture(f'lesson-{words[number]}-pressed')
    if 'ECLIPSEMODE' not in c.read()['focus']: raise RuntimeError('the map does not show the battle of the eclipse')


@view(save=(*OPEN, 'level=9', 'win=ZONE_1|Tournament|1', *(f'win=ZONE_1|BOSS_LYNX|{n}' for n in range(2, 6)), 'battle=ZONE_1|BOSS_LYNX', 'focus=ZONE_1|BOSS_LYNX|'), files=('map_screen',), live=True)
def act2_map(c):
    """The Lynx is won on a save that never saw act 2: its quest shows all six battles at once, three of them locked. Every one is looked at."""
    go(c, 1, 'map'); c.press('A', after=1); c.dialogs(); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); c.win()
    c.wait(lambda s: s['scene'] == 'map', 90); c.rest(2); print('    dialogs', len(c.dialogs()))
    c.wait(lambda s: s['scene'] == 'map' and not s['window'] and s['focus'].startswith('ZONE_2|'), 60, 'the map of act 2'); c.rest(4); c.dialogs(); c.rest(2)
    seen = set()
    for stick in ((0, 1), (-1, 0), (0, 1), (0, -1), (0, -1), (1, 0), (1, 0), (0, 1), (-1, 0), (0, 1), (-1, 0), (-1, 0), (0, -1), (0, 1)):
        name = c.read()['focus']
        if name not in seen: seen.add(name); c.picture('act2-' + name.split('|')[1].lower())
        c.press(stick=stick, seconds=.1, after=.35)
    print('    battles', sorted(seen))
    if len(seen) != 6: raise RuntimeError('six battles stand on the map of act 2')


@view(save=(*OPEN, 'level=9', 'zone=ZONE_2', *(f'win=ZONE_1|BOSS_LYNX|{n}' for n in range(2, 7)), *(f'win=ZONE_2|Tournament|{n}' for n in range(1, 3)),
            'battle=ZONE_2|Tournament', 'battle=ZONE_2|BOSS_HERMIT', 'focus=ZONE_2|Tournament|', 'set=CurrentZone:ZONE_2'), files=('forge', 'enchantments', 'shop_screen'), live=True)
def forge(c):
    """The forge opens behind tournament 3 of act 2: the lesson in the shop with its materials, an enchantment, a locked and a poor recipe, the
    drawer with what the armor has now, a fight with it."""
    def win():
        c.press('A', after=.3); c.dialogs(); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); c.win(); c.wait(lambda s: s['scene'] == 'map', 90)
    go(c, 1, 'map'); win(); c.rest(1); c.picture('forge-gift'); c.dialogs(); c.rest(4); c.picture('forge-hint')
    c.touch(32 + 64 * 2, 120); c.wait(lambda s: s['scene'] == 'shop', 60); said = c.dialogs(); c.rest(1.5); c.picture('forge-lesson'); print('    lesson:', len(said), 'dialogs')
    if len(said) != 2: raise RuntimeError('no lesson at the forge')
    c.press('RIGHT', after=.4); c.picture('forge-medium'); c.press('RIGHT', after=.4); c.press('A', after=.3); c.picture('forge-complex'); c.rest(2.5)
    c.press('LEFT', after=.3); c.press('LEFT', after=.3); c.press('A', after=1); c.picture('forge-question'); c.press('A', after=2); c.picture('forge-done'); c.dialogs(); c.rest(1); c.picture('forge-drawer')
    c.rest(2); c.press('RIGHT', after=1); c.press('RIGHT', after=1); c.picture('forge-shop'); c.press('RIGHT', after=1); c.press('A', after=.5); c.picture('forge-poor')
    c.press('B', after=1); go(c, 1, 'map'); win(); c.dialogs()


ASCENT = (*OPEN, 'level=20', 'zone=ZONE_2', 'set=ForgeEnabled:2', 'set=EclipseModeEnabled:1', 'set=EclipseModeReplayTutorial:1', *(f'win=ZONE_1|BOSS_LYNX|{n}' for n in range(2, 7)),
          *(f'win=ZONE_2|Tournament|{n}' for n in range(1, 12)), 'battle=ZONE_2|Tournament', 'battle=ZONE_2|BOSS_HERMIT', 'battle=ZONE_2|Duel', 'set=CurrentZone:ZONE_2')


@view(save=(*ASCENT, 'locked=ZONE_2|Ascension', 'focus=ZONE_2|Tournament|'), files=('ascension', 'wheel_screen', 'map_screen', 'sf2_game_files'), live=True)
def ascension(c):
    """The Ascension opens behind tournament 12 with three tickets: its panel, the words of the Puppeteer, the window of the tickets, a fight that is
    won, the tickets and the resistance behind the results, the wheel, the panel of the second fight; then a loss begins it anew."""
    def fight(win):
        c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90)
        if win: c.win(); return
        c.press('START', after=1); c.press('DOWN', after=.3); c.press('DOWN', after=.3); c.press('A', after=.8); c.dialogs(most=2)
    go(c, 1, 'map'); c.press('A', after=1); c.dialogs(); fight(True); c.wait(lambda s: s['scene'] == 'map', 90); c.rest(2)
    said = c.dialogs(picture='ascension-open'); print('    said:', said); c.rest(2); c.picture('ascension-panel')
    if c.read()['focus'] != 'ZONE_2|Ascension|': raise RuntimeError('the Ascension is not chosen: ' + c.read()['focus'])
    c.press('A', after=1.5)
    for n in range(5): c.press('A', after=1.2)
    c.picture('ascension-tickets'); c.press('A', after=1); beat(c); close(c, 'ascension', False, 'wheel')
    c.wait(lambda s: s['scene'] == 'wheel', 60); c.rest(1.5); c.picture('wheel'); c.press('A', after=.7); c.picture('wheel-turns'); c.rest(9); c.picture('wheel-prize')
    c.press('A', after=1.5); c.picture('wheel-again'); c.rest(9); c.press('B', after=1); c.picture('wheel-farewell'); c.press('A', after=1)
    c.wait(lambda s: s['scene'] in ('map', 'shop'), 60); c.rest(2); print('    after the wheel:', c.dialogs()); c.rest(1)
    if c.read()['scene'] == 'shop': c.picture('ascension-shop'); c.read()['window'] == 'set' and c.press('B', after=1); go(c, 1, 'map')          # a thing of the set: OpenShop of zone_2/story.xml shows it
    c.picture('ascension-second')
    print('    unknown to the quests:', repr(c.read()['last_unknown']))


ASCENDED = (*ASCENT, 'win=ZONE_2|Tournament|12', 'battle=ZONE_2|Ascension', 'focus=ZONE_2|Ascension|', 'set=asc_tutorial_first_ticket:1', 'set=CurrentAscensionZoneIntro:ZONE_2')
MONK = {'Weapon': 'WEAPON_C2_Z2_MONK_KATAR', 'Armor': 'ARMOR_C2_Z2_MONK', 'Helm': 'HELM_C2_Z2_MONK', 'Ranged': 'RANGED_C2_Z2_MONK_SHURIKEN', 'Magic': 'MAGIC_C2_Z2_MONK_ROOT_STUN'}


@view(save=(*ASCENDED, 'seed=2', 'set=Currency_AscensionTicket:3', 'set=CurrentAscensionFight:ZONE_2|Ascension|1'), files=('ascension', 'wheel_screen', 'fight_view'), live=True)
def ascension_kicks(c):
    """The rule that is drawn for the first fight stands in the window of the tickets: only kicks. In the fight A does nothing and B hurts the enemy."""
    go(c, 1, 'map'); c.rest(1); c.dialogs(); c.press('A', after=1.5); c.picture('kicks-words')
    for n in range(5):
        if c.read()['scene'] != 'map': break
        c.press('A', after=1.2); c.picture(f'kicks-words-{n}')
    c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); lost = {'B': 0.0, 'A': 0.0}
    for button, seconds in (('B', 30), ('A', 10)):
        end, held = time.monotonic() + seconds, c.read()['enemy_health']
        while time.monotonic() < end and not (button == 'B' and lost['B']):
            s = c.read(); apart = s['enemy_x'] - s['player_x']
            if s['stage'] != 2: held = 0.0; c.rest(.2); continue                 # a new round fills the bars again
            lost[button] += max(held - s['enemy_health'], 0.0) if held else 0.0; held = s['enemy_health']
            if abs(apart) > 130: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.02)
            else: c.press(button, after=.12)
        c.picture(f'kicks-{button}')
    print('    health the enemy lost to A and to B:', lost)
    if lost['A'] > 0 or lost['B'] <= 0: raise RuntimeError(f'the rule of the kicks: {lost}')


@view(save=(*ASCENDED, 'win=ZONE_2|Ascension|1', 'set=PortFight_ZONE_2|Ascension:2', 'set=PortResistance_2:200', 'set=Currency_AscensionTicket:1'), files=('ascension', 'hud_results'), live=True)
def ascension_loss(c):
    """The second fight is lost: the resistance grows on a page behind the money, the Ascension begins anew, and one ticket is too few for it."""
    go(c, 1, 'map'); c.rest(1); c.picture('loss-panel'); c.press('A', after=1.5); c.picture('loss-words'); c.press('A', after=1); c.dialogs()
    c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); end = time.monotonic() + 170
    while not c.read()['page'] and time.monotonic() < end:
        s = c.read(); apart = s['enemy_x'] - s['player_x']
        if abs(apart) > 90: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.02)
        else: c.rest(.3)
    c.rest(5.5); c.press('A', after=.4)
    if c.read()['page'] != 1: raise RuntimeError('no page of the resistance')
    c.picture('loss-grows'); c.rest(1.5); c.picture('loss-grown'); c.press('A', after=.5); c.wait(lambda s: s['scene'] == 'map', 60); c.rest(2); print('    after:', c.dialogs()); c.picture('loss-anew')
    c.press('A', after=1.5); c.picture('loss-poor'); c.press('A', after=1); c.picture('loss-bought')


@view(save=(*ASCENDED, *(f'item={n}:2000' for n in MONK.values()), *(f'combo={n}:PERK_MONK_SET_WHIRL' for n in MONK.values()), *(f'wear={k}:{n}' for k, n in MONK.items()), 'focus=ZONE_2|Tournament|'),
      files=('move_effects', 'forge', 'wheel_screen'), live=True)
def monk_set(c):
    """The five things of the Monk on the player: the word of the quests, the shop, and a fight in which the storm grows stage by stage and strikes."""
    c.touch(32 + 64, 120); c.wait(lambda s: s['window'] == 'dialog', 30); c.rest(1); c.picture('set-word'); print('    said:', c.dialogs()); go(c, 2, 'shop'); c.rest(1); c.picture('set-shop')
    go(c, 1, 'map'); c.ask_fight('ZONE_2|Tournament|13'); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); end, n = time.monotonic() + 75, 0
    while time.monotonic() < end and n < 40:
        s = c.read(); apart = s['enemy_x'] - s['player_x']
        if s['stage'] != 2 or s['scene'] != 'fight': c.rest(.2); continue
        if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.02); continue
        c.press('A' if n % 3 else 'B', after=.25); n += 1
        if c.read()['shakes'] or n % 2 == 0: c.picture(f'set-fight-{n // 2:02}')
        if c.read()['shakes']: c.picture('set-strike'); break
    c.press('X', after=.6); c.picture('set-magic'); c.rest(.5); c.picture('set-magic-later')


@view(save=(*ASCENDED, *(f'item={n}:2000' for n in MONK.values()), *(f'combo={n}:PERK_MONK_SET_WHIRL' for n in MONK.values() if 'HELM' not in n), *(f'wear={k}:{n}' for k, n in MONK.items()), 'focus=ZONE_2|Tournament|',
            'set=SuperEnchantmentActive:0', 'set=Currency_ForgeMaterial1:3000', 'set=Currency_ForgeMaterial2:3000', 'set=Currency_ForgeMaterial3:3000'), files=('forge', 'forge_window'), live=True)
def monk_forge(c):
    """The helm of the Monk has lost the perk of the set: the Complex recipe gives it back, the Puppeteer says that the set works; then the magic of the Monk."""
    go(c, 1, 'map'); c.dialogs(); go(c, 2, 'shop'); c.rest(1)
    for n in range(4):                                      # to the drawer of the helms, own things first
        c.press('R', after=.7); c.picture(f'monk-shop-{n}')
    c.press('RIGHT', after=1); c.picture('monk-shop-forge')
    c.press('RIGHT', after=.5); c.press('RIGHT', after=.5); c.picture('monk-complex'); c.press('A', after=1); c.picture('monk-question'); c.press('A', after=2.5); c.picture('monk-forged'); print('    said:', c.dialogs(picture='monk-said'))
    c.rest(1.5)
    for n in range(6): c.press('RIGHT', after=.7)       # the drawers of the thing first, then the recipes
    c.press('A', after=.5); c.picture('monk-has')
    if c.read()['window'] == 'dialog': raise RuntimeError('asks about an enchantment the thing already has')


@view(save=(*ASCENDED, 'win=ZONE_2|Ascension|1', 'item=HELM_C2_Z2_MONK:2000', 'combo=HELM_C2_Z2_MONK:PERK_MONK_SET_WHIRL', 'set=PortLottery:ZONE_2|Ascension|1', 'set=PortLotterySpins:1',
            'set=PortLotteryThing:HELM_C2_Z2_MONK'), files=('wheel_screen',), live=True)
def monk_first(c):
    """The game was closed on the wheel after the first thing of the set: the wheel is back, then the shop with the thing and the window of the set."""
    c.touch(32 + 64, 120); c.wait(lambda s: s['scene'] == 'wheel', 60); c.rest(2); c.picture('first-wheel'); c.press('B', after=1); c.press('A', after=1)
    c.wait(lambda s: s['scene'] == 'shop', 60); c.rest(1); c.picture('first-shop'); print('    said:', c.dialogs(picture='first-said')); c.wait(lambda s: s['window'] == 'set', 30); c.rest(1); c.picture('first-set')
    c.press('A', after=1); c.picture('first-after')
    if c.read()['window']: raise RuntimeError('the window of the set stays')


@view(save=(*ASCENDED, *(f'item={n}:2000' for n in MONK.values()), *(f'wear={k}:{n}' for k, n in MONK.items()), 'focus=ZONE_2|Tournament|'), files=('move_effects', 'sf2_move_effects'), live=True)
def monk_magic(c):
    """RootStun and the shuriken of the Monk in a fight."""
    go(c, 1, 'map'); c.dialogs(); c.ask_fight('ZONE_2|Tournament|13'); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90)
    c.press('Y', after=.25); c.picture('monk-throw-1'); c.rest(.2); c.picture('monk-throw-2'); c.weaken()
    end = time.monotonic() + 30
    while not c.read()['magics'] and time.monotonic() < end: c.charge(100); c.rest(.3)
    c.press('X', after=.3)
    for n in range(9): c.picture(f'monk-magic-{n}'); c.rest(.15)
    print('    health', c.read()['player_health'], c.read()['enemy_health'])


@view(save=(*OPEN, 'level=25', 'win=ZONE_1|BOSS_LYNX|6', 'win=ZONE_2|BOSS_HERMIT|6', *(f'item={n}:2500' for n in ('ARMOR_CHAIN_ROBE', 'HELM_BLOOD'))),
      files=('move_effects', 'sf2_move_effects', 'fight_camera'), live=True)
def shake(c):
    """The ShakeScreen of a Move: the earthquake of the Butcher and the storm of the Hermit move the picture. The player stays away from them."""
    go(c, 1, 'map'); shaken = {}
    for name in ('ZONE_3|BOSS_BUTCHER|6', 'ZONE_2|BOSS_HERMIT|6'):
        c.ask_fight(name); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); end = time.monotonic() + 70
        while time.monotonic() < end:                       # the first opponent cannot do it: PERK_EARTHQUAKE, PERK_HERMITSTORM come with the second one
            s = c.read(); apart = s['enemy_x'] - s['player_x']
            if s['shakes']: shaken[name] = s['shakes']; c.picture('shake-' + name.split('|')[1].lower()); break
            if s['over'] or s['scene'] != 'fight': break
            if s['wins'] + s['losses']: c.press(stick=(-1 if apart > 0 else 1, 0), seconds=.1, after=.02) if abs(apart) < 300 else c.rest(.1)
            else:
                c.weaken()
                if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.03)
                else: c.press('A', after=.1)
        if c.read()['scene'] == 'fight': c.win()
        c.calm('map', 90)
    print('    shakes:', shaken)
    if len(shaken) != 2: raise RuntimeError(f'no shake: {shaken}')


@view(save=(*OPEN, 'level=25', 'win=ZONE_1|BOSS_LYNX|6', 'win=ZONE_2|BOSS_HERMIT|6', 'win=ZONE_3|BOSS_BUTCHER|6', 'item=MAGIC_FIRE_BALL:2500', 'wear=Magic:MAGIC_FIRE_BALL'),
      files=('magic_ring', 'fight_cooldown', 'figure_mesh'), live=True)
def magic_ring(c):
    """The charge of the magic on the bottom screen: it grows with the strikes, half, almost full, ready, thrown with X and back to nothing; the pause and
    its touch; the next round keeps it; a fight that takes the magic away has the pause in the middle."""
    def charge(part, most=20):                              # the opponent strikes meanwhile and that charges too: asked for until the ring is there
        want, end = 100 if part >= 100 else min(part, 97), time.monotonic() + most
        while time.monotonic() < end:
            s = c.read()
            if s['over']: break
            if abs(s['ring'] - want) < .01: return s
            if s['magics'] != (part >= 100) or abs(s['charge'] - part % 100 / 100) > .001: c.weaken(); c.rest(.05); c.charge(part)
            c.rest(.05)
        raise RuntimeError(f'the ring does not come to {part} %: {s["ring"]}, charge {s["charge"]}, ready {s["magics"]}, over {s["over"]}')
    go(c, 1, 'map'); c.ask_fight('ZONE_3|Tournament|1'); c.calm('fight', 90); s = c.wait(lambda s: s['stage'] == 2, 90)
    if s['ring'] != 0: raise RuntimeError(f'the ring begins with {s["ring"]}')
    c.picture('ring-0')
    for n in range(60):                                     # by strikes alone: the ring follows the charge of the fighter
        s = c.read(); apart = s['enemy_x'] - s['player_x']
        if s['charge'] > .05 or s['over']: break
        if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.03)
        else: c.press('A', after=.1)
    s = c.wait(lambda s: s['magics'] or abs(s['ring'] - min(97, 100 * s['charge'])) < .01, 20, 'the ring of the strikes')
    print(f'    after strikes: charge {s["charge"]:.3f}, ring {s["ring"]:.1f}')
    if not s['charge'] and not s['magics']: raise RuntimeError('no strike has charged the magic')
    for part in (50, 99, 100):
        charge(part); c.rest(.1); c.picture(f'ring-{part}')
    c.press('START', after=.6); c.picture('ring-pause'); paused = c.read()['ring']; drawn = c.read()['bottoms']; c.rest(1); drawn = c.read()['bottoms'] - drawn
    if drawn: raise RuntimeError(f'the bottom screen is drawn {drawn} times in a pause')
    c.touch(99, 120); c.rest(.4)       # the touch closes the pause where it is drawn
    if c.read()['window']: raise RuntimeError('the pause has not heard the touch')
    c.touch(99, 120); c.rest(.4)
    if c.read()['window'] != 'pause' or c.read()['ring'] != paused: raise RuntimeError('the touch does not open the pause, or the ring moves in it')
    c.press('B', after=.3); charge(100)
    rows, end = [], time.monotonic() + 20
    c.hold('X'); c.rest(.1); c.picture('ring-pressed')
    while time.monotonic() < end:
        s = c.read(); rows.append((s['frame'], round(s['ring'], 1), s['magics']))
        if not s['magics']: break
        c.press('X', after=.1)
    c.hold(); s = c.read()
    if s['magics']: raise RuntimeError('X has thrown nothing')
    c.wait(lambda s: s['ring'] < 60, 20, 'the ring runs back'); c.picture('ring-thrown')
    c.wait(lambda s: abs(s['ring'] - min(97, 100 * s['charge'])) < .01, 20, 'the ring after the throw'); print('    thrown:', rows[-3:], 'now', c.read()['ring'])
    charge(40); end = time.monotonic() + 60; jumps = []
    while time.monotonic() < end:                           # the end of the round, the next one, the results: the ring is always the charge or on its way to it
        s = c.read(); apart = s['enemy_x'] - s['player_x']; jumps.append(s['ring'])
        if s['wins'] == 1 and s['stage'] != 2 and not any(p.startswith('ring-round') for p in c.pictures): c.picture('ring-round')
        if s['over']: break
        c.weaken()
        if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.03)
        else: c.press('A', after=.1)
    c.rest(2); c.picture('ring-results'); print('    rounds: ring', min(jumps), '..', max(jumps))
    if min(jumps) < 40 or not c.read()['over']: raise RuntimeError('the ring has lost the charge between the rounds')
    for _ in range(10):
        if c.read()['scene'] != 'fight': break
        c.press('A', after=.6)
    c.calm('map', 90); c.dialogs()
    c.ask_fight('ZONE_3|Challenge|1'); c.calm('fight', 90); s = c.wait(lambda s: s['stage'] == 2, 90); c.picture('ring-none')
    if s['ring'] != -1: raise RuntimeError('a ring without a magic')
    c.touch(160, 120); c.rest(.4)
    if c.read()['window'] != 'pause': raise RuntimeError('the pause in the middle does not hear the touch')
    c.press('B', after=.3); c.win(); c.calm('map', 90)


RING = (*OPEN, 'level=25', 'win=ZONE_1|BOSS_LYNX|6', 'win=ZONE_2|BOSS_HERMIT|6', 'win=ZONE_3|BOSS_BUTCHER|6', 'item=MAGIC_FIRE_BALL:2500', 'wear=Magic:MAGIC_FIRE_BALL')


def strikes(c):
    """How much of a charge a strike of the weapon brings for the health it takes; the round goes on for the ring, both fighters are healed by the check."""
    go(c, 1, 'map'); c.ask_fight('ZONE_1|Tournament|3'); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90)
    rates, before, end = [], c.read(), time.monotonic() + 25
    while time.monotonic() < end:
        s = c.read(); apart = s['enemy_x'] - s['player_x']
        lost, gained = before['enemy_health'] - s['enemy_health'], s['charge'] - before['charge']
        if lost > .02 and gained > 0 and s['player_health'] == before['player_health']: rates.append(gained / lost)
        if s['over']: break
        if s['magics']: c.charge(0); c.rest(.1); s = c.read()
        before = s
        if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.02)
        else: c.press('A', after=.1)
    c.picture(f'ring-strikes'); print('    a charge for a whole health:', [round(r, 2) for r in rates])
    if c.read()['scene'] == 'fight': c.win(); c.calm('map', 90)
    return rates


@view(save=RING, files=(), live=True)
def ring_plain(c):
    strikes(c)


@view(save=(*RING, 'enchant=WEAPON_MACHETE:PERK_ITEM_SPECIAL_MAGIC_DAMAGE_RECHARGE_WEAPON'), files=('magic_ring',), live=True)
def ring_recharge(c):
    """MAGIC_DAMAGE_RECHARGE of the forge: some of the strikes charge more than any does without it (at most 1.15 of a charge for a whole health, ring_plain)."""
    rates = strikes(c)
    if len(rates) > 7 and max(rates) < 1.3: raise RuntimeError('the enchantment does not charge')


@view(save=(*OPEN, 'level=32', 'win=ZONE_1|BOSS_LYNX|6', 'win=ZONE_2|BOSS_HERMIT|6', 'win=ZONE_3|BOSS_BUTCHER|6', 'item=WEAPON_SHOGUN_KATANA:3200', 'wear=Weapon:WEAPON_SHOGUN_KATANA',
            'item=MAGIC_WATER_BALL:3200', 'wear=Magic:MAGIC_WATER_BALL', 'item=ARMOR_NOT_IN_THE_GAME:100', 'wear=Armor:ARMOR_NOT_IN_THE_GAME'),
      files=('data_file', 'fight_view', 'fighter_models', 'move_pack', 'game'), live=True)
def undress(c):
    """Things this build has nothing for: a weapon and a magic of act 6, an armor that is nowhere. The dojo, the shop, the profile and a fight go on without
    them and log.txt says why; then a fight that breaks: the map, a window, and the next fight."""
    c.picture('undress-dojo'); go(c, 2, 'shop'); c.picture('undress-shop'); c.press('DOWN', after=.7); go(c, 3, 'profile'); c.picture('undress-profile')
    go(c, 1, 'map'); c.ask_fight('ZONE_3|Tournament|1'); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); c.rest(.5); c.picture('undress-fight')
    log = c.card / 'sf2/log.txt'; said = log.read_text() if log.exists() else ''; print('    ' + said.replace('\n', '\n    '))
    for word in ('WEAPON_SHOGUN_KATANA', 'MAGIC_WATER_BALL', 'ARMOR_NOT_IN_THE_GAME'):
        if word not in said: raise RuntimeError(f'{word} is not in the log')
    if c.read()['ring'] != -1: raise RuntimeError('a ring of a magic that cannot be thrown')
    c.rpc.write_memory(c.request, b'#\0\0\0'); c.wait(lambda s: s['scene'] == 'map' and s['window'] == 'dialog', 60, 'the window about the broken fight'); c.rest(.5); c.picture('undress-broken')
    print('    window:', c.read()['dialog']); c.press('A', after=1); c.dialogs()
    c.rpc.write_memory(c.request, b'#\0\0\0'); c.rest(.2); c.touch(32 + 64 * 2, 120); c.wait(lambda s: s['scene'] == 'map' and s['window'] == 'dialog', 60, 'the window about the shop'); c.press('A', after=1); c.dialogs()
    go(c, 2, 'shop'); go(c, 1, 'map')
    c.ask_fight('ZONE_1|Tournament|2'); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); c.win(); c.calm('map', 90)
    log.unlink()


@view(save=('language=eng', *OPEN[1:], 'level=8', 'zone=ZONE_1', *(f'win=ZONE_1|BOSS_LYNX|{n}' for n in range(2, 7)), *(f'win=ZONE_1|Tournament|{n}' for n in range(1, 25)),
            *(f'win=ZONE_2|Tournament|{n}' for n in range(1, 6)), 'battle=ZONE_1|BOSS_LYNX', 'battle=ZONE_2|Tournament', 'battle=ZONE_2|BOSS_HERMIT', 'set=CurrentZone:ZONE_2',
            'set=ForgeEnabled:1', 'set=EclipseModeEnabled:1', 'set=InEclipseMode:1', 'set=PortEclipseMode:On', 'set=PortMapMask:0xDBA37D90'),
      files=('sf2_game_files', 'map_screen', 'windows'), live=True)
def eclipse_first(c):
    """The save of the user (21 December 2026): the game was closed in the eclipse during its first lesson, act 1 is won. The map has its button and
    the battles of the eclipse instead of COMPLETED, the button changes them both ways; the long words of Sensei in the shop, in English."""
    go(c, 1, 'map'); c.dialogs(); c.rest(1); seen = {}
    def look(name):
        found = set()
        for stick in ((0, 1), (-1, 0), (-1, 0), (0, -1), (1, 0), (0, 1), (1, 0)):
            found.add(c.read()['focus']); c.press(stick=stick, seconds=.1, after=.35)
        seen[name] = sorted(found); c.picture('first-' + name)
    look('eclipse'); c.press('X', after=2); c.dialogs(); look('sun'); c.press('X', after=2); c.dialogs(); look('again')
    for k, v in seen.items(): print('   ', k, v)
    if not any('LYNX_ECLIPSEMODE' in n for n in seen['eclipse']) or any('_ECLIPSEMODE' in n for n in seen['sun']) or seen['again'] != seen['eclipse']: raise RuntimeError('battles of the map')
    c.touch(32 + 64 * 2, 120); c.wait(lambda s: s['scene'] == 'shop' and s['window'] == 'dialog', 60); c.rest(1)
    for n in range(6):
        if c.read()['window'] != 'dialog': break
        c.picture(f'first-sensei-{n}'); c.press('A', after=1.2)


WON = (('ZONE_1', 'BOSS_LYNX', 'WEAPON_LYNX_CLAWS'), ('ZONE_2', 'BOSS_HERMIT', 'WEAPON_HERMIT_SWORDS'), ('ZONE_3', 'BOSS_BUTCHER', 'WEAPON_BUTCHER_KNIVES'), ('ZONE_4', 'BOSS_WASP', 'WEAPON_WASP_NAGINATA'),
       ('ZONE_5', 'BOSS_HUNTRESS', 'WEAPON_WIDOW_FANS'))


def boss_weapon(name):
    """What the boss of an act is won for in the eclipse: the dojo, the shop and a fight with it."""
    def run(c):
        c.rest(2); c.picture('dojo'); go(c, 2, 'shop'); c.rest(1); c.picture('shop'); free = [c.read()['linear_free']]
        for _ in range(5): c.press('R', after=.6); free.append(c.read()['linear_free'])
        print('    free in the shop, MB:', [round(f / 2 ** 20, 1) for f in free]); c.touch(32 + 64, 120); c.calm('map', 60)
        c.ask_fight('ZONE_1|Tournament|1'); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); touches = c.read()['touches']
        for n in range(40):
            s = c.read(); apart = s['enemy_x'] - s['player_x']
            if s['scene'] != 'fight' or s['over'] or s['touches'] - touches > 2: break
            if abs(apart) > 130: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.03)
            else: c.press('A', after=.12)
        c.picture('fight'); print('   ', name, 'touches', c.read()['touches'] - touches)
        if c.read()['touches'] == touches: raise RuntimeError('nothing is hit with it')
    run.__name__ = 'weapon_' + name.split('_')[1].lower()
    return run


for _n, (_zone, _boss, _weapon) in enumerate(WON):
    view(save=(*OPEN, 'level=12', f'item={_weapon}:1200', f'wear=Weapon:{_weapon}', *(f'win={z}|{b}|{n}' for z, b, _ in WON[:_n + 1] for n in range(1, 7))), files=('sf2_packs',), live=True)(boss_weapon(_weapon))


@view(save=(*OPEN, 'level=30', 'money=9000000', 'item=HELM_BLOOD:800', 'wear=Helm:HELM_BLOOD', 'set=ForgeEnabled:2', 'set=Currency_ForgeMaterial1:900', *(f'win={z}|{b}|{n}' for z, b, _ in WON for n in range(1, 7))),
      files=('item_pictures', 'shop_screen', 'sf2_ui_assets'), live=True)
def shop_full(c):
    """The shop of a player with five bosses behind him on an Old 3DS: the helms are the largest section; the window of a purchase and the forge over it."""
    go(c, 2, 'shop'); c.press('R', after=.8); c.press('R', after=1); c.picture('full-helm'); low = [c.read()['linear_free']]
    c.press('A', after=1); s = c.read(); low.append(s['linear_free']); c.picture('full-buy'); print('    window', s['window'])
    if s['window'] != 'dialog': raise RuntimeError('no window of the purchase')
    c.press('B', after=1); c.press('RIGHT', after=1.2); c.picture('full-forge'); c.press('A', after=1); low.append(c.read()['linear_free']); c.picture('full-question'); c.press('B', after=.6); c.press('B', after=.6)
    print('    free, MB:', [round(f / 2 ** 20, 1) for f in low])


@view(save=(*OPEN, 'level=8', 'zone=ZONE_2', *(f'win=ZONE_1|BOSS_LYNX|{n}' for n in range(1, 7)), 'win=ZONE_2|Tournament|4', 'item=WEAPON_TONFA:800', 'wear=Weapon:WEAPON_TONFA',
            'item=ARMOR_CHAIN_ROBE:800', 'wear=Armor:ARMOR_CHAIN_ROBE', 'item=HELM_BLOOD:800', 'wear=Helm:HELM_BLOOD', 'battle=ZONE_2|BOSS_HERMIT', 'focus=ZONE_2|BOSS_HERMIT|',
            'set=CurrentZone:ZONE_2', 'set=ForgeEnabled:2', 'set=EclipseModeEnabled:1', 'set=EclipseModeTutorialPart2:1', 'set=EclipseModeReplayTutorial:1', 'set=InEclipseMode:0'),
      files=('difficulty', 'map_screen'), live=True)
def eclipse_words(c):
    """The first bodyguard of the Hermit for a player of level 8: easy under the sun, impossible in the eclipse (0x4a6c2f0c: 0.796 and 31.4)."""
    go(c, 1, 'map'); c.dialogs(); c.rest(1); c.picture('words-sun'); c.press('X', after=2); c.dialogs(); c.picture('words-eclipse'); c.press('X', after=2); c.picture('words-back')


@view(save=(*OPEN, 'level=20', 'zone=ZONE_1', *(f'win=ZONE_1|BOSS_LYNX|{n}' for n in range(1, 7)), *(f'win=ZONE_1|Tournament|{n}' for n in range(1, 25)),
            *(f'win=ZONE_2|Tournament|{n}' for n in range(1, 25)), 'win=ZONE_2|BOSS_HERMIT|6', *(f'win=ZONE_2|Challenge|{n}' for n in range(1, 25)), 'battle=ZONE_1|Tournament_ECLIPSEMODE',
            'battle=ZONE_2|Tournament_ECLIPSEMODE', 'battle=ZONE_2|Challenge_ECLIPSEMODE', 'focus=ZONE_1|Tournament_ECLIPSEMODE|', 'set=CurrentZone:ZONE_1',
            'set=ForgeEnabled:2', 'set=EclipseModeEnabled:1', 'set=EclipseModeTutorialPart2:1', 'set=EclipseModeReplayTutorial:1', 'set=InEclipseMode:1', 'set=PortEclipseMode:On', 'set=PortMapMask:0xDBA37D90'),
      files=('sf2_difficulty_assets', 'map_screen'), live=True)
def eclipse_tournament(c):
    """The words of the Tournament and the Challenge of the eclipse, whose opponents stand at the battle (0x4a2a02c8): not "easy" any more."""
    go(c, 1, 'map'); c.dialogs(); c.rest(1); seen = set()
    for turn in range(2):
        for stick in ((0, 0), (0, 1), (-1, 0), (0, -1), (1, 0), (1, 0), (0, 1), (-1, 0)):
            if any(stick): c.press(stick=stick, seconds=.1, after=.35)
            name = c.read()['focus']
            if '_ECLIPSEMODE' in name and 'BOSS' not in name and name not in seen: seen.add(name); c.picture('words-' + name.strip('|').lower().replace('|', '-'))
        c.press('R', after=2.5); c.dialogs()
    print('    ', sorted(seen))
    if len(seen) < 2: raise RuntimeError('the battles of the eclipse are not on the map')


BOMBER = ('win=ZONE_1|BOSS_LYNX|6', 'set=ForgeEnabled:2')


def blast(c, fight, seconds=70):
    """A fight until the time bomb of the player has gone off: the mark on the enemy, 120 frames later the blast. His health is what the blast takes."""
    go(c, 1, 'map'); c.ask_fight(fight); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90)
    sounds, end, seen = set(), time.monotonic() + seconds, 0
    while time.monotonic() < end and seen < 2:
        s = c.read(); apart = s['enemy_x'] - s['player_x']
        if s['scene'] != 'fight' or s['over']: break
        if s['bombs'] > seen:
            seen = s['bombs']; c.rest(.12); c.picture(f'blast-{seen}'); print('    blast', seen, 'enemy health', round(s['enemy_health'], 3), 'MB free', round(s['linear_free'] / 2 ** 20, 1))
        if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.02)
        else: c.press('A', after=.08)
    if not seen: raise RuntimeError('no bomb has gone off')
    if c.read()['scene'] == 'fight': c.win(); c.calm('map', 90)


@view(save=(*OPEN, 'level=12', 'item=WEAPON_LYNX_CLAWS:1200', 'wear=Weapon:WEAPON_LYNX_CLAWS', *BOMBER, 'enchant=WEAPON_LYNX_CLAWS:PERK_ITEM_SPECIAL_TIME_BOMB_WEAPON'), files=('fight_view', 'fight_pack'), live=True)
def bomb(c):
    """The time bomb of the claws of Lynx in the hands of the player."""
    blast(c, 'ZONE_2|Tournament|3')


@view(save=(*OPEN, 'level=8', *BOMBER, 'enchant=WEAPON_MACHETE:PERK_ITEM_SPECIAL_TIME_BOMB_WEAPON'), files=('fight_view', 'fight_pack', 'move_pack'), live=True)
def bomb_act1(c):
    """The same on a weapon of act 1 in act 1: the fight takes the pack of all acts for it."""
    blast(c, 'ZONE_1|Tournament|5')


@view(save=(*OPEN, 'level=12', 'win=ZONE_1|BOSS_LYNX|6', 'item=WEAPON_MACHETE:1200', 'item=ARMOR_CHAIN_ROBE:1200', 'item=HELM_BLOOD:1200'), files=('battle_rules', 'sf2_stages_oracle'), live=True)
def drawn(c):
    """The Ascension draws two or three perks for its opponent (three times, another set each time); the opponent of the contest without armor of act 2 has none."""
    go(c, 1, 'map')
    for n in range(3):
        c.ask_fight('ZONE_2|Ascension|1'); c.calm('fight', 90); s = c.wait(lambda s: s['stage'] == 2, 90); c.rest(1.5)
        c.picture(f'drawn-{n + 1}'); print('    perks of the opponent:', s['perks_theirs'], 'of the player:', s['perks_mine'], 'MB free', round(s['linear_free'] / 2 ** 20, 1))
        if s['perks_theirs'] < 2: raise RuntimeError('the drawn perks are not there')
        c.win(); c.calm('map', 90)
    c.ask_fight('ZONE_2|Challenge|15'); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); c.rest(.5); c.picture('no-armor'); c.win(); c.calm('map', 90)


CROWDED = (*OPEN, 'level=25', *BOMBER, 'win=ZONE_2|BOSS_HERMIT|6', 'win=ZONE_3|BOSS_BUTCHER|6', 'item=WEAPON_LYNX_CLAWS:2500', 'wear=Weapon:WEAPON_LYNX_CLAWS', 'enchant=WEAPON_LYNX_CLAWS:PERK_ITEM_SPECIAL_TIME_BOMB_WEAPON',
            'item=RANGED_NEEDLE:2500', 'wear=Ranged:RANGED_NEEDLE', 'item=MAGIC_FIRE_BALL:2500', 'wear=Magic:MAGIC_FIRE_BALL', 'item=ARMOR_CHAIN_ROBE:2500', 'item=HELM_BLOOD:2500')


@view(save=CROWDED, files=('fight_child', 'fight_view'), live=True)
def crowded(c):
    """The most things that two fighters can make: the Hermit in his third form (needles, water ball, storm) against needles, a magic and a time bomb."""
    go(c, 1, 'map'); c.ask_fight('ZONE_2|BOSS_HERMIT|6'); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); end, third = time.monotonic() + 100, None
    while time.monotonic() < end:
        s = c.read(); apart = s['enemy_x'] - s['player_x']
        if s['over'] or s['scene'] != 'fight' or s['window']: break
        if s['wins'] < 2: c.weaken()
        elif third is None:
            c.wait(lambda s: s['stage'] == 2, 60); third = time.monotonic(); c.charge(100); c.picture('crowded-third'); print('    the third form, MB free', round(c.read()['linear_free'] / 2 ** 20, 1)); continue
        elif time.monotonic() - third > 12: break
        if third and int(time.monotonic() * 2) % 4 == 0: c.press('Y', after=.1); c.press('X', after=.1)
        elif abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.02)
        else: c.press('A', after=.08)
    s = c.read(); c.picture('crowded-end'); print('    bombs', s['bombs'], 'wins', s['wins'], 'window', repr(s['window']))
    if third is None or s['window'] or s['scene'] != 'fight': raise RuntimeError(f'the fight has stopped: {s["scene"]}, window {s["window"]!r}, wins {s["wins"]}')
    if not s['over']: c.win()
    for _ in range(12):
        if c.read()['scene'] != 'fight': break
        c.press('A', after=.6)
    c.calm('map', 90)


@view(save=tuple(w for w in CROWDED if 'BOMB' not in w), files=(), live=True)
def crowded_plain(c):
    """The same without the time bomb."""
    crowded(c)


@view(save=(*OPEN, 'level=25', 'win=ZONE_1|BOSS_LYNX|6', 'win=ZONE_2|BOSS_HERMIT|6', 'win=ZONE_3|BOSS_BUTCHER|6', 'item=WEAPON_MACHETE:2500', 'item=ARMOR_CHAIN_ROBE:2500', 'item=HELM_BLOOD:2500', 'item=RANGED_NEEDLE:2500', 'wear=Ranged:RANGED_NEEDLE'),
      files=('fight_child', 'move_points'), live=True)
def needles(c):
    """The needles of the shop of act 4 in the hands of the player: he throws them again and again, nothing stops the fight."""
    go(c, 1, 'map')
    for name in ('ZONE_4|Tournament|3', 'ZONE_1|Tournament|5'):
        c.ask_fight(name); c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); end, sounds = time.monotonic() + 20, c.read()['sounds']
        while time.monotonic() < end:
            s = c.read()
            if s['over'] or s['scene'] != 'fight' or s['window']: break
            c.press('Y', after=.1)
        s = c.read(); print('   ', name, 'touches', s['touches'], 'sounds', s['sounds'] - sounds, 'scene', s['scene'], 'over', s['over'], 'window', repr(s['window']))
        if s['window'] or s['scene'] not in ('fight', 'map'): c.picture('needles-stopped'); raise RuntimeError('the fight has stopped')
        if s['scene'] == 'fight' and not s['over']: c.win()
        c.calm('map', 90)


def beat(c):
    """From the map with A to the results by the buttons of a player: they open with the money."""
    if c.read()['scene'] == 'map': c.press('A', after=.5); c.dialogs()
    c.calm('fight', 90); c.wait(lambda s: s['stage'] == 2, 90); end = time.monotonic() + 80
    while not c.read()['page'] and time.monotonic() < end:
        c.weaken(); s = c.read(); apart = s['enemy_x'] - s['player_x']
        if abs(apart) > 110: c.press(stick=(1 if apart > 0 else -1, 0), seconds=.1, after=.02)
        else: c.press('A', after=.1)
    s = c.read()
    if s['page'] != 2 or s['over'] != 1: raise RuntimeError(f'the results open with page {s["page"]}, over {s["over"]}')


def close(c, name, drops, then='map'):
    """The pages one after another: a press shows the whole number, the next one goes on. drops: a page of what has dropped follows the money."""
    c.rest(5.5); c.picture(f'{name}-money'); c.press('A', after=.4)
    if (c.read()['page'] == 1) != drops: raise RuntimeError('the page of what has dropped' + (' does not follow the money' if drops else ' is there without anything'))
    if drops: c.rest(1.4); c.picture(f'{name}-dropped'); c.press('A', after=.4)
    c.wait(lambda s: s['scene'] == then and not s['wanted'], 60); c.rest(.6); c.picture(f'{name}-{then}')
    if then == 'map': c.dialogs()


@view(save=(*OPEN, 'level=20', 'item=WEAPON_MACHETE:2000', 'item=ARMOR_CHAIN_ROBE:2000', 'item=HELM_BLOOD:2000', 'zone=ZONE_2', *(f'win=ZONE_1|BOSS_LYNX|{n}' for n in range(2, 7)), *(f'win=ZONE_2|Tournament|{n}' for n in range(1, 11)),
            'battle=ZONE_2|Tournament', 'battle=ZONE_2|BOSS_HERMIT', 'focus=ZONE_2|Tournament|', 'set=CurrentZone:ZONE_2', 'set=ForgeEnabled:2', 'set=EclipseModeEnabled:1',
            'set=EclipseModeTutorialPart2:1'), files=('hud_results', 'forge', 'game'), live=True)
def drops(c):
    """Tournament 11 of act 2 with the forge open: the shadow energy on a page of its own behind the money, nothing on the map."""
    go(c, 1, 'map'); beat(c); close(c, 'drops', True)


@view(save=(*OPEN, 'level=20', *(f'win=ZONE_1|BOSS_LYNX|{n}' for n in range(2, 7)), *(f'win=ZONE_1|BOSS_LYNX_ECLIPSEMODE|{n}' for n in range(1, 6)), 'win=ZONE_2|BOSS_HERMIT|6',
            'battle=ZONE_1|BOSS_LYNX_ECLIPSEMODE', 'focus=ZONE_1|BOSS_LYNX_ECLIPSEMODE|', 'set=CurrentZone:ZONE_1', 'set=ForgeEnabled:2', 'set=EclipseModeEnabled:1',
            'set=EclipseModeTutorialPart2:1', 'set=EclipseModeReplayTutorial:1', 'set=InEclipseMode:1', 'set=PortEclipseMode:On', 'set=PortMapMask:0xDBA37D90'),
      files=('hud_results',), live=True)
def drops_weapon(c):
    """The Lynx of the eclipse, fight 6: her Claws above the energy."""
    go(c, 1, 'map'); beat(c); close(c, 'claws', True)


@view(files=('hud_results', 'forge'), live=True)
def drops_none(c):
    """Act 1, the forge is not open: the results are the money alone."""
    go(c, 1, 'map'); beat(c); close(c, 'none', False)


def difference(new, old):
    """Share of the pixels of the top screen that are not the same to the eye."""
    a, b = (Image.open(p).convert('L') for p in (new, old))
    return 1.0 if a.size != b.size else ImageStat.Stat(ImageChops.difference(a, b).point(lambda v: 255 if v > 24 else 0)).mean[0] / 255


def empty(path):
    return ImageStat.Stat(Image.open(path).convert('L').crop((0, 0, 400, 240))).stddev[0] < 4


def changed():
    names = subprocess.run(['git', 'status', '--porcelain'], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    names += subprocess.run(['git', 'diff', '--name-only', 'HEAD~1'], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [n for n, v in VIEWS.items() if any(f'/{f}' in names or f in names for f in v['files'])]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('views', nargs='*')
    parser.add_argument('--app', type=Path, default=ROOT / 'build/recovery/day')
    parser.add_argument('--stereo', action='store_true', help='3D at 100 %%, both eyes side by side')
    parser.add_argument('--new', action='store_true')
    parser.add_argument('--all', action='store_true')
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--accept', action='store_true')
    parser.add_argument('--sound', action='store_true', default=True)
    args = parser.parse_args()
    if args.list:
        return print('\n'.join(f'{n}: {", ".join(v["files"])}' for n, v in VIEWS.items()))
    names = args.views or (list(VIEWS) if args.all else changed())
    kind = ('new' if args.new else 'old') + ('-stereo' if args.stereo else '')
    kept, bad, started, board = ROOT / f'build/recovery/quick-kept/{kind}', [], time.monotonic(), []
    kept.mkdir(parents=True, exist_ok=True)
    for name in names:
        v = VIEWS[name]
        save = make_save(args.app, ROOT / f'build/recovery/quick/{name}.sf2', *v['save']) if v['save'] else None
        at = time.monotonic()
        try:
            with Console(args.app, f'quick-{name}', model='new' if args.new else 'old', depth=100 if args.stereo else 0, stereo=args.stereo, sound=args.sound, save=save, speed=400) as c:
                if name not in ('lesson', 'film'):
                    c.pass_film(); c.calm('dojo', 60); c.dialogs()
                elif name == 'lesson':
                    c.pass_film()
                v['run'](c)
                folder, pictures = c.checks, list(dict.fromkeys(c.pictures))
                costs = c.costs
        except Exception as e:
            bad.append(f'{name}: {str(e)[:700]}')
            traceback.print_exc(limit=3)
            continue
        for p in pictures:
            path, old = folder / p, kept / p
            board.append(path)
            if empty(path):
                bad.append(f'{p}: the top screen is empty')
            if old.exists() and not v['live'] and (d := difference(path, old)) > .01:
                print(f'  {p}: {d:.1%} of it is different now')
            if args.accept:
                shutil.copyfile(path, old)
        print(f'{name}: {time.monotonic() - at:.0f} s, ' + ', '.join(f'{p[:-4]} {costs.get(p, "")}' for p in pictures), flush=True)
    if board:
        rows = [Image.open(p).convert('RGB') for p in board]
        w, h = max(i.width for i in rows) + 8, max(i.height for i in rows) + 8
        sheet = Image.new('RGB', (w * min(4, len(rows)), h * ((len(rows) + 3) // 4)), (70, 70, 70))
        for i, picture in enumerate(rows):
            sheet.paste(picture, (i % 4 * w, i // 4 * h))
        sheet.save(ROOT / f'build/recovery/quick/board-{kind}.png')
        print(f'look: build/recovery/quick/board-{kind}.png')
    print(f'{"FAIL" if bad else "PASS"}: {len(names)} views, {time.monotonic() - started:.0f} s')
    print('\n'.join(bad))
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
