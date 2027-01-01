"""Offline projection of ConditionKeys 4a45c628, checked against real XML ARM."""
KEYS = {'Up': 1, 'Up-Forward': 2, 'Forward': 3, 'Down-Forward': 4,
        'Down': 5, 'Down-Back': 6, 'Back': 7, 'Up-Back': 8,
        'BigUp': 9, 'BigDown': 10, 'BigBack': 11, 'BigForward': 12,
        'Punch': 13, 'Kick': 14, 'Ranged': 15, 'Magic': 16,
        'RaidCharge': 17, 'Super': 18}


def condition_keys(node):
    lists = [[], [], []]
    for child in node:
        key = KEYS[child.get('Type', '')]
        press = child.get('PressType', '')
        if press in ('Tap', 'Hold', 'Release'):
            lists[('Tap', 'Hold', 'Release').index(press)].append(key)
    disjoint = int(len(lists[0]) != 1 and not set(lists[0]).intersection(lists[1]))
    direct = lists+[disjoint]
    mirrored = [[10-key if 2 <= key <= 8 else key for key in row] for row in lists]+[disjoint]
    return [direct, mirrored]
