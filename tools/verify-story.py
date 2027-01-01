#!/usr/bin/env python3
"""Act 1 from the new game to zone 2 without pictures: engine/tests/test_story.c answers the dialogs and wins the fights in the order
of the map, on the files the game has. ASan and UBSan; three players, who lose every fight 0, 1 and 2 times first.

This runs the port only. The rules of the quests are compared with the original by tools/verify-quests.py; the order of the dialogs
here is read against story.xml by the list EXPECTED, it is not a recording of the original game."""
import hashlib
import subprocess
import tempfile
from pathlib import Path

import sf2_game_files
from sf2_recovery import ROOT

SOURCES = ('quest', 'account', 'data_tree')
# In this order, among others.
EXPECTED = ('tutorial_bodyguard_win_1', 'tutorial_girl_hello', 'focus ZONE_1|Tournament|', 'tutorial_girl_winn_tournament_1', 'dlgSenseiCongratulation',
            'zone1_guard2_greetings', 'zone1_guard2_defeated', 'tutorial_girl_duel_1', 'focus ZONE_1|Duel|',
            'zone1_guard3_greetings', 'zone1_guard3_defeated', 'zone1_guard4_greetings', 'zone1_guard4_defeated', 'zone1_guard5_greetings', 'zone1_guard5_defeated',
            'zone1_lynx_greetings', 'lynx_beaten', 'zone1_seal_drop', 'endzone1_sensei_1', 'endzone1_girl_come_along', 'focus ZONE_2|BOSS_HERMIT| 100', 'zone2_begin_1')
# Survival opens after the sixth fight of the Tournament or, by SurvivalUnlock, after the second defeat in one: anywhere before act 2.
ANYWHERE = ('tutorial_tournament_fail_1', 'focus ZONE_1|Survival|')
LOSER = ('tutorial_buy_armor_1', 'tutorial_buy_armor_3', 'tutorial_bodyguard_fail_1', 'lynx_won')
# Files the port leaves out on purpose (docs/PORT_RULES.md): discounts and the quests of the network.
LEFT_OUT = {'? file assets/quests_cdn.xml', '? file assets/quest_extensions/dynamic_discounts.xml', '? file assets/quest_extensions/promotions.xml'}


def main():
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory(prefix='sf2-story-') as d:
        d = Path(d)
        sf2_game_files.prepare(d, ratings=False)
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', ROOT / 'engine/include',
                        ROOT / 'engine/tests/test_story.c', *(ROOT / f'engine/src/{s}.c' for s in SOURCES), '-o', d / 'story'], check=True)
        for losses in (0, 1, 2):
            run = subprocess.run([d / 'story', d / 'romfs/game', '7', str(losses)], capture_output=True, text=True)
            if run.returncode or run.stderr:
                raise SystemExit(f'{losses} losses: exit {run.returncode}\n{run.stdout[-1500:]}\n{run.stderr[-1500:]}')
            text, at = run.stdout, 0
            for word in EXPECTED:
                at = text.find(word, at)
                if at < 0:
                    raise SystemExit(f'{losses} losses: {word} does not follow')
            if any(word not in text for word in ANYWHERE):
                raise SystemExit(f'{losses} losses: Survival does not open')
            if losses and any(word not in text for word in LOSER):
                raise SystemExit(f'{losses} losses: the advice after a defeat is missing')
            strange = {line for line in text.split('\n') if line.startswith(('?', '!'))} - LEFT_OUT
            if strange or 'END zone ZONE_2' not in text:
                raise SystemExit(f'{losses} losses: {strange}')
            digest.update(text.encode())
            print(f'{losses} losses: {text.count("WIN ")} fights won, {text.count("  dialog ")} dialogs, act 2 is open')
    print('result', digest.hexdigest())


if __name__ == '__main__':
    main()
