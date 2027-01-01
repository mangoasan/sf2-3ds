#!/usr/bin/env python3
"""The shop of the port (engine/src/shop.c) over list.xml: every item for sale with its level and prices, the upgrades of the knives, buying
and wearing, under ASan and UBSan. The numbers are compared with the XML read by another parser; the original code is not run here."""
import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import sf2_data_files as D
import sf2_game_files
from sf2_recovery import ROOT


def main():
    root = D.load_xml(sf2_game_files.TABLES / 'list.xml')
    items = [i for i in root.find('Items') if i.tag == 'Item']
    number = lambda i, k: int(i.get(k) or 0)
    with tempfile.TemporaryDirectory(prefix='sf2-shop-') as d:
        d = Path(d)
        sf2_game_files.prepare(d, ratings=False)             # the shop reads none of them; verify-difficulty.py compares them
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', ROOT / 'engine/include',
                        ROOT / 'engine/tests/test_shop.c', *(ROOT / f'engine/src/{s}.c' for s in ('shop', 'account', 'data_tree')), '-o', d / 't'], check=True)
        run = subprocess.run([d / 't', d / 'romfs/game'], capture_output=True, text=True)
        if run.returncode:
            raise SystemExit(run.stdout[-800:] + run.stderr[-2000:])
    lines = [l.split() for l in run.stdout.splitlines()]
    first = [l[1:] for l in lines if l[0] == 'act1']
    sold = {l[1]: l for l in lines if l[0] not in ('upgrade', 'act1', 'step')}
    coins = 0

    lists = {u.get('Name'): list(u) for u in root.find('UpgradeList')}
    priced = {}                                                 # the first item of a Type and Level that has both prices
    for i in items:
        if number(i, 'Price') and number(i, 'BonusPrice'):
            priced.setdefault(i.get('Type'), {}).setdefault(number(i, 'Level'), (number(i, 'Price'), number(i, 'BonusPrice')))

    def rate(kind, level, step, bonus):
        """The rule of the port for what is sold for rubies only: the rate of its level; the same step for coins where that says nothing."""
        row = next((u for u in lists[f'{kind}_Bonus'] if number(u, 'UpgradeLevel') == step), None)
        usual = bonus * number(row, 'Price') // number(row, 'BonusPrice') if row is not None and number(row, 'BonusPrice') else 0
        known = sorted(l for l in priced[kind] if l <= level)
        price = 0
        if known:
            p, b = priced[kind][known[-1]]
            price = bonus * p // b
        if usual and (not known or known[-1] != level or price > usual or price * 2 < usual):
            price = usual
        if usual and not (usual <= 2 * price and price <= usual):
            raise SystemExit(f'{kind} {step}: {price} coins, {usual} for the same step of the usual list')
        return (price + 9) // 10 * 10
    for i in items:
        if i.get('Type') not in ('Weapon', 'Armor', 'Helm', 'Ranged', 'Magic'):
            continue
        for_sale = number(i, 'ShopHide') != 1 and (number(i, 'Price') or number(i, 'BonusPrice')) and (number(i, 'Level') or 1) <= 52
        if bool(for_sale) != (i.get('Name') in sold):
            raise SystemExit(f'{i.get("Name")}: for sale {bool(for_sale)}')
        if not for_sale:
            continue
        kind, _, level, price, bonus, upgrade = sold[i.get('Name')]
        want = number(i, 'Price')
        if not want:                                            # the rule of the port for items sold for rubies only
            want = rate(kind, number(i, 'Level'), number(i, 'UpgradeLevel'), number(i, 'BonusPrice'))
            coins += 1
        if (int(level), int(price), int(bonus), int(upgrade)) != (number(i, 'Level') or 1, want, number(i, 'BonusPrice'), number(i, 'UpgradeLevel')):
            raise SystemExit(f'{i.get("Name")}: {sold[i.get("Name")]}, {want} expected')
    # Every step of every thing: the prices of the file, or the rate at the level of the step.
    by_name = {i.get('Name'): i for i in items}
    taken = {}
    for _, kind, name, to, level, price, bonus in (l for l in lines if l[0] == 'step'):
        taken.setdefault((kind, name), []).append((int(to), int(level), int(price), int(bonus)))
    all_steps = 0
    for (kind, name), got in taken.items():
        own = by_name[name].find('Upgrades')
        rows = lists[own.get('Template')] if own.get('Template') else list(own)
        want = [(number(u, 'UpgradeLevel'), number(u, 'Level'), number(u, 'Price') or rate(kind, number(u, 'Level'), number(u, 'UpgradeLevel'), number(u, 'BonusPrice')), number(u, 'BonusPrice'))
                for u in sorted(rows, key=lambda u: number(u, 'UpgradeLevel')) if number(u, 'UpgradeLevel') > number(by_name[name], 'UpgradeLevel')]
        if got != want:
            raise SystemExit(f'the steps of {name} differ: {[(g, w) for g, w in zip(got, want) if g != w][:3]} {len(got)} {len(want)}')
        all_steps += len(got)
    # Act 1: no label is on. Weakest first, locked by the level only (docs/SHOP_LAYOUT.md, 2.3).
    for kind in ('Weapon', 'Armor', 'Helm', 'Ranged', 'Magic'):
        mine = [i for i in items if i.get('Type') == kind and number(i, 'ShopHide') != 1 and not (i.get('PackLabel') or i.get('GroupID')) and
                (number(i, 'Price') or number(i, 'BonusPrice'))]
        want = [[kind, i.get('Name'), str(int(number(i, 'Level') > 1))] for i in sorted(mine, key=lambda i: number(i, 'UpgradeLevel'))]
        if [l for l in first if l[0] == kind] != want:
            raise SystemExit(f'the {kind} of act 1 differ: {[l for l in first if l[0] == kind]} {want}')
    # A roll of the application that is too short drops the strongest things, those of the newest act.
    room = int(re.search(r'kTabs = 5, kMost = (\d+)', (ROOT / 'fighter/source/shop_screen.h').read_text()).group(1))
    for kind in ('Weapon', 'Armor', 'Helm', 'Ranged', 'Magic'):
        there = sum(i.get('Type') == kind for i in items)
        if there > room:
            raise SystemExit(f'{there} things of the type {kind}, the roll of the shop holds {room}')
    # 0x4a2557b0, again by its words: the highest Milestone the level allows, above the item's own level 1, else the next step.
    table = next(u for u in root.find('UpgradeList') if u.get('Name') == 'Weapon_Bonus')
    have, want = 100, []
    for level in (2, 3, 4, 6, 7, 8):
        while True:
            above = [u for u in table if number(u, 'UpgradeLevel') > have]
            great = [u for u in above if u.get('Milestone') == '1' and 1 < number(u, 'Level') <= level]
            pick = max(great, key=lambda u: number(u, 'UpgradeLevel')) if great else min(above, key=lambda u: number(u, 'UpgradeLevel'))
            if number(pick, 'Level') > level:
                break
            have = number(pick, 'UpgradeLevel')
            want.append((have, number(pick, 'Price'), number(pick, 'WeaponDamage'), level))
    steps = [tuple(map(int, l[1:])) for l in lines if l[0] == 'upgrade']
    if steps != want:
        raise SystemExit(f'the upgrades of the knives differ: {steps} {want}')
    if len(sys.argv) > 1:                                       # the lines themselves, for a table
        Path(sys.argv[1]).write_text(run.stdout)
    print(f'{len(first)} items in act 1, {len(sold)} in all, {coins} of them with a price of the port, {len(steps)} upgrades, {all_steps} steps of all things; result {hashlib.sha256(run.stdout.encode()).hexdigest()}')


if __name__ == '__main__':
    main()
