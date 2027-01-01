#!/usr/bin/env python3
"""The story of acts 2 to 6 and of the interlude without pictures, from the last fight of act 1 through the interlude to the first map of act 7: engine/tests/test_zones.c answers the
dialogs and wins the fights in the order of the map, on the files the game has. ASan and UBSan; three players, who lose every fight 0, 1 and
2 times first. After every fight the save goes through its file, behind every boss the program starts anew, and once in every act it is
switched off in the middle of the words after the last fight.

This runs the port only. The rules of the quests are compared with the original by tools/verify-quests.py; the order of the dialogs here
is read from the story files of the zones, it is not a recording of the original game. What it does not see: pictures, sounds, the fights."""
import hashlib
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import sf2_data_files as D
import sf2_game_files
import sf2_roots
from sf2_recovery import INPUT, ROOT

SOURCES = ('quest', 'account', 'data_tree')
ZONES = {2: ('BOSS_HERMIT', 'greenseal'), 3: ('BOSS_BUTCHER', 'redseal'), 4: ('BOSS_WASP', 'purpleseal'), 5: ('BOSS_HUNTRESS', 'orangeseal'), 6: ('BOSS_SAMURAI', 'jadeseal')}
IM, ALL = ('lynx', 'hermit', 'butcher', 'wasp', 'widow', 'shogun'), ('BOSS_LYNX', *(b for b, _ in ZONES.values()))
NEXT = {3: 'BOSS_BUTCHER', 4: 'BOSS_WASP', 5: 'BOSS_HUNTRESS', 6: 'BOSS_SAMURAI'}
# Files the port leaves out on purpose (docs/PORT_RULES.md): discounts and the quests of the network.
LEFT_OUT = {'? file assets/quests_cdn.xml', '? file assets/quest_extensions/dynamic_discounts.xml', '? file assets/quest_extensions/promotions.xml'}


def expected(zone):
    """The first words of every quest of the six fights of the boss, in the order of the story file, and the way to the next zone."""
    boss, seal = ZONES[zone]
    story = {q.get('Name'): q for q in D.load_xml(INPUT / f'unpacked/files/assets/quest_extensions/zone_{zone}/story.xml')}
    out = []
    for number in range(1, 7):
        name = f'ZONE_{zone}|{boss}|{number}'
        if zone == 6 and number == 5:                       # a fight of the story stands before guard 5
            before = [q for q in story.values() if any(c.get('Value2') == 'ZONE_6|QuestBattle|1' for c in q.findall('Conditions/Equal'))]
            out += [line.get('Text') for q in before if q.find('Events/FightEnter') is not None for line in q.find('Actions').findall('Dialog/Line')]
            out.append('WIN ZONE_6|QuestBattle|1 ')
            out += [line.get('Text') for q in before if q.find('Events/FightEnd') is not None for line in q.find('Actions').findall('Dialog/Line')]
        for event in ('FightEnter', 'FightEnd'):
            for q in story.values():
                says = [c.get('Value2') for c in q.findall('Conditions/Equal') if c.get('Value1') in ('_$Fight', '_$FightResult')]
                if q.find(f'Events/{event}') is not None and name in says and 'Loss' not in says:
                    out += [line.get('Text') for line in q.find('Actions').findall('Dialog/Line')]
            if event == 'FightEnter':
                out.append(f'WIN {name} ')
    if zone == 6:                                           # the last battle, its film, and the way into the interlude
        for q in story.values():
            says = [c.get('Value2') for c in q.findall('Conditions/Equal')]
            if 'ZONE_6|FINAL_BATTLE|1' in says and q.find('Actions/Dialog') is not None:
                out += [line.get('Text') for line in q.find('Actions').findall('Dialog/Line')]
        return out + ['film shadow_gate.mp4', 'focus ZONE_7|BOSS_TITAN_LOCKED| 100', 'im_begin_1', 'act Interlude', 'dlgDenomination2', 'film shadow_gate.mp4'], 'zone6_seal_drop'
    return out, f'zone{zone}_seal_drop', f'act Act_{zone + 1}', f'focus ZONE_{zone + 1}|{NEXT[zone + 1]}| 100'


def interlude(losses, part):
    """111 fights less the four of the Stranger that is not drawn, every boss with his words, the way to act 7."""
    at = 0
    for word in (*(w for n, who in enumerate(IM, 1) for w in (f'im_{who}_greetings', f'WIN ZONE_{n}|{ALL[n - 1]}_INTERMISSION|1 ', f'im_{who}_defeated')), *((*(f'im_ending_{n}' for n in range(1, 7)), 'act Act_7_Chapter_1') if losses != 1 else ('OFF in the middle of ImShogunDefeated', 'START', 'focus ZONE_7|Tournament|'))):
        found = part.find(word, at)
        if found < 0:
            raise SystemExit(f'{losses} losses, the interlude: {word} does not follow')
        at = found
    wins = set(re.findall(r'^WIN (ZONE_\d\|(?:Tournament|Challenge|Survival|Duel|BOSS_\w+?)_INTERMISSION\|\d) ', part, re.M))
    if len(wins) != 6 * 8 + 5 * 8 + 3 * 6 or len(re.findall(r'^WIN ZONE_6\|Stranger_INTERMISSION\|', part, re.M)) != 1 or 'intermission_stranger_1_drop' not in part:
        raise SystemExit(f'{losses} losses, the interlude: {len(wins)} fights')


def main():
    digest = hashlib.sha256()
    words = (INPUT / 'unpacked/files/assets/localizations/eng.xml').read_text()
    with tempfile.TemporaryDirectory(prefix='sf2-zones-') as d:
        d = Path(d)
        sf2_game_files.prepare(d, ('Punchbag', *sf2_roots.EVERY[:7]), ratings=False, ahead=True)
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', ROOT / 'engine/include',
                        ROOT / 'engine/tests/test_zones.c', *(ROOT / f'engine/src/{s}.c' for s in SOURCES), '-o', d / 'zones'], check=True)
        with ThreadPoolExecutor(3) as pool:
            runs = list(pool.map(lambda losses: subprocess.run([d / 'zones', d / 'romfs/game', '7', str(losses), '7'], capture_output=True, text=True), (0, 1, 2)))
        for losses, run in enumerate(runs):
            text = run.stdout
            if run.returncode or run.stderr:
                raise SystemExit(f'{losses} losses: exit {run.returncode}\n{text[-1500:]}\n{run.stderr[-1500:]}')
            parts = {int(n): part for n, part in re.findall(r'^ZONE (\d)\n(.*?)(?=^ZONE \d\n|^END )', text, re.S | re.M)}
            interlude(losses, parts.pop(7))
            for zone, part in parts.items():
                lines, *way = expected(zone)
                at = 0
                for word in lines:
                    found = part.find(word, at)
                    if found < 0:
                        raise SystemExit(f'{losses} losses, zone {zone}: {word} does not follow')
                    at = found
                for word in (*way, f'common_challenge_unlock' if zone > 2 else 'tutorial_challenge', 'common_duel_unlock', f'WIN ZONE_{zone}|Stranger|', f'focus ZONE_{zone}|Challenge| 0',
                             f'focus ZONE_{zone}|Duel| 0', 'OFF in the middle of'):
                    if word not in part:
                        raise SystemExit(f'{losses} losses, zone {zone}: no {word}')
                wins = len(set(re.findall(rf'^WIN ZONE_{zone}\|(?:Tournament|Challenge|{ZONES[zone][0]})\|\d+ ', part, re.M)))
                if wins != 54 or part.count(f'WIN ZONE_{zone}|Duel|1') != 2:
                    raise SystemExit(f'{losses} losses, zone {zone}: {wins} fights of 54')
                if f'seal drop_name_{ZONES[zone][1]} 0' not in text or f'drop_name_{ZONES[zone][1]}: ' not in part:       # won, and gone with the gates
                    raise SystemExit(f'zone {zone}: no seal')
            strange = {line for line in text.split('\n') if line.startswith(('?', '!'))} - LEFT_OUT
            silent = {w for w in re.findall(r' (FULL_DESCRIPTION_\w+)', text) if f'"{w}"' not in words}
            if set(parts) != set(ZONES) or strange or silent or ('END zone ZONE_7 focus ZONE_7|' if losses != 1 else 'END zone ZONE_IM focus ZONE_7|Tournament|') not in text or 'lost 0 ' not in text or 'refused 0 strange 0' not in text:
                raise SystemExit(f'{losses} losses: {strange} without words: {silent}')
            digest.update(text.encode())
            print(f'{losses} losses: {text.count("WIN ")} fights won, {text.count("LOSS ")} lost, {text.count("  dialog ")} dialogs, {text.count("START ")} starts;', re.search(r'^END .*', text, re.M).group(0)[4:])
    print('PASS zones 2 to 6 and the interlude to the first map of act 7, result', digest.hexdigest())


CHAPTERS = ('ZONE_7|MINIBOSS_CYPHER|1', 'ZONE_7|MINIBOSS_HYPERION|1', 'TRAP', 'ZONE_7|MINIBOSS_ANCIENT|1', 'ZONE_7|Tournament2|8', 'ZONE_7|MINIBOSS_SHROUD2|1', 'act Act_7_Chapter_3', 'ZONE_7|Challenge1_1|8',
            'ZONE_7|C3_Tournament|24', 'focus ZONE_7|C3_BOSS_TITAN|', *(f'ZONE_7|C3_BOSS_TITAN|{n}' for n in range(1, 6)), 'ZONE_7|C3_FightWithMay|1', 'ZONE_7|C3_BOSS_TITAN|6', 'film Shadow_fight_ending.mp4')
FIGHTS_7 = {'Tournament': 24, 'Challenge': 16, 'Challenge1_1': 8, 'Tournament2': 8, 'C3_Tournament': 24, 'C3_Challenge': 24, 'C3_BOSS_TITAN': 6, 'C3_FightWithMay': 1, 'MINIBOSS_CYPHER': 1, 'MINIBOSS_HYPERION': 1,
            'MINIBOSS_ANCIENT': 1, 'MINIBOSS_SHROUD2': 1, 'Survival': 1, 'Survival2': 1, 'C3_Survival': 1, 'C3_Duel': 1}
# The raids need a server (docs/ACT7_PLAN.md).
LEFT_OUT_7 = {'? action RaidsButtonTutorial'}


def act_7():
    """--act7: the same story on to the end of act 7, three chapters, May and the Titan. A result of its own."""
    digest = hashlib.sha256()
    words = (INPUT / 'unpacked/files/assets/localizations/eng.xml').read_text()
    with tempfile.TemporaryDirectory(prefix='sf2-zones-') as d:
        d = Path(d)
        sf2_game_files.prepare(d, ('Punchbag', *sf2_roots.EVERY[:7]), ratings=False, ahead=True)
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', ROOT / 'engine/include',
                        ROOT / 'engine/tests/test_zones.c', *(ROOT / f'engine/src/{s}.c' for s in SOURCES), '-o', d / 'zones'], check=True)
        with ThreadPoolExecutor(3) as pool:
            runs = list(pool.map(lambda losses: subprocess.run([d / 'zones', d / 'romfs/game', '7', str(losses), '8'], capture_output=True, text=True), (0, 1, 2)))
        for losses, run in enumerate(runs):
            text = run.stdout
            if run.returncode or run.stderr:
                raise SystemExit(f'{losses} losses: exit {run.returncode}\n{text[-1500:]}\n{run.stderr[-1500:]}')
            part = text[text.index('\nZONE 8\n'):]
            at = 0
            for word in CHAPTERS:
                at = part.find(word if word[:4] in ('TRAP', 'act ', 'focu', 'film') else f'WIN {word} ', at)
                if at < 0:
                    raise SystemExit(f'{losses} losses, act 7: {word} does not follow')
            won = {}
            for battle, _ in set(re.findall(r'^WIN ZONE_7\|(\w+)\|(\d+) ', part, re.M)):
                won[battle] = won.get(battle, 0) + 1
            strange = {line for line in text.split('\n') if line.startswith(('?', '!'))} - LEFT_OUT - LEFT_OUT_7
            silent = {w for w in re.findall(r'  dialog \S*: .*?\b(zone7_\w+)', part) if f'"{w}"' not in words}
            labels = set(re.findall(r'^label (\S+)', text, re.M))
            if won != FIGHTS_7 or strange or silent or not {'ZONE_7', 'ZONE_7_2', 'ZONE_7_3'} <= labels or 'lost 0 ' not in text or 'refused 0 ' not in text:
                raise SystemExit(f'{losses} losses: {won} {strange} without words: {silent} {labels}')
            digest.update(text.encode())
            print(f'{losses} losses: {part.count("WIN ")} fights won, {part.count("LOSS ")} lost, {part.count("  dialog ")} dialogs;', re.search(r'^END .*', text, re.M).group(0)[4:])
    print('PASS act 7 to the film of the end, result', digest.hexdigest())


if __name__ == '__main__':
    act_7() if '--act7' in sys.argv else main()
